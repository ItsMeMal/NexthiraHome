from __future__ import annotations

import asyncio
import html
import json
import os
import re
import secrets
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, FastAPI, HTTPException, Request

from . import monitoring_bot

CONFIG_DIR = Path(os.environ.get("NEXTHIRA_CONFIG_DIR", "/etc/nexthira-home"))
CONFIG_PATH = Path(os.environ.get(
    "NEXTHIRA_MONITORING_BOT_CONFIG_FILE",
    str(CONFIG_DIR / "monitoring-bot.json"),
))
PAIRING_TTL = 60 * 60
MAX_PAIRINGS = 50
MAX_CHATS = 100
SENSOR_COOLDOWN = 15


DEFAULT_NOTIFICATION_SETTINGS: dict[str, Any] = {
    "metrics": {"cpu": True, "memory": True, "disk": True, "temperature": True},
    "send_recovery": True,
    "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00"},
}


def _normalise_notification_settings(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Notification settings must be an object.")
    defaults = DEFAULT_NOTIFICATION_SETTINGS
    metrics_value = value.get("metrics", {})
    if not isinstance(metrics_value, dict):
        raise ValueError("Metric notification settings must be an object.")
    metrics = dict(defaults["metrics"])
    for metric in metrics:
        if metric in metrics_value:
            if not isinstance(metrics_value[metric], bool):
                raise ValueError("Metric notification switches must be true or false.")
            metrics[metric] = metrics_value[metric]
    send_recovery = value.get("send_recovery", defaults["send_recovery"])
    if not isinstance(send_recovery, bool):
        raise ValueError("Recovery notification switch must be true or false.")
    quiet_value = value.get("quiet_hours", {})
    if not isinstance(quiet_value, dict):
        raise ValueError("Quiet hours settings must be an object.")
    quiet_enabled = quiet_value.get("enabled", False)
    if not isinstance(quiet_enabled, bool):
        raise ValueError("Quiet hours switch must be true or false.")
    start = str(quiet_value.get("start", defaults["quiet_hours"]["start"]))
    end = str(quiet_value.get("end", defaults["quiet_hours"]["end"]))
    if not re.fullmatch(r"(?:[01]\\d|2[0-3]):[0-5]\\d", start):
        raise ValueError("Quiet hours start must use HH:MM format.")
    if not re.fullmatch(r"(?:[01]\\d|2[0-3]):[0-5]\\d", end):
        raise ValueError("Quiet hours end must use HH:MM format.")
    if quiet_enabled and start == end:
        raise ValueError("Quiet hours start and end cannot be the same.")
    return {
        "metrics": metrics,
        "send_recovery": send_recovery,
        "quiet_hours": {"enabled": quiet_enabled, "start": start, "end": end},
    }


def _notification_settings(data: dict[str, Any] | None = None) -> dict[str, Any]:
    config = data if data is not None else _read_config()
    raw = config.get("notification_settings")
    if not isinstance(raw, dict):
        raw = {}
    try:
        return _normalise_notification_settings(raw)
    except ValueError:
        return _normalise_notification_settings({})


def _quiet_hours_active(settings: dict[str, Any], now: datetime | None = None) -> bool:
    quiet = settings.get("quiet_hours") or {}
    if not quiet.get("enabled"):
        return False
    current = (now or datetime.now().astimezone()).astimezone()
    current_minute = current.hour * 60 + current.minute
    start_hour, start_minute = (int(part) for part in str(quiet["start"]).split(":"))
    end_hour, end_minute = (int(part) for part in str(quiet["end"]).split(":"))
    start = start_hour * 60 + start_minute
    end = end_hour * 60 + end_minute
    if start < end:
        return start <= current_minute < end
    return current_minute >= start or current_minute < end


def _save_notification_settings(value: Any) -> dict[str, Any]:
    try:
        settings = _normalise_notification_settings(value)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    data = _read_config()
    data["notification_settings"] = settings
    _write_config(data)
    return settings


def _mark_alert_delivered(alert: dict[str, Any], recipient: str) -> None:
    try:
        asyncio.run(monitoring_bot.mark_alert_delivered(
            int(alert["id"]), recipient, str(alert["event_type"])
        ))
    except RuntimeError:
        # The alert loop already runs inside an event loop; use its thread helper there.
        raise



_RUNTIME: dict[str, Any] = {
    "connected": False,
    "bot_username": "",
    "last_error": "",
    "last_update_at": "",
}
_TASKS: list[asyncio.Task[Any]] = []
_SENSOR_LAST: dict[str, float] = {}

COMMANDS = [
    {"command": "start", "description": "Open the monitoring dashboard"},
    {"command": "menu", "description": "Show monitoring controls"},
    {"command": "status", "description": "Server health summary"},
    {"command": "cpu", "description": "CPU usage"},
    {"command": "ram", "description": "Memory usage"},
    {"command": "disk", "description": "Disk usage"},
    {"command": "temperature", "description": "Device temperature"},
    {"command": "battery", "description": "Android battery details"},
    {"command": "sensors", "description": "Read Android sensors once"},
    {"command": "network", "description": "Network interfaces"},
    {"command": "services", "description": "Service status"},
    {"command": "alerts", "description": "Active and recent alerts"},
    {"command": "uptime", "description": "System uptime"},
    {"command": "subscribe", "description": "Enable alert notifications"},
    {"command": "unsubscribe", "description": "Disable alert notifications"},
]

_TITLES = {
    "/status": "Server overview",
    "/cpu": "CPU",
    "/ram": "Memory",
    "/disk": "Storage",
    "/temperature": "Temperature",
    "/battery": "Battery",
    "/sensors": "Hardware sensors",
    "/network": "Network",
    "/services": "Services",
    "/alerts": "Alert history",
    "/uptime": "Uptime",
}


def _read_config() -> dict[str, Any]:
    try:
        value = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_config(value: dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(CONFIG_PATH.parent, 0o700)
    except OSError:
        pass
    descriptor, temporary = tempfile.mkstemp(prefix=".monitoring-bot-", dir=str(CONFIG_PATH.parent))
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


def _telegram_api(token: str, method: str, payload: dict[str, Any] | None = None, timeout: int = 35) -> Any:
    url = "https://api.telegram.org/bot" + urllib.parse.quote(token, safe=":") + "/" + method
    request = urllib.request.Request(
        url,
        data=json.dumps(payload or {}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(1_000_001)
    except urllib.error.HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", "replace")
        raise RuntimeError(f"Telegram API returned HTTP {exc.code}: {detail[:180]}")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("Could not connect to Telegram API (network or TLS error).")
    if len(raw) > 1_000_000:
        raise RuntimeError("Telegram API response exceeded the size limit.")
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RuntimeError("Telegram API returned invalid JSON.")
    if not isinstance(result, dict) or result.get("ok") is not True:
        detail = str(result.get("description") or "unknown Telegram API error") if isinstance(result, dict) else "invalid response"
        raise RuntimeError(detail[:240])
    return result.get("result")


def _keyboard() -> dict[str, Any]:
    def button(label: str, command: str) -> dict[str, str]:
        return {"text": label, "callback_data": "monitor:" + command.lstrip("/")}
    return {"inline_keyboard": [
        [button("📊 Overview", "/status"), button("⚙️ CPU", "/cpu")],
        [button("🧠 RAM", "/ram"), button("💽 Disk", "/disk")],
        [button("🌡 Temperature", "/temperature"), button("🔋 Battery", "/battery")],
        [button("📡 Network", "/network"), button("🧩 Sensors", "/sensors")],
        [button("🛠 Services", "/services"), button("🚨 Alerts", "/alerts")],
        [button("⏱ Uptime", "/uptime"), button("❔ Help", "/help")],
        [button("🔔 Subscribe", "/subscribe"), button("🔕 Unsubscribe", "/unsubscribe")],
        [button("↻ Refresh overview", "/status")],
    ]}


def _help_text() -> str:
    return (
        "🖥️ <b>NexthiraHome Monitor</b>\n"
        "<i>Your server, at a glance.</i>\n\n"
        "Choose a section below or use a Telegram command:\n"
        "• /status — host health summary\n"
        "• /cpu, /ram, /disk — resource usage\n"
        "• /temperature, /battery, /sensors — device telemetry\n"
        "• /network, /services — connectivity and services\n"
        "• /alerts, /uptime — history and runtime\n\n"
        "Use <b>Subscribe</b> to receive alert and recovery notifications. "
        "Read-only bot: it cannot execute shell commands or control the host."
    )


def _format_report(command: str, report: str) -> str:
    title = _TITLES.get(command, "Monitoring")
    lines = [line.strip() for line in str(report or "").splitlines() if line.strip()]
    if not lines:
        return f"ℹ️ <b>{html.escape(title)}</b>\nNo data was returned."
    host = ""
    if command == "/status":
        host = lines.pop(0)
    body: list[str] = []
    for line in lines:
        if line.startswith(("•", "…")):
            body.append(html.escape(line))
            continue
        if ":" in line:
            label, value = line.split(":", 1)
            body.append(f"▫️ <b>{html.escape(label.strip())}</b>  <code>{html.escape(value.strip())}</code>")
        else:
            body.append(html.escape(line))
    heading = f"🖥️ <b>{html.escape(host)}</b>" if host else f"📈 <b>{html.escape(title)}</b>"
    return heading + "\n<i>NexthiraHome · Live reading</i>\n\n" + "\n".join(body)


def _public_pairing(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(item.get("id") or ""),
        "chat_id": str(item.get("chat_id") or ""),
        "user_id": str(item.get("user_id") or ""),
        "name": str(item.get("name") or "Unknown"),
        "code": str(item.get("code") or ""),
        "created_at": str(item.get("created_at") or ""),
    }


def _pairings(data: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    value = (data or _read_config()).get("pending_pairings")
    if not isinstance(value, list):
        return []
    now = time.time()
    items = []
    for item in value[:MAX_PAIRINGS]:
        if not isinstance(item, dict):
            continue
        try:
            created = float(item.get("created_at_epoch") or 0)
        except (TypeError, ValueError):
            continue
        if created and now - created <= PAIRING_TTL and item.get("chat_id"):
            items.append(item)
    return items


def _allowed_chats(data: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    value = (data or _read_config()).get("allowed_chats")
    if not isinstance(value, list):
        return []
    result = []
    for item in value[:MAX_CHATS]:
        if not isinstance(item, dict) or not str(item.get("chat_id") or ""):
            continue
        result.append({
            "chat_id": str(item["chat_id"])[:80],
            "user_id": str(item.get("user_id") or "")[:80],
            "name": str(item.get("name") or item["chat_id"])[:100],
            "approved_at": str(item.get("approved_at") or ""),
        })
    return result


def _is_allowed(chat_id: str, user_id: str) -> bool:
    for item in _allowed_chats():
        if item["chat_id"] == str(chat_id):
            return not item["user_id"] or not user_id or item["user_id"] == str(user_id)
    return False


def _record_pairing(chat_id: str, user_id: str, name: str) -> tuple[dict[str, Any], bool]:
    data = _read_config()
    pending = _pairings(data)
    existing = next((item for item in pending if str(item.get("chat_id")) == str(chat_id)), None)
    if existing:
        return _public_pairing(existing), False
    if len(pending) >= MAX_PAIRINGS:
        pending.pop(0)
    item = {
        "id": secrets.token_urlsafe(12),
        "chat_id": str(chat_id)[:80],
        "user_id": str(user_id)[:80],
        "name": str(name or chat_id)[:100],
        "code": secrets.token_hex(3).upper(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_at_epoch": time.time(),
    }
    pending.append(item)
    data["pending_pairings"] = pending
    _write_config(data)
    return _public_pairing(item), True


def _approve_pairing(pairing_id: str) -> dict[str, Any]:
    data = _read_config()
    pending = _pairings(data)
    item = next((row for row in pending if secrets.compare_digest(str(row.get("id") or ""), pairing_id)), None)
    if not item:
        raise HTTPException(404, "Pairing request expired or not found.")
    allowed = _allowed_chats(data)
    approved = {
        "chat_id": str(item["chat_id"]),
        "user_id": str(item.get("user_id") or ""),
        "name": str(item.get("name") or item["chat_id"]),
        "approved_at": datetime.now(timezone.utc).isoformat(),
    }
    if any(row["chat_id"] == approved["chat_id"] for row in allowed):
        allowed = [approved if row["chat_id"] == approved["chat_id"] else row for row in allowed]
    else:
        if len(allowed) >= MAX_CHATS:
            raise HTTPException(409, "The maximum number of monitoring chats has been reached.")
        allowed.append(approved)
    data["allowed_chats"] = allowed
    data["pending_pairings"] = [row for row in pending if row.get("id") != pairing_id]
    _write_config(data)
    return approved



def _remove_connection(chat_id: str) -> None:
    data = _read_config()
    allowed = _allowed_chats(data)
    if not any(item["chat_id"] == str(chat_id) for item in allowed):
        raise HTTPException(404, "Approved monitoring chat not found.")
    data["allowed_chats"] = [item for item in allowed if item["chat_id"] != str(chat_id)]
    subscriptions = data.get("subscriptions")
    if not isinstance(subscriptions, list):
        subscriptions = []
    data["subscriptions"] = [str(value) for value in subscriptions if str(value) != str(chat_id)]
    _write_config(data)



def _set_subscription(chat_id: str, enabled: bool) -> None:
    data = _read_config()
    subscriptions = data.get("subscriptions")
    if not isinstance(subscriptions, list):
        subscriptions = []
    subscriptions = [str(value) for value in subscriptions if str(value) != str(chat_id)]
    if enabled:
        subscriptions.append(str(chat_id))
    data["subscriptions"] = subscriptions[:MAX_CHATS]
    _write_config(data)


async def _send_message(chat_id: str, text: str, *, reply_markup: dict[str, Any] | None = None) -> None:
    data = _read_config()
    token = str(data.get("token") or "")
    if not token:
        raise RuntimeError("Monitoring bot token is not configured.")
    payload: dict[str, Any] = {
        "chat_id": str(chat_id),
        "text": str(text)[:3900],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    await asyncio.to_thread(_telegram_api, token, "sendMessage", payload, 25)


async def _edit_message(chat_id: str, message_id: int, text: str) -> None:
    data = _read_config()
    token = str(data.get("token") or "")
    if not token:
        raise RuntimeError("Monitoring bot token is not configured.")
    await asyncio.to_thread(_telegram_api, token, "editMessageText", {
        "chat_id": str(chat_id),
        "message_id": int(message_id),
        "text": str(text)[:3900],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
        "reply_markup": _keyboard(),
    }, 25)


async def _answer_callback(callback_id: str, text: str = "") -> None:
    data = _read_config()
    token = str(data.get("token") or "")
    if not token:
        return
    await asyncio.to_thread(_telegram_api, token, "answerCallbackQuery", {
        "callback_query_id": callback_id,
        "text": str(text)[:180],
        "show_alert": False,
    }, 15)


async def _send_welcome(chat_id: str) -> None:
    await _send_message(
        chat_id,
        "👋 <b>Welcome to NexthiraHome Monitor</b>\n"
        "<i>Server telemetry and alerts in one place.</i>\n\n"
        "Pick a metric below to inspect your host. Use <b>/subscribe</b> when you want alerts.",
        reply_markup=_keyboard(),
    )


async def _handle_command(chat_id: str, user_id: str, message: str) -> None:
    parts = str(message or "").strip().split(maxsplit=1)
    command = (parts[0].split("@", 1)[0].lower() if parts else "")
    allowed = {
        "/start", "/help", "/menu", "/status", "/cpu", "/ram", "/disk",
        "/temperature", "/battery", "/sensors", "/network", "/services",
        "/alerts", "/uptime", "/subscribe", "/unsubscribe",
    }
    if command not in allowed:
        await _send_message(chat_id, "I didn't recognize that command. Use /menu to see available controls.", reply_markup=_keyboard())
        return
    if command == "/start":
        await _send_welcome(chat_id)
        return
    if command in {"/menu", "/help"}:
        await _send_message(chat_id, _help_text(), reply_markup=_keyboard())
        return
    if command == "/subscribe":
        _set_subscription(chat_id, True)
        await _send_message(chat_id, "🔔 <b>Alerts enabled</b>\nThis chat will receive monitoring alerts and recovery updates.", reply_markup=_keyboard())
        return
    if command == "/unsubscribe":
        _set_subscription(chat_id, False)
        await _send_message(chat_id, "🔕 <b>Alerts paused</b>\nYou can still use the monitoring menu at any time.", reply_markup=_keyboard())
        return
    if command == "/sensors":
        now = time.monotonic()
        last = _SENSOR_LAST.get(str(chat_id), 0.0)
        if now - last < SENSOR_COOLDOWN:
            remaining = int(SENSOR_COOLDOWN - (now - last)) + 1
            await _send_message(chat_id, f"⏳ Sensor sampling is limited. Try again in {remaining} seconds.", reply_markup=_keyboard())
            return
        _SENSOR_LAST[str(chat_id)] = now
    report = await asyncio.to_thread(monitoring_bot.build_response, command, parts[1] if len(parts) > 1 else "")
    await _send_message(chat_id, _format_report(command, report), reply_markup=_keyboard())


async def _handle_callback(callback: dict[str, Any]) -> None:
    callback_id = str(callback.get("id") or "")
    sender = callback.get("from") if isinstance(callback.get("from"), dict) else {}
    message = callback.get("message") if isinstance(callback.get("message"), dict) else {}
    chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
    chat_id = str(chat.get("id") or "")
    user_id = str(sender.get("id") or "")
    data_value = str(callback.get("data") or "")
    if not callback_id or not chat_id or not user_id:
        return
    if chat.get("type") != "private" or not _is_allowed(chat_id, user_id):
        await _answer_callback(callback_id, "This chat is not approved.")
        return
    if not data_value.startswith("monitor:"):
        await _answer_callback(callback_id, "Unknown action.")
        return
    command = "/" + data_value.split(":", 1)[1].lower()
    if command in {"/menu", "/help"}:
        await _answer_callback(callback_id)
        await _edit_message(chat_id, int(message.get("message_id") or 0), _help_text())
        return
    if command == "/subscribe":
        _set_subscription(chat_id, True)
        await _answer_callback(callback_id, "Notifications enabled")
        await _edit_message(chat_id, int(message.get("message_id") or 0), "🔔 <b>Alerts enabled</b>\nThis chat will receive monitoring alerts and recovery updates.")
        return
    if command == "/unsubscribe":
        _set_subscription(chat_id, False)
        await _answer_callback(callback_id, "Notifications paused")
        await _edit_message(chat_id, int(message.get("message_id") or 0), "🔕 <b>Alerts paused</b>\nYou can still use the monitoring menu at any time.")
        return
    if command not in {"/status", "/cpu", "/ram", "/disk", "/temperature", "/battery", "/sensors", "/network", "/services", "/alerts", "/uptime"}:
        await _answer_callback(callback_id, "Unknown action.")
        return
    if command == "/sensors":
        now = time.monotonic()
        last = _SENSOR_LAST.get(str(chat_id), 0.0)
        if now - last < SENSOR_COOLDOWN:
            await _answer_callback(callback_id, f"Wait {int(SENSOR_COOLDOWN - (now - last)) + 1}s before sampling again.")
            return
        _SENSOR_LAST[str(chat_id)] = now
    await _answer_callback(callback_id, "Reading " + command[1:] + "…")
    report = await asyncio.to_thread(monitoring_bot.build_response, command)
    await _edit_message(chat_id, int(message.get("message_id") or 0), _format_report(command, report))


async def _handle_update(update: dict[str, Any]) -> None:
    callback = update.get("callback_query")
    if isinstance(callback, dict):
        await _handle_callback(callback)
        return
    message = update.get("message")
    if not isinstance(message, dict):
        return
    chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    chat_id = str(chat.get("id") or "")
    user_id = str(sender.get("id") or "")
    if not chat_id or not user_id or chat.get("type") != "private":
        return
    text_value = message.get("text") or message.get("caption") or ""
    if not isinstance(text_value, str) or not text_value.strip():
        return
    name = " ".join(part for part in (sender.get("first_name"), sender.get("last_name")) if isinstance(part, str)).strip()
    if not _is_allowed(chat_id, user_id):
        pairing, created = _record_pairing(chat_id, user_id, name or str(sender.get("username") or chat_id))
        if created or text_value.startswith("/start"):
            await _send_message(
                chat_id,
                "🔐 <b>Approval required</b>\n"
                "This private chat is not linked to your NexthiraHome server yet. "
                "Approve the pairing request in <b>Monitoring → Monitoring Bot</b>.\n\n"
                f"Verification code: <code>{html.escape(pairing['code'])}</code>\n"
                "<i>No telemetry is shared before approval.</i>",
            )
        return
    await _handle_command(chat_id, user_id, text_value)


def _format_alert(alert: dict[str, Any]) -> str:
    metric = html.escape(str(alert.get("metric") or "metric").replace("_", " ").title())
    value = float(alert.get("value") or 0)
    threshold = float(alert.get("threshold") or 0)
    if alert.get("event_type") == "recovered":
        return (
            "✅ <b>Condition recovered</b>\n"
            f"{metric}: <code>{value:.1f}</code> (threshold {threshold:.1f})\n"
            "<i>The metric returned to its normal range.</i>"
        )
    return (
        "🚨 <b>Monitoring alert</b>\n"
        f"{metric}: <code>{value:.1f}</code> (threshold {threshold:.1f})\n"
        "<i>Open /alerts for recent events and details.</i>"
    )


async def _alert_loop() -> None:
    while True:
        try:
            data = _read_config()
            token = str(data.get("token") or "")
            if data.get("enabled") and token:
                allowed = {item["chat_id"] for item in _allowed_chats(data)}
                subscriptions = data.get("subscriptions") if isinstance(data.get("subscriptions"), list) else []
                for chat_id in subscriptions[:MAX_CHATS]:
                    chat_id = str(chat_id)
                    if chat_id not in allowed:
                        continue
                    recipient = "monitoring:telegram:" + chat_id
                    pending = await asyncio.to_thread(monitoring_bot.pending_alert_deliveries, recipient)
                    settings = _notification_settings(data)
                    for alert in pending:
                        metric = str(alert.get("metric") or "")
                        is_recovery = str(alert.get("event_type") or "") == "recovered"
                        metric_enabled = settings["metrics"].get(metric, False)
                        if not metric_enabled or (is_recovery and not settings["send_recovery"]):
                            await asyncio.to_thread(
                                monitoring_bot.mark_alert_delivered,
                                int(alert["id"]), recipient, str(alert["event_type"]),
                            )
                            continue
                        if _quiet_hours_active(settings):
                            break
                        try:
                            await _send_message(chat_id, _format_alert(alert), reply_markup=_keyboard())
                        except Exception:
                            break
                        await asyncio.to_thread(
                            monitoring_bot.mark_alert_delivered,
                            int(alert["id"]), recipient, str(alert["event_type"]),
                        )
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
        await asyncio.sleep(15)


async def _poll_loop() -> None:
    last_token = ""
    commands_ready = False
    while True:
        data = _read_config()
        token = str(data.get("token") or "")
        if not data.get("enabled") or not token:
            _RUNTIME["connected"] = False
            await asyncio.sleep(2)
            continue
        if token != last_token:
            last_token = token
            commands_ready = False
            _RUNTIME["last_error"] = ""
        try:
            if not commands_ready:
                me = await asyncio.to_thread(_telegram_api, token, "getMe", {}, 20)
                await asyncio.to_thread(_telegram_api, token, "setMyCommands", {"commands": COMMANDS}, 20)
                _RUNTIME["bot_username"] = str(me.get("username") or "") if isinstance(me, dict) else ""
                commands_ready = True
            updates = await asyncio.to_thread(
                _telegram_api,
                token,
                "getUpdates",
                {
                    "offset": int(data.get("offset") or 0),
                    "timeout": 25,
                    "limit": 50,
                    "allowed_updates": ["message", "callback_query"],
                },
                35,
            )
            if not isinstance(updates, list):
                raise RuntimeError("Telegram returned an invalid update list.")
            _RUNTIME["connected"] = True
            _RUNTIME["last_error"] = ""
            for update in updates:
                if not isinstance(update, dict):
                    continue
                update_id = update.get("update_id")
                if isinstance(update_id, int):
                    current = _read_config()
                    if current.get("token") == token:
                        current["offset"] = max(int(current.get("offset") or 0), update_id + 1)
                        _write_config(current)
                await _handle_update(update)
                _RUNTIME["last_update_at"] = datetime.now(timezone.utc).isoformat()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _RUNTIME["connected"] = False
            detail = str(exc)
            _RUNTIME["last_error"] = "Telegram API request failed." if token and token in detail else detail[:260]
            await asyncio.sleep(5)


def _public_status() -> dict[str, Any]:
    data = _read_config()
    pairings = [_public_pairing(item) for item in _pairings(data)]
    allowed = _allowed_chats(data)
    configured = bool(data.get("token"))
    enabled = bool(data.get("enabled")) and configured
    connected = bool(_RUNTIME.get("connected")) and enabled
    return {
        "configured": configured,
        "enabled": enabled,
        "connected": connected,
        "bot_username": str(data.get("bot_username") or _RUNTIME.get("bot_username") or ""),
        "last_error": str(_RUNTIME.get("last_error") or ""),
        "last_update_at": str(_RUNTIME.get("last_update_at") or ""),
        "paired_count": len(allowed),
        "pending_pairings": pairings,
        "connections": allowed,
        "subscribed_count": len(data.get("subscriptions") or []),
        "subscriptions": [
            str(chat_id) for chat_id in (data.get("subscriptions") or [])
            if str(chat_id) in {item["chat_id"] for item in allowed}
        ],
        "notification_settings": _notification_settings(data),
    }


def _save_token(token: str) -> dict[str, Any]:
    token = str(token or "").strip()
    if not re.fullmatch(r"\d{5,15}:[A-Za-z0-9_-]{20,}", token):
        raise HTTPException(400, "Telegram bot token format is invalid.")
    try:
        me = _telegram_api(token, "getMe", {}, 20)
        _telegram_api(token, "deleteWebhook", {"drop_pending_updates": False}, 20)
        _telegram_api(token, "setMyCommands", {"commands": COMMANDS}, 20)
    except Exception as exc:
        detail = str(exc)[:180]
        if token in detail:
            detail = "Telegram API request failed."
        raise HTTPException(400, "Monitoring bot token verification failed: " + detail)
    if not isinstance(me, dict) or not me.get("is_bot"):
        raise HTTPException(400, "The Telegram token does not belong to a bot.")
    data = _read_config()
    changed = token != str(data.get("token") or "")
    data["token"] = token
    data["bot_username"] = str(me.get("username") or "")[:64]
    data["enabled"] = True
    if changed:
        data["offset"] = 0
        data["pending_pairings"] = []
        data["allowed_chats"] = []
        data["subscriptions"] = []
    _write_config(data)
    _RUNTIME["bot_username"] = data["bot_username"]
    _RUNTIME["last_error"] = ""
    return {"ok": True, "bot_username": data["bot_username"]}


def _set_enabled(enabled: bool) -> None:
    data = _read_config()
    if enabled and not data.get("token"):
        raise HTTPException(409, "Save a Monitoring Bot token before enabling it.")
    data["enabled"] = bool(enabled)
    _write_config(data)


def _approve_and_notify(pairing_id: str) -> dict[str, Any]:
    approved = _approve_pairing(pairing_id)
    try:
        token = str(_read_config().get("token") or "")
        _telegram_api(token, "sendMessage", {
            "chat_id": approved["chat_id"],
            "text": "✅ <b>NexthiraHome Monitor linked</b>\nYour chat is approved. Send /menu to open the monitoring controls.",
            "parse_mode": "HTML",
            "reply_markup": _keyboard(),
        }, 20)
    except Exception as exc:
        approved["notification_error"] = str(exc)[:180]
    return approved


def build_monitoring_bot_router(
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> APIRouter:
    router = APIRouter(prefix="/api/monitoring-bot")

    def guard(request: Request) -> None:
        require_auth(request)

    def write_guard(request: Request) -> None:
        require_auth(request)
        require_post_origin(request)

    @router.get("/status")
    async def status(request: Request):
        guard(request)
        return _public_status()

    @router.post("/settings")
    async def save_settings(request: Request):
        write_guard(request)
        body = json_body(await request.json())
        settings = await asyncio.to_thread(_save_notification_settings, body.get("notification_settings"))
        return {"ok": True, "notification_settings": settings, **_public_status()}

    @router.post("/test")
    async def test_notification(request: Request):
        write_guard(request)
        body = json_body(await request.json())
        chat_id = str(body.get("chat_id") or "").strip()
        data = _read_config()
        token = str(data.get("token") or "")
        if not token:
            raise HTTPException(409, "Configure the standalone Monitoring Bot token first.")
        if chat_id not in {item["chat_id"] for item in _allowed_chats(data)}:
            raise HTTPException(404, "Choose an approved Monitoring Bot chat.")
        try:
            me = await asyncio.to_thread(_telegram_api, token, "getMe", {}, 20)
            await asyncio.to_thread(_telegram_api, token, "sendMessage", {
                "chat_id": chat_id,
                "text": "✅ <b>NexthiraHome Monitoring Bot test</b>\\nTelegram delivery is working. This message was sent from the Monitoring Bot configuration panel.",
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }, 20)
        except Exception as exc:
            detail = str(exc)
            if token and token in detail:
                detail = "Telegram API request failed."
            raise HTTPException(502, "Monitoring Bot test failed: " + detail[:180]) from exc
        _RUNTIME["connected"] = True
        _RUNTIME["bot_username"] = str(me.get("username") or "") if isinstance(me, dict) else ""
        _RUNTIME["last_error"] = ""
        return {"ok": True, "bot_username": _RUNTIME["bot_username"], "chat_id": chat_id}

    @router.post("/config")
    async def save_config(request: Request):
        write_guard(request)
        body = json_body(await request.json())
        token = str(body.get("token") or "").strip()
        if token:
            await asyncio.to_thread(_save_token, token)
        if "enabled" in body:
            await asyncio.to_thread(_set_enabled, body.get("enabled") is True)
        return _public_status()

    @router.post("/enabled")
    async def enabled(request: Request):
        write_guard(request)
        body = json_body(await request.json())
        await asyncio.to_thread(_set_enabled, body.get("enabled") is True)
        return _public_status()

    @router.delete("/config")
    async def remove_config(request: Request):
        write_guard(request)
        data = _read_config()
        data["token"] = ""
        data["bot_username"] = ""
        data["enabled"] = False
        data["offset"] = 0
        data["pending_pairings"] = []
        data["allowed_chats"] = []
        data["subscriptions"] = []
        _write_config(data)
        _RUNTIME["connected"] = False
        _RUNTIME["bot_username"] = ""
        _RUNTIME["last_error"] = ""
        return _public_status()

    @router.post("/pairings/{pairing_id}/approve")
    async def approve(pairing_id: str, request: Request):
        write_guard(request)
        result = await asyncio.to_thread(_approve_and_notify, pairing_id)
        return {"connection": result, **_public_status()}

    @router.post("/pairings/{pairing_id}/reject")
    async def reject(pairing_id: str, request: Request):
        write_guard(request)
        data = _read_config()
        data["pending_pairings"] = [item for item in _pairings(data) if item.get("id") != pairing_id]
        _write_config(data)
        return _public_status()

    @router.post("/connections/{chat_id}/subscription")
    async def update_subscription(chat_id: str, request: Request):
        write_guard(request)
        allowed_ids = {item["chat_id"] for item in _allowed_chats()}
        if chat_id not in allowed_ids:
            raise HTTPException(404, "Approved monitoring chat not found.")
        body = json_body(await request.json())
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            raise HTTPException(400, "Subscription switch must be true or false.")
        _set_subscription(chat_id, enabled)
        return _public_status()

    @router.delete("/connections/{chat_id}")
    async def remove_connection(chat_id: str, request: Request):
        write_guard(request)
        _remove_connection(chat_id)
        return _public_status()

    return router


def register_monitoring_bot(
    app: FastAPI,
    require_auth: Callable[[Request], None],
    require_post_origin: Callable[[Request], None],
    json_body: Callable[[Any], dict[str, Any]],
) -> None:
    app.include_router(build_monitoring_bot_router(require_auth, require_post_origin, json_body))

    @app.on_event("startup")
    async def _start_monitoring_bot() -> None:
        _TASKS.clear()
        _TASKS.append(asyncio.create_task(_poll_loop(), name="nexthira-monitoring-bot"))
        _TASKS.append(asyncio.create_task(_alert_loop(), name="nexthira-monitoring-alerts"))

    @app.on_event("shutdown")
    async def _stop_monitoring_bot() -> None:
        for task in _TASKS:
            task.cancel()
        if _TASKS:
            await asyncio.gather(*_TASKS, return_exceptions=True)
        _TASKS.clear()
