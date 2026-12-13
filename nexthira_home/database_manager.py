from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Request

from . import os_compat
from fastapi.responses import FileResponse

BACKUP_DIR = Path(os.environ.get("NEXTHIRA_DATABASE_BACKUP_DIR", "/var/backups/nexthira-home/databases"))
INSTALL_LOG = Path(os.environ.get("NEXTHIRA_DATABASE_INSTALL_LOG", str(Path(os.environ.get("NEXTHIRA_LOG_DIR", "/var/log/nexthira-home")) / "database-install.log")))
INSTALL_STATE: dict[str, Any] = {"pid": None, "engine": None}
MANAGED_START = "# BEGIN NEXTHIRA HOME MANAGED REMOTE ACCESS"
MANAGED_END = "# END NEXTHIRA HOME MANAGED REMOTE ACCESS"
MYSQL_MANAGED_MARKER = "# Managed by Nexthira Home"
ENGINE_LABELS = {"mariadb": "MariaDB / MySQL", "postgresql": "PostgreSQL"}
SYSTEM_DATABASES = {
    "mariadb": {"information_schema", "mysql", "performance_schema", "sys"},
    "postgresql": {"postgres", "template0", "template1"},
}


class DatabaseCommandError(RuntimeError):
    pass


def validate_engine(value: Any) -> str:
    engine = str(value or "").strip().lower()
    if engine not in ENGINE_LABELS:
        raise HTTPException(400, "Unsupported database engine.")
    return engine


def validate_identifier(value: Any, *, username: bool = False) -> str:
    name = str(value or "").strip()
    maximum = 32 if username else 63
    pattern = r"[A-Za-z_][A-Za-z0-9_-]{0," + str(maximum - 1) + r"}"
    if not re.fullmatch(pattern, name):
        kind = "Username" if username else "Database name"
        raise HTTPException(400, f"{kind} must start with a letter or underscore and contain only letters, numbers, underscores or hyphens (maximum {maximum} characters).")
    return name


def mysql_identifier(value: str) -> str:
    return chr(96) + value + chr(96)


def mysql_literal(value: str) -> str:
    if chr(0) in value or "\n" in value or "\r" in value or "\\" in value:
        raise HTTPException(400, "MariaDB/MySQL values cannot contain null bytes, line breaks or backslashes.")
    # Doubled quotes are safe with and without NO_BACKSLASH_ESCAPES.
    return "'" + value.replace("'", "''") + "'"


def postgres_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def postgres_literal(value: str) -> str:
    if chr(0) in value or "\n" in value or "\r" in value:
        raise HTTPException(400, "Values cannot contain null bytes or line breaks.")
    return "E'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def validate_password(value: Any) -> str:
    password = str(value or "")
    if len(password) < 12:
        raise HTTPException(400, "Database passwords must contain at least 12 characters.")
    if len(password) > 128 or chr(0) in password or "\n" in password or "\r" in password:
        raise HTTPException(400, "Password is too long or contains unsupported characters.")
    return password


def validate_mysql_host(value: Any) -> str:
    host = str(value or "localhost").strip()
    if host in {"localhost", "%"}:
        return host
    try:
        ipaddress.ip_address(host)
    except ValueError:
        raise HTTPException(400, "MySQL host must be localhost, %, or an exact IP address.")
    return host


def validate_cidr(value: Any) -> str:
    try:
        network = ipaddress.ip_network(str(value or "").strip(), strict=False)
    except ValueError:
        raise HTTPException(400, "Enter a valid network CIDR, for example 192.168.1.0/24.")
    if network.prefixlen == 0:
        raise HTTPException(400, "A world-open network (0.0.0.0/0 or ::/0) is not allowed.")
    return str(network)


def validate_port(value: Any, default: int) -> int:
    try:
        port = int(value if value not in (None, "") else default)
    except (TypeError, ValueError):
        raise HTTPException(400, "Database port must be a number.")
    if not 1024 <= port <= 65535:
        raise HTTPException(400, "Database port must be between 1024 and 65535.")
    return port


def run_command(args: list[str], *, input_text: str | None = None, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, input=input_text, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise DatabaseCommandError("Database command timed out.") from exc
    except FileNotFoundError as exc:
        raise DatabaseCommandError(f"Required command not found: {args[0]}") from exc


def service_exists(unit: str) -> bool:
    result = run_command(["systemctl", "show", unit, "--property=LoadState", "--value"], timeout=8)
    return result.returncode == 0 and result.stdout.strip() not in {"", "not-found"}


def service_active(unit: str) -> bool:
    return run_command(["systemctl", "is-active", "--quiet", unit], timeout=8).returncode == 0


def mysql_service() -> str:
    return "mariadb.service" if service_exists("mariadb.service") else "mysql.service"


def mysql_binary() -> str | None:
    return shutil.which("mariadb") or shutil.which("mysql")


def mysql_dump_binary() -> str | None:
    return shutil.which("mariadb-dump") or shutil.which("mysqldump")


def postgres_service() -> str:
    try:
        config, _hba = postgres_config_paths()
        version = config.parent.parent.name
        cluster = config.parent.name
        return f"postgresql@{version}-{cluster}.service"
    except (HTTPException, DatabaseCommandError, OSError):
        return "postgresql.service"


def mysql_query(sql: str, timeout: int = 30) -> str:
    binary = mysql_binary()
    if not binary:
        raise DatabaseCommandError("MariaDB/MySQL client is not installed.")
    result = run_command([binary, "--protocol=socket", "--batch", "--raw", "--skip-column-names"], input_text=sql, timeout=timeout)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "MariaDB/MySQL command failed."
        raise DatabaseCommandError(detail[:1200])
    return result.stdout.strip()


def postgres_query(sql: str, database: str = "postgres", timeout: int = 30) -> str:
    result = run_command(
        ["runuser", "-u", "postgres", "--", "psql", "-X", "-q", "-A", "-t", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-p", str(postgres_port()), "-d", database],
        input_text=sql,
        timeout=timeout,
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "PostgreSQL command failed."
        raise DatabaseCommandError(detail[:1200])
    return result.stdout.strip()


def engine_installed(engine: str) -> bool:
    if engine == "mariadb":
        return service_exists("mariadb.service") or service_exists("mysql.service") or bool(shutil.which("mariadbd")) or bool(shutil.which("mysqld"))
    return service_exists("postgresql.service") or bool(shutil.which("pg_ctlcluster")) or Path("/etc/postgresql").is_dir()


def engine_active(engine: str) -> bool:
    return service_active(mysql_service() if engine == "mariadb" else postgres_service()) if engine_installed(engine) else False


def engine_state(engine: str) -> dict[str, Any]:
    installed = engine_installed(engine)
    active = engine_active(engine) if installed else False
    info: dict[str, Any] = {
        "id": engine, "label": ENGINE_LABELS[engine], "installed": installed, "active": active,
        "ready": False, "version": None, "service": mysql_service() if engine == "mariadb" else postgres_service(),
        "error": None, "port": 3306 if engine == "mariadb" else 5432,
    }
    if not active:
        return info
    try:
        if engine == "mariadb":
            info["version"] = mysql_query("SELECT VERSION();", timeout=8).splitlines()[0]
            info["port"] = int(mysql_query("SELECT @@port;", timeout=8).splitlines()[0])
        else:
            info["version"] = postgres_query("SELECT version();", timeout=8).splitlines()[0]
            info["port"] = int(postgres_query("SHOW port;", timeout=8).splitlines()[0])
        info["ready"] = True
    except (DatabaseCommandError, ValueError, IndexError) as exc:
        info["error"] = str(exc)
    return info


def list_databases(engine: str) -> list[str]:
    if engine == "mariadb":
        output = mysql_query("SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME NOT IN ('information_schema','mysql','performance_schema','sys') ORDER BY SCHEMA_NAME;")
    else:
        output = postgres_query("SELECT datname FROM pg_database WHERE datistemplate = false AND datname <> 'postgres' ORDER BY datname;")
    return [line.strip() for line in output.splitlines() if line.strip()]


def list_users(engine: str) -> list[dict[str, str]]:
    if engine == "mariadb":
        output = mysql_query("SELECT CONCAT(User, CHAR(9), Host) FROM mysql.user WHERE User NOT IN ('root','mariadb.sys','mysql.sys','mysql.session','mysql.infoschema') ORDER BY User, Host;")
        users = []
        for line in output.splitlines():
            parts = line.split("\t", 1)
            if len(parts) == 2:
                users.append({"username": parts[0], "host": parts[1]})
        return users
    output = postgres_query("SELECT rolname FROM pg_roles WHERE rolcanlogin AND rolname NOT LIKE 'pg_%' AND rolname <> 'postgres' ORDER BY rolname;")
    return [{"username": line.strip(), "host": "—"} for line in output.splitlines() if line.strip()]


def replace_managed_block(content: str, body: str | None, *, prepend: bool = False) -> str:
    pattern = re.escape(MANAGED_START) + r".*?" + re.escape(MANAGED_END) + r"\s*"
    cleaned = re.sub(pattern, "", content, flags=re.DOTALL).rstrip()
    if body is None:
        return cleaned + ("\n" if cleaned else "")
    block = MANAGED_START + "\n" + body.rstrip() + "\n" + MANAGED_END
    if prepend:
        return block + ("\n\n" + cleaned if cleaned else "") + "\n"
    return (cleaned + "\n\n" if cleaned else "") + block + "\n"


def atomic_write(path: Path, content: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        existing = path.stat()
        owner = (existing.st_uid, existing.st_gid)
    except FileNotFoundError:
        owner = None
    temp = path.with_name(path.name + ".nexthira-tmp")
    temp.write_text(content, encoding="utf-8")
    if owner is not None:
        os.chown(temp, owner[0], owner[1])
    os.chmod(temp, mode)
    os.replace(temp, path)


def mysql_remote_config_path() -> Path:
    mariadb_dir = Path("/etc/mysql/mariadb.conf.d")
    mysql_dir = Path("/etc/mysql/mysql.conf.d")
    preferred = mariadb_dir if service_exists("mariadb.service") else mysql_dir
    fallback = mysql_dir if preferred == mariadb_dir else mariadb_dir
    for directory in (preferred, fallback):
        if directory.is_dir():
            return directory / "99-nexthira-home-remote.cnf"
    raise HTTPException(400, "Could not locate the MySQL/MariaDB server configuration directory.")


def postgres_config_paths() -> tuple[Path, Path]:
    root = Path("/etc/postgresql")
    clusters = run_command(["pg_lsclusters", "--no-header"], timeout=10)
    if clusters.returncode == 0:
        for line in clusters.stdout.splitlines():
            fields = line.split()
            if len(fields) >= 4 and fields[3] == "online":
                config = root / fields[0] / fields[1] / "postgresql.conf"
                hba = config.with_name("pg_hba.conf")
                if config.is_file() and hba.is_file():
                    return config, hba
    configs = list(root.glob("*/*/postgresql.conf"))
    configs.sort(key=lambda path: tuple(int(part) for part in re.findall(r"\d+", path.parent.parent.name)), reverse=True)
    for config in configs:
        hba = config.with_name("pg_hba.conf")
        if hba.is_file():
            return config, hba
    raise HTTPException(400, "No PostgreSQL cluster configuration was found under /etc/postgresql.")


def postgres_port() -> int:
    try:
        clusters = run_command(["pg_lsclusters", "--no-header"], timeout=10)
    except DatabaseCommandError:
        clusters = None
    if clusters and clusters.returncode == 0:
        for line in clusters.stdout.splitlines():
            fields = line.split()
            if len(fields) >= 4 and fields[3] == "online":
                try:
                    return int(fields[2])
                except ValueError:
                    continue
    config, _hba = postgres_config_paths()
    config_text = config.read_text(encoding="utf-8", errors="replace")
    managed = re.search(re.escape(MANAGED_START) + r".*?^\s*port\s*=\s*(\d+)", config_text, flags=re.DOTALL | re.MULTILINE)
    if managed:
        return int(managed.group(1))
    configured = re.findall(r"(?m)^\s*port\s*=\s*(\d+)", config_text)
    return int(configured[-1]) if configured else 5432


def remote_state(engine: str) -> dict[str, Any]:
    if engine == "mariadb":
        config = mysql_remote_config_path()
        current = config.read_text(encoding="utf-8", errors="replace") if config.is_file() else ""
        port_match = re.search(r"(?im)^\s*port\s*=\s*(\d+)", current)
        return {"enabled": MYSQL_MANAGED_MARKER in current and re.search(r"(?im)^\s*bind-address\s*=\s*0\.0\.0\.0\s*$", current) is not None, "cidr": None, "port": int(port_match.group(1)) if port_match else 3306, "note": "MySQL/MariaDB users are restricted by their account host. The OS firewall is not changed."}
    config, hba = postgres_config_paths()
    config_text = config.read_text(encoding="utf-8", errors="replace")
    hba_text = hba.read_text(encoding="utf-8", errors="replace")
    match = re.search(re.escape(MANAGED_START) + r".*?host\s+all\s+all\s+(\S+)\s+scram-sha-256", hba_text, flags=re.DOTALL)
    port_match = re.search(re.escape(MANAGED_START) + r".*?^\s*port\s*=\s*(\d+)", config_text, flags=re.DOTALL | re.MULTILINE)
    return {"enabled": bool(match) and MANAGED_START in config_text, "cidr": match.group(1) if match else None, "port": int(port_match.group(1)) if port_match else 5432, "note": "Only the configured CIDR is added to pg_hba.conf. The OS firewall is not changed."}


def backup_entries() -> list[dict[str, Any]]:
    if not BACKUP_DIR.is_dir():
        return []
    pattern = re.compile(r"^(mariadb|postgresql)__([A-Za-z_][A-Za-z0-9_-]*)__([0-9]{8}T[0-9]{6}Z)\.(sql|dump)$")
    entries = []
    for item in BACKUP_DIR.iterdir():
        match = pattern.fullmatch(item.name)
        if not match or item.is_symlink() or not item.is_file():
            continue
        engine, database, stamp, _extension = match.groups()
        stat = item.stat()
        entries.append({"filename": item.name, "engine": engine, "database": database, "created": stamp, "size": stat.st_size, "modified": stat.st_mtime})
    return sorted(entries, key=lambda row: row["modified"], reverse=True)


def backup_path(filename: Any) -> Path:
    name = str(filename or "")
    if not re.fullmatch(r"(mariadb|postgresql)__[A-Za-z_][A-Za-z0-9_-]*__[0-9]{8}T[0-9]{6}Z\.(sql|dump)", name):
        raise HTTPException(400, "Invalid backup filename.")
    path = BACKUP_DIR / name
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError:
        raise HTTPException(404, "Backup file not found.")
    if path.is_symlink() or resolved.parent != BACKUP_DIR.resolve():
        raise HTTPException(400, "Backup path is not allowed.")
    return resolved


def create_backup(engine: str, database: str) -> dict[str, Any]:
    if database not in list_databases(engine):
        raise HTTPException(404, "Database not found.")
    BACKUP_DIR.parent.mkdir(parents=True, exist_ok=True, mode=0o711)
    os.chmod(BACKUP_DIR.parent, 0o711)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True, mode=0o711)
    # PostgreSQL runs pg_dump/pg_restore as the postgres OS account. Execute-only
    # directory access lets it open its own 0600 backup without exposing listings.
    os.chmod(BACKUP_DIR, 0o711)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    extension = "sql" if engine == "mariadb" else "dump"
    filename = f"{engine}__{database}__{stamp}.{extension}"
    target = BACKUP_DIR / filename
    if engine == "mariadb":
        binary = mysql_dump_binary()
        if not binary:
            raise HTTPException(503, "mariadb-dump or mysqldump is not installed.")
        args = [binary, "--protocol=socket", "--single-transaction", "--quick", "--routines", "--triggers", "--events", database]
    else:
        args = ["runuser", "-u", "postgres", "--", "pg_dump", "--format=custom", "--no-owner", "--port", str(postgres_port()), "--dbname", database]
    try:
        with target.open("xb") as output:
            result = subprocess.run(args, stdout=output, stderr=subprocess.PIPE, text=True, timeout=3600, check=False)
        if result.returncode:
            target.unlink(missing_ok=True)
            raise HTTPException(400, result.stderr.strip()[:1200] or "Database backup failed.")
        os.chmod(target, 0o600)
        if engine == "postgresql":
            import pwd
            postgres_user = pwd.getpwnam("postgres")
            os.chown(target, postgres_user.pw_uid, postgres_user.pw_gid)
    except subprocess.TimeoutExpired:
        target.unlink(missing_ok=True)
        raise HTTPException(504, "Database backup timed out.")
    except OSError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(400, str(exc))
    return {"filename": filename, "engine": engine, "database": database, "size": target.stat().st_size}


def restore_backup(engine: str, filename: Any, database: str, confirmation: str) -> None:
    path = backup_path(filename)
    expected_engine = "mariadb" if engine == "mariadb" else "postgresql"
    if path.name.split("__", 1)[0] != expected_engine:
        raise HTTPException(400, "Backup engine does not match the selected database engine.")
    if confirmation != database:
        raise HTTPException(400, "Type the exact target database name to confirm restore.")
    if database not in list_databases(engine):
        raise HTTPException(404, "Target database not found.")
    try:
        if engine == "mariadb":
            binary = mysql_binary()
            if not binary:
                raise HTTPException(503, "MariaDB/MySQL client is not installed.")
            with path.open("r", encoding="utf-8", errors="replace") as source:
                result = subprocess.run([binary, "--protocol=socket", "--database", database], stdin=source, capture_output=True, text=True, timeout=3600, check=False)
        else:
            result = subprocess.run(["runuser", "-u", "postgres", "--", "pg_restore", "--clean", "--if-exists", "--no-owner", "--exit-on-error", "--port", str(postgres_port()), "--dbname", database, str(path)], capture_output=True, text=True, timeout=3600, check=False)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Database restore timed out.")
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "Database restore failed."
        raise HTTPException(400, detail[:1600])


PRIVILEGES: dict[str, dict[str, str]] = {
    "read-only": {"mysql": "SELECT, SHOW VIEW", "postgres_tables": "SELECT", "postgres_sequences": "SELECT"},
    "read-write": {"mysql": "SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX", "postgres_tables": "SELECT, INSERT, UPDATE, DELETE", "postgres_sequences": "USAGE, SELECT, UPDATE"},
    "admin": {"mysql": "ALL PRIVILEGES", "postgres_tables": "ALL PRIVILEGES", "postgres_sequences": "ALL PRIVILEGES"},
}


def postgres_privilege_sql(username: str, privilege: str) -> str:
    """Build database-scoped grants for every user schema and current schema creator."""
    if privilege not in PRIVILEGES:
        raise HTTPException(400, "Unsupported privilege level.")
    role_literal = postgres_literal(username)
    table_privileges = PRIVILEGES[privilege]["postgres_tables"]
    sequence_privileges = PRIVILEGES[privilege]["postgres_sequences"]
    schema_create = (
        f"EXECUTE format('GRANT CREATE ON SCHEMA %I TO %I', schema_row.nspname, {role_literal});"
        if privilege == "admin" else ""
    )
    return f"""
DO $nexthira_privileges$
DECLARE
    schema_row record;
    owner_row record;
BEGIN
    FOR schema_row IN
        SELECT nspname
        FROM pg_namespace
        WHERE nspname <> 'information_schema'
          AND nspname !~ '^pg_'
        ORDER BY nspname
    LOOP
        -- Replace existing object and schema grants for this account.
        EXECUTE format('REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA %I FROM %I', schema_row.nspname, {role_literal});
        EXECUTE format('REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA %I FROM %I', schema_row.nspname, {role_literal});
        EXECUTE format('REVOKE ALL PRIVILEGES ON SCHEMA %I FROM %I', schema_row.nspname, {role_literal});
        EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I', schema_row.nspname, {role_literal});
        {schema_create}
        EXECUTE format('GRANT {table_privileges} ON ALL TABLES IN SCHEMA %I TO %I', schema_row.nspname, {role_literal});
        EXECUTE format('GRANT {sequence_privileges} ON ALL SEQUENCES IN SCHEMA %I TO %I', schema_row.nspname, {role_literal});

        -- Default privileges are per object-creating role, not global to a schema.
        -- First remove stale grants for every current role, then add the selected
        -- level for roles that can create objects in this schema.
        FOR owner_row IN SELECT rolname FROM pg_roles LOOP
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL PRIVILEGES ON TABLES FROM %I',
                owner_row.rolname, schema_row.nspname, {role_literal}
            );
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL PRIVILEGES ON SEQUENCES FROM %I',
                owner_row.rolname, schema_row.nspname, {role_literal}
            );
            IF has_schema_privilege(owner_row.rolname, schema_row.nspname, 'CREATE') THEN
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT {table_privileges} ON TABLES TO %I',
                    owner_row.rolname, schema_row.nspname, {role_literal}
                );
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT {sequence_privileges} ON SEQUENCES TO %I',
                    owner_row.rolname, schema_row.nspname, {role_literal}
                );
            END IF;
        END LOOP;
    END LOOP;
END
$nexthira_privileges$;
"""


def apply_privileges(engine: str, username: str, host: str, database: str, privilege: str, replace_existing: bool = True) -> None:
    if privilege not in PRIVILEGES:
        raise HTTPException(400, "Unsupported privilege level.")
    if database not in list_databases(engine):
        raise HTTPException(404, "Database not found.")
    if engine == "mariadb":
        account = mysql_literal(username) + "@" + mysql_literal(host)
        schema = mysql_identifier(database)
        grant = PRIVILEGES[privilege]["mysql"]
        statements = []
        if replace_existing:
            statements.append(f"REVOKE ALL PRIVILEGES ON {schema}.* FROM {account};")
        statements.append(f"GRANT {grant} ON {schema}.* TO {account};")
        statements.append("FLUSH PRIVILEGES;")
        mysql_query("\n".join(statements))
        return
    db = postgres_identifier(database)
    postgres_query(
        f"GRANT CONNECT ON DATABASE {db} TO {postgres_identifier(username)};\n"
        f"REVOKE CREATE ON DATABASE {db} FROM {postgres_identifier(username)};\n"
        + postgres_privilege_sql(username, privilege),
        database=database,
    )


def create_database(engine: str, name: str) -> None:
    if name in SYSTEM_DATABASES[engine]:
        raise HTTPException(400, "This database name is reserved.")
    if engine == "mariadb":
        mysql_query(f"CREATE DATABASE {mysql_identifier(name)} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
    else:
        postgres_query(f"CREATE DATABASE {postgres_identifier(name)} WITH TEMPLATE template0 ENCODING 'UTF8';")


def drop_database(engine: str, name: str, confirmation: str) -> None:
    if name in SYSTEM_DATABASES[engine]:
        raise HTTPException(403, "System databases cannot be deleted.")
    if confirmation != name:
        raise HTTPException(400, "Type the exact database name to confirm deletion.")
    if name not in list_databases(engine):
        raise HTTPException(404, "Database not found.")
    if engine == "mariadb":
        mysql_query(f"DROP DATABASE {mysql_identifier(name)};")
    else:
        version = postgres_query("SHOW server_version_num;")
        force = " WITH (FORCE)" if version.isdigit() and int(version) >= 130000 else ""
        postgres_query(f"DROP DATABASE {postgres_identifier(name)}{force};")


def create_database_user(engine: str, username: str, password: str, database: str, privilege: str, host: str) -> None:
    if engine == "mariadb":
        account = mysql_literal(username) + "@" + mysql_literal(host)
        mysql_query(f"CREATE USER {account} IDENTIFIED BY {mysql_literal(password)};")
        try:
            apply_privileges(engine, username, host, database, privilege, replace_existing=False)
        except Exception:
            try:
                mysql_query(f"DROP USER {account};")
            except Exception:
                pass
            raise
        return
    role = postgres_identifier(username)
    postgres_query(f"CREATE ROLE {role} LOGIN PASSWORD {postgres_literal(password)};")
    try:
        apply_privileges(engine, username, "—", database, privilege)
    except Exception:
        try:
            postgres_query(f"DROP ROLE {role};")
        except Exception:
            pass
        raise



def protect_system_user(engine: str, username: str) -> None:
    protected = {"root", "mysql.sys", "mysql.session", "mysql.infoschema", "mariadb.sys"}
    if engine == "mariadb" and username.lower() in protected:
        raise HTTPException(403, "System database accounts cannot be managed from this page.")


def delete_database_user(engine: str, username: str, host: str) -> None:
    if engine == "mariadb":
        mysql_query("DROP USER " + mysql_literal(username) + "@" + mysql_literal(host) + ";")
    else:
        postgres_query(f"DROP ROLE {postgres_identifier(username)};")


def change_database_user_password(engine: str, username: str, host: str, password: str) -> None:
    if engine == "mariadb":
        account = mysql_literal(username) + "@" + mysql_literal(host)
        mysql_query(f"ALTER USER {account} IDENTIFIED BY {mysql_literal(password)};")
    else:
        postgres_query(f"ALTER ROLE {postgres_identifier(username)} PASSWORD {postgres_literal(password)};")


def apply_remote_access(engine: str, enabled: bool, cidr: str | None, port: int) -> dict[str, Any]:
    if engine == "mariadb":
        config = mysql_remote_config_path()
        old = config.read_text(encoding="utf-8") if config.is_file() else None
        if old is not None and MYSQL_MANAGED_MARKER not in old:
            raise HTTPException(409, "The Nexthira remote-access config path already contains unmanaged content; it was left unchanged.")
        bind_address = "0.0.0.0" if enabled else "127.0.0.1"
        atomic_write(config, MYSQL_MANAGED_MARKER + f"\n[mysqld]\nbind-address = {bind_address}\nport = {port}\n")
        try:
            result = run_command(["systemctl", "restart", mysql_service()], timeout=45)
            if result.returncode:
                raise DatabaseCommandError(result.stderr.strip() or "Could not restart MySQL/MariaDB.")
        except Exception as exc:
            if old is None:
                config.unlink(missing_ok=True)
            else:
                atomic_write(config, old)
            raise HTTPException(400, str(exc))
        return remote_state(engine)

    config, hba = postgres_config_paths()
    old_config = config.read_text(encoding="utf-8")
    old_hba = hba.read_text(encoding="utf-8")
    if enabled:
        if not cidr:
            raise HTTPException(400, "A trusted network CIDR is required for PostgreSQL remote access.")
        network = validate_cidr(cidr)
        config_body = f"listen_addresses = '*'\nport = {port}"
        hba_body = f"host all all {network} scram-sha-256"
    else:
        config_body = f"listen_addresses = 'localhost'\nport = {port}"
        hba_body = None
    new_config = replace_managed_block(old_config, config_body)
    # PostgreSQL uses the first matching pg_hba.conf rule, so the managed
    # allow rule must precede broad reject rules already present in the file.
    new_hba = replace_managed_block(old_hba, hba_body, prepend=True)
    atomic_write(config, new_config, config.stat().st_mode & 0o777)
    atomic_write(hba, new_hba, hba.stat().st_mode & 0o777)
    try:
        result = run_command(["systemctl", "restart", postgres_service()], timeout=60)
        if result.returncode:
            raise DatabaseCommandError(result.stderr.strip() or "Could not restart PostgreSQL.")
    except Exception as exc:
        atomic_write(config, old_config, config.stat().st_mode & 0o777)
        atomic_write(hba, old_hba, hba.stat().st_mode & 0o777)
        raise HTTPException(400, str(exc))
    return remote_state(engine)


def install_status() -> dict[str, Any]:
    pid = INSTALL_STATE.get("pid")
    running = False
    if pid:
        try:
            os.kill(int(pid), 0)
            state_result = run_command(["ps", "-o", "stat=", "-p", str(pid)], timeout=5)
            running = state_result.returncode == 0 and bool(state_result.stdout.strip()) and "Z" not in state_result.stdout
        except (OSError, ValueError, DatabaseCommandError):
            running = False
    try:
        lines = INSTALL_LOG.read_text(errors="replace").splitlines()[-60:]
    except OSError:
        lines = []
    return {"running": running, "pid": pid, "engine": INSTALL_STATE.get("engine"), "output": lines}


def start_install(engine: str) -> dict[str, Any]:
    if not shutil.which("apt-get"):
        raise HTTPException(400, "Database installation currently requires Debian/Ubuntu/Armbian with APT.")
    if engine_installed(engine):
        raise HTTPException(409, f"{ENGINE_LABELS[engine]} is already installed.")
    if install_status()["running"]:
        raise HTTPException(409, "Another database installation is already running.")
    INSTALL_LOG.parent.mkdir(parents=True, exist_ok=True)
    packages = ["mariadb-server", "mariadb-client"] if engine == "mariadb" else ["postgresql", "postgresql-client"]
    handle = INSTALL_LOG.open("w")
    try:
        process = subprocess.Popen(
            ["/bin/bash", "-lc", "apt-get update && apt-get install -y " + " ".join(packages)],
            stdout=handle, stderr=subprocess.STDOUT, start_new_session=True,
            env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"},
        )
    except Exception:
        handle.close()
        raise
    handle.close()
    INSTALL_STATE.update({"pid": process.pid, "engine": engine})
    return {"ok": True, "pid": process.pid, "engine": engine}


def build_database_router(
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> APIRouter:
    def require_database_adapter(request: Request) -> None:
        require_auth(request)
        capability = os_compat.detect_environment()["capabilities"]["database_management"]
        if not capability["supported"]:
            raise HTTPException(409, capability["reason"])

    router = APIRouter(prefix="/api/databases", dependencies=[Depends(require_database_adapter)])

    @router.get("")
    async def database_overview(request: Request):
        require_auth(request)
        engines = [engine_state("mariadb"), engine_state("postgresql")]
        databases: list[dict[str, str]] = []
        users: list[dict[str, str]] = []
        for engine_info in engines:
            if not engine_info["ready"]:
                continue
            engine = engine_info["id"]
            try:
                databases.extend({"engine": engine, "name": name} for name in list_databases(engine))
                users.extend({"engine": engine, **user} for user in list_users(engine))
            except DatabaseCommandError as exc:
                engine_info["error"] = str(exc)
                engine_info["ready"] = False
        remote = {}
        for engine in ("mariadb", "postgresql"):
            if engine_installed(engine):
                try:
                    remote[engine] = remote_state(engine)
                except HTTPException as exc:
                    remote[engine] = {"enabled": False, "error": str(exc.detail)}
                except (DatabaseCommandError, OSError) as exc:
                    remote[engine] = {"enabled": False, "error": str(exc)[:800]}
        return {"engines": engines, "databases": databases, "users": users, "backups": backup_entries(), "remote": remote, "install": install_status()}

    @router.get("/install/status")
    async def database_install_status(request: Request):
        require_auth(request)
        return install_status()

    @router.post("/install")
    async def database_install(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return start_install(validate_engine(body.get("engine")))

    @router.post("/service")
    async def database_service(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        action = str(body.get("action", ""))
        if action not in {"start", "stop", "restart"}:
            raise HTTPException(400, "Unsupported database service action.")
        if not engine_installed(engine):
            raise HTTPException(404, "Database engine is not installed.")
        unit = mysql_service() if engine == "mariadb" else postgres_service()
        result = await asyncio.to_thread(run_command, ["systemctl", action, unit], timeout=45)
        if result.returncode:
            raise HTTPException(400, result.stderr.strip() or f"Could not {action} {ENGINE_LABELS[engine]}.")
        return {"ok": True, "engine": engine, "action": action}

    @router.post("/database")
    async def database_create(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        name = validate_identifier(body.get("name"))
        if not engine_active(engine):
            raise HTTPException(409, "Start the database service first.")
        await asyncio.to_thread(create_database, engine, name)
        return {"ok": True, "engine": engine, "name": name}

    @router.post("/database/drop")
    async def database_delete(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        name = validate_identifier(body.get("name"))
        await asyncio.to_thread(drop_database, engine, name, str(body.get("confirmation", "")))
        return {"ok": True}

    @router.post("/users")
    async def database_user_create(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        username = validate_identifier(body.get("username"), username=True)
        protect_system_user(engine, username)
        password = validate_password(body.get("password"))
        database = validate_identifier(body.get("database"))
        privilege = str(body.get("privilege", "read-write"))
        host = validate_mysql_host(body.get("host", "localhost")) if engine == "mariadb" else "—"
        if not engine_active(engine):
            raise HTTPException(409, "Start the database service first.")
        await asyncio.to_thread(create_database_user, engine, username, password, database, privilege, host)
        return {"ok": True, "username": username, "engine": engine}

    @router.post("/users/password")
    async def database_user_password(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        username = validate_identifier(body.get("username"), username=True)
        protect_system_user(engine, username)
        password = validate_password(body.get("password"))
        host = validate_mysql_host(body.get("host", "localhost")) if engine == "mariadb" else "—"
        await asyncio.to_thread(change_database_user_password, engine, username, host, password)
        return {"ok": True}

    @router.post("/users/privileges")
    async def database_user_privileges(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        username = validate_identifier(body.get("username"), username=True)
        protect_system_user(engine, username)
        database = validate_identifier(body.get("database"))
        privilege = str(body.get("privilege", "read-write"))
        host = validate_mysql_host(body.get("host", "localhost")) if engine == "mariadb" else "—"
        await asyncio.to_thread(apply_privileges, engine, username, host, database, privilege)
        return {"ok": True}

    @router.post("/users/drop")
    async def database_user_delete(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        username = validate_identifier(body.get("username"), username=True)
        protect_system_user(engine, username)
        host = validate_mysql_host(body.get("host", "localhost")) if engine == "mariadb" else "—"
        await asyncio.to_thread(delete_database_user, engine, username, host)
        return {"ok": True}

    @router.post("/remote")
    async def database_remote(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        enabled = bool(body.get("enabled", False))
        cidr = validate_cidr(body.get("cidr")) if enabled and engine == "postgresql" else None
        port = validate_port(body.get("port"), 3306 if engine == "mariadb" else 5432)
        if not engine_installed(engine):
            raise HTTPException(404, "Database engine is not installed.")
        result = await asyncio.to_thread(apply_remote_access, engine, enabled, cidr, port)
        return {"ok": True, **result}

    @router.post("/backup")
    async def database_backup(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        database = validate_identifier(body.get("database"))
        result = await asyncio.to_thread(create_backup, engine, database)
        return {"ok": True, **result}

    @router.post("/restore")
    async def database_restore(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        engine = validate_engine(body.get("engine"))
        database = validate_identifier(body.get("database"))
        await asyncio.to_thread(restore_backup, engine, body.get("filename"), database, str(body.get("confirmation", "")))
        return {"ok": True}

    @router.get("/backup/{filename}")
    async def database_backup_download(request: Request, filename: str):
        require_auth(request)
        path = backup_path(filename)
        return FileResponse(path, filename=path.name, media_type="application/octet-stream")

    return router
