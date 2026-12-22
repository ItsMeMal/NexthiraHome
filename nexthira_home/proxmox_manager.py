from __future__ import annotations

import json
import os
import re
import secrets
import ssl
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

CONFIG_DIR = Path(os.environ.get("NEXTHIRA_CONFIG_DIR", "/etc/nexthira-home"))
CONNECTION_FILE = CONFIG_DIR / "proxmox_connections.json"
TOKEN_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}@[A-Za-z0-9._-]{1,64}![A-Za-z0-9._-]{1,64}$")
NODE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
GUEST_TYPES = {"qemu", "lxc"}
GUEST_ACTIONS = {"start", "shutdown", "reboot", "stop"}
SNAPSHOT_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,39}$")


def normalize_base_url(value: Any) -> str:
    raw = str(value or "").strip()
    try:
        parsed = urllib.parse.urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Proxmox URL or port is invalid.") from exc
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("Use an HTTPS Proxmox URL such as https://192.168.1.10:8006.")
    return "https://" + parsed.netloc.rstrip("/")


def validate_token_id(value: Any) -> str:
    token_id = str(value or "").strip()
    if not TOKEN_ID_RE.fullmatch(token_id):
        raise ValueError("Token ID must use the user@realm!token-name format.")
    return token_id


def validate_snapshot_name(value: Any) -> str:
    name = str(value or "").strip()
    if not SNAPSHOT_NAME_RE.fullmatch(name) or name.lower() == "current":
        raise ValueError("Snapshot name must be 1–40 letters, numbers, dots, dashes, or underscores, and cannot be 'current'.")
    return name


def _snapshot_rows(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise RuntimeError("Proxmox returned an invalid snapshot list.")
    rows = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name or name.lower() == "current":
            continue
        try:
            snaptime = int(item.get("snaptime")) if item.get("snaptime") is not None else None
        except (TypeError, ValueError, OverflowError):
            snaptime = None
        rows.append({
            "name": name,
            "description": str(item.get("description") or ""),
            "snaptime": snaptime,
            "parent": str(item.get("parent") or ""),
            "vmstate": bool(item.get("vmstate", False)),
        })
    return rows


def _read_connections() -> list[dict[str, Any]]:
    try:
        data = json.loads(CONNECTION_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return []
    rows = data.get("connections", []) if isinstance(data, dict) else []
    return [row for row in rows if isinstance(row, dict) and row.get("id") and row.get("url") and row.get("token_id") and row.get("token_secret")]


def _write_connections(rows: list[dict[str, Any]]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(CONFIG_DIR, 0o700)
    payload = json.dumps({"connections": rows}, ensure_ascii=False, indent=2) + "\n"
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=CONFIG_DIR, prefix=".proxmox-", suffix=".tmp", delete=False
        ) as handle:
            temporary_path = Path(handle.name)
            os.chmod(temporary_path, 0o600)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, CONNECTION_FILE)
        os.chmod(CONNECTION_FILE, 0o600)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink(missing_ok=True)


def _public_connection(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "label": row["label"],
        "url": row["url"],
        "token_id": row["token_id"],
        "verify_tls": bool(row.get("verify_tls", True)),
    }


def _api_request(
    connection: dict[str, Any],
    path: str,
    method: str = "GET",
    data: dict[str, Any] | None = None,
) -> Any:
    token = f'{connection["token_id"]}={connection["token_secret"]}'
    headers = {
        "Authorization": "PVEAPIToken=" + token,
        "Accept": "application/json",
    }
    if data is not None:
        request_data = urllib.parse.urlencode({key: str(value) for key, value in data.items()}).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        request_data = b"" if method == "POST" else None
    request = urllib.request.Request(connection["url"] + path, data=request_data, headers=headers, method=method)
    context = ssl.create_default_context() if connection.get("verify_tls", True) else ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(request, timeout=10, context=context) as response:
            raw = response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        detail = f"Proxmox returned HTTP {exc.code}."
        try:
            body = json.loads(exc.read(8192).decode("utf-8", errors="replace"))
            if isinstance(body, dict) and isinstance(body.get("errors"), dict):
                detail += " " + "; ".join(str(value) for value in body["errors"].values())[:400]
        except (ValueError, OSError):
            pass
        raise RuntimeError(detail) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise RuntimeError("Could not reach Proxmox: " + str(reason)[:300]) from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RuntimeError("Proxmox returned an invalid JSON response.") from exc
    if not isinstance(payload, dict) or "data" not in payload:
        raise RuntimeError("Proxmox returned an unexpected API response.")
    return payload["data"]


def _get_connection(connection_id: str) -> dict[str, Any]:
    if not re.fullmatch(r"[a-f0-9]{16}", connection_id):
        raise HTTPException(400, "Invalid Proxmox connection ID.")
    row = next((item for item in _read_connections() if item.get("id") == connection_id), None)
    if row is None:
        raise HTTPException(404, "Proxmox connection not found.")
    return row


def _guest_row(connection: dict[str, Any], item: dict[str, Any]) -> dict[str, Any] | None:
    guest_type = item.get("type")
    if guest_type not in GUEST_TYPES:
        return None
    try:
        vmid = int(item.get("vmid"))
    except (TypeError, ValueError):
        return None
    if vmid < 1:
        return None
    return {
        "connection_id": connection["id"],
        "connection_label": connection["label"],
        "node": str(item.get("node") or ""),
        "type": guest_type,
        "vmid": vmid,
        "name": str(item.get("name") or f"{guest_type.upper()} {vmid}"),
        "status": str(item.get("status") or "unknown"),
        "cpu_percent": round(float(item.get("cpu") or 0) * 100, 1),
        "memory": int(item.get("mem") or 0),
        "max_memory": int(item.get("maxmem") or 0),
        "disk": int(item.get("disk") or 0),
        "max_disk": int(item.get("maxdisk") or 0),
    }


def build_proxmox_router(
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> APIRouter:
    router = APIRouter(prefix="/api/proxmox")

    @router.get("/connections")
    async def list_connections(request: Request):
        require_auth(request)
        return {"connections": [_public_connection(row) for row in _read_connections()]}

    @router.post("/connections")
    async def add_connection(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        label = str(body.get("label") or "").strip()
        if not label or len(label) > 64:
            raise HTTPException(400, "Connection name must contain 1–64 characters.")
        try:
            base_url = normalize_base_url(body.get("url"))
            token_id = validate_token_id(body.get("token_id"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        token_secret = str(body.get("token_secret") or "").strip()
        if len(token_secret) < 16 or len(token_secret) > 512 or any(ch.isspace() for ch in token_secret):
            raise HTTPException(400, "Proxmox token secret is invalid.")
        connection = {
            "id": secrets.token_hex(8),
            "label": label,
            "url": base_url,
            "token_id": token_id,
            "token_secret": token_secret,
            "verify_tls": bool(body.get("verify_tls", True)),
        }
        try:
            _api_request(connection, "/api2/json/version")
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        rows = _read_connections()
        if any(row.get("url") == base_url and row.get("token_id") == token_id for row in rows):
            raise HTTPException(409, "This Proxmox connection is already registered.")
        rows.append(connection)
        _write_connections(rows)
        return {"ok": True, "connection": _public_connection(connection)}

    @router.delete("/connections/{connection_id}")
    async def remove_connection(connection_id: str, request: Request):
        require_auth(request)
        require_post_origin(request)
        _get_connection(connection_id)
        rows = [row for row in _read_connections() if row.get("id") != connection_id]
        _write_connections(rows)
        return {"ok": True}

    @router.get("/overview")
    async def proxmox_overview(request: Request):
        require_auth(request)
        connections = _read_connections()
        guests: list[dict[str, Any]] = []
        summaries = []
        for connection in connections:
            summary = _public_connection(connection)
            try:
                resources = _api_request(connection, "/api2/json/cluster/resources?type=vm")
                if not isinstance(resources, list):
                    raise RuntimeError("Proxmox returned an invalid guest list.")
                for item in resources:
                    if isinstance(item, dict):
                        row = _guest_row(connection, item)
                        if row:
                            guests.append(row)
                summary["connected"] = True
                summary["guest_count"] = sum(1 for guest in guests if guest["connection_id"] == connection["id"])
                summary["error"] = None
            except RuntimeError as exc:
                summary["connected"] = False
                summary["guest_count"] = 0
                summary["error"] = str(exc)
            summaries.append(summary)
        guests.sort(key=lambda row: (row["connection_label"].casefold(), row["node"], row["vmid"]))
        return {"connections": summaries, "guests": guests}

    @router.post("/connections/{connection_id}/guests/{node}/{guest_type}/{vmid}/action")
    async def guest_action(connection_id: str, node: str, guest_type: str, vmid: int, request: Request):
        require_auth(request)
        require_post_origin(request)
        connection = _get_connection(connection_id)
        if not NODE_RE.fullmatch(node):
            raise HTTPException(400, "Invalid Proxmox node name.")
        if guest_type not in GUEST_TYPES or vmid < 1:
            raise HTTPException(400, "Invalid VM or container identifier.")
        body = json_body(await request.json())
        action = str(body.get("action") or "")
        if action not in GUEST_ACTIONS:
            raise HTTPException(400, "Unsupported VM or container action.")
        path = f"/api2/json/nodes/{urllib.parse.quote(node, safe='')}/{guest_type}/{vmid}/status/{action}"
        try:
            task = _api_request(connection, path, method="POST")
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"ok": True, "task": task}

    @router.get("/connections/{connection_id}/guests/{node}/{guest_type}/{vmid}/snapshots")
    async def list_guest_snapshots(
        connection_id: str, node: str, guest_type: str, vmid: int, request: Request
    ):
        require_auth(request)
        connection = _get_connection(connection_id)
        if not NODE_RE.fullmatch(node):
            raise HTTPException(400, "Invalid Proxmox node name.")
        if guest_type not in GUEST_TYPES or vmid < 1:
            raise HTTPException(400, "Invalid VM or container identifier.")
        path = (
            f"/api2/json/nodes/{urllib.parse.quote(node, safe='')}/"
            f"{guest_type}/{vmid}/snapshot"
        )
        try:
            snapshots = _snapshot_rows(_api_request(connection, path))
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"snapshots": snapshots}

    @router.post("/connections/{connection_id}/guests/{node}/{guest_type}/{vmid}/snapshots")
    async def create_guest_snapshot(
        connection_id: str, node: str, guest_type: str, vmid: int, request: Request
    ):
        require_auth(request)
        require_post_origin(request)
        connection = _get_connection(connection_id)
        if not NODE_RE.fullmatch(node):
            raise HTTPException(400, "Invalid Proxmox node name.")
        if guest_type not in GUEST_TYPES or vmid < 1:
            raise HTTPException(400, "Invalid VM or container identifier.")
        body = json_body(await request.json())
        try:
            snapname = validate_snapshot_name(body.get("snapname"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        description = str(body.get("description") or "").strip()
        if len(description) > 1024:
            raise HTTPException(400, "Snapshot description must be 1024 characters or fewer.")
        path = (
            f"/api2/json/nodes/{urllib.parse.quote(node, safe='')}/"
            f"{guest_type}/{vmid}/snapshot"
        )
        try:
            task = _api_request(
                connection,
                path,
                method="POST",
                data={"snapname": snapname, "description": description},
            )
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"ok": True, "task": task}

    @router.delete("/connections/{connection_id}/guests/{node}/{guest_type}/{vmid}/snapshots/{snapname}")
    async def delete_guest_snapshot(
        connection_id: str, node: str, guest_type: str, vmid: int, snapname: str, request: Request
    ):
        require_auth(request)
        require_post_origin(request)
        connection = _get_connection(connection_id)
        if not NODE_RE.fullmatch(node):
            raise HTTPException(400, "Invalid Proxmox node name.")
        if guest_type not in GUEST_TYPES or vmid < 1:
            raise HTTPException(400, "Invalid VM or container identifier.")
        try:
            snapname = validate_snapshot_name(snapname)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        path = (
            f"/api2/json/nodes/{urllib.parse.quote(node, safe='')}/"
            f"{guest_type}/{vmid}/snapshot/{urllib.parse.quote(snapname, safe='')}"
        )
        try:
            task = _api_request(connection, path, method="DELETE")
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"ok": True, "task": task}

    @router.post("/connections/{connection_id}/guests/{node}/{guest_type}/{vmid}/snapshots/{snapname}/rollback")
    async def rollback_guest_snapshot(
        connection_id: str, node: str, guest_type: str, vmid: int, snapname: str, request: Request
    ):
        require_auth(request)
        require_post_origin(request)
        connection = _get_connection(connection_id)
        if not NODE_RE.fullmatch(node):
            raise HTTPException(400, "Invalid Proxmox node name.")
        if guest_type not in GUEST_TYPES or vmid < 1:
            raise HTTPException(400, "Invalid VM or container identifier.")
        try:
            snapname = validate_snapshot_name(snapname)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        path = (
            f"/api2/json/nodes/{urllib.parse.quote(node, safe='')}/"
            f"{guest_type}/{vmid}/snapshot/{urllib.parse.quote(snapname, safe='')}/rollback"
        )
        try:
            task = _api_request(connection, path, method="POST")
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {"ok": True, "task": task}

    return router
