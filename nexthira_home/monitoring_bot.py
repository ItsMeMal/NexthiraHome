from __future__ import annotations

import socket
import time
from datetime import datetime, timezone
from typing import Any

import psutil

from . import mobile_runtime, monitoring, os_compat


COMMANDS = {
    "/start", "/help", "/status", "/cpu", "/ram", "/disk", "/temperature",
    "/battery", "/sensors", "/network", "/services", "/alerts", "/uptime",
    "/subscribe", "/unsubscribe",
}


def parse_command(message: str) -> tuple[str, str] | None:
    text = str(message or "").strip()
    if not text.startswith("/"):
        return None
    parts = text.split(maxsplit=1)
    command = parts[0].split("@", 1)[0].lower()
    if command not in COMMANDS:
        return None
    return command, parts[1].strip() if len(parts) > 1 else ""


def help_message() -> str:
    return (
        "NexthiraHome Monitoring Bot\n\n"
        "Status & metrics\n"
        "/status — CPU, RAM, disk, temperature and uptime\n"
        "/cpu — CPU usage\n"
        "/ram — memory usage\n"
        "/disk — root filesystem usage\n"
        "/temperature — available thermal reading\n"
        "/battery — Android battery details\n"
        "/sensors — one on-demand Android sensor sample\n"
        "/network — network interfaces and IPv4 addresses\n"
        "/services — systemd/OpenRC service status\n"
        "/alerts — active and recent monitoring alerts\n"
        "/uptime — system uptime\n\n"
        "Notifications\n"
        "/subscribe — receive monitoring alert and recovery messages\n"
        "/unsubscribe — stop monitoring notifications\n\n"
        "Pairing and notification access are controlled by the NexthiraHome dashboard. "
        "Commands are read-only; the bot cannot run shell commands or control the device."
    )


def _format_bytes(value: float) -> str:
    number = float(value)
    units = ("B", "KB", "MB", "GB", "TB")
    for unit in units:
        if number < 1024 or unit == units[-1]:
            return f"{number:.1f} {unit}" if unit != "B" else f"{number:.0f} B"
        number /= 1024
    return f"{number:.1f} TB"


def _format_uptime(seconds: float) -> str:
    total = max(0, int(seconds))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, _ = divmod(remainder, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def _uptime_seconds() -> float:
    return max(0.0, time.time() - psutil.boot_time())


def _metric_sample() -> dict[str, Any]:
    return monitoring.collect_sample()


def _cpu_report() -> str:
    value = _metric_sample()["cpu"]
    return f"CPU usage: {value:.1f}%"


def _ram_report() -> str:
    memory = psutil.virtual_memory()
    return (
        f"RAM usage: {memory.percent:.1f}%\n"
        f"Used: {_format_bytes(memory.used)} / {_format_bytes(memory.total)}\n"
        f"Available: {_format_bytes(memory.available)}"
    )


def _disk_report() -> str:
    disk = psutil.disk_usage("/")
    return (
        f"Root filesystem: {disk.percent:.1f}% used\n"
        f"Used: {_format_bytes(disk.used)} / {_format_bytes(disk.total)}\n"
        f"Free: {_format_bytes(disk.free)}"
    )


def _temperature_report() -> str:
    value = monitoring.temperature()
    if value is None:
        return "Temperature: sensor unavailable. No readable thermal sensor was exposed by this device."
    return f"Temperature: {value:.1f} °C"


def _uptime_report() -> str:
    try:
        return f"System uptime: {_format_uptime(_uptime_seconds())}"
    except (OSError, ValueError):
        return "System uptime: unavailable on this runtime."


def _status_report() -> str:
    sample = _metric_sample()
    try:
        uptime = _format_uptime(_uptime_seconds())
    except (OSError, ValueError):
        uptime = "unavailable"
    temperature = (
        f"{sample['temperature']:.1f} °C"
        if sample.get("temperature") is not None
        else "unavailable"
    )
    return (
        f"{socket.gethostname()} · NexthiraHome\n"
        f"Uptime: {uptime}\n"
        f"CPU: {sample['cpu']:.1f}%\n"
        f"RAM: {sample['memory']:.1f}%\n"
        f"Disk (/): {sample['disk']:.1f}%\n"
        f"Temperature: {temperature}"
    )


def _battery_report() -> str:
    if not mobile_runtime.is_termux():
        return "Battery telemetry is currently available only when NexthiraHome runs in Android/Termux mode."
    battery = mobile_runtime.read_battery_status()
    if not battery.get("available"):
        return "Battery telemetry unavailable: " + str(battery.get("message") or "Termux:API did not return data.")
    lines = ["Android battery"]
    fields = (
        ("percentage", "Charge", "%"),
        ("temperature_c", "Temperature", " °C"),
        ("voltage_mv", "Voltage", " mV"),
        ("current_ma", "Current", " mA"),
        ("health", "Health", ""),
        ("status", "Status", ""),
        ("plugged", "Power source", ""),
        ("cycle_count", "Cycle count", ""),
    )
    for key, label, unit in fields:
        value = battery.get(key)
        if value is not None and value != "—":
            lines.append(f"{label}: {value}{unit}")
    return "\n".join(lines)


def _sensors_report() -> str:
    if not mobile_runtime.is_termux():
        return "Hardware sensor sampling is currently supported on Android/Termux devices."
    sample = mobile_runtime.read_device_sensor_sample()
    if not sample.get("available"):
        return "Sensor sample unavailable: " + str(sample.get("message") or "Termux:API did not return data.")
    readings = sample.get("sensors") if isinstance(sample.get("sensors"), list) else []
    if not readings:
        return "No sensor readings were returned by Android on this sample."
    lines = [f"Android sensor sample · {len(readings)} readings"]
    for item in readings[:10]:
        values = ", ".join(str(value) for value in item.get("values", [])[:4])
        unit = str(item.get("unit") or "").strip()
        suffix = f" {unit}" if unit else ""
        lines.append(f"• {str(item.get('name') or 'Sensor')[:48]}: {values}{suffix}")
    if len(readings) > 10:
        lines.append(f"…and {len(readings) - 10} more. Open the dashboard for details.")
    lines.append("This is a one-shot sample; continuous sensor polling is disabled.")
    return "\n".join(lines)


def _network_report() -> str:
    interfaces = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    rows = []
    for name, addresses in interfaces.items():
        if name == "lo":
            continue
        ipv4 = []
        for address in addresses:
            if address.family == socket.AF_INET and address.address:
                ipv4.append(address.address)
        if not ipv4 and name not in stats:
            continue
        state = "up" if stats.get(name) and stats[name].isup else "down"
        address_text = ", ".join(ipv4) if ipv4 else "no IPv4"
        rows.append(f"• {name} ({state}): {address_text}")
    if not rows:
        return "Network interfaces: no readable non-loopback interfaces were found."
    return "Network interfaces\n" + "\n".join(rows[:8])


def _services_report() -> str:
    environment = os_compat.detect_environment()
    capability = environment.get("capabilities", {}).get("service_management", {})
    if not capability.get("supported"):
        reason = capability.get("reason") or "No supported service manager is active."
        return "Service status unavailable: " + str(reason)
    try:
        services = os_compat.list_services()
    except Exception as exc:
        return "Could not read service status: " + str(exc)[:180]
    if not services:
        return "No services were returned by the active service manager."
    active = [item for item in services if item.get("active") == "active"]
    inactive = [item for item in services if item.get("active") != "active"]
    lines = [f"Services: {len(active)} active · {len(inactive)} inactive"]
    for item in (active[:8] + inactive[:4]):
        lines.append(f"• {item.get('name', 'unknown')}: {item.get('active', 'unknown')} ({item.get('sub', 'unknown')})")
    remaining = max(0, len(active) - 8) + max(0, len(inactive) - 4)
    if remaining:
        lines.append(f"…and {remaining} more services.")
    return "\n".join(lines)


def _alerts_report() -> str:
    data = monitoring.read_monitoring(24)
    alerts = data.get("alerts") if isinstance(data.get("alerts"), list) else []
    active = [item for item in alerts if item.get("resolved_at") is None]
    recent = [item for item in alerts if item.get("resolved_at") is not None][:3]
    if not active:
        lines = ["No active monitoring alerts."]
    else:
        lines = [f"Active monitoring alerts: {len(active)}"]
        for item in active[:8]:
            lines.append(
                f"• #{item['id']} {item['metric']}: {float(item['value']):.1f} "
                f"(threshold {float(item['threshold']):.1f})"
            )
    if recent:
        lines.append("\nRecently recovered:")
        for item in recent:
            lines.append(f"• #{item['id']} {item['metric']} — recovered")
    return "\n".join(lines)


def build_response(command: str, arguments: str = "") -> str:
    if command in {"/start", "/help"}:
        return help_message()
    if command == "/status":
        return _status_report()
    if command == "/cpu":
        return _cpu_report()
    if command == "/ram":
        return _ram_report()
    if command == "/disk":
        return _disk_report()
    if command == "/temperature":
        return _temperature_report()
    if command == "/battery":
        return _battery_report()
    if command == "/sensors":
        return _sensors_report()
    if command == "/network":
        return _network_report()
    if command == "/services":
        return _services_report()
    if command == "/alerts":
        return _alerts_report()
    if command == "/uptime":
        return _uptime_report()
    return help_message()


def pending_alert_deliveries(recipient_key: str, hours: int = 24) -> list[dict[str, Any]]:
    cutoff = time.time() - max(1, min(int(hours), 168)) * 3600
    db = monitoring.connect()
    try:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS bot_alert_deliveries (
                alert_id INTEGER NOT NULL,
                recipient_key TEXT NOT NULL,
                event_type TEXT NOT NULL,
                sent_at REAL NOT NULL,
                PRIMARY KEY(alert_id, recipient_key, event_type)
            )
            """
        )
        raised = [
            dict(row)
            for row in db.execute(
                """
                SELECT a.id, a.metric, a.value, a.threshold, a.ts, a.resolved_at,
                       'raised' AS event_type
                FROM alerts a
                WHERE a.ts >= ? AND a.resolved_at IS NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM bot_alert_deliveries d
                    WHERE d.alert_id = a.id AND d.recipient_key = ? AND d.event_type = 'raised'
                  )
                ORDER BY a.ts ASC LIMIT 20
                """,
                (cutoff, recipient_key),
            )
        ]
        recovered = [
            dict(row)
            for row in db.execute(
                """
                SELECT a.id, a.metric, a.value, a.threshold, a.ts, a.resolved_at,
                       'recovered' AS event_type
                FROM alerts a
                WHERE a.resolved_at IS NOT NULL AND a.resolved_at >= ?
                  AND EXISTS (
                    SELECT 1 FROM bot_alert_deliveries sent
                    WHERE sent.alert_id = a.id AND sent.recipient_key = ? AND sent.event_type = 'raised'
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM bot_alert_deliveries d
                    WHERE d.alert_id = a.id AND d.recipient_key = ? AND d.event_type = 'recovered'
                  )
                ORDER BY a.resolved_at ASC LIMIT 20
                """,
                (cutoff, recipient_key, recipient_key),
            )
        ]
        db.commit()
        return sorted(raised + recovered, key=lambda item: float(item.get("ts") or 0))[:20]
    finally:
        db.close()


def mark_alert_delivered(alert_id: int, recipient_key: str, event_type: str) -> None:
    if event_type not in {"raised", "recovered"}:
        raise ValueError("Unsupported monitoring alert event.")
    db = monitoring.connect()
    try:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS bot_alert_deliveries (
                alert_id INTEGER NOT NULL,
                recipient_key TEXT NOT NULL,
                event_type TEXT NOT NULL,
                sent_at REAL NOT NULL,
                PRIMARY KEY(alert_id, recipient_key, event_type)
            )
            """
        )
        db.execute(
            """
            INSERT OR IGNORE INTO bot_alert_deliveries(alert_id, recipient_key, event_type, sent_at)
            VALUES(?,?,?,?)
            """,
            (int(alert_id), recipient_key, event_type, time.time()),
        )
        db.commit()
    finally:
        db.close()


def format_alert_notification(alert: dict[str, Any]) -> str:
    metric = str(alert.get("metric") or "metric")
    value = float(alert.get("value") or 0)
    threshold = float(alert.get("threshold") or 0)
    if alert.get("event_type") == "recovered":
        return (
            f"✅ Monitoring recovered\n{metric}: {value:.1f} "
            f"(threshold {threshold:.1f}). The metric is back below its threshold."
        )
    return (
        f"⚠️ Monitoring alert\n{metric}: {value:.1f} "
        f"(threshold {threshold:.1f}). Check NexthiraHome for details."
    )
