from __future__ import annotations

import ipaddress
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request


def command(args: list[str], timeout: int = 10) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(504, f"Network diagnostic timed out: {args[0]}") from exc
    except FileNotFoundError as exc:
        raise HTTPException(503, f"Required command not found: {args[0]}") from exc


def validate_host(value: Any) -> str:
    host = str(value or "").strip()
    if not host or len(host) > 253 or any(ch.isspace() for ch in host) or host.startswith("-"):
        raise HTTPException(400, "Enter a valid IP address or hostname.")
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    labels = host.rstrip(".").split(".")
    if not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label) for label in labels):
        raise HTTPException(400, "Enter a valid IP address or hostname.")
    return host


def network_route() -> dict[str, Any]:
    routes = []
    ip_binary = shutil.which("ip")
    if ip_binary:
        route = command([ip_binary, "-j", "route", "show", "default"])
        try:
            routes = __import__("json").loads(route.stdout) if route.returncode == 0 else []
        except ValueError:
            routes = []
    resolvers = []
    candidates = [Path(os.environ["NEXTHIRA_RESOLV_CONF"])] if os.environ.get("NEXTHIRA_RESOLV_CONF") else []
    prefix = os.environ.get("PREFIX")
    if prefix:
        candidates.append(Path(prefix) / "etc" / "resolv.conf")
    candidates.append(Path("/etc/resolv.conf"))
    for candidate in candidates:
        try:
            for line in candidate.read_text(encoding="utf-8", errors="replace").splitlines():
                match = re.match(r"\s*nameserver\s+(\S+)", line)
                if match and match.group(1) not in resolvers:
                    resolvers.append(match.group(1))
            if resolvers:
                break
        except OSError:
            continue
    return {"default_routes": routes, "dns_servers": resolvers}

def ping_host(host: str) -> dict[str, Any]:
    host = validate_host(host)
    if not shutil.which("ping"):
        raise HTTPException(503, "ping is not installed.")
    result = command(["ping", "-n", "-c", "3", "-W", "2", "--", host], timeout=9)
    output = (result.stdout + "\n" + result.stderr).strip()[-4000:]
    latency = re.search(r"(?:rtt|round-trip).*?=\s*([\d.]+)/([\d.]+)/([\d.]+)", output)
    loss = re.search(r"([\d.]+)%\s*packet loss", output, re.IGNORECASE)
    return {"host": host, "reachable": result.returncode == 0, "packet_loss_percent": float(loss.group(1)) if loss else None, "latency_ms": {"min": float(latency.group(1)), "avg": float(latency.group(2)), "max": float(latency.group(3))} if latency else None, "output": output}


def dns_lookup(host: str) -> dict[str, Any]:
    host = validate_host(host)
    getent = shutil.which("getent")
    if not getent:
        raise HTTPException(503, "getent is not available in this OS environment.")
    result = command([getent, "ahosts", host], timeout=8)
    rows = []
    for line in result.stdout.splitlines():
        parts = line.split()
        if parts and parts[0] not in rows:
            rows.append(parts[0])
    return {"host": host, "resolved": result.returncode == 0 and bool(rows), "addresses": rows[:20], "error": result.stderr.strip() if result.returncode else None}


def build_network_router(require_auth: Callable[[Request], None], require_post_origin: Callable[[Request], None], json_body: Callable[[Any], dict[str, Any]]) -> APIRouter:
    router = APIRouter(prefix="/api/network/diagnostics")

    @router.get("")
    async def diagnostics_overview(request: Request):
        require_auth(request)
        return network_route()

    @router.post("/ping")
    async def diagnostics_ping(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return ping_host(body.get("host"))

    @router.post("/dns")
    async def diagnostics_dns(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return dns_lookup(body.get("host"))

    return router
