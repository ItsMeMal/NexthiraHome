from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

from . import os_compat

FSTAB = Path("/etc/fstab")
FSTAB_MARK = "# nexthira-home:"
MANAGED_ROOT = Path("/mnt")


def command(args: list[str], timeout: int = 15) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, f"Command timed out: {args[0]}") from exc
    except FileNotFoundError as exc:
        raise HTTPException(503, f"Required command not found: {args[0]}") from exc


def find_block_device(device: str) -> dict[str, Any]:
    if not re.fullmatch(r"/dev/(?:sd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+)", device):
        raise HTTPException(400, "Select a physical disk device.")
    result = command(["lsblk", "--json", "-o", "PATH,TYPE,UUID,MODEL", device])
    if result.returncode:
        raise HTTPException(400, result.stderr.strip() or "Could not inspect block device.")
    try:
        tree = json.loads(result.stdout).get("blockdevices", [])
    except json.JSONDecodeError as exc:
        raise HTTPException(500, "Invalid lsblk response.") from exc
    if not tree or tree[0].get("type") != "disk":
        raise HTTPException(400, "SMART diagnostics are available for physical disks only.")
    return tree[0]


def smart_summary(device: str) -> dict[str, Any]:
    disk = find_block_device(device)
    binary = shutil.which("smartctl")
    if not binary:
        raise HTTPException(503, "smartmontools is not installed. Install it with: sudo apt-get install smartmontools")
    result = command([binary, "-j", "-a", device], timeout=25)
    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        raise HTTPException(400, result.stderr.strip() or "smartctl did not return valid JSON.")
    smart_status = data.get("smart_status") or {}
    temp = (data.get("temperature") or {}).get("current")
    if temp is None:
        temp = (data.get("nvme_smart_health_information_log") or {}).get("temperature")
    power = (data.get("power_on_time") or {}).get("hours")
    if power is None:
        power = (data.get("nvme_smart_health_information_log") or {}).get("power_on_hours")
    attributes = []
    for row in (data.get("ata_smart_attributes") or {}).get("table", []):
        name = row.get("name")
        raw = row.get("raw") or {}
        if name:
            attributes.append({"name": name, "value": row.get("value"), "worst": row.get("worst"), "raw": raw.get("value")})
    nvme = data.get("nvme_smart_health_information_log") or {}
    return {
        "device": device,
        "model": disk.get("model") or data.get("model_name") or data.get("model_family") or "Unknown",
        "protocol": data.get("device", {}).get("protocol"),
        "passed": smart_status.get("passed"),
        "available": bool(data),
        "temperature_c": temp,
        "power_on_hours": power,
        "percentage_used": nvme.get("percentage_used"),
        "critical_warning": nvme.get("critical_warning"),
        "reallocated_sectors": next((x.get("raw") for x in attributes if x["name"] == "Reallocated_Sector_Ct"), None),
        "attributes": attributes[:30],
        "smartctl_exit_code": result.returncode,
        "message": "SMART status reported healthy." if smart_status.get("passed") is True else "SMART status is unavailable or reports a warning. Review the attributes below.",
    }


def validate_mountpoint(value: Any) -> Path:
    raw = str(value or "").strip()
    path = Path(raw)
    if not path.is_absolute() or ".." in path.parts or path == MANAGED_ROOT or MANAGED_ROOT not in path.parents:
        raise HTTPException(400, "Mountpoint must be a child path under /mnt, for example /mnt/storage.")
    parts = path.relative_to(MANAGED_ROOT).parts
    if not parts or any(not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,79}", part) for part in parts):
        raise HTTPException(400, "Mountpoint path segments may contain only letters, numbers, dots, underscores and hyphens.")
    current = MANAGED_ROOT
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise HTTPException(400, "Mountpoint cannot traverse symbolic links.")
    return path


def read_fstab() -> str:
    try:
        return FSTAB.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise HTTPException(500, "/etc/fstab was not found.")
    except OSError as exc:
        raise HTTPException(500, f"Could not read /etc/fstab: {exc}") from exc


def write_fstab(content: str) -> None:
    old_mode = FSTAB.stat().st_mode & 0o777
    temp = FSTAB.with_name("fstab.nexthira-tmp")
    temp.write_text(content.rstrip() + "\n", encoding="utf-8")
    os.chmod(temp, old_mode)
    os.replace(temp, FSTAB)
    check = command(["findmnt", "--verify", "--tab-file", str(FSTAB)], timeout=12)
    if check.returncode:
        raise HTTPException(400, check.stderr.strip() or "The updated fstab failed validation.")


def update_fstab(uuid: str, mountpoint: Path, enabled: bool) -> bool:
    old = read_fstab()
    lines = [line for line in old.splitlines() if FSTAB_MARK + uuid not in line]
    changed = len(lines) != len(old.splitlines())
    if enabled:
        if any(line.strip() and not line.lstrip().startswith("#") and (line.split()[0] == f"UUID={uuid}" or (len(line.split()) > 1 and line.split()[1] == str(mountpoint))) for line in lines):
            raise HTTPException(409, "This UUID or mountpoint already exists in /etc/fstab.")
        fs = command(["blkid", "-o", "value", "-s", "TYPE", f"UUID={uuid}"])
        filesystem = fs.stdout.strip() if fs.returncode == 0 and fs.stdout.strip() else "auto"
        lines.append(f"UUID={uuid}\t{mountpoint}\t{filesystem}\tdefaults,nofail,x-systemd.device-timeout=10\t0\t2 {FSTAB_MARK}{uuid}")
        changed = True
    if changed:
        try:
            write_fstab("\n".join(lines) + "\n")
        except Exception:
            try:
                temp = FSTAB.with_name("fstab.nexthira-rollback")
                temp.write_text(old, encoding="utf-8")
                os.chmod(temp, FSTAB.stat().st_mode & 0o777)
                os.replace(temp, FSTAB)
            except OSError:
                pass
            raise
    return changed


def manage_mount(body: dict[str, Any]) -> dict[str, Any]:
    action = str(body.get("action", "mount"))
    uuid = str(body.get("uuid", "")).strip()
    if not re.fullmatch(r"[A-Fa-f0-9-]{8,64}", uuid):
        raise HTTPException(400, "Invalid filesystem UUID.")
    mountpoint = validate_mountpoint(body.get("mountpoint"))
    if action == "mount":
        devices = command(["lsblk", "--json", "-o", "UUID"])
        try:
            rows = json.loads(devices.stdout).get("blockdevices", [])
        except json.JSONDecodeError:
            rows = []
        known: set[str] = set()
        def collect(items: list[dict[str, Any]]) -> None:
            for item in items:
                if item.get("uuid"):
                    known.add(str(item["uuid"]))
                collect(item.get("children") or [])
        collect(rows)
        if uuid not in known:
            raise HTTPException(404, "Filesystem UUID was not found.")
        mountpoint.mkdir(parents=True, exist_ok=True)
        if command(["findmnt", "--mountpoint", str(mountpoint)]).returncode == 0:
            raise HTTPException(409, "Mountpoint is already in use.")
        try:
            if any(mountpoint.iterdir()):
                raise HTTPException(409, "Mountpoint directory must be empty before mounting.")
        except OSError as exc:
            raise HTTPException(400, f"Could not inspect mountpoint: {exc}") from exc
        persistent = bool(body.get("persistent", False))
        if persistent:
            update_fstab(uuid, mountpoint, True)
        mounted = command(["mount", f"UUID={uuid}", str(mountpoint)], timeout=30)
        if mounted.returncode:
            if persistent:
                update_fstab(uuid, mountpoint, False)
            raise HTTPException(400, mounted.stderr.strip() or "Mount failed.")
        return {"ok": True, "action": action, "uuid": uuid, "mountpoint": str(mountpoint), "persistent": persistent}
    if action == "unmount":
        mounted = command(["findmnt", "--mountpoint", str(mountpoint), "--noheadings", "--output", "SOURCE"])
        if mounted.returncode:
            raise HTTPException(409, "Mountpoint is not mounted.")
        result = command(["umount", str(mountpoint)], timeout=30)
        if result.returncode:
            raise HTTPException(400, result.stderr.strip() or "Unmount failed.")
        removed = update_fstab(uuid, mountpoint, False) if bool(body.get("remove_persistent", True)) else False
        return {"ok": True, "action": action, "uuid": uuid, "mountpoint": str(mountpoint), "persistent_removed": removed}
    raise HTTPException(400, "Unsupported storage mount action.")


def build_storage_router(require_auth: Callable[[Request], None], require_post_origin: Callable[[Request], None], json_body: Callable[[Any], dict[str, Any]]) -> APIRouter:
    router = APIRouter(prefix="/api/storage")

    @router.get("/smart")
    async def storage_smart(request: Request, device: str):
        require_auth(request)
        capability = os_compat.detect_environment()["capabilities"]["smart_health"]
        if not capability["supported"]:
            raise HTTPException(409, capability["reason"])
        return smart_summary(device)

    @router.post("/mount-config")
    async def storage_mount_config(request: Request):
        require_auth(request)
        require_post_origin(request)
        capability = os_compat.detect_environment()["capabilities"]["storage_management"]
        if not capability["supported"]:
            raise HTTPException(409, capability["reason"])
        return manage_mount(json_body(await request.json()))

    return router
