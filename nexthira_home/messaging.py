from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, FastAPI, HTTPException, Request

CONFIG_DIR = Path(os.environ.get("NEXTHIRA_CONFIG_DIR", "/etc/nexthira-home"))
CONFIG_PATH = Path(os.environ.get("NEXTHIRA_MESSAGING_CONFIG_FILE", str(CONFIG_DIR / "messaging.json")))
DATA_DIR = Path(os.environ.get("NEXTHIRA_DATA_DIR", "/var/lib/nexthira-home"))
BRIDGE_DIR = Path(__file__).resolve().parent / "whatsapp"
BRIDGE_SCRIPT = BRIDGE_DIR / "bridge.mjs"
WHATSAPP_AUTH_DIR = DATA_DIR / "messaging" / "whatsapp-auth"
MAX_HISTORY_MESSAGES = 24
MAX_HISTORY_CHARS = 12_000
MAX_PENDING_PAIRINGS = 50
MAX_ALLOWED_CHATS = 100
PAIRING_TTL = 60 * 60
SESSION_LIMIT = 50
MAX_MESSAGING_ATTACHMENT_BYTES = 8 * 1024 * 1024
MAX_MESSAGING_EVENT_LINE_BYTES = 12 * 1024 * 1024
GATEWAY_ATTACHMENT_TTL = 30 * 60

_TELEGRAM_RUNTIME: dict[str, Any] = {
    "connected": False,
    "bot_username": "",
    "last_error": "",
    "last_update_at": "",
}
_WHATSAPP_RUNTIME: dict[str, Any] = {
    "status": "stopped",
    "connected": False,
    "qr": "",
    "last_error": "",
    "node_version": "",
    "process": None,
}
_BACKGROUND_TASKS: list[asyncio.Task[Any]] = []
_CHAT_SEMAPHORE = asyncio.Semaphore(2)

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_config() -> dict[str, Any]:
    try:
        value = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_config(value: dict[str, Any]) -> None:
    parent = CONFIG_PATH.parent
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(parent, 0o700)
    except OSError:
        pass
    descriptor, temporary = tempfile.mkstemp(prefix=".messaging-", dir=str(parent))
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, CONFIG_PATH)
        os.chmod(CONFIG_PATH, 0o600)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _allowed_chats(data: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    raw = (data or _read_config()).get("allowed_chats")
    if not isinstance(raw, list):
        return []
    clean = []
    for item in raw[:MAX_ALLOWED_CHATS]:
        if not isinstance(item, dict) or item.get("platform") not in {"telegram", "whatsapp"}:
            continue
        chat_id = str(item.get("chat_id") or "")[:160]
        if not chat_id:
            continue
        clean.append({
            "platform": item["platform"],
            "chat_id": chat_id,
            "user_id": str(item.get("user_id") or "")[:160],
            "name": str(item.get("name") or chat_id)[:100],
            "approved_at": str(item.get("approved_at") or ""),
        })
    return clean


def _pending_pairings(data: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    raw = (data or _read_config()).get("pending_pairings")
    if not isinstance(raw, list):
        return []
    now = time.time()
    clean = []
    changed = False
    for item in raw[:MAX_PENDING_PAIRINGS]:
        if not isinstance(item, dict):
            changed = True
            continue
        try:
            created = float(item.get("created_at_epoch") or 0)
        except (TypeError, ValueError):
            created = 0
        if not created or now - created > PAIRING_TTL:
            changed = True
            continue
        if item.get("platform") not in {"telegram", "whatsapp"} or not item.get("chat_id"):
            changed = True
            continue
        clean.append(item)
    if changed and data is None:
        stored = _read_config()
        stored["pending_pairings"] = clean
        _write_config(stored)
    return clean


def _public_pairing(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(item.get("id") or ""),
        "platform": str(item.get("platform") or ""),
        "chat_id": str(item.get("chat_id") or ""),
        "user_id": str(item.get("user_id") or ""),
        "name": str(item.get("name") or "Unknown"),
        "code": str(item.get("code") or ""),
        "created_at": str(item.get("created_at") or ""),
    }


def _record_pairing(platform: str, chat_id: str, user_id: str, name: str) -> tuple[dict[str, Any], bool]:
    data = _read_config()
    pending = _pending_pairings(data)
    existing = next((item for item in pending if item.get("platform") == platform and item.get("chat_id") == chat_id), None)
    if existing:
        return _public_pairing(existing), False
    if len(pending) >= MAX_PENDING_PAIRINGS:
        pending.pop(0)
    item = {
        "id": secrets.token_urlsafe(12),
        "platform": platform,
        "chat_id": str(chat_id)[:160],
        "user_id": str(user_id)[:160],
        "name": str(name or chat_id)[:100],
        "code": secrets.token_hex(3).upper(),
        "created_at": _utc_now(),
        "created_at_epoch": time.time(),
    }
    pending.append(item)
    data["pending_pairings"] = pending
    _write_config(data)
    return _public_pairing(item), True


def _is_allowed(platform: str, chat_id: str, user_id: str) -> bool:
    for item in _allowed_chats():
        if item["platform"] != platform or item["chat_id"] != str(chat_id):
            continue
        if item["user_id"] and user_id and item["user_id"] != str(user_id):
            return False
        return True
    return False


def _approve_pairing(pairing_id: str) -> dict[str, Any]:
    data = _read_config()
    pending = _pending_pairings(data)
    item = next((entry for entry in pending if secrets.compare_digest(str(entry.get("id") or ""), pairing_id)), None)
    if not item:
        raise HTTPException(404, "Pairing request expired or not found.")
    allowed = _allowed_chats(data)
    existing = next((entry for entry in allowed if entry["platform"] == item["platform"] and entry["chat_id"] == item["chat_id"]), None)
    approved = {
        "platform": item["platform"],
        "chat_id": str(item["chat_id"]),
        "user_id": str(item.get("user_id") or ""),
        "name": str(item.get("name") or item["chat_id"]),
        "approved_at": _utc_now(),
    }
    if existing:
        allowed = [approved if entry["platform"] == item["platform"] and entry["chat_id"] == item["chat_id"] else entry for entry in allowed]
    else:
        if len(allowed) >= MAX_ALLOWED_CHATS:
            raise HTTPException(409, "The maximum number of paired chats has been reached.")
        allowed.append(approved)
    data["allowed_chats"] = allowed
    data["pending_pairings"] = [entry for entry in pending if entry.get("id") != pairing_id]
    _write_config(data)
    return approved


def _reject_pairing(pairing_id: str) -> None:
    data = _read_config()
    pending = _pending_pairings(data)
    if not any(entry.get("id") == pairing_id for entry in pending):
        raise HTTPException(404, "Pairing request expired or not found.")
    data["pending_pairings"] = [entry for entry in pending if entry.get("id") != pairing_id]
    _write_config(data)


def _remove_connection(platform: str, chat_id: str) -> None:
    if platform not in {"telegram", "whatsapp"}:
        raise HTTPException(404, "Messaging platform not found.")
    data = _read_config()
    allowed = _allowed_chats(data)
    if not any(item["platform"] == platform and item["chat_id"] == chat_id for item in allowed):
        raise HTTPException(404, "Paired chat not found.")
    data["allowed_chats"] = [item for item in allowed if not (item["platform"] == platform and item["chat_id"] == chat_id)]
    sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}
    sessions.pop(platform + ":" + chat_id, None)
    data["sessions"] = sessions
    _write_config(data)


def _telegram_api(token: str, method: str, payload: dict[str, Any] | None = None, timeout: int = 35) -> Any:
    url = "https://api.telegram.org/bot" + urllib.parse.quote(token, safe=":") + "/" + method
    body = json.dumps(payload or {}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(1_000_001)
    except urllib.error.HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", "replace")
        raise RuntimeError("Telegram API returned HTTP " + str(exc.code) + ": " + detail[:240])
    except (urllib.error.URLError, TimeoutError, OSError):
        # Do not expose the Bot API URL: it contains the bot token.
        raise RuntimeError("Could not connect to Telegram API (network or TLS error).")
    if len(raw) > 1_000_000:
        raise RuntimeError("Telegram API response exceeded the size limit.")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RuntimeError("Telegram API returned invalid JSON.")
    if not isinstance(result, dict) or result.get("ok") is not True:
        detail = str(result.get("description") or "unknown Telegram API error") if isinstance(result, dict) else "invalid response"
        raise RuntimeError(detail[:260])
    return result.get("result")


def _safe_attachment_name(value: Any, fallback: str) -> str:
    name = str(value or fallback).replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")
    if not name or name.startswith("."):
        name = fallback
    return name[:180]


def _prepare_gateway_attachment(name: str, raw: bytes) -> dict[str, Any]:
    if not isinstance(raw, bytes) or not raw:
        raise RuntimeError("The attachment is empty.")
    if len(raw) > MAX_MESSAGING_ATTACHMENT_BYTES:
        raise RuntimeError("Attachments are limited to 8 MB each.")
    from .ai_assistant import prepare_agent_attachment

    try:
        return prepare_agent_attachment(
            _safe_attachment_name(name, "attachment.txt"),
            base64.b64encode(raw).decode("ascii"),
        )
    except HTTPException as exc:
        raise RuntimeError(str(exc.detail)[:240]) from exc


def _telegram_media_info(message: dict[str, Any]) -> dict[str, Any] | None:
    document = message.get("document")
    if isinstance(document, dict) and document.get("file_id"):
        return {
            "file_id": str(document["file_id"]),
            "name": _safe_attachment_name(document.get("file_name"), "attachment.txt"),
            "size": int(document.get("file_size") or 0),
        }
    photos = message.get("photo")
    if isinstance(photos, list) and photos:
        candidates = [item for item in photos if isinstance(item, dict) and item.get("file_id")]
        if candidates:
            photo = max(candidates, key=lambda item: int(item.get("file_size") or 0))
            return {
                "file_id": str(photo["file_id"]),
                "name": "telegram-photo.jpg",
                "size": int(photo.get("file_size") or 0),
            }
    return None


def _download_telegram_file(token: str, file_id: str) -> bytes:
    info = _telegram_api(token, "getFile", {"file_id": file_id}, 20)
    file_path = str(info.get("file_path") or "") if isinstance(info, dict) else ""
    if (
        not file_path or file_path.startswith("/")
        or any(part in {".", ".."} for part in file_path.split("/"))
        or len(file_path) > 400
    ):
        raise RuntimeError("Telegram did not return a valid attachment path.")
    file_size = int(info.get("file_size") or 0)
    if file_size > MAX_MESSAGING_ATTACHMENT_BYTES:
        raise RuntimeError("Attachments are limited to 8 MB each.")
    url = (
        "https://api.telegram.org/file/bot"
        + urllib.parse.quote(token, safe=":")
        + "/"
        + urllib.parse.quote(file_path, safe="/")
    )
    request = urllib.request.Request(url, headers={"Accept": "application/octet-stream"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(MAX_MESSAGING_ATTACHMENT_BYTES + 1)
    except Exception as exc:
        raise RuntimeError("Could not download the Telegram attachment.") from exc
    if not raw or len(raw) > MAX_MESSAGING_ATTACHMENT_BYTES:
        raise RuntimeError("The Telegram attachment is empty or exceeds 8 MB.")
    return raw


def _split_message(message: str, limit: int = 3800) -> list[str]:
    text = str(message or "").strip()
    if not text:
        return ["The AI returned an empty response."]
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts


async def _send_telegram(chat_id: str, message: str) -> None:
    data = _read_config()
    token = str(data.get("telegram_token") or "")
    if not token:
        raise RuntimeError("Telegram bot token is not configured.")
    for part in _split_message(message, 3900):
        await asyncio.to_thread(_telegram_api, token, "sendMessage", {"chat_id": chat_id, "text": part}, 25)


async def _send_whatsapp(chat_id: str, message: str) -> None:
    process = _WHATSAPP_RUNTIME.get("process")
    if process is None or process.returncode is not None or process.stdin is None:
        raise RuntimeError("WhatsApp bridge is not connected.")
    for part in _split_message(message, 3500):
        payload = json.dumps({"op": "send", "jid": chat_id, "text": part}, ensure_ascii=False) + "\n"
        process.stdin.write(payload.encode("utf-8"))
        await process.stdin.drain()


async def _send_channel(platform: str, chat_id: str, message: str) -> None:
    if platform == "telegram":
        await _send_telegram(chat_id, message)
    elif platform == "whatsapp":
        await _send_whatsapp(chat_id, message)
    else:
        raise RuntimeError("Unsupported messaging platform.")


async def _agent_reply(
    platform: str,
    chat_id: str,
    prompt: str,
    attachments: list[dict[str, Any]] | None = None,
) -> str:
    from .ai_assistant import complete_agent_chat, validate_messages

    key = platform + ":" + str(chat_id)
    async with _CHAT_SEMAPHORE:
        data = _read_config()
        sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}
        history = sessions.get(key) if isinstance(sessions.get(key), list) else []
        now = time.time()
        clean_history: list[dict[str, Any]] = []
        for item in history[-MAX_HISTORY_MESSAGES:]:
            if not isinstance(item, dict) or item.get("role") not in {"user", "assistant"} or not item.get("content"):
                continue
            row: dict[str, Any] = {
                "role": item["role"],
                "content": str(item.get("content") or "")[:MAX_HISTORY_CHARS],
            }
            old_attachments = item.get("attachments")
            try:
                expires_at = float(item.get("attachments_expires_at") or 0)
            except (TypeError, ValueError):
                expires_at = 0
            if (
                item["role"] == "user"
                and isinstance(old_attachments, list)
                and old_attachments
                and expires_at > now
            ):
                row["attachments"] = old_attachments[:5]
                row["attachments_expires_at"] = expires_at
            clean_history.append(row)

        user_message: dict[str, Any] = {
            "role": "user",
            "content": str(prompt or "Please analyze the attached file(s).")[:MAX_HISTORY_CHARS],
        }
        if attachments:
            if len(attachments) > 5:
                raise HTTPException(400, "Attach no more than 5 files to one message.")
            user_message["attachments"] = attachments
            user_message["attachments_expires_at"] = now + GATEWAY_ATTACHMENT_TTL
        clean_history.append(user_message)
        clean_history = clean_history[-MAX_HISTORY_MESSAGES:]
        while len(clean_history) > 1 and (
            len(clean_history) > 24
            or sum(len(str(item.get("content") or "")) for item in clean_history) > 24_000
        ):
            clean_history.pop(0)
        try:
            validated = validate_messages(clean_history)
            result = await asyncio.to_thread(complete_agent_chat, validated)
            answer = str(result.get("message") or "").strip()
            pending = result.get("pending_deployments") or []
            if pending:
                details = []
                for item in pending[:3]:
                    details.append(str(item.get("name") or item.get("app_id") or "application") + " (proposal " + str(item.get("id") or "") + ")")
                answer += "\n\nInstallation proposal prepared: " + ", ".join(details) + ". Nothing has been installed. Sign in to NexthiraHome → AI Assistant to review and approve it."
            if not answer:
                answer = "The AI provider returned an empty response."
        except HTTPException as exc:
            answer = "NexthiraHome AI error: " + str(exc.detail)[:500]
        except Exception as exc:
            answer = "NexthiraHome AI is temporarily unavailable: " + str(exc)[:300]

        stored_history = []
        for item in clean_history:
            row = {"role": item["role"], "content": str(item.get("content") or "")[:MAX_HISTORY_CHARS]}
            if item.get("attachments"):
                row["attachments"] = item["attachments"]
                row["attachments_expires_at"] = item.get("attachments_expires_at", 0)
            stored_history.append(row)
        stored_history.append({"role": "assistant", "content": answer})
        data = _read_config()
        sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}
        sessions[key] = stored_history[-MAX_HISTORY_MESSAGES:]
        while len(sessions) > SESSION_LIMIT:
            sessions.pop(next(iter(sessions)))
        data["sessions"] = sessions
        _write_config(data)
        return answer


async def _handle_incoming(
    platform: str,
    chat_id: str,
    user_id: str,
    name: str,
    text: str,
    attachments: list[dict[str, Any]] | None = None,
    attachment_error: str = "",
) -> None:
    message = str(text or "").strip()
    if not message and not attachments and not attachment_error:
        return
    if not message:
        message = "Please analyze the attached file(s)."
    if not _is_allowed(platform, chat_id, user_id):
        pairing, created = _record_pairing(platform, chat_id, user_id, name)
        if created or message.startswith("/start"):
            reply = (
                "NexthiraHome AI Agent is not paired with this chat yet.\n"
                "Open NexthiraHome → AI Assistant → Messaging Gateway, "
                "then approve this pairing request.\n"
                "Verification code: " + pairing["code"] + "\n"
                "No messages are processed before approval."
            )
            try:
                await _send_channel(platform, chat_id, reply)
            except Exception:
                pass
        return

    command = message.split(maxsplit=1)[0].split("@", 1)[0].lower() if message.startswith("/") else ""
    if command in {"/start", "/help"}:
        await _send_channel(
            platform, chat_id,
            "🤖 NexthiraHome AI Agent is ready.\n"
            "Send a question or describe a task. Use /reset to clear this chat's conversation history."
        )
        return
    if command == "/reset":
        data = _read_config()
        sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}
        sessions.pop(platform + ":" + chat_id, None)
        data["sessions"] = sessions
        _write_config(data)
        await _send_channel(platform, chat_id, "Conversation history cleared for this chat.")
        return
    if command.startswith("/"):
        await _send_channel(platform, chat_id, "Unknown AI Agent command. Send a message to start a task, or use /reset.")
        return
    if attachment_error:
        await _send_channel(platform, chat_id, "I could not process that attachment: " + str(attachment_error)[:240])
        return
    answer = await _agent_reply(platform, chat_id, message, attachments)
    await _send_channel(platform, chat_id, answer)


async def _handle_telegram_update(update: dict[str, Any]) -> None:
    message = update.get("message")
    if not isinstance(message, dict):
        return
    chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    chat_id = str(chat.get("id") or "")
    user_id = str(sender.get("id") or "")
    if not chat_id or not user_id:
        return
    if chat.get("type") != "private":
        return
    text = message.get("text") or message.get("caption") or ""
    if not isinstance(text, str):
        text = ""
    media = _telegram_media_info(message)
    if not text.strip() and not media:
        return
    name = " ".join(part for part in [sender.get("first_name"), sender.get("last_name")] if isinstance(part, str)).strip()
    display_name = name or str(sender.get("username") or chat_id)
    if not _is_allowed("telegram", chat_id, user_id):
        await _handle_incoming("telegram", chat_id, user_id, display_name, text or "Please analyze the attached file.")
        return
    attachments: list[dict[str, Any]] = []
    attachment_error = ""
    if media:
        try:
            if media["size"] > MAX_MESSAGING_ATTACHMENT_BYTES:
                raise RuntimeError("Attachments are limited to 8 MB each.")
            raw = await asyncio.to_thread(_download_telegram_file, str(_read_config().get("telegram_token") or ""), media["file_id"])
            attachment = await asyncio.to_thread(_prepare_gateway_attachment, media["name"], raw)
            attachments.append(attachment)
        except Exception as exc:
            attachment_error = str(exc)[:240]
    await _handle_incoming(
        "telegram", chat_id, user_id, display_name,
        text or "Please analyze the attached file.",
        attachments, attachment_error,
    )


async def _telegram_poll_loop() -> None:
    last_token = ""
    while True:
        data = _read_config()
        token = str(data.get("telegram_token") or "")
        enabled = bool(data.get("telegram_enabled")) and bool(token)
        if not enabled:
            _TELEGRAM_RUNTIME["connected"] = False
            _TELEGRAM_RUNTIME["last_error"] = ""
            await asyncio.sleep(2)
            continue
        if token != last_token:
            last_token = token
            _TELEGRAM_RUNTIME["last_error"] = ""
        try:
            offset = int(data.get("telegram_offset") or 0)
            updates = await asyncio.to_thread(
                _telegram_api,
                token,
                "getUpdates",
                {"offset": offset, "timeout": 25, "limit": 50, "allowed_updates": ["message"]},
                35,
            )
            if not isinstance(updates, list):
                raise RuntimeError("Telegram returned an invalid update list.")
            _TELEGRAM_RUNTIME["connected"] = True
            _TELEGRAM_RUNTIME["last_error"] = ""
            for update in updates:
                if not isinstance(update, dict):
                    continue
                update_id = update.get("update_id")
                if isinstance(update_id, int):
                    current = _read_config()
                    if current.get("telegram_token") == token:
                        current["telegram_offset"] = max(int(current.get("telegram_offset") or 0), update_id + 1)
                        _write_config(current)
                await _handle_telegram_update(update)
                _TELEGRAM_RUNTIME["last_update_at"] = _utc_now()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _TELEGRAM_RUNTIME["connected"] = False
            _TELEGRAM_RUNTIME["last_error"] = str(exc)[:300]
            await asyncio.sleep(5)


def _node_info() -> tuple[str, str]:
    node = shutil.which("node")
    npm = shutil.which("npm")
    if not node:
        return "", ""
    try:
        version = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=4, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        version = ""
    return version, npm or ""


def _node_major(version: str) -> int:
    match = re.search(r"v?(\d+)", version or "")
    return int(match.group(1)) if match else 0


def _bridge_installed() -> bool:
    return (BRIDGE_DIR / "node_modules" / "@whiskeysockets" / "baileys").is_dir() and (BRIDGE_DIR / "node_modules" / "qrcode").is_dir()


async def _bridge_write(payload: dict[str, Any]) -> None:
    process = _WHATSAPP_RUNTIME.get("process")
    if process is None or process.returncode is not None or process.stdin is None:
        return
    process.stdin.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
    await process.stdin.drain()


async def _read_whatsapp_events(process: asyncio.subprocess.Process) -> None:
    if process.stdout is None:
        return
    while True:
        line = await process.stdout.readline()
        if not line:
            return
        if len(line) > MAX_MESSAGING_EVENT_LINE_BYTES:
            continue
        try:
            event = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("event")
        if kind == "qr":
            _WHATSAPP_RUNTIME["qr"] = str(event.get("data") or "")
            _WHATSAPP_RUNTIME["status"] = "waiting_qr"
            _WHATSAPP_RUNTIME["connected"] = False
        elif kind == "status":
            status = str(event.get("status") or "connecting")
            _WHATSAPP_RUNTIME["status"] = status
            _WHATSAPP_RUNTIME["connected"] = status == "connected"
            if status == "connected":
                _WHATSAPP_RUNTIME["qr"] = ""
                _WHATSAPP_RUNTIME["last_error"] = ""
        elif kind == "error":
            _WHATSAPP_RUNTIME["last_error"] = str(event.get("message") or "WhatsApp bridge error")[:300]
        elif kind == "message":
            chat_id = str(event.get("chat_id") or "")
            text = str(event.get("text") or "")
            raw_attachment = event.get("attachment")
            attachment_error = str(event.get("attachment_error") or "")[:240]
            if not chat_id or (not text and not isinstance(raw_attachment, dict) and not attachment_error):
                continue
            name = str(event.get("name") or chat_id)
            if not _is_allowed("whatsapp", chat_id, chat_id):
                await _handle_incoming("whatsapp", chat_id, chat_id, name, text or "Please analyze the attached file.")
                continue
            attachments: list[dict[str, Any]] = []
            if isinstance(raw_attachment, dict):
                try:
                    encoded = str(raw_attachment.get("data") or "")
                    media_name = _safe_attachment_name(raw_attachment.get("name"), "attachment.txt")
                    if not encoded or len(encoded) > ((MAX_MESSAGING_ATTACHMENT_BYTES + 2) // 3) * 4 + 16:
                        raise RuntimeError("The WhatsApp attachment is empty or exceeds 8 MB.")
                    from .ai_assistant import prepare_agent_attachment
                    descriptor = await asyncio.to_thread(prepare_agent_attachment, media_name, encoded)
                    attachments.append(descriptor)
                except Exception as exc:
                    attachment_error = str(getattr(exc, "detail", exc))[:240]
            await _handle_incoming(
                "whatsapp", chat_id, chat_id, name,
                text or "Please analyze the attached file.",
                attachments, attachment_error,
            )


async def _whatsapp_supervisor() -> None:
    while True:
        data = _read_config()
        if not data.get("whatsapp_enabled"):
            _WHATSAPP_RUNTIME["status"] = "stopped"
            _WHATSAPP_RUNTIME["connected"] = False
            _WHATSAPP_RUNTIME["qr"] = ""
            await asyncio.sleep(2)
            continue
        version, _npm = _node_info()
        _WHATSAPP_RUNTIME["node_version"] = version
        if not version or _node_major(version) < 20:
            _WHATSAPP_RUNTIME["status"] = "node_required"
            _WHATSAPP_RUNTIME["last_error"] = "WhatsApp requires Node.js 20 or later."
            await asyncio.sleep(10)
            continue
        if not _bridge_installed():
            _WHATSAPP_RUNTIME["status"] = "dependencies_required"
            _WHATSAPP_RUNTIME["last_error"] = "Install the WhatsApp bridge dependencies first."
            await asyncio.sleep(10)
            continue
        WHATSAPP_AUTH_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(WHATSAPP_AUTH_DIR.parent, 0o700)
            os.chmod(WHATSAPP_AUTH_DIR, 0o700)
        except OSError:
            pass
        _WHATSAPP_RUNTIME["status"] = "starting"
        _WHATSAPP_RUNTIME["last_error"] = ""
        try:
            process = await asyncio.create_subprocess_exec(
                shutil.which("node") or "node",
                str(BRIDGE_SCRIPT),
                str(WHATSAPP_AUTH_DIR),
                cwd=str(BRIDGE_DIR),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=MAX_MESSAGING_EVENT_LINE_BYTES,
            )
            _WHATSAPP_RUNTIME["process"] = process
            await _read_whatsapp_events(process)
            await process.wait()
        except asyncio.CancelledError:
            process = _WHATSAPP_RUNTIME.get("process")
            if process is not None and process.returncode is None:
                process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), timeout=4)
                except asyncio.TimeoutError:
                    process.kill()
            raise
        except Exception as exc:
            _WHATSAPP_RUNTIME["status"] = "error"
            _WHATSAPP_RUNTIME["last_error"] = str(exc)[:300]
        finally:
            _WHATSAPP_RUNTIME["process"] = None
            _WHATSAPP_RUNTIME["connected"] = False
        if _read_config().get("whatsapp_enabled"):
            _WHATSAPP_RUNTIME["status"] = "reconnecting"
            await asyncio.sleep(4)


def _public_status() -> dict[str, Any]:
    data = _read_config()
    version, npm = _node_info()
    pending = [_public_pairing(item) for item in _pending_pairings(data)]
    allowed = _allowed_chats(data)
    telegram_token = str(data.get("telegram_token") or "")
    whatsapp_enabled = bool(data.get("whatsapp_enabled"))
    return {
        "telegram": {
            "configured": bool(telegram_token),
            "enabled": bool(data.get("telegram_enabled")) and bool(telegram_token),
            "connected": bool(_TELEGRAM_RUNTIME.get("connected")),
            "bot_username": str(data.get("telegram_username") or ""),
            "last_error": str(_TELEGRAM_RUNTIME.get("last_error") or ""),
            "last_update_at": str(_TELEGRAM_RUNTIME.get("last_update_at") or ""),
            "paired_count": sum(1 for item in allowed if item["platform"] == "telegram"),
        },
        "whatsapp": {
            "enabled": whatsapp_enabled,
            "status": str(_WHATSAPP_RUNTIME.get("status") or "stopped"),
            "connected": bool(_WHATSAPP_RUNTIME.get("connected")),
            "qr_data_url": str(_WHATSAPP_RUNTIME.get("qr") or ""),
            "last_error": str(_WHATSAPP_RUNTIME.get("last_error") or ""),
            "node_version": version,
            "node_supported": _node_major(version) >= 20,
            "npm_available": bool(npm),
            "bridge_installed": _bridge_installed(),
            "paired_count": sum(1 for item in allowed if item["platform"] == "whatsapp"),
        },
        "pending_pairings": pending,
        "connections": allowed,
        "session_count": len(data.get("sessions") or {}) if isinstance(data.get("sessions"), dict) else 0,
    }


async def _install_whatsapp_bridge() -> dict[str, Any]:
    if _read_config().get("whatsapp_enabled") or _WHATSAPP_RUNTIME.get("process") is not None:
        raise HTTPException(409, "Stop WhatsApp before installing or updating the bridge.")
    version, npm = _node_info()
    if not version or _node_major(version) < 20 or not npm:
        raise HTTPException(409, "WhatsApp needs Node.js 20+ and npm. Install them with your OS package manager, then retry.")
    if not BRIDGE_SCRIPT.is_file():
        raise HTTPException(500, "WhatsApp bridge files are missing from this NexthiraHome installation.")
    process = await asyncio.create_subprocess_exec(
        npm, "install", "--omit=dev", "--no-audit", "--no-fund",
        cwd=str(BRIDGE_DIR),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=900)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise HTTPException(504, "WhatsApp dependency installation timed out.")
    log = output.decode("utf-8", "replace")[-1800:]
    if process.returncode != 0 or not _bridge_installed():
        raise HTTPException(500, "Could not install WhatsApp bridge dependencies. " + log[-900:])
    return {"ok": True, "node_version": version, "message": "WhatsApp bridge dependencies installed."}


def _save_telegram_token(body: dict[str, Any]) -> dict[str, Any]:
    token = str(body.get("token") or "").strip()
    if not re.fullmatch(r"\d{5,15}:[A-Za-z0-9_-]{20,}", token):
        raise HTTPException(400, "Telegram bot token format is invalid.")
    try:
        me = _telegram_api(token, "getMe", {}, 20)
        _telegram_api(token, "deleteWebhook", {"drop_pending_updates": False}, 20)
    except Exception as exc:
        detail = str(exc)[:180]
        if token in detail:
            detail = "Telegram API request failed."
        raise HTTPException(400, "Telegram token verification failed: " + detail)
    if not isinstance(me, dict) or not me.get("id") or not me.get("is_bot"):
        raise HTTPException(400, "The Telegram token does not belong to a bot.")
    data = _read_config()
    changed = token != str(data.get("telegram_token") or "")
    data["telegram_token"] = token
    data["telegram_username"] = str(me.get("username") or "")[:64]
    data["telegram_enabled"] = True
    if changed:
        data["telegram_offset"] = 0
    _write_config(data)
    _TELEGRAM_RUNTIME["last_error"] = ""
    return {"ok": True, "bot_username": data["telegram_username"]}


def _disconnect_telegram(remove: bool = False) -> None:
    data = _read_config()
    data["telegram_enabled"] = False
    if remove:
        data["telegram_token"] = ""
        data["telegram_username"] = ""
        data["telegram_offset"] = 0
        data["allowed_chats"] = [item for item in _allowed_chats(data) if item["platform"] != "telegram"]
        data["pending_pairings"] = [item for item in _pending_pairings(data) if item.get("platform") != "telegram"]
        sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}
        data["sessions"] = {key: value for key, value in sessions.items() if not key.startswith("telegram:")}
    _write_config(data)
    _TELEGRAM_RUNTIME["connected"] = False


async def _approve_and_notify(pairing_id: str) -> dict[str, Any]:
    approved = _approve_pairing(pairing_id)
    try:
        await _send_channel(
            approved["platform"], approved["chat_id"],
            "✅ Your NexthiraHome AI Agent pairing is approved. Send a question or task to begin. "
            "Use /reset to clear this chat's conversation history."
        )
    except Exception as exc:
        approved["notification_error"] = str(exc)[:180]
    return approved


def build_messaging_router(
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> APIRouter:
    router = APIRouter(prefix="/api/ai/messaging")

    def _guard(request: Request) -> None:
        require_auth(request)

    def _write_guard(request: Request) -> None:
        require_auth(request)
        require_post_origin(request)

    @router.get("/status")
    async def status(request: Request):
        _guard(request)
        return _public_status()

    @router.post("/telegram/connect")
    async def telegram_connect(request: Request):
        _write_guard(request)
        body = json_body(await request.json())
        result = await asyncio.to_thread(_save_telegram_token, body)
        return {"ok": True, **result, "status": _public_status()}

    @router.post("/telegram/disconnect")
    async def telegram_disconnect(request: Request):
        _write_guard(request)
        _disconnect_telegram(False)
        return {"ok": True, "status": _public_status()}

    @router.delete("/telegram")
    async def telegram_remove(request: Request):
        _write_guard(request)
        _disconnect_telegram(True)
        return {"ok": True, "status": _public_status()}

    @router.post("/whatsapp/install")
    async def whatsapp_install(request: Request):
        _write_guard(request)
        result = await _install_whatsapp_bridge()
        return {"ok": True, **result, "status": _public_status()}

    @router.post("/whatsapp/start")
    async def whatsapp_start(request: Request):
        _write_guard(request)
        if not _bridge_installed():
            raise HTTPException(409, "Install the WhatsApp bridge dependencies first.")
        version, _npm = _node_info()
        if _node_major(version) < 20:
            raise HTTPException(409, "WhatsApp requires Node.js 20 or later.")
        data = _read_config()
        data["whatsapp_enabled"] = True
        _write_config(data)
        _WHATSAPP_RUNTIME["status"] = "starting"
        _WHATSAPP_RUNTIME["last_error"] = ""
        return {"ok": True, "status": _public_status()}

    @router.post("/whatsapp/stop")
    async def whatsapp_stop(request: Request):
        _write_guard(request)
        data = _read_config()
        data["whatsapp_enabled"] = False
        _write_config(data)
        await _bridge_write({"op": "disconnect"})
        _WHATSAPP_RUNTIME["status"] = "stopping"
        return {"ok": True, "status": _public_status()}

    @router.post("/whatsapp/logout")
    async def whatsapp_logout(request: Request):
        _write_guard(request)
        data = _read_config()
        data["whatsapp_enabled"] = False
        data["allowed_chats"] = [item for item in _allowed_chats(data) if item["platform"] != "whatsapp"]
        data["pending_pairings"] = [item for item in _pending_pairings(data) if item.get("platform") != "whatsapp"]
        sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else {}
        data["sessions"] = {key: value for key, value in sessions.items() if not key.startswith("whatsapp:")}
        _write_config(data)
        await _bridge_write({"op": "logout"})
        await asyncio.sleep(1)
        process = _WHATSAPP_RUNTIME.get("process")
        if process is not None and process.returncode is None:
            process.terminate()
        shutil.rmtree(WHATSAPP_AUTH_DIR, ignore_errors=True)
        _WHATSAPP_RUNTIME["qr"] = ""
        _WHATSAPP_RUNTIME["connected"] = False
        _WHATSAPP_RUNTIME["status"] = "stopped"
        return {"ok": True, "status": _public_status()}

    @router.post("/pairings/{pairing_id}/approve")
    async def pairing_approve(pairing_id: str, request: Request):
        _write_guard(request)
        approved = await _approve_and_notify(pairing_id)
        return {"ok": True, "connection": approved, "status": _public_status()}

    @router.post("/pairings/{pairing_id}/reject")
    async def pairing_reject(pairing_id: str, request: Request):
        _write_guard(request)
        _reject_pairing(pairing_id)
        return {"ok": True, "status": _public_status()}

    @router.delete("/connections/{platform}/{chat_id}")
    async def connection_remove(platform: str, chat_id: str, request: Request):
        _write_guard(request)
        _remove_connection(platform, chat_id)
        return {"ok": True, "status": _public_status()}

    return router


def register_messaging(
    app: FastAPI,
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> None:
    app.include_router(build_messaging_router(require_auth, require_post_origin, json_body))

    @app.on_event("startup")
    async def _start_messaging_workers() -> None:
        _BACKGROUND_TASKS.clear()
        _BACKGROUND_TASKS.append(asyncio.create_task(_telegram_poll_loop(), name="nexthira-telegram"))
        _BACKGROUND_TASKS.append(asyncio.create_task(_whatsapp_supervisor(), name="nexthira-whatsapp"))

    @app.on_event("shutdown")
    async def _stop_messaging_workers() -> None:
        for task in _BACKGROUND_TASKS:
            task.cancel()
        if _BACKGROUND_TASKS:
            await asyncio.gather(*_BACKGROUND_TASKS, return_exceptions=True)
        _BACKGROUND_TASKS.clear()
