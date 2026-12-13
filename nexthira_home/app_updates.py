from __future__ import annotations

import asyncio
import json
import os
import shlex
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Request

REPOSITORY = "ItsMeMal/NexthiraHome"
BUILD_FILE = Path(os.environ.get("NEXTHIRA_BUILD_FILE", "/var/lib/nexthira-home/build.json"))
_cache: dict[str, Any] = {"checked_at": 0.0, "data": None}


def installed_build() -> dict[str, Any]:
    try:
        value = json.loads(BUILD_FILE.read_text(encoding="utf-8"))
        if isinstance(value, dict):
            return value
    except (OSError, json.JSONDecodeError):
        pass
    return {"commit": "unknown", "installed_at": None}

def update_command() -> str:
    source_dir = os.environ.get("NEXTHIRA_SOURCE_DIR")
    prefix = os.environ.get("PREFIX", "")
    if source_dir:
        pull = f"git -C {shlex.quote(source_dir)} pull --ff-only origin main"
        installer = str(Path(source_dir) / "install.sh")
        if "/com.termux/" in prefix:
            return f"{pull} && bash {shlex.quote(installer)}"
        return f"{pull} && sudo bash {shlex.quote(installer)}"
    return "git pull origin main && sudo bash install.sh"

def check_remote_update(force: bool = False) -> dict[str, Any]:
    now = time.time()
    if not force and _cache["data"] is not None and now - float(_cache["checked_at"]) < 300:
        return _cache["data"]
    installed = installed_build()
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPOSITORY}/commits/main",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "NexthiraHome-UpdateChecker"},
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            remote = json.loads(response.read(1_000_000).decode("utf-8"))
        latest = str(remote.get("sha") or "")
        commit = remote.get("commit") or {}
        committer = (commit.get("committer") or {}).get("date")
        result = {
            "repository": REPOSITORY,
            "installed_commit": installed.get("commit", "unknown"),
            "installed_at": installed.get("installed_at"),
            "latest_commit": latest,
            "latest_short": latest[:7],
            "latest_message": str(commit.get("message") or "").splitlines()[0][:180],
            "latest_date": committer,
            "commit_url": remote.get("html_url"),
            "update_available": bool(latest and installed.get("commit") not in {None, "", "unknown"} and not latest.startswith(str(installed.get("commit")))),
            "installed_build_known": installed.get("commit") not in {None, "", "unknown"},
            "checked_at": now,
            "error": None,
            "update_command": update_command(),
        }
    except (OSError, urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
        result = {
            "repository": REPOSITORY,
            "installed_commit": installed.get("commit", "unknown"),
            "installed_at": installed.get("installed_at"),
            "latest_commit": None,
            "latest_short": None,
            "latest_message": None,
            "latest_date": None,
            "commit_url": f"https://github.com/{REPOSITORY}/commits/main",
            "update_available": None,
            "installed_build_known": installed.get("commit") not in {None, "", "unknown"},
            "checked_at": now,
            "error": str(exc)[:300],
            "update_command": "git pull origin main && sudo bash install.sh",
        }
    _cache.update({"checked_at": now, "data": result})
    return result


def build_update_router(require_auth: Callable[[Request], None]) -> APIRouter:
    router = APIRouter(prefix="/api/system")

    @router.get("/app-update")
    async def app_update_status(request: Request, force: bool = False):
        require_auth(request)
        return await asyncio.to_thread(check_remote_update, force)

    return router
