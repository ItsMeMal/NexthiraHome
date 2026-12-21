from __future__ import annotations

import asyncio
import concurrent.futures
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import threading
from typing import Any, Callable

import psutil
from fastapi import APIRouter, HTTPException, Request

MAC_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
SCAN_LOCK = threading.Lock()


def local_networks() -> list[dict[str, str]]:
    found: dict[tuple[str, str], dict[str, str]] = {}
    for interface, addresses in psutil.net_if_addrs().items():
        for address in addresses:
            if address.family != socket.AF_INET or not address.address or not address.netmask:
                continue
            try:
                local = ipaddress.IPv4Interface(f"{address.address}/{address.netmask}")
            except ValueError:
                continue
            network = local.network
            if (
                not network.is_private
                or network.is_loopback
                or network.is_link_local
                or network.num_addresses > 256
                or local.ip in {network.network_address, network.broadcast_address}
            ):
                continue
            key = (interface, str(network))
            found[key] = {
                "interface": interface,
                "cidr": str(network),
                "address": str(local.ip),
                "broadcast": str(network.broadcast_address),
            }
    return sorted(found.values(), key=lambda row: (row["interface"], row["cidr"]))


def selected_network(cidr: Any) -> tuple[ipaddress.IPv4Network, dict[str, str]]:
    try:
        requested = ipaddress.ip_network(str(cidr or ""), strict=False)
    except ValueError as exc:
        raise HTTPException(400, "Select a valid local IPv4 subnet.") from exc
    if not isinstance(requested, ipaddress.IPv4Network) or requested.num_addresses > 256 or not requested.is_private:
        raise HTTPException(400, "LAN scans are limited to private IPv4 subnets with at most 256 addresses.")
    for row in local_networks():
        attached = ipaddress.ip_network(row["cidr"])
        if requested.subnet_of(attached):
            return requested, row
    raise HTTPException(400, "The selected subnet is not directly attached to this NexthiraHome host.")


def magic_packet(mac: Any) -> bytes:
    value = str(mac or "").strip()
    if not MAC_RE.fullmatch(value):
        raise ValueError("A valid MAC address is required.")
    address = bytes.fromhex(value.replace(":", ""))
    return b"\xff" * 6 + address * 16


def _ping(address: str) -> tuple[bool, float | None]:
    binary = shutil.which("ping")
    if not binary:
        return False, None
    try:
        result = subprocess.run(
            [binary, "-n", "-c", "1", "-W", "1", address],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, None
    output = result.stdout + "\n" + result.stderr
    match = re.search(r"time[=<]([\d.]+)\s*ms", output, re.IGNORECASE)
    return result.returncode == 0, float(match.group(1)) if match else None


def _neighbor_table() -> dict[str, dict[str, str]]:
    binary = shutil.which("ip")
    if not binary:
        return {}
    try:
        result = subprocess.run(
            [binary, "-j", "neigh", "show"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if result.returncode:
            return {}
        rows = json.loads(result.stdout or "[]")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}
    output: dict[str, dict[str, str]] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not row.get("dst"):
            continue
        output[str(row["dst"])] = {
            "mac": str(row.get("lladdr") or ""),
            "interface": str(row.get("dev") or ""),
            "state": " ".join(row.get("state") or []) if isinstance(row.get("state"), list) else str(row.get("state") or ""),
        }
    return output


def scan_network(cidr: Any) -> dict[str, Any]:
    if not shutil.which("ping"):
        raise HTTPException(503, "The ping command is required for LAN discovery.")
    if not shutil.which("ip"):
        raise HTTPException(503, "The iproute2 'ip' command is required for MAC address discovery.")
    network, attached = selected_network(cidr)
    if not SCAN_LOCK.acquire(blocking=False):
        raise HTTPException(409, "A LAN scan is already running.")
    try:
        local_ips = {row["address"] for row in local_networks() if row["cidr"] == attached["cidr"] and row["interface"] == attached["interface"]}
        targets = [str(address) for address in network.hosts() if str(address) not in local_ips]
        with concurrent.futures.ThreadPoolExecutor(max_workers=32) as pool:
            ping_rows = list(pool.map(_ping, targets))
        neighbors = _neighbor_table()
        devices = []
        for address, (reachable, latency) in zip(targets, ping_rows):
            neighbor = neighbors.get(address, {})
            mac = neighbor.get("mac") or None
            state = neighbor.get("state", "").upper()
            online = reachable or state in {"REACHABLE", "DELAY", "PROBE"}
            if not online and not mac:
                continue
            devices.append({
                "ip": address,
                "mac": mac,
                "interface": neighbor.get("interface") or attached["interface"],
                "online": online,
                "latency_ms": round(latency, 2) if latency is not None else None,
                "neighbor_state": state.lower() or None,
            })
        devices.sort(key=lambda row: int(ipaddress.ip_address(row["ip"])))
        return {
            "network": str(network),
            "interface": attached["interface"],
            "scanned": len(targets),
            "devices": devices,
        }
    finally:
        SCAN_LOCK.release()


def send_wake_on_lan(mac: Any, cidr: Any) -> dict[str, Any]:
    try:
        packet = magic_packet(mac)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    network, attached = selected_network(cidr)
    broadcast = str(network.broadcast_address)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sent = sock.sendto(packet, (broadcast, 9))
    except OSError as exc:
        raise HTTPException(502, f"Could not send Wake-on-LAN packet: {exc}") from exc
    return {"ok": True, "mac": str(mac).upper(), "broadcast": broadcast, "port": 9, "bytes_sent": sent, "interface": attached["interface"]}


def build_lan_router(
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> APIRouter:
    router = APIRouter(prefix="/api/network/lan")

    @router.get("/networks")
    async def lan_networks(request: Request):
        require_auth(request)
        return {"networks": local_networks()}

    @router.post("/scan")
    async def lan_scan(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return await asyncio.to_thread(scan_network, body.get("cidr"))

    @router.post("/wake-on-lan")
    async def wake_on_lan(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return send_wake_on_lan(body.get("mac"), body.get("cidr"))

    return router
