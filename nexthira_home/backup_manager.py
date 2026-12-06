from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tarfile
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

BACKUP_DIR = Path(os.environ.get("NEXTHIRA_SYSTEM_BACKUP_DIR", "/var/backups/nexthira-home/system"))
STATE_FILE = Path(os.environ.get("NEXTHIRA_BACKUP_SCHEDULE_FILE", "/var/lib/nexthira-home/backup-schedules.json"))
_scheduler_task: asyncio.Task | None = None


def load_state() -> dict[str, Any]:
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {"schedules": []}
    except (OSError, json.JSONDecodeError):
        return {"schedules": []}


def save_state(state: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.chmod(temp, 0o600)
    os.replace(temp, STATE_FILE)


def validate_source(raw: Any) -> Path:
    path = Path(str(raw or "").strip())
    if path.is_symlink():
        raise HTTPException(400, "Symbolic-link backup sources are not supported.")
    if not path.is_absolute():
        raise HTTPException(400, "Backup source must be an absolute path.")
    try:
        source = path.resolve(strict=True)
    except FileNotFoundError:
        raise HTTPException(404, "Backup source does not exist.")
    backup_root = BACKUP_DIR.resolve(strict=False)
    if source == Path("/") or source in {Path("/proc"), Path("/sys"), Path("/dev")} or source.is_relative_to(backup_root) or backup_root.is_relative_to(source):
        raise HTTPException(400, "This source path is not allowed for system backup.")
    if not source.is_file() and not source.is_dir():
        raise HTTPException(400, "Backup source must be a regular file or directory.")
    return source


def create_system_backup(raw_source: str) -> dict[str, Any]:
    source = validate_source(raw_source)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(BACKUP_DIR, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name)[:80] or "backup"
    filename = f"{safe_name}__{stamp}__{uuid.uuid4().hex[:8]}.tar.gz"
    target = BACKUP_DIR / filename
    try:
        with tarfile.open(target, "w:gz", compresslevel=5) as archive:
            def include(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
                if info.issym() or info.islnk() or not (info.isfile() or info.isdir()):
                    return None
                return info
            archive.add(source, arcname=source.name, recursive=True, filter=include)
        os.chmod(target, 0o600)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    stat = target.stat()
    return {"filename": filename, "source": str(source), "size": stat.st_size, "created": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()}


def list_system_backups() -> list[dict[str, Any]]:
    if not BACKUP_DIR.is_dir():
        return []
    rows = []
    for path in BACKUP_DIR.glob("*.tar.gz"):
        if path.is_symlink() or not path.is_file():
            continue
        stat = path.stat()
        rows.append({"filename": path.name, "size": stat.st_size, "created": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()})
    return sorted(rows, key=lambda row: row["created"], reverse=True)


def resolve_backup(filename: Any) -> Path:
    name = str(filename or "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}__[0-9]{8}T[0-9]{6}Z__[a-f0-9]{8}\.tar\.gz", name):
        raise HTTPException(400, "Invalid backup filename.")
    path = BACKUP_DIR / name
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404, "Backup archive not found.")
    return path.resolve(strict=True)


def restore_system_backup(filename: Any, destination_raw: Any, confirmation: str) -> dict[str, Any]:
    archive_path = resolve_backup(filename)
    if confirmation != archive_path.name:
        raise HTTPException(400, "Type the exact backup filename to confirm restore.")
    destination = Path(str(destination_raw or "").strip())
    if not destination.is_absolute():
        raise HTTPException(400, "Restore destination must be an absolute path.")
    destination.mkdir(parents=True, exist_ok=True)
    destination = destination.resolve(strict=True)
    restored = 0
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            members = archive.getmembers()
            for member in members:
                relative = PurePosixPath(member.name)
                if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
                    raise HTTPException(400, "Archive contains an unsafe path.")
                if not (member.isdir() or member.isfile()):
                    raise HTTPException(400, "Archive contains unsupported links or special files.")
                target = destination.joinpath(*relative.parts)
                try:
                    target.resolve(strict=False).relative_to(destination)
                except ValueError:
                    raise HTTPException(400, "Archive path escapes restore destination.")
                if target.exists() or target.is_symlink():
                    raise HTTPException(409, f"Restore would overwrite existing path: {target}")
            for member in members:
                target = destination.joinpath(*PurePosixPath(member.name).parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True, mode=0o755)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                    source = archive.extractfile(member)
                    if source is None:
                        raise HTTPException(400, "Could not read an archive entry.")
                    with source, target.open("xb") as output:
                        shutil.copyfileobj(source, output)
                    os.chmod(target, 0o600 if (member.mode & 0o077) == 0 else 0o644)
                    restored += 1
    except tarfile.TarError as exc:
        raise HTTPException(400, f"Invalid backup archive: {exc}") from exc
    return {"ok": True, "restored_files": restored, "destination": str(destination)}


def prune_backups(retention_days: int, source: str | None = None) -> int:
    cutoff = datetime.now(timezone.utc).timestamp() - retention_days * 86400
    prefix = None
    if source:
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(source).name)[:80] or "backup"
        prefix = safe_name + "__"
    removed = 0
    if BACKUP_DIR.is_dir():
        for path in BACKUP_DIR.glob("*.tar.gz"):
            if prefix and not path.name.startswith(prefix):
                continue
            if not path.is_symlink() and path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
    return removed


def prune_database_backups(retention_days: int, engine: str | None = None, database: str | None = None) -> int:
    from .database_manager import BACKUP_DIR as DATABASE_BACKUP_DIR
    cutoff = datetime.now(timezone.utc).timestamp() - retention_days * 86400
    pattern = re.compile(r"^(mariadb|postgresql)__[A-Za-z_][A-Za-z0-9_-]*__[0-9]{8}T[0-9]{6}Z\.(sql|dump)$")
    prefix = f"{engine}__{database}__" if engine and database else None
    removed = 0
    if DATABASE_BACKUP_DIR.is_dir():
        for path in DATABASE_BACKUP_DIR.iterdir():
            if prefix and not path.name.startswith(prefix):
                continue
            if pattern.fullmatch(path.name) and not path.is_symlink() and path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
    return removed


def add_schedule(source: str, interval_hours: int, retention_days: int, schedule_type: str = "files", engine: str | None = None, database: str | None = None) -> dict[str, Any]:
    if not 1 <= interval_hours <= 720:
        raise HTTPException(400, "Backup interval must be between 1 and 720 hours.")
    if not 1 <= retention_days <= 365:
        raise HTTPException(400, "Retention must be between 1 and 365 days.")
    item: dict[str, Any] = {"id": uuid.uuid4().hex[:12], "type": schedule_type, "interval_hours": interval_hours, "retention_days": retention_days}
    if schedule_type == "files":
        path = validate_source(source)
        item["source"] = str(path)
    elif schedule_type == "database":
        if engine not in {"mariadb", "postgresql"}:
            raise HTTPException(400, "Unsupported database engine for scheduled backup.")
        from .database_manager import list_databases, validate_identifier
        database_name = validate_identifier(database)
        if database_name not in list_databases(engine):
            raise HTTPException(404, "Database not found or its engine is not ready.")
        item["engine"] = engine
        item["database"] = database_name
        item["source"] = f"{engine}:{database_name}"
    else:
        raise HTTPException(400, "Unsupported backup schedule type.")
    state = load_state()
    now = datetime.now(timezone.utc).timestamp()
    item.update({"created": now, "next_run": now + interval_hours * 3600, "last_run": None, "last_error": None})
    state.setdefault("schedules", []).append(item)
    save_state(state)
    return item


async def scheduler_loop() -> None:
    while True:
        try:
            state = load_state()
            now = datetime.now(timezone.utc).timestamp()
            changed = False
            for item in state.get("schedules", []):
                if float(item.get("next_run") or 0) > now:
                    continue
                try:
                    retention = int(item.get("retention_days", 30))
                    if item.get("type", "files") == "database":
                        from .database_manager import create_backup
                        await asyncio.to_thread(create_backup, str(item["engine"]), str(item["database"]))
                        await asyncio.to_thread(prune_database_backups, retention, str(item["engine"]), str(item["database"]))
                    else:
                        await asyncio.to_thread(create_system_backup, str(item["source"]))
                        await asyncio.to_thread(prune_backups, retention, str(item["source"]))
                    item["last_error"] = None
                except Exception as exc:
                    item["last_error"] = str(exc)[:500]
                item["last_run"] = now
                item["next_run"] = now + int(item.get("interval_hours", 24)) * 3600
                changed = True
            if changed:
                save_state(state)
        except Exception:
            pass
        await asyncio.sleep(30)


def register_backup_scheduler(app: Any) -> None:
    @app.on_event("startup")
    async def _start_backup_scheduler() -> None:
        global _scheduler_task
        if _scheduler_task is None or _scheduler_task.done():
            _scheduler_task = asyncio.create_task(scheduler_loop())

    @app.on_event("shutdown")
    async def _stop_backup_scheduler() -> None:
        global _scheduler_task
        if _scheduler_task:
            _scheduler_task.cancel()
            try:
                await _scheduler_task
            except asyncio.CancelledError:
                pass
            _scheduler_task = None


def build_backup_router(require_auth: Callable[[Request], None], require_post_origin: Callable[[Request], None], json_body: Callable[[Any], dict[str, Any]]) -> APIRouter:
    router = APIRouter(prefix="/api/backups")

    @router.get("/system")
    async def backups_list(request: Request):
        require_auth(request)
        return {"backups": list_system_backups(), "schedules": load_state().get("schedules", [])}

    @router.post("/system/create")
    async def backups_create(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return {"ok": True, **await asyncio.to_thread(create_system_backup, str(body.get("source", "")))}

    @router.get("/system/download/{filename}")
    async def backups_download(filename: str, request: Request):
        require_auth(request)
        path = resolve_backup(filename)
        return FileResponse(path, filename=path.name, media_type="application/gzip")

    @router.post("/system/restore")
    async def backups_restore(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return await asyncio.to_thread(restore_system_backup, body.get("filename"), body.get("destination"), str(body.get("confirmation", "")))

    @router.post("/system/schedules")
    async def backups_schedule_add(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        try:
            interval = int(body.get("interval_hours", 24))
            retention = int(body.get("retention_days", 30))
        except (TypeError, ValueError):
            raise HTTPException(400, "Backup interval and retention must be whole numbers.")
        schedule_type = str(body.get("type", "files"))
        return {"ok": True, "schedule": add_schedule(
            str(body.get("source", "")), interval, retention, schedule_type,
            str(body.get("engine", "")) or None, str(body.get("database", "")) or None
        )}

    @router.delete("/system/schedules/{schedule_id}")
    async def backups_schedule_delete(schedule_id: str, request: Request):
        require_auth(request)
        require_post_origin(request)
        if not re.fullmatch(r"[a-f0-9]{12}", schedule_id):
            raise HTTPException(400, "Invalid schedule ID.")
        state = load_state()
        before = len(state.get("schedules", []))
        state["schedules"] = [item for item in state.get("schedules", []) if item.get("id") != schedule_id]
        if len(state["schedules"]) == before:
            raise HTTPException(404, "Backup schedule not found.")
        save_state(state)
        return {"ok": True}

    return router
