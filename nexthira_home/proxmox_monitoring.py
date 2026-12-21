from __future__ import annotations

import asyncio
import math
import urllib.parse
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

from .proxmox_manager import _api_request, _guest_row, _public_connection, _read_connections

TIMEFRAMES = {"1h": "hour", "24h": "day", "7d": "week", "30d": "month"}


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _integer(value: Any) -> int:
    number = _number(value)
    return max(0, int(number)) if number is not None else 0


def _percent(used: Any, total: Any) -> float | None:
    used_value, total_value = _number(used), _number(total)
    if used_value is None or total_value is None or total_value <= 0:
        return None
    return round(max(0.0, min(100.0, used_value / total_value * 100)), 1)


def _history_rows(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    rows = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        cpu = _number(item.get("cpu"))
        rows.append({
            "ts": _number(item.get("time", item.get("timestamp"))),
            "cpu_percent": round(max(0.0, min(100.0, cpu * 100)), 1) if cpu is not None else None,
            "memory_percent": _percent(item.get("memused"), item.get("memtotal")),
            "net_in": _integer(item.get("netin")),
            "net_out": _integer(item.get("netout")),
            "disk_read": _integer(item.get("diskread")),
            "disk_write": _integer(item.get("diskwrite")),
        })
    return rows


def _storage_rows(connection: dict[str, Any], node: str, raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise RuntimeError("Proxmox returned an invalid storage list.")
    rows = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        total, used = _integer(item.get("total")), _integer(item.get("used"))
        rows.append({
            "connection_id": connection["id"],
            "connection_label": connection["label"],
            "node": node,
            "storage": str(item.get("storage") or item.get("name") or "Unknown"),
            "type": str(item.get("type") or "unknown"),
            "content": str(item.get("content") or ""),
            "active": bool(item.get("active", True)),
            "enabled": bool(item.get("enabled", True)),
            "shared": bool(item.get("shared", False)),
            "total": total,
            "used": used,
            "available": _integer(item.get("avail")),
            "used_percent": _percent(used, total),
        })
    return rows


def _guest_monitor_row(connection: dict[str, Any], item: dict[str, Any]) -> dict[str, Any] | None:
    row = _guest_row(connection, item)
    if row is None:
        return None
    row["memory_percent"] = _percent(row["memory"], row["max_memory"])
    row["disk_percent"] = _percent(row["disk"], row["max_disk"])
    row["net_in"] = _integer(item.get("netin"))
    row["net_out"] = _integer(item.get("netout"))
    return row


def collect_monitoring_snapshot(
    connections: list[dict[str, Any]],
    timeframe: str = "24h",
    api_request: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    if timeframe not in TIMEFRAMES:
        raise ValueError("Unsupported Proxmox monitoring timeframe.")
    request_api = api_request or _api_request
    nodes: list[dict[str, Any]] = []
    guests: list[dict[str, Any]] = []
    storages: list[dict[str, Any]] = []
    connection_rows = []

    for connection in connections:
        summary = _public_connection(connection)
        summary.update({"connected": False, "node_count": 0, "guest_count": 0, "error": None, "guest_error": None})
        try:
            raw_nodes = request_api(connection, "/api2/json/nodes")
            if not isinstance(raw_nodes, list):
                raise RuntimeError("Proxmox returned an invalid node list.")
            summary["connected"] = True
        except RuntimeError as exc:
            summary["error"] = str(exc)
            connection_rows.append(summary)
            continue

        summary["node_count"] = len(raw_nodes)
        try:
            raw_guests = request_api(connection, "/api2/json/cluster/resources?type=vm")
            if not isinstance(raw_guests, list):
                raise RuntimeError("Proxmox returned an invalid guest list.")
            for item in raw_guests:
                if isinstance(item, dict):
                    guest = _guest_monitor_row(connection, item)
                    if guest:
                        guests.append(guest)
            summary["guest_count"] = sum(1 for guest in guests if guest["connection_id"] == connection["id"])
        except RuntimeError as exc:
            summary["guest_error"] = str(exc)

        for item in raw_nodes:
            if not isinstance(item, dict):
                continue
            node_name = str(item.get("node") or item.get("name") or "").strip()
            if not node_name:
                continue
            encoded_node = urllib.parse.quote(node_name, safe="")
            status = str(item.get("status") or "unknown").lower()
            node = {
                "connection_id": connection["id"],
                "connection_label": connection["label"],
                "node": node_name,
                "status": status,
                "cpu_percent": _number(item.get("cpu")),
                "cpu_cores": _integer(item.get("maxcpu")),
                "memory_used": _integer(item.get("mem")),
                "memory_total": _integer(item.get("maxmem")),
                "memory_percent": _percent(item.get("mem"), item.get("maxmem")),
                "swap_used": 0,
                "swap_total": 0,
                "disk_used": _integer(item.get("disk")),
                "disk_total": _integer(item.get("maxdisk")),
                "disk_percent": _percent(item.get("disk"), item.get("maxdisk")),
                "uptime": _integer(item.get("uptime")),
                "load_average": [],
                "history": [],
                "status_error": None,
                "history_error": None,
                "storage_error": None,
                "storage_count": 0,
            }
            if node["cpu_percent"] is not None:
                node["cpu_percent"] = round(max(0.0, min(100.0, node["cpu_percent"] * 100)), 1)

            if status == "online":
                try:
                    detail = request_api(connection, f"/api2/json/nodes/{encoded_node}/status")
                    if not isinstance(detail, dict):
                        raise RuntimeError("Proxmox returned invalid node status.")
                    memory = detail.get("memory") if isinstance(detail.get("memory"), dict) else {}
                    swap = detail.get("swap") if isinstance(detail.get("swap"), dict) else {}
                    rootfs = detail.get("rootfs") if isinstance(detail.get("rootfs"), dict) else {}
                    cpu = _number(detail.get("cpu"))
                    if cpu is not None:
                        node["cpu_percent"] = round(max(0.0, min(100.0, cpu * 100)), 1)
                    if memory:
                        node["memory_used"] = _integer(memory.get("used", node["memory_used"]))
                        node["memory_total"] = _integer(memory.get("total", node["memory_total"]))
                        node["memory_percent"] = _percent(node["memory_used"], node["memory_total"])
                    node["swap_used"], node["swap_total"] = _integer(swap.get("used")), _integer(swap.get("total"))
                    if rootfs:
                        node["disk_used"] = _integer(rootfs.get("used", node["disk_used"]))
                        node["disk_total"] = _integer(rootfs.get("total", node["disk_total"]))
                        node["disk_percent"] = _percent(node["disk_used"], node["disk_total"])
                    node["uptime"] = _integer(detail.get("uptime", node["uptime"]))
                    load = detail.get("loadavg")
                    if isinstance(load, list):
                        node["load_average"] = [str(value) for value in load[:3]]
                except RuntimeError as exc:
                    node["status_error"] = str(exc)

                try:
                    raw_history = request_api(
                        connection,
                        f"/api2/json/nodes/{encoded_node}/rrddata?timeframe={TIMEFRAMES[timeframe]}&cf=AVERAGE",
                    )
                    node["history"] = _history_rows(raw_history)
                except RuntimeError as exc:
                    node["history_error"] = str(exc)

                try:
                    raw_storage = request_api(connection, f"/api2/json/nodes/{encoded_node}/storage")
                    node_storages = _storage_rows(connection, node_name, raw_storage)
                    node["storage_count"] = len(node_storages)
                    storages.extend(node_storages)
                except RuntimeError as exc:
                    node["storage_error"] = str(exc)
            nodes.append(node)
        connection_rows.append(summary)

    guests.sort(key=lambda row: (row["connection_label"].casefold(), row["node"], row["vmid"]))
    storages.sort(key=lambda row: (row["connection_label"].casefold(), row["node"], row["storage"]))
    online_nodes = [node for node in nodes if node["status"] == "online"]
    cpu_weight = sum((node["cpu_percent"] or 0) * max(1, node["cpu_cores"]) for node in online_nodes)
    cpu_cores = sum(max(1, node["cpu_cores"]) for node in online_nodes)
    memory_used = sum(node["memory_used"] for node in online_nodes)
    memory_total = sum(node["memory_total"] for node in online_nodes)
    return {
        "timeframe": timeframe,
        "connections": connection_rows,
        "summary": {
            "connection_count": len(connection_rows),
            "connected_count": sum(1 for connection in connection_rows if connection["connected"]),
            "node_count": len(nodes),
            "online_nodes": len(online_nodes),
            "guest_count": len(guests),
            "running_guests": sum(1 for guest in guests if guest["status"] == "running"),
            "cpu_percent": round(cpu_weight / cpu_cores, 1) if cpu_cores else None,
            "memory_used": memory_used,
            "memory_total": memory_total,
            "memory_percent": _percent(memory_used, memory_total),
            "storage_count": len(storages),
        },
        "nodes": nodes,
        "guests": guests,
        "storages": storages,
    }


def build_proxmox_monitoring_router(require_auth: Callable[[Request], None]) -> APIRouter:
    router = APIRouter(prefix="/api/proxmox")

    @router.get("/monitoring")
    async def proxmox_monitoring(request: Request, timeframe: str = "24h"):
        require_auth(request)
        if timeframe not in TIMEFRAMES:
            raise HTTPException(400, "Timeframe must be 1h, 24h, 7d, or 30d.")
        connections = await asyncio.to_thread(_read_connections)
        return await asyncio.to_thread(collect_monitoring_snapshot, connections, timeframe)

    return router
