from __future__ import annotations

import asyncio
import grp
import hashlib
import hmac
import json
import os
import pty
import pwd
import re
import secrets
import select
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import uuid
import fcntl
import struct
import termios
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil
from . import file_editor
from . import os_compat
from .mobile_runtime import build_mobile_router
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
CONFIG_DIR = Path(os.environ.get("NEXTHIRA_CONFIG_DIR", "/etc/nexthira-home"))
PASSWORD_FILE = CONFIG_DIR / "password.hash"
SECRET_FILE = CONFIG_DIR / "session.secret"
COOKIE = "nh_session"
SESSION_TTL = 12 * 60 * 60
TERMINAL_SHELL = os.environ.get("NEXTHIRA_TERMINAL_SHELL") or shutil.which("bash") or shutil.which("sh") or "/bin/sh"
if not Path(TERMINAL_SHELL).exists():
    TERMINAL_SHELL = shutil.which("sh") or "/bin/sh"

app = FastAPI(title="Nexthira Home", docs_url=None, redoc_url=None)
app.mount("/assets", StaticFiles(directory=str(WEB)), name="assets")

login_failures: dict[str, tuple[int, float]] = {}
LOG_DIR = Path(os.environ.get("NEXTHIRA_LOG_DIR", "/var/log/nexthira-home"))
update_state: dict[str, Any] = {"running": False, "pid": None, "log": str(LOG_DIR / "nexthira-home-update.log")}


def command(args: list[str], timeout: int = 12) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "Command timed out")
    except FileNotFoundError:
        return subprocess.CompletedProcess(args, 127, "", f"Command not found: {args[0]}")


def secret_value(path: Path, env_name: str) -> bytes:
    env = os.environ.get(env_name)
    if env:
        return env.encode()
    try:
        return path.read_bytes().strip()
    except OSError:
        return b""


def verify_password(candidate: str) -> bool:
    try:
        stored = PASSWORD_FILE.read_text().strip()
        salt_hex, digest_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", candidate.encode(), salt, 310_000)
        return hmac.compare_digest(actual, expected)
    except (OSError, ValueError):
        return False


def make_session() -> str:
    secret = secret_value(SECRET_FILE, "NEXTHIRA_SESSION_SECRET")
    if not secret:
        raise HTTPException(503, "Dashboard credentials are not initialized. Run install.sh.")
    payload = f"{int(time.time())}.{secrets.token_urlsafe(18)}"
    signature = hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def valid_session(value: str | None) -> bool:
    if not value:
        return False
    try:
        issued, nonce, signature = value.split(".", 2)
        issued_at = int(issued)
        if issued_at > int(time.time()) + 60 or int(time.time()) - issued_at > SESSION_TTL:
            return False
        payload = f"{issued}.{nonce}"
        secret = secret_value(SECRET_FILE, "NEXTHIRA_SESSION_SECRET")
        expected = hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest()
        return bool(secret) and hmac.compare_digest(signature, expected)
    except (ValueError, TypeError):
        return False


def require_auth(request: Request) -> None:
    if not valid_session(request.cookies.get(COOKIE)):
        raise HTTPException(401, "Please sign in again.")


def require_post_origin(request: Request) -> None:
    if request.headers.get("x-requested-with") != "NexthiraHome":
        raise HTTPException(403, "Missing request origin marker.")


def json_body(data: Any) -> dict[str, Any]:
    return data if isinstance(data, dict) else {}


def get_temperature() -> float | None:
    try:
        for zone in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
            raw = zone.read_text().strip()
            value = float(raw)
            value = value / 1000 if value > 1000 else value
            if 0 < value < 130:
                return round(value, 1)
    except (OSError, ValueError):
        pass
    try:
        sensors = psutil.sensors_temperatures(fahrenheit=False)
        for entries in sensors.values():
            for entry in entries:
                if entry.current is not None:
                    return round(float(entry.current), 1)
    except Exception:
        pass
    return None


def get_lsblk() -> list[dict[str, Any]]:
    result = command([
        "lsblk", "--json", "--bytes",
        "-o", "NAME,SIZE,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINTS,MODEL,TRAN"
    ])
    if result.returncode != 0:
        return []
    try:
        data = json.loads(result.stdout)
        return data.get("blockdevices", [])
    except json.JSONDecodeError:
        return []


def flatten_devices(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for item in items:
        output.append({
            "name": item.get("name"),
            "path": "/dev/" + str(item.get("name", "")),
            "size": int(item.get("size") or 0),
            "type": item.get("type"),
            "filesystem": item.get("fstype"),
            "label": item.get("label"),
            "uuid": item.get("uuid"),
            "mountpoints": item.get("mountpoints") or ([item["mountpoint"]] if item.get("mountpoint") else []),
            "model": item.get("model"),
            "transport": item.get("tran"),
        })
        output.extend(flatten_devices(item.get("children") or []))
    return output


def network_data() -> dict[str, Any]:
    interfaces = []
    counters = psutil.net_io_counters(pernic=True)
    for name, addresses in psutil.net_if_addrs().items():
        ips = []
        for address in addresses:
            if address.family == socket.AF_INET:
                ips.append(address.address)
        stats = psutil.net_if_stats().get(name)
        traffic = counters.get(name)
        interfaces.append({
            "name": name,
            "ipv4": ips,
            "up": bool(stats.isup) if stats else False,
            "speed_mbps": stats.speed if stats else 0,
            "rx_bytes": traffic.bytes_recv if traffic else 0,
            "tx_bytes": traffic.bytes_sent if traffic else 0,
        })
    return {"hostname": socket.gethostname(), "interfaces": interfaces}


def overview_data() -> dict[str, Any]:
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")
    boot_time = psutil.boot_time()
    try:
        load = list(os.getloadavg())
    except (AttributeError, OSError):
        load = [0, 0, 0]
    cpu_freq = psutil.cpu_freq()
    return {
        "hostname": socket.gethostname(),
        "platform": f"{psutil.LINUX and 'Linux'} {os.uname().release}",
        "architecture": os.uname().machine,
        "uptime_seconds": max(0, int(time.time() - boot_time)),
        "boot_time": datetime.fromtimestamp(boot_time, timezone.utc).isoformat(),
        "cpu": {
            "percent": psutil.cpu_percent(interval=0.2),
            "cores": psutil.cpu_count(logical=True) or 1,
            "frequency_mhz": round(cpu_freq.current, 0) if cpu_freq else None,
            "load": [round(float(x), 2) for x in load],
        },
        "memory": {
            "total": memory.total, "used": memory.used, "available": memory.available,
            "percent": memory.percent,
        },
        "swap": {"total": swap.total, "used": swap.used, "percent": swap.percent},
        "root_disk": {
            "total": disk.total, "used": disk.used, "free": disk.free, "percent": disk.percent,
        },
        "temperature": get_temperature(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def list_services() -> list[dict[str, str]]:
    return os_compat.list_services()


def list_users() -> list[dict[str, Any]]:
    users = []
    for user in pwd.getpwall():
        if user.pw_uid != 0 and (user.pw_uid < 1000 or user.pw_uid >= 60000):
            continue
        try:
            groups = [g.gr_name for g in grp.getgrall() if user.pw_name in g.gr_mem]
        except Exception:
            groups = []
        users.append({
            "username": user.pw_name,
            "uid": user.pw_uid,
            "gid": user.pw_gid,
            "home": user.pw_dir,
            "shell": user.pw_shell,
            "groups": groups,
        })
    return sorted(users, key=lambda item: (item["uid"] != 0, item["username"]))


@app.get("/")
async def index():
    return FileResponse(WEB / "index.html")

@app.get("/manifest.webmanifest")
async def app_manifest():
    return FileResponse(WEB / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/service-worker.js")
async def app_service_worker():
    return FileResponse(
        WEB / "service-worker.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@app.get("/api/session")
async def session(request: Request):
    if not valid_session(request.cookies.get(COOKIE)):
        raise HTTPException(401, "Not signed in")
    return {"authenticated": True, "hostname": socket.gethostname()}


@app.post("/api/login")
async def login(request: Request):
    ip = request.client.host if request.client else "unknown"
    count, blocked_until = login_failures.get(ip, (0, 0))
    if time.time() < blocked_until:
        raise HTTPException(429, "Too many attempts. Try again in one minute.")
    body = json_body(await request.json())
    password = str(body.get("password", ""))
    if not verify_password(password):
        count += 1
        login_failures[ip] = (count, time.time() + 60 if count >= 5 else 0)
        raise HTTPException(401, "Incorrect password.")
    login_failures.pop(ip, None)
    response = JSONResponse({"ok": True})
    response.set_cookie(
        COOKIE, make_session(), httponly=True, samesite="strict",
        secure=os.environ.get("NEXTHIRA_COOKIE_SECURE", "0") == "1",
        max_age=SESSION_TTL, path="/",
    )
    return response


@app.post("/api/logout")
async def logout(request: Request):
    require_auth(request)
    require_post_origin(request)
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, path="/")
    return response


@app.post("/api/security/password")
async def change_dashboard_password(request: Request):
    require_auth(request)
    require_post_origin(request)
    body = json_body(await request.json())
    current = str(body.get("current_password", ""))
    new_password = str(body.get("new_password", ""))
    if not verify_password(current):
        raise HTTPException(400, "Current password is incorrect.")
    if len(new_password) < 16:
        raise HTTPException(400, "New dashboard password must contain at least 16 characters.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", new_password.encode(), salt, 310_000)
    temporary = PASSWORD_FILE.with_suffix(".tmp")
    temporary.write_text(salt.hex() + "$" + digest.hex() + "\n")
    os.chmod(temporary, 0o600)
    os.replace(temporary, PASSWORD_FILE)
    return {"ok": True}


@app.get("/api/overview")
async def overview(request: Request):
    require_auth(request)
    return overview_data()


@app.get("/api/storage")
async def storage(request: Request):
    require_auth(request)
    capability = os_compat.detect_environment()["capabilities"]["storage_management"]
    if not capability["supported"]:
        return {"devices": [], "supported": False, "reason": capability["reason"]}
    devices = flatten_devices(get_lsblk())
    partitions = []
    for device in devices:
        if device["type"] in ("part", "disk", "lvm"):
            usage = None
            mountpoint = next((p for p in device["mountpoints"] if p), None)
            if mountpoint:
                try:
                    stat = psutil.disk_usage(mountpoint)
                    usage = {"total": stat.total, "used": stat.used, "free": stat.free, "percent": stat.percent}
                except OSError:
                    pass
            device["usage"] = usage
            partitions.append(device)
    return {"devices": partitions}


@app.post("/api/storage/mount")
async def mount_storage(request: Request):
    require_auth(request)
    require_post_origin(request)
    if not os_compat.supports("storage_management"):
        raise HTTPException(409, os_compat.detect_environment()["capabilities"]["storage_management"]["reason"])
    body = json_body(await request.json())
    uuid = str(body.get("uuid", ""))
    if not re.fullmatch(r"[A-Fa-f0-9-]{8,64}", uuid):
        raise HTTPException(400, "Invalid filesystem UUID.")
    known = {d.get("uuid") for d in flatten_devices(get_lsblk())}
    if uuid not in known:
        raise HTTPException(404, "Filesystem UUID not found.")
    target = Path("/mnt/nexthira") / uuid
    target.mkdir(parents=True, exist_ok=True)
    result = command(["mount", f"UUID={uuid}", str(target)])
    if result.returncode:
        raise HTTPException(400, result.stderr.strip() or "Mount failed.")
    return {"ok": True, "mountpoint": str(target)}


@app.post("/api/storage/unmount")
async def unmount_storage(request: Request):
    require_auth(request)
    require_post_origin(request)
    if not os_compat.supports("storage_management"):
        raise HTTPException(409, os_compat.detect_environment()["capabilities"]["storage_management"]["reason"])
    body = json_body(await request.json())
    mountpoint = str(body.get("mountpoint", ""))
    if not mountpoint.startswith("/mnt/nexthira/") or ".." in Path(mountpoint).parts:
        raise HTTPException(400, "Mountpoint is not managed by Nexthira Home.")
    result = command(["umount", mountpoint])
    if result.returncode:
        raise HTTPException(400, result.stderr.strip() or "Unmount failed.")
    return {"ok": True}


def resolve_directory(raw_path: str) -> Path:
    candidate = Path(raw_path or "/").expanduser()
    home = Path.home().resolve()
    if os_compat.detect_environment()["is_termux"] and candidate == Path("/"):
        candidate = home
    if not candidate.is_absolute(): candidate = (home if os_compat.detect_environment()["is_termux"] else Path("/")) / candidate
    try: resolved = candidate.resolve(strict=True)
    except FileNotFoundError: raise HTTPException(404, "Directory not found.")
    except OSError as exc: raise HTTPException(400, str(exc))
    if not resolved.is_dir(): raise HTTPException(400, "Path is not a directory.")
    if os_compat.detect_environment()["is_termux"] and resolved != home and home not in resolved.parents:
        raise HTTPException(403, "Termux file access is restricted to the application user home directory.")
    return resolved

def safe_filename(name: str) -> str:
    name = str(name or "").strip()
    if not name or name in {".",".."} or "/" in name or chr(92) in name or chr(0) in name: raise HTTPException(400, "Invalid filename.")
    if len(name.encode("utf-8")) > 240: raise HTTPException(400, "Filename is too long.")
    return name

def file_entry(item: os.DirEntry[str]) -> dict[str, Any]:
    info = item.stat(follow_symlinks=False)
    link = item.is_symlink()
    return {"name":item.name,"path":item.path,"type":"symlink" if link else "directory" if item.is_dir(follow_symlinks=False) else "file","size":info.st_size,"modified":info.st_mtime,"hidden":item.name.startswith(".")}

@app.get("/api/files")
async def browse_files(request: Request, path: str = "/"):
    require_auth(request)
    directory = resolve_directory(path)
    try: entries = [file_entry(x) for x in os.scandir(directory)]
    except PermissionError: raise HTTPException(403, "Permission denied for this directory.")
    except OSError as exc: raise HTTPException(400, str(exc))
    entries.sort(key=lambda x:(x["type"]!="directory",x["name"].casefold()))
    return {"path":str(directory),"parent":str(directory.parent) if directory != Path("/") else None,"entries":entries[:2000],"truncated":len(entries)>2000}

@app.get("/api/files/download")
async def download_file(request: Request, path: str):
    require_auth(request)
    try:
        target=Path(path).expanduser().resolve(strict=True)
        if not target.is_file(): raise HTTPException(400,"Path is not a regular file.")
        return FileResponse(target,filename=target.name)
    except FileNotFoundError: raise HTTPException(404,"File not found.")
    except PermissionError: raise HTTPException(403,"Permission denied.")

@app.get("/api/files/read")
async def read_text_file(request: Request, path: str):
    require_auth(request)
    return file_editor.read_text_file(path)


@app.post("/api/files/write")
async def write_text_file(request: Request):
    require_auth(request)
    require_post_origin(request)
    body = json_body(await request.json())
    result = file_editor.write_text_file(str(body.get("path", "")), body.get("content"))
    return {"ok": True, **result}



@app.post("/api/files/upload")
async def upload_file(request: Request, directory: str = "/", filename: str = ""):
    require_auth(request); require_post_origin(request)
    folder=resolve_directory(directory); name=safe_filename(filename); target=folder/name
    if target.exists() or target.is_symlink(): raise HTTPException(409,"A file with that name already exists.")
    data=await request.body()
    if len(data)>100*1024*1024: raise HTTPException(413,"Upload limit is 100 MB per file.")
    try:
        with target.open("xb") as handle: handle.write(data)
    except PermissionError: raise HTTPException(403,"Permission denied.")
    except OSError as exc: raise HTTPException(400,str(exc))
    return {"ok":True,"name":name,"size":len(data)}

@app.post("/api/files/mkdir")
async def create_directory(request: Request):
    require_auth(request); require_post_origin(request); body=json_body(await request.json())
    folder=resolve_directory(str(body.get("directory","/"))); name=safe_filename(body.get("name",""))
    try: (folder/name).mkdir()
    except FileExistsError: raise HTTPException(409,"An item with that name already exists.")
    except PermissionError: raise HTTPException(403,"Permission denied.")
    except OSError as exc: raise HTTPException(400,str(exc))
    return {"ok":True}

@app.post("/api/files/rename")
async def rename_file(request: Request):
    require_auth(request); require_post_origin(request); body=json_body(await request.json())
    folder=resolve_directory(str(body.get("directory","/")))
    old=safe_filename(body.get("name","")); new=safe_filename(body.get("new_name",""))
    source,dest=folder/old,folder/new
    if not source.exists() and not source.is_symlink(): raise HTTPException(404,"Item not found.")
    if dest.exists() or dest.is_symlink(): raise HTTPException(409,"An item with that name already exists.")
    try: source.rename(dest)
    except PermissionError: raise HTTPException(403,"Permission denied.")
    except OSError as exc: raise HTTPException(400,str(exc))
    return {"ok":True}

@app.post("/api/files/delete")
async def delete_file(request: Request):
    require_auth(request); require_post_origin(request); body=json_body(await request.json())
    folder=resolve_directory(str(body.get("directory","/"))); name=safe_filename(body.get("name","")); target=folder/name
    try:
        target.lstat()
        if target.is_symlink() or not target.is_dir(): target.unlink()
        else: target.rmdir()
    except FileNotFoundError: raise HTTPException(404,"Item not found.")
    except PermissionError: raise HTTPException(403,"Permission denied.")
    except OSError as exc:
        if exc.errno in {39,66}: raise HTTPException(400,"Directory is not empty. Remove its contents first.")
        raise HTTPException(400,str(exc))
    return {"ok":True}

@app.get("/api/network")
async def network(request: Request):
    require_auth(request)
    return network_data()


@app.get("/api/services")
async def services(request: Request):
    require_auth(request)
    capability = os_compat.detect_environment()["capabilities"]["service_management"]
    return {"services": list_services(), "supported": capability["supported"], "reason": capability["reason"], "manager": os_compat.service_backend()}


@app.post("/api/services/{unit}/{action}")
async def service_action(unit: str, action: str, request: Request):
    require_auth(request)
    require_post_origin(request)
    capability = os_compat.detect_environment()["capabilities"]["service_management"]
    if not capability["supported"]:
        raise HTTPException(409, capability["reason"])
    success, detail = os_compat.service_action(unit, action)
    if not success:
        raise HTTPException(400, detail or f"Could not {action} {unit}.")
    return {"ok": True, "service": unit, "action": action}


@app.get("/api/logs")
async def logs(request: Request, lines: int = 120):
    require_auth(request)
    lines = max(20, min(lines, 300))
    info = os_compat.detect_environment()
    capability = info["capabilities"]["system_logs"]
    if not capability["supported"]:
        raise HTTPException(409, capability["reason"])
    if info["init_system"] == "systemd" and shutil.which("journalctl"):
        result = command(["journalctl", "-n", str(lines), "--no-pager", "-o", "short-iso"], timeout=15)
        if result.returncode and not result.stdout:
            raise HTTPException(500, result.stderr.strip() or "Could not read journal.")
        return {"lines": result.stdout.splitlines()[-lines:], "source": "journal"}
    for candidate in (LOG_DIR / "nexthira-home.log", Path("/var/log/messages"), Path("/var/log/syslog")):
        try:
            if candidate.is_file():
                return {"lines": candidate.read_text(errors="replace").splitlines()[-lines:], "source": str(candidate)}
        except OSError:
            continue
    return {"lines": [], "source": "none"}


@app.get("/api/processes")
async def processes(request: Request):
    require_auth(request)
    rows = []
    for process in psutil.process_iter(["pid", "name", "username", "memory_info", "status"]):
        try:
            info = process.info
            rows.append({
                "pid": info["pid"],
                "name": info.get("name") or "",
                "user": info.get("username") or "",
                "memory": info["memory_info"].rss if info.get("memory_info") else 0,
                "status": info.get("status") or "",
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    rows.sort(key=lambda row: row["memory"], reverse=True)
    return {"processes": rows[:30]}


@app.get("/api/users")
async def users(request: Request):
    require_auth(request)
    return {"users": list_users()}


@app.post("/api/users")
async def create_user(request: Request):
    require_auth(request)
    require_post_origin(request)
    if not os_compat.supports("user_management"):
        raise HTTPException(409, os_compat.detect_environment()["capabilities"]["user_management"]["reason"])
    body = json_body(await request.json())
    username = str(body.get("username", ""))
    password = str(body.get("password", ""))
    admin = bool(body.get("admin", False))
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{1,31}", username):
        raise HTTPException(400, "Username must be 2–32 lowercase letters, digits, _ or -.")
    if len(password) < 12:
        raise HTTPException(400, "Use a password with at least 12 characters.")
    if any(u["username"] == username for u in list_users()):
        raise HTTPException(409, "Username already exists.")
    result = command(["useradd", "--create-home", "--shell", TERMINAL_SHELL, username])
    if result.returncode:
        raise HTTPException(400, result.stderr.strip() or "Could not create user.")
    set_pass = subprocess.run(["chpasswd"], input=f"{username}:{password}\n", capture_output=True, text=True)
    if set_pass.returncode:
        command(["userdel", "--remove", username])
        raise HTTPException(400, set_pass.stderr.strip() or "Could not set password.")
    if admin:
        group_name = "wheel" if os_compat.detect_environment()["os_family"] in {"fedora", "arch", "alpine"} else "sudo"
        try:
            grp.getgrnam(group_name)
        except KeyError:
            command(["userdel", "--remove", username])
            raise HTTPException(409, f"Administrative group {group_name} is not configured on this OS.")
        command(["usermod", "-aG", group_name, username])
    return {"ok": True, "username": username, "admin": admin}


@app.post("/api/users/{username}/{action}")
async def user_action(username: str, action: str, request: Request):
    require_auth(request)
    require_post_origin(request)
    if not os_compat.supports("user_management"):
        raise HTTPException(409, os_compat.detect_environment()["capabilities"]["user_management"]["reason"])
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{1,31}", username) or username == "root":
        raise HTTPException(400, "Invalid or protected username.")
    if action == "lock":
        args = ["usermod", "--lock", username]
    elif action == "unlock":
        args = ["usermod", "--unlock", username]
    elif action == "delete":
        if username == "mallssz":
            raise HTTPException(403, "The primary setup user is protected.")
        args = ["userdel", "--remove", username]
    else:
        raise HTTPException(400, "Unsupported user action.")
    result = command(args)
    if result.returncode:
        raise HTTPException(400, result.stderr.strip() or f"Could not {action} user.")
    return {"ok": True}


@app.get("/api/system/update")
async def update_status(request: Request):
    require_auth(request)
    pid = update_state.get("pid")
    running = False
    if pid:
        try:
            os.kill(int(pid), 0)
            running = True
        except OSError:
            running = False
    log_path = Path(update_state["log"])
    try:
        output = log_path.read_text(errors="replace").splitlines()[-80:]
    except OSError:
        output = []
    return {"running": running, "pid": pid, "output": output}


@app.post("/api/system/update")
async def start_update(request: Request):
    require_auth(request)
    require_post_origin(request)
    status = await update_status(request)
    if status["running"]:
        raise HTTPException(409, "Package update is already running.")
    log_path = Path(update_state["log"])
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = log_path.open("w")
    info = os_compat.detect_environment()
    if not info["capabilities"]["package_updates"]["supported"]:
        handle.close()
        raise HTTPException(409, info["capabilities"]["package_updates"]["reason"])
    shell = shutil.which("sh") or "/bin/sh"
    process = subprocess.Popen(
        [shell, "-lc", os_compat.package_update_script()],
        stdout=handle, stderr=subprocess.STDOUT, start_new_session=True,
        env=os_compat.package_update_environment(),
    )
    handle.close()
    update_state["pid"] = process.pid
    return {"ok": True, "pid": process.pid}


@app.post("/api/system/power/{action}")
async def power_action(action: str, request: Request):
    require_auth(request)
    require_post_origin(request)
    if action not in {"reboot", "shutdown"}:
        raise HTTPException(400, "Unsupported power action.")
    try:
        command_args = os_compat.power_command(action)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    subprocess.Popen(command_args, start_new_session=True)
    return {"ok": True, "action": action}


@app.get("/api/system/info")
async def system_info(request: Request):
    require_auth(request)
    try:
        os_release = Path("/etc/os-release").read_text()
    except OSError:
        os_release = ""
    environment = os_compat.detect_environment()
    return {
        "os_release": os_release,
        "kernel": environment["kernel"],
        "architecture": environment["architecture"],
        "hostname": socket.gethostname(),
        "python": environment["python"],
        "package_manager": environment["package_manager"],
        "platform": environment,
    }


def _terminal_launch_command(shell: str, env: dict[str, str]) -> tuple[list[str], str | None]:
    """Launch systemd-host terminal shells outside the dashboard service cgroup."""
    environment = os_compat.detect_environment()
    systemd_run = shutil.which("systemd-run")
    if environment.get("init_system") != "systemd" or not systemd_run:
        return [shell, "-i"], None

    fd, pid_file = tempfile.mkstemp(prefix="nexthira-terminal-", suffix=".pid")
    os.close(fd)
    env["NEXTHIRA_TERMINAL_PID_FILE"] = pid_file
    wrapper_shell = shutil.which("sh") or "/bin/sh"
    scope_name = f"nexthira-terminal-{uuid.uuid4().hex}.scope"
    return [
        systemd_run,
        "--scope",
        "--quiet",
        f"--unit={scope_name}",
        "--slice=nexthira-terminals.slice",
        "--",
        wrapper_shell,
        "-c",
        'printf "%s\\n" "$$" > "$NEXTHIRA_TERMINAL_PID_FILE"; exec "$@"',
        "nexthira-terminal",
        shell,
        "-i",
    ], pid_file


def _stop_terminal_shell(process: subprocess.Popen[Any], pid_file: str | None) -> None:
    """Stop only the interactive shell; leave its background jobs in their own scope."""
    shell_pid: int | None = None
    if pid_file:
        try:
            shell_pid = int(Path(pid_file).read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            shell_pid = None

    if shell_pid is not None:
        try:
            os.kill(shell_pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except OSError:
            shell_pid = None

    if shell_pid is None and process.poll() is None:
        process.terminate()

    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        if shell_pid is not None:
            try:
                os.kill(shell_pid, signal.SIGKILL)
            except OSError:
                pass
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()


@app.websocket("/api/terminal")
async def terminal(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    host = websocket.headers.get("host")
    if origin and origin.split("://", 1)[-1].split("/", 1)[0] != host:
        await websocket.close(code=1008)
        return
    if not valid_session(websocket.cookies.get(COOKIE)):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    master, slave = pty.openpty()
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
    process: subprocess.Popen[Any] | None = None
    terminal_pid_file: str | None = None
    try:
        shell = TERMINAL_SHELL if Path(TERMINAL_SHELL).exists() else (shutil.which("sh") or "/bin/sh")
        terminal_environment = os_compat.detect_environment()
        terminal_cwd = str(Path.home()) if terminal_environment.get("is_termux") else "/root"
        env = os.environ.copy()
        env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor"})
        # Each systemd terminal session gets a separate scope. Its child daemons
        # survive a restart of nexthira-home.service without weakening KillMode.
        launch_command, terminal_pid_file = _terminal_launch_command(shell, env)
        # Avoid login profiles: Armbian first-login hooks can relaunch account setup.
        process = subprocess.Popen(
            launch_command, stdin=slave, stdout=slave, stderr=slave,
            cwd=terminal_cwd, env=env, preexec_fn=os.setsid, close_fds=True,
        )
        os.close(slave)
        while process.poll() is None:
            readable, _, _ = select.select([master], [], [], 0)
            if readable:
                try:
                    output = os.read(master, 8192)
                    if output:
                        await websocket.send_text(output.decode("utf-8", errors="replace"))
                except OSError:
                    break
            try:
                message = await asyncio.wait_for(websocket.receive_text(), timeout=0.025)
                payload = json.loads(message)
                if payload.get("type") == "input":
                    data = str(payload.get("data", ""))[:4096]
                    os.write(master, data.encode())
                elif payload.get("type") == "resize":
                    rows = max(10, min(int(payload.get("rows", 24)), 100))
                    cols = max(40, min(int(payload.get("cols", 100)), 240))
                    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
                elif payload.get("type") == "interrupt":
                    os.write(master, b"\\x03")
            except asyncio.TimeoutError:
                continue
            except WebSocketDisconnect:
                break
            except (json.JSONDecodeError, ValueError, OSError):
                continue
        try:
            await websocket.send_text("\\r\\n[terminal session ended]\\r\\n")
        except Exception:
            pass
        if process.poll() is None:
            _stop_terminal_shell(process, terminal_pid_file)
    except Exception:
        if process is not None and process.poll() is None:
            _stop_terminal_shell(process, terminal_pid_file)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        if terminal_pid_file:
            try:
                Path(terminal_pid_file).unlink(missing_ok=True)
            except OSError:
                pass
        try:
            os.close(master)
        except OSError:
            pass
        try:
            os.close(slave)
        except OSError:
            pass


from .database_manager import DatabaseCommandError, build_database_router
app.include_router(build_database_router(require_auth, require_post_origin, json_body))

from .storage_manager import build_storage_router
from .backup_manager import build_backup_router, register_backup_scheduler
from .network_diagnostics import build_network_router
from .monitoring import build_monitoring_router, register_monitor
from .power_monitoring import build_power_router, register_power_monitor
from .app_updates import build_update_router
from .app_store import build_app_store_router
from .ai_assistant import build_ai_router, build_ai_gateway_router
from .messaging import register_messaging
from .monitoring_bot_service import register_monitoring_bot

app.include_router(build_storage_router(require_auth, require_post_origin, json_body))
app.include_router(build_backup_router(require_auth, require_post_origin, json_body))
app.include_router(build_network_router(require_auth, require_post_origin, json_body))
app.include_router(build_monitoring_router(require_auth, require_post_origin, json_body))
app.include_router(build_power_router(require_auth, require_post_origin, json_body))
app.include_router(build_update_router(require_auth))
app.include_router(build_app_store_router(require_auth, require_post_origin, json_body))
app.include_router(build_ai_router(require_auth, require_post_origin, json_body))
app.include_router(build_ai_gateway_router())
register_messaging(app, require_auth, require_post_origin, json_body)
register_monitoring_bot(app, require_auth, require_post_origin, json_body)

from .proxmox_manager import build_proxmox_router
from .proxmox_monitoring import build_proxmox_monitoring_router
from .lan_discovery import build_lan_router

app.include_router(build_proxmox_router(require_auth, require_post_origin, json_body))
app.include_router(build_proxmox_monitoring_router(require_auth))
app.include_router(build_lan_router(require_auth, require_post_origin, json_body))
app.include_router(build_mobile_router(require_auth, require_post_origin, json_body))
register_backup_scheduler(app)
register_monitor(app)
register_power_monitor(app)


@app.exception_handler(DatabaseCommandError)
async def database_command_error(request: Request, exc: DatabaseCommandError):
    # Keep database driver/CLI failures visible to the dashboard as structured API errors.
    return JSONResponse({"detail": str(exc)[:1600]}, status_code=400)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "nexthira_home.server:app",
        host=os.environ.get("NEXTHIRA_HOST", "0.0.0.0"),
        port=int(os.environ.get("NEXTHIRA_PORT", "8787")),
        workers=1,
    )
