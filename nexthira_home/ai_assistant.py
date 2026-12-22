from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

CONFIG_PATH = Path(os.environ.get("NEXTHIRA_AI_CONFIG_FILE", "/etc/nexthira-home/ai.json"))
MAX_MESSAGES = 24
MAX_MESSAGE_CHARS = 12_000
MAX_TOTAL_CHARS = 24_000
SYSTEM_PROMPT = (
    "You are the NexthiraHome homelab assistant. Help with Linux, self-hosting, Docker, "
    "storage, networking, and Proxmox. Answer in Indonesian unless the user writes in another "
    "language. Explain risks before suggesting destructive operations. You cannot inspect this "
    "server or run commands; never claim that you have executed an action. Ask the user to verify "
    "commands before running them. Do not request passwords, API tokens, or private keys."
)


def validate_base_url(value: Any) -> str:
    if not isinstance(value, str) or len(value.strip()) > 500:
        raise HTTPException(400, "Base URL is required and must be shorter than 500 characters.")
    raw = value.strip().rstrip("/")
    try:
        parsed = urllib.parse.urlsplit(raw)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError:
        raise HTTPException(400, "AI base URL is invalid.")
    if parsed.scheme not in {"https", "http"} or not hostname or parsed.username or parsed.password:
        raise HTTPException(400, "AI base URL must be an HTTPS URL or a private HTTP endpoint.")
    if parsed.query or parsed.fragment:
        raise HTTPException(400, "AI base URL must not contain a query string or fragment.")
    if parsed.scheme == "http":
        local_http = hostname.lower() == "localhost"
        try:
            address = ipaddress.ip_address(hostname)
            local_http = local_http or address.is_loopback or address.is_private or address.is_link_local
        except ValueError:
            pass
        if not local_http:
            raise HTTPException(400, "Plain HTTP is allowed only for localhost or a private IP address.")
    return raw


def validate_model(value: Any) -> str:
    model = str(value or "").strip()
    if not model or len(model) > 128 or not re.fullmatch(r"[A-Za-z0-9._:/+ -]+", model):
        raise HTTPException(400, "Model name is required and may contain only letters, numbers, spaces, and . _ : / + -.")
    return model


def load_config() -> dict[str, str]:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
    except (OSError, ValueError):
        return {}
    return {
        "base_url": str(data.get("base_url") or ""),
        "model": str(data.get("model") or ""),
        "api_key": str(data.get("api_key") or ""),
    }


def public_config() -> dict[str, Any]:
    data = load_config()
    return {
        "configured": bool(data.get("base_url") and data.get("model")),
        "base_url": data.get("base_url", ""),
        "model": data.get("model", ""),
        "api_key_configured": bool(data.get("api_key")),
    }


def save_config(body: dict[str, Any]) -> dict[str, Any]:
    base_url = validate_base_url(body.get("base_url"))
    model = validate_model(body.get("model"))
    previous = load_config()
    key = body.get("api_key")
    if key is None or key == "":
        api_key = "" if body.get("clear_api_key") else previous.get("api_key", "")
    elif not isinstance(key, str) or len(key) > 2000 or "\n" in key or "\r" in key:
        raise HTTPException(400, "API key is invalid.")
    else:
        api_key = key.strip()
    payload = {"base_url": base_url, "model": model, "api_key": api_key}
    parent = CONFIG_PATH.parent
    try:
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(parent, 0o700)
        descriptor, temporary = tempfile.mkstemp(prefix=".ai-config-", dir=str(parent))
        try:
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, CONFIG_PATH)
            os.chmod(CONFIG_PATH, 0o600)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    except OSError as exc:
        raise HTTPException(500, f"Could not save AI configuration: {exc}")
    return public_config()


def validate_messages(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list) or not raw or len(raw) > MAX_MESSAGES:
        raise HTTPException(400, f"Send between 1 and {MAX_MESSAGES} chat messages.")
    messages: list[dict[str, str]] = []
    total = 0
    for item in raw:
        if not isinstance(item, dict) or item.get("role") not in {"user", "assistant"}:
            raise HTTPException(400, "Only user and assistant chat messages are accepted.")
        content = item.get("content")
        if not isinstance(content, str) or not content.strip() or len(content) > MAX_MESSAGE_CHARS:
            raise HTTPException(400, "Each chat message must contain 1–12,000 characters.")
        total += len(content)
        if total > MAX_TOTAL_CHARS:
            raise HTTPException(413, "Chat context is too large. Start a new conversation.")
        messages.append({"role": item["role"], "content": content.strip()})
    if messages[-1]["role"] != "user":
        raise HTTPException(400, "The latest chat message must be from the user.")
    return messages


def complete_chat(config: dict[str, str], messages: list[dict[str, str]]) -> str:
    url = config["base_url"].rstrip("/") + "/chat/completions"
    payload = {"model": config["model"], "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages], "stream": False}
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if config.get("api_key"):
        headers["Authorization"] = "Bearer " + config["api_key"]
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = response.read(2_000_001)
    except urllib.error.HTTPError as exc:
        detail = exc.read(1200).decode("utf-8", "replace")
        raise HTTPException(502, f"AI provider returned HTTP {exc.code}: {detail[:800]}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HTTPException(502, f"Could not reach the configured AI provider: {str(exc)[:300]}")
    if len(raw) > 2_000_000:
        raise HTTPException(502, "AI response was larger than the 2 MB limit.")
    try:
        data = json.loads(raw.decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
    except (UnicodeDecodeError, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(502, "AI provider returned an invalid OpenAI-compatible chat response.")
    if isinstance(content, list):
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    if not isinstance(content, str) or not content.strip():
        raise HTTPException(502, "AI provider returned an empty response.")
    return content.strip()


def build_ai_router(
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> APIRouter:
    router = APIRouter(prefix="/api/ai")

    @router.get("/config")
    async def ai_config(request: Request):
        require_auth(request)
        return public_config()

    @router.post("/config")
    async def ai_save_config(request: Request):
        require_auth(request)
        require_post_origin(request)
        return save_config(json_body(await request.json()))

    @router.post("/chat")
    async def ai_chat(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        messages = validate_messages(body.get("messages"))
        config = load_config()
        if not config.get("base_url") or not config.get("model"):
            raise HTTPException(409, "Configure an AI provider and model first.")
        answer = await asyncio.to_thread(complete_chat, config, messages)
        return {"message": answer, "model": config["model"]}

    return router
