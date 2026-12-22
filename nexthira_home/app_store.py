from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import psutil
from fastapi import APIRouter, HTTPException, Request

from . import os_compat

APP_DATA_ROOT = Path(os.environ.get("NEXTHIRA_APP_DATA_DIR", "/var/lib/nexthira-home/apps"))
APP_LOG_DIR = Path(os.environ.get("NEXTHIRA_APP_LOG_DIR", "/var/log/nexthira-home/apps"))
MEDIA_ALLOWED_ROOTS = ("/mnt", "/media", "/home", "/srv")
CONTAINER_PREFIX = "nexthira-app-"

APP_CATALOG: dict[str, dict[str, Any]] = {
    "uptime-kuma": {
        "name": "Uptime Kuma",
        "description": "Self-hosted status pages and uptime checks for services you use at home.",
        "category": "Utilities",
        "icon": "📡",
        "image": "louislam/uptime-kuma:1",
        "architectures": ["amd64", "arm64"],
        "resource_level": "light",
        "default_port": 3001,
        "ports": [{"container": 3001, "protocol": "tcp", "host": 3001, "primary": True, "label": "Web UI"}],
        "mounts": [{"folder": "data", "container": "/app/data"}],
        "environment": [],
        "media_mount": False,
        "storage_note": "Application database and settings",
        "security_note": "The Web UI is published over HTTP. Keep it on a trusted home network; use HTTPS before connecting Bitwarden clients or exposing it beyond your LAN.",
    },
    "vaultwarden": {
        "name": "Vaultwarden",
        "description": "A lightweight, self-hosted password manager server compatible with Bitwarden clients.",
        "category": "Privacy",
        "icon": "🔐",
        "image": "vaultwarden/server:latest",
        "architectures": ["amd64", "arm64"],
        "resource_level": "light",
        "default_port": 8080,
        "ports": [{"container": 80, "protocol": "tcp", "host": 8080, "primary": True, "label": "Web UI"}],
        "mounts": [{"folder": "data", "container": "/data"}],
        "environment": [],
        "media_mount": False,
        "storage_note": "Vault database and attachments",
        "security_note": "A password manager should use HTTPS. This catalog does not configure TLS, so do not expose this HTTP endpoint to untrusted networks.",
    },
    "syncthing": {
        "name": "Syncthing",
        "description": "Synchronize selected folders between your own computers and mobile devices.",
        "category": "Files",
        "icon": "🔄",
        "image": "syncthing/syncthing:latest",
        "architectures": ["amd64", "arm64"],
        "resource_level": "light",
        "default_port": 8384,
        "ports": [
            {"container": 8384, "protocol": "tcp", "host": 8384, "primary": True, "label": "Web UI"},
            {"container": 22000, "protocol": "tcp", "host": 22000, "primary": False, "label": "Sync TCP"},
            {"container": 22000, "protocol": "udp", "host": 22000, "primary": False, "label": "Sync UDP"},
            {"container": 21027, "protocol": "udp", "host": 21027, "primary": False, "label": "Local discovery"},
        ],
        "mounts": [{"folder": "sync", "container": "/var/syncthing"}],
        "environment": [],
        "media_mount": False,
        "storage_note": "Syncthing configuration and synchronized folders",
        "security_note": "Set a GUI username and password in Syncthing before allowing access from devices you do not fully trust.",
    },
    "jellyfin": {
        "name": "Jellyfin",
        "description": "Organize and stream your personal movies, shows, music, and other media.",
        "category": "Media",
        "icon": "🎬",
        "image": "jellyfin/jellyfin:latest",
        "architectures": ["amd64", "arm64"],
        "resource_level": "heavy",
        "default_port": 8096,
        "ports": [{"container": 8096, "protocol": "tcp", "host": 8096, "primary": True, "label": "Web UI"}],
        "mounts": [{"folder": "config", "container": "/config"}, {"folder": "cache", "container": "/cache"}],
        "environment": [],
        "media_mount": True,
        "storage_note": "Jellyfin configuration and cache; media folder is mounted read-only",
    },
    "gitea": {
        "name": "Gitea",
        "description": "Lightweight self-hosted Git service for personal repositories and homelab projects.",
        "category": "Development",
        "icon": "🦊",
        "image": "docker.gitea.com/gitea:latest",
        "architectures": ["amd64", "arm64"],
        "resource_level": "light",
        "default_port": 3000,
        "ports": [
            {"container": 3000, "protocol": "tcp", "host": 3000, "primary": True, "label": "Web UI"},
            {"container": 22, "protocol": "tcp", "host": 2222, "primary": False, "label": "Git SSH"}
        ],
        "mounts": [{"folder": "data", "container": "/data"}],
        "environment": ["USER_UID=1000", "USER_GID=1000"],
        "media_mount": False,
        "storage_note": "Repositories, Git LFS objects, and application settings",
        "security_note": "Set an administrator account, keep registration restricted, and do not expose the service publicly without HTTPS and a deliberate access policy."
    },
    "mealie": {
        "name": "Mealie",
        "description": "Self-hosted recipe manager with meal planning and shopping lists.",
        "category": "Food & Home",
        "icon": "🥘",
        "image": "ghcr.io/mealie-recipes/mealie:latest",
        "architectures": ["amd64", "arm64"],
        "resource_level": "heavy",
        "default_port": 9925,
        "ports": [{"container": 9000, "protocol": "tcp", "host": 9925, "primary": True, "label": "Web UI"}],
        "mounts": [{"folder": "data", "container": "/app/data"}],
        "environment": ["ALLOW_SIGNUP=false", "PUID=1000", "PGID=1000", "TZ=Etc/UTC"],
        "media_mount": False,
        "storage_note": "Recipes, user data, and SQLite database",
        "security_note": "Create your own admin account during setup. It is marked resource-heavy; consider available RAM before installing."
    },
    "changedetection": {
        "name": "ChangeDetection.io",
        "description": "Monitor web pages for content changes and receive notifications.",
        "category": "Monitoring",
        "icon": "🔎",
        "image": "lscr.io/linuxserver/changedetection.io:latest",
        "architectures": ["amd64", "arm64"],
        "resource_level": "medium",
        "default_port": 5000,
        "ports": [{"container": 5000, "protocol": "tcp", "host": 5000, "primary": True, "label": "Web UI"}],
        "mounts": [{"folder": "config", "container": "/config"}],
        "environment": ["PUID=1000", "PGID=1000", "TZ=Etc/UTC"],
        "media_mount": False,
        "storage_note": "Watch definitions, browser settings, and application database",
        "security_note": "Keep the Web UI on a trusted LAN and enable authentication before allowing other users to access it."
    },
    "qbittorrent": {
        "name": "qBittorrent",
        "description": "A web-managed download client for files you choose to download.",
        "category": "Downloads",
        "icon": "⬇️",
        "image": "lscr.io/linuxserver/qbittorrent:latest",
        "architectures": ["amd64", "arm64"],
        "resource_level": "medium",
        "default_port": 8080,
        "ports": [
            {"container": 8080, "protocol": "tcp", "host": 8080, "primary": True, "label": "Web UI"},
            {"container": 6881, "protocol": "tcp", "host": 6881, "primary": False, "label": "Peer TCP"},
            {"container": 6881, "protocol": "udp", "host": 6881, "primary": False, "label": "Peer UDP"},
        ],
        "mounts": [{"folder": "config", "container": "/config"}, {"folder": "downloads", "container": "/downloads"}],
        "environment": ["PUID=1000", "PGID=1000", "TZ=Etc/UTC", "WEBUI_PORT=8080", "TORRENTING_PORT=6881"],
        "media_mount": False,
        "storage_note": "Settings and download directory",
        "security_note": "Change the Web UI password after first login and keep the interface on a trusted network.",
    },
}


_operations: dict[str, dict[str, Any]] = {}
_processes: dict[str, subprocess.Popen[bytes]] = {}
_active_operation_id: str | None = None


def command(args: list[str], timeout: int = 12) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "Command timed out")
    except FileNotFoundError:
        return subprocess.CompletedProcess(args, 127, "", f"Command not found: {args[0]}")


def normalize_architecture(value: str | None = None) -> str:
    raw = (value or platform.machine()).lower()
    return {
        "x86_64": "amd64",
        "amd64": "amd64",
        "aarch64": "arm64",
        "arm64": "arm64",
        "armv7l": "arm/v7",
        "armv6l": "arm/v6",
    }.get(raw, raw)


def validate_app_id(value: Any) -> str:
    app_id = str(value or "").strip().lower()
    if app_id not in APP_CATALOG:
        raise HTTPException(404, "App not found in the NexthiraHome catalog.")
    return app_id


def validate_port(value: Any, default: int) -> int:
    try:
        port = int(default if value in (None, "") else value)
    except (TypeError, ValueError):
        raise HTTPException(400, "Port must be a number.")
    if port < 1024 or port > 65535:
        raise HTTPException(400, "Choose a host port between 1024 and 65535.")
    return port


def app_compatibility(app_id: str, architecture: str | None = None) -> dict[str, Any]:
    app = APP_CATALOG[app_id]
    current = normalize_architecture(architecture)
    supported = current in app["architectures"]
    return {
        "compatible": supported,
        "architecture": current,
        "reason": "" if supported else f"This app image does not list support for {current}.",
    }


def docker_runtime() -> dict[str, Any]:
    docker = shutil.which("docker")
    architecture = normalize_architecture()
    if not docker:
        return {
            "installed": False, "running": False, "version": None,
            "architecture": architecture, "error": None,
        }
    result = command(["docker", "version", "--format", "{{.Server.Version}}"], timeout=8)
    if result.returncode:
        return {
            "installed": True, "running": False, "version": None,
            "architecture": architecture,
            "error": (result.stderr or result.stdout or "Docker daemon is not responding.").strip()[:500],
        }
    return {
        "installed": True, "running": True, "version": result.stdout.strip() or "unknown",
        "architecture": architecture, "error": None,
    }


def _disk_free(path: Path) -> int:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return int(shutil.disk_usage(probe).free)
    except OSError:
        return 0


def available_locations() -> list[dict[str, Any]]:
    locations = [{
        "id": "system",
        "label": "System storage",
        "path": str(APP_DATA_ROOT),
        "free_bytes": _disk_free(APP_DATA_ROOT.parent),
        "system": True,
    }]
    seen = {str(APP_DATA_ROOT)}
    try:
        partitions = psutil.disk_partitions(all=False)
    except Exception:
        partitions = []
    for partition in partitions:
        mountpoint = str(Path(partition.mountpoint))
        if not mountpoint.startswith(("/mnt/", "/media/", "/run/media/")):
            continue
        if mountpoint in seen or partition.fstype.lower() in {"tmpfs", "devtmpfs", "overlay", "squashfs"}:
            continue
        mount = Path(mountpoint)
        if not mount.is_dir() or not os.access(mount, os.W_OK):
            continue
        seen.add(mountpoint)
        locations.append({
            "id": mountpoint,
            "label": f"External storage · {mountpoint}",
            "path": str(mount / "nexthira-apps"),
            "free_bytes": _disk_free(mount),
            "system": False,
        })
    return locations


def resolve_data_root(location_id: Any) -> Path:
    requested = str(location_id or "system")
    for location in available_locations():
        if location["id"] == requested:
            if requested == "system":
                return APP_DATA_ROOT
            mountpoint = Path(requested)
            if not mountpoint.is_mount():
                raise HTTPException(409, "The selected storage is no longer mounted.")
            return mountpoint / "nexthira-apps"
    raise HTTPException(400, "Choose a storage location listed by NexthiraHome.")


def resolve_media_path(value: Any) -> Path | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute() or candidate.is_symlink():
        raise HTTPException(400, "Media folder must be an absolute, non-symlink directory path.")
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        raise HTTPException(400, "Media folder does not exist.")
    allowed = False
    for root in MEDIA_ALLOWED_ROOTS:
        try:
            resolved.relative_to(Path(root).resolve())
            allowed = True
            break
        except (OSError, ValueError):
            continue
    if not allowed or not resolved.is_dir():
        raise HTTPException(400, "Media folder must be an existing directory under /mnt, /media, /home, or /srv.")
    return resolved


def ensure_app_data(app_id: str, data_root: Path) -> Path:
    if data_root.exists() and data_root.is_symlink():
        raise HTTPException(400, "Application storage cannot be a symbolic link.")
    data_root.mkdir(parents=True, exist_ok=True)
    app_dir = data_root / app_id
    if app_dir.exists() and app_dir.is_symlink():
        raise HTTPException(400, "Application data directory cannot be a symbolic link.")
    app_dir.mkdir(parents=True, exist_ok=True)
    for mount in APP_CATALOG[app_id]["mounts"]:
        target = app_dir / mount["folder"]
        if target.exists() and target.is_symlink():
            raise HTTPException(400, "Application data contains an unexpected symbolic link.")
        target.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(target, 0o775)
            os.chown(target, 1000, 1000)
        except OSError:
            pass
    return app_dir


def install_command(app_id: str, host_port: int, app_dir: Path, media_path: Path | None = None) -> list[str]:
    app = APP_CATALOG[app_id]
    args = [
        "docker", "run", "--detach",
        "--name", CONTAINER_PREFIX + app_id,
        "--label", "io.nexthira.managed=true",
        "--label", f"io.nexthira.app={app_id}",
        "--restart", "unless-stopped",
    ]
    for binding in app["ports"]:
        published = host_port if binding.get("primary") else int(binding["host"])
        args.extend(["--publish", f"{published}:{binding['container']}/{binding['protocol']}"])
    for mount in app["mounts"]:
        host_path = app_dir / mount["folder"]
        args.extend(["--volume", f"{host_path}:{mount['container']}"])
    if media_path is not None:
        args.extend(["--volume", f"{media_path}:/media:ro"])
    for item in app["environment"]:
        args.extend(["--env", item])
    args.append(app["image"])
    return args


def _tail(path: str, limit: int = 120) -> str:
    try:
        return "\n".join(Path(path).read_text(encoding="utf-8", errors="replace").splitlines()[-limit:])
    except OSError:
        return ""


def _refresh_operation() -> dict[str, Any] | None:
    global _active_operation_id
    if not _active_operation_id:
        return None
    item = _operations.get(_active_operation_id)
    if item is None:
        _active_operation_id = None
        return None
    process = _processes.get(_active_operation_id)
    if process is not None:
        returncode = process.poll()
        if returncode is not None and item["status"] == "running":
            item["status"] = "completed" if returncode == 0 else "failed"
            item["return_code"] = returncode
            item["finished_at"] = datetime.now(timezone.utc).isoformat()
            item["message"] = "Operation completed." if returncode == 0 else "Operation failed. See the operation log."
    return item


def operation_snapshot() -> dict[str, Any] | None:
    item = _refresh_operation()
    if item is None:
        return None
    result = {key: value for key, value in item.items() if key != "log_path"}
    result["output"] = _tail(item["log_path"])
    return result


def start_operation(kind: str, app_id: str | None, args: list[str]) -> dict[str, Any]:
    global _active_operation_id
    current = _refresh_operation()
    if current and current.get("status") == "running":
        raise HTTPException(409, "Another App Store operation is already running.")
    APP_LOG_DIR.mkdir(parents=True, exist_ok=True)
    operation_id = uuid.uuid4().hex[:12]
    log_path = APP_LOG_DIR / f"{operation_id}.log"
    try:
        with log_path.open("ab") as output:
            process = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
    except OSError as exc:
        raise HTTPException(500, f"Could not start App Store operation: {exc}")
    now = datetime.now(timezone.utc).isoformat()
    _operations[operation_id] = {
        "id": operation_id, "type": kind, "app_id": app_id,
        "status": "running", "message": "Operation started.",
        "started_at": now, "finished_at": None, "return_code": None,
        "log_path": str(log_path),
    }
    _processes[operation_id] = process
    _active_operation_id = operation_id
    return operation_snapshot() or {}


def installed_apps() -> list[dict[str, Any]]:
    if not docker_runtime()["running"]:
        return []
    result = command([
        "docker", "ps", "-a", "--filter", "label=io.nexthira.managed=true",
        "--format", "{{.Names}}",
    ], timeout=12)
    if result.returncode:
        return []
    installed: list[dict[str, Any]] = []
    for container_name in result.stdout.splitlines()[:50]:
        container_name = container_name.strip()
        if not container_name.startswith(CONTAINER_PREFIX):
            continue
        details = command(["docker", "inspect", container_name], timeout=10)
        if details.returncode:
            continue
        try:
            info = json.loads(details.stdout)[0]
        except (ValueError, IndexError, KeyError):
            continue
        labels = ((info.get("Config") or {}).get("Labels") or {})
        app_id = labels.get("io.nexthira.app")
        if app_id not in APP_CATALOG:
            continue
        state = info.get("State") or {}
        ports: list[dict[str, Any]] = []
        bindings = ((info.get("NetworkSettings") or {}).get("Ports") or {})
        for container_port, host_bindings in bindings.items():
            for binding in host_bindings or []:
                try:
                    ports.append({
                        "container": container_port,
                        "host": int(binding.get("HostPort")),
                        "host_ip": binding.get("HostIp") or "0.0.0.0",
                    })
                except (TypeError, ValueError):
                    continue
        primary_spec = next((binding for binding in APP_CATALOG[app_id]["ports"] if binding.get("primary")), None)
        primary_key = f"{primary_spec['container']}/{primary_spec['protocol']}" if primary_spec else None
        primary_bindings = bindings.get(primary_key, []) if primary_key else []
        try:
            primary = int(primary_bindings[0].get("HostPort")) if primary_bindings else None
        except (TypeError, ValueError):
            primary = None
        installed.append({
            "id": app_id,
            "name": APP_CATALOG[app_id]["name"],
            "container": container_name,
            "image": (info.get("Config") or {}).get("Image", APP_CATALOG[app_id]["image"]),
            "state": state.get("Status", "unknown"),
            "status": state.get("Error") or state.get("Status", "unknown"),
            "ports": ports,
            "primary_port": primary,
            "data_path": next((mount.get("Source") for mount in info.get("Mounts", []) if mount.get("Destination") in {item["container"] for item in APP_CATALOG[app_id]["mounts"]}), None),
        })
    installed.sort(key=lambda item: item["name"].casefold())
    return installed


def start_runtime_install() -> dict[str, Any]:
    if shutil.which("docker"):
        raise HTTPException(409, "Docker is already installed. Start the Docker service if it is not running.")
    if not os_compat.supports("app_store_install"):
        reason = os_compat.detect_environment()["capabilities"]["app_store"]["reason"]
        raise HTTPException(409, reason)
    shell = shutil.which("sh") or "/bin/sh"
    return start_operation(
        "runtime-install", None,
        [shell, "-lc", "apt-get update && apt-get install -y docker.io && systemctl enable --now docker"],
    )


def start_runtime_service() -> dict[str, Any]:
    if not shutil.which("docker"):
        raise HTTPException(404, "Docker is not installed.")
    backend = os_compat.service_backend()
    if backend == "systemd":
        args = ["systemctl", "enable", "--now", "docker"]
    elif backend == "openrc":
        shell = shutil.which("sh") or "/bin/sh"
        args = [shell, "-lc", "rc-update add docker default && rc-service docker start"]
    else:
        raise HTTPException(409, "Docker service control is unsupported by this OS/init system.")
    return start_operation("runtime-start", None, args)


def start_app_install(app_id: str, body: dict[str, Any]) -> dict[str, Any]:
    runtime = docker_runtime()
    if not runtime["running"]:
        raise HTTPException(409, "Docker Engine is not ready. Install or start Docker first.")
    compatibility = app_compatibility(app_id, runtime["architecture"])
    if not compatibility["compatible"]:
        raise HTTPException(400, compatibility["reason"])
    if any(item["id"] == app_id for item in installed_apps()):
        raise HTTPException(409, "This app is already installed.")
    app = APP_CATALOG[app_id]
    host_port = validate_port(body.get("port"), app["default_port"])
    for binding in app["ports"]:
        port = host_port if binding.get("primary") else int(binding["host"])
        socket_type = socket.SOCK_STREAM if binding["protocol"] == "tcp" else socket.SOCK_DGRAM
        try:
            with socket.socket(socket.AF_INET, socket_type) as probe:
                probe.bind(("0.0.0.0", port))
        except OSError:
            raise HTTPException(409, f"Host port {port}/{binding['protocol']} is already in use.")
    data_root = resolve_data_root(body.get("location", "system"))
    if not data_root.parent.exists() and data_root != APP_DATA_ROOT:
        raise HTTPException(409, "Selected storage is unavailable.")
    app_dir = ensure_app_data(app_id, data_root)
    media_path = resolve_media_path(body.get("media_path")) if app["media_mount"] else None
    return start_operation("install", app_id, install_command(app_id, host_port, app_dir, media_path))


def app_action(app_id: str, action: str) -> dict[str, Any]:
    if action not in {"start", "stop", "restart"}:
        raise HTTPException(400, "Unsupported app action.")
    if not docker_runtime()["running"]:
        raise HTTPException(409, "Docker Engine is not running.")
    container = CONTAINER_PREFIX + app_id
    inspect = command(["docker", "inspect", container], timeout=8)
    if inspect.returncode:
        raise HTTPException(404, "This app is not installed.")
    return start_operation("app-" + action, app_id, ["docker", action, container])


def uninstall_app(app_id: str) -> dict[str, Any]:
    if not docker_runtime()["running"]:
        raise HTTPException(409, "Docker Engine is not running.")
    container = CONTAINER_PREFIX + app_id
    inspect = command(["docker", "inspect", container], timeout=8)
    if inspect.returncode:
        raise HTTPException(404, "This app is not installed.")
    return start_operation("uninstall", app_id, ["docker", "rm", "--force", container])


def app_logs(app_id: str, lines: int) -> str:
    if not docker_runtime()["running"]:
        raise HTTPException(409, "Docker Engine is not running.")
    result = command(["docker", "logs", "--tail", str(lines), CONTAINER_PREFIX + app_id], timeout=12)
    if result.returncode:
        raise HTTPException(400, (result.stderr or result.stdout or "Could not read container logs.").strip()[:1200])
    return (result.stdout + result.stderr)[-24000:]


def build_app_store_router(
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> APIRouter:
    router = APIRouter(prefix="/api/apps")

    @router.get("")
    async def app_store_overview(request: Request):
        require_auth(request)
        runtime = docker_runtime()
        architecture = runtime["architecture"]
        catalog = []
        installed_ids = {item["id"] for item in installed_apps()} if runtime["running"] else set()
        for app_id, app in APP_CATALOG.items():
            item = {key: value for key, value in app.items() if key not in {"mounts", "environment"}}
            item.update({"id": app_id, **app_compatibility(app_id, architecture), "installed": app_id in installed_ids})
            catalog.append(item)
        return {
            "runtime": runtime,
            "platform": os_compat.detect_environment(),
            "catalog": catalog,
            "installed": installed_apps(),
            "locations": available_locations(),
            "operation": operation_snapshot(),
        }

    @router.post("/runtime/install")
    async def app_runtime_install(request: Request):
        require_auth(request)
        require_post_origin(request)
        return start_runtime_install()

    @router.post("/runtime/start")
    async def app_runtime_start(request: Request):
        require_auth(request)
        require_post_origin(request)
        return start_runtime_service()

    @router.post("/{app_id}/install")
    async def app_install(app_id: str, request: Request):
        require_auth(request)
        require_post_origin(request)
        app_id = validate_app_id(app_id)
        body = json_body(await request.json())
        return start_app_install(app_id, body)

    @router.post("/{app_id}/action")
    async def app_control(app_id: str, request: Request):
        require_auth(request)
        require_post_origin(request)
        app_id = validate_app_id(app_id)
        body = json_body(await request.json())
        return app_action(app_id, str(body.get("action", "")))

    @router.delete("/{app_id}")
    async def app_remove(app_id: str, request: Request):
        require_auth(request)
        require_post_origin(request)
        return uninstall_app(validate_app_id(app_id))

    @router.get("/{app_id}/logs")
    async def app_container_logs(app_id: str, request: Request, lines: int = 120):
        require_auth(request)
        return {"app_id": validate_app_id(app_id), "output": app_logs(app_id, max(1, min(lines, 300)))}

    return router
