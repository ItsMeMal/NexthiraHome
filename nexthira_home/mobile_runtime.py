from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import shlex
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

from . import os_compat

_DATA_DIR = Path(os.environ.get("NEXTHIRA_DATA_DIR", str(Path.home() / ".local/share/nexthira-home")))
SETTINGS_FILE = Path(os.environ.get("NEXTHIRA_MOBILE_SETTINGS_FILE", str(_DATA_DIR / "mobile-settings.json")))
BOOT_SCRIPT = Path(os.environ.get("NEXTHIRA_TERMUX_BOOT_SCRIPT", str(Path.home() / ".termux/boot/nexthira-home")))
THERMAL_ROOT = Path(os.environ.get("NEXTHIRA_ANDROID_THERMAL_ROOT", "/sys/class/thermal"))
LOCAL_HOST = "127.0.0.1"
WIFI_INTERFACE_PREFIXES = ("wlan", "swlan", "ap", "eth", "en")


def is_termux() -> bool:
    return bool(os_compat.detect_environment().get("is_termux"))


def _read_settings() -> dict[str, Any]:
    try:
        value = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    mode = value.get("network_mode")
    return {"network_mode": mode if mode in {"local", "lan"} else "local"}


def _write_settings(values: dict[str, Any]) -> dict[str, Any]:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = SETTINGS_FILE.with_name(SETTINGS_FILE.name + ".tmp")
    temporary.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(SETTINGS_FILE)
    return values


def network_mode() -> str:
    return str(_read_settings()["network_mode"])


def get_private_lan_ipv4() -> str | None:
    """Return a private IPv4 address from Wi-Fi, hotspot, or Ethernet interfaces only."""
    candidates: list[tuple[int, str]] = []
    try:
        interfaces = psutil.net_if_addrs()
    except Exception:
        return None

    for interface, addresses in interfaces.items():
        name = interface.lower()
        if not name.startswith(WIFI_INTERFACE_PREFIXES):
            continue
        rank = 0 if name == "wlan0" else 1 if name.startswith("wlan") else 2 if name.startswith("ap") else 3
        for address in addresses:
            if address.family != socket.AF_INET:
                continue
            try:
                parsed = ipaddress.ip_address(address.address)
            except ValueError:
                continue
            if parsed.is_private and not parsed.is_loopback and not parsed.is_link_local:
                candidates.append((rank, str(parsed)))

    candidates.sort()
    return candidates[0][1] if candidates else None


def resolve_bind_host() -> str:
    """Bind Termux to localhost by default, or one private Wi-Fi/Ethernet address."""
    if not is_termux():
        return os.environ.get("NEXTHIRA_HOST", LOCAL_HOST)
    if network_mode() == "local":
        return LOCAL_HOST
    return get_private_lan_ipv4() or LOCAL_HOST


def configure_network_mode(mode: Any) -> dict[str, Any]:
    if not is_termux():
        raise ValueError("Pengaturan server Android hanya tersedia di Termux.")
    if not isinstance(mode, str) or mode not in {"local", "lan"}:
        raise ValueError("Mode jaringan harus local atau lan.")
    lan_ip = get_private_lan_ipv4()
    if mode == "lan" and not lan_ip:
        raise ValueError("Tidak menemukan alamat IPv4 privat pada Wi-Fi/Ethernet. Hubungkan HP ke jaringan lokal terlebih dahulu.")
    _write_settings({"network_mode": mode})
    desired_host = lan_ip if mode == "lan" else LOCAL_HOST
    active_host = os.environ.get("NEXTHIRA_HOST", LOCAL_HOST)
    return {
        "network_mode": mode,
        "desired_host": desired_host,
        "restart_required": desired_host != active_host,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if value.count(",") == 1 and "." not in value:
            value = value.replace(",", ".")
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def read_battery_status() -> dict[str, Any]:
    executable = shutil.which("termux-battery-status")
    if not executable:
        return {
            "available": False,
            "message": "Pasang paket termux-api dan aplikasi pendamping Termux:API untuk membaca baterai.",
        }
    try:
        result = subprocess.run(
            [executable], capture_output=True, text=True, timeout=5, check=False
        )
    except subprocess.TimeoutExpired:
        return {"available": False, "message": "Termux:API tidak merespons dalam 5 detik."}
    except OSError as exc:
        return {"available": False, "message": f"Gagal menjalankan Termux:API: {exc}"}
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "Termux:API gagal membaca baterai.").strip()
        return {"available": False, "message": detail[:240]}
    try:
        raw = json.loads(result.stdout)
    except (TypeError, json.JSONDecodeError):
        return {"available": False, "message": "Termux:API mengembalikan data baterai yang tidak valid."}
    if not isinstance(raw, dict):
        return {"available": False, "message": "Format data baterai tidak dikenali."}

    percentage = _number(raw.get("percentage", raw.get("level")))
    temperature = _number(raw.get("temperature"))
    voltage = _number(raw.get("voltage"))
    current = _number(raw.get("current"))
    cycle = _number(raw.get("cycle"))
    return {
        "available": True,
        "source": "Termux:API",
        "percentage": int(percentage) if percentage is not None and 0 <= percentage <= 100 else None,
        "temperature_c": round(temperature, 1) if temperature is not None and -40 <= temperature <= 120 else None,
        "voltage_mv": int(voltage) if voltage is not None and 0 < voltage <= 100000 else None,
        "current_ma": round(current / 1000, 1) if current is not None and abs(current) <= 100000000 else None,
        "health": str(raw.get("health") or "—")[:40],
        "status": str(raw.get("status") or "—")[:40],
        "plugged": str(raw.get("plugged") or "—")[:40],
        "technology": str(raw.get("technology") or "—")[:40],
        "cycle_count": int(cycle) if cycle is not None and 0 <= cycle <= 100000 else None,
        "present": raw.get("present") if isinstance(raw.get("present"), bool) else None,
        "plugged": str(raw.get("plugged") or "—")[:40],
        "technology": str(raw.get("technology") or "—")[:40],
    }


def _termux_json_command(command_name: str, args: list[str], timeout: int = 8) -> tuple[Any | None, str | None]:
    executable = shutil.which(command_name)
    if not executable:
        return None, "Install paket termux-api dan aplikasi pendamping Termux:API yang cocok."
    try:
        result = subprocess.run(
            [executable, *args], capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return None, f"{command_name} tidak merespons dalam {timeout} detik."
    except OSError as exc:
        return None, f"Gagal menjalankan {command_name}: {exc}"
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or f"{command_name} gagal.").strip()
        return None, detail[:240]
    try:
        payload = json.loads(result.stdout)
    except (TypeError, json.JSONDecodeError):
        return None, f"{command_name} mengembalikan JSON yang tidak valid."
    if isinstance(payload, dict):
        api_error = payload.get("error") or payload.get("API_ERROR")
        if api_error:
            return None, str(api_error)[:240]
    return payload, None


def _sensor_payload_items(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return []
    for key in ("sensors", "data", "results", "result"):
        nested = payload.get(key)
        if isinstance(nested, list):
            return nested
        if isinstance(nested, dict):
            return [
                ({"name": name, **value} if isinstance(value, dict) else {"name": name, "values": value})
                for name, value in nested.items()
            ]
    if any(key in payload for key in ("name", "sensorName", "stringType", "values", "value")):
        return [payload]
    items = []
    for name, value in payload.items():
        if isinstance(value, dict):
            item = dict(value)
            item.setdefault("name", name)
        else:
            item = {"name": name, "values": value}
        items.append(item)
    return items


def _sensor_name(item: Any) -> str:
    if isinstance(item, str):
        return item[:120]
    if not isinstance(item, dict):
        return "Unknown sensor"
    value = item.get("name") or item.get("sensorName") or item.get("stringType") or item.get("type")
    return str(value or "Unknown sensor")[:120]


def _sensor_unit(name: str) -> str:
    value = name.lower()
    if any(key in value for key in ("accelerometer", "linear acceleration", "gravity")):
        return "m/s²"
    if "gyroscope" in value or "gyro" in value:
        return "rad/s"
    if "magnetic" in value or "magnetometer" in value:
        return "µT"
    if "pressure" in value or "barometer" in value:
        return "hPa"
    if "light" in value or "illuminance" in value:
        return "lx"
    if "proximity" in value:
        return "cm"
    if "humidity" in value:
        return "%"
    if "temperature" in value:
        return "°C"
    if "orientation" in value or "rotation" in value:
        return "° / unitless"
    if "step" in value:
        return "steps"
    if "heart" in value:
        return "bpm"
    return ""


def _normalize_sensor_inventory_item(item: Any) -> dict[str, Any] | None:
    if isinstance(item, str):
        return {"name": item[:120], "vendor": "", "sensor_type": "", "resolution": None, "power_ma": None, "min_delay_us": None, "max_delay_us": None}
    if not isinstance(item, dict):
        return None
    name = _sensor_name(item)
    if name == "Unknown sensor":
        return None
    def numeric(*keys: str) -> float | None:
        for key in keys:
            result = _number(item.get(key))
            if result is not None:
                return result
        return None
    return {
        "name": name,
        "vendor": str(item.get("vendor") or "")[:100],
        "sensor_type": str(item.get("stringType") or item.get("type") or "")[:80],
        "resolution": numeric("resolution"),
        "power_ma": numeric("power"),
        "min_delay_us": numeric("minDelay", "min_delay"),
        "max_delay_us": numeric("maxDelay", "max_delay"),
    }


def read_device_sensor_inventory() -> dict[str, Any]:
    payload, error = _termux_json_command("termux-sensor", ["-l"])
    if error:
        return {"available": False, "count": 0, "sensors": [], "message": error}
    sensors = []
    for item in _sensor_payload_items(payload):
        normalized = _normalize_sensor_inventory_item(item)
        if normalized:
            sensors.append(normalized)
    return {
        "available": True,
        "source": "Android SensorManager via Termux:API",
        "count": len(sensors),
        "sensors": sensors,
        "message": "" if sensors else "Android tidak melaporkan sensor yang dapat dibaca.",
    }


def _normalize_sensor_reading(item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict):
        return None
    name = _sensor_name(item)
    raw_values = item.get("values", item.get("value", item.get("data")))
    if isinstance(raw_values, dict):
        raw_values = list(raw_values.values())
    elif not isinstance(raw_values, list):
        raw_values = [raw_values] if raw_values is not None else []
    values = []
    for value in raw_values[:8]:
        number = _number(value)
        if number is not None:
            values.append(round(number, 6))
    if not values:
        return None
    accuracy = item.get("accuracy")
    if isinstance(accuracy, (str, int, float)) and not isinstance(accuracy, bool):
        accuracy = str(accuracy)[:32]
    else:
        accuracy = None
    return {"name": name, "values": values, "unit": _sensor_unit(name), "accuracy": accuracy}


def read_device_sensor_sample() -> dict[str, Any]:
    # A one-shot sample is requested only after the user presses the dashboard button.
    # Termux warns that continuously listening to all sensors can affect battery life.
    payload, error = _termux_json_command("termux-sensor", ["-a", "-n", "1"], timeout=15)
    if error:
        return {"available": False, "count": 0, "sensors": [], "message": error}
    readings = []
    for item in _sensor_payload_items(payload):
        normalized = _normalize_sensor_reading(item)
        if normalized:
            readings.append(normalized)
    return {
        "available": True,
        "source": "Termux:API",
        "sampled_at": time.time(),
        "count": len(readings),
        "sensors": readings,
        "message": "" if readings else "Sensor belum mengirim data pada pemindaian ini.",
    }


def read_android_thermal_zones() -> list[dict[str, Any]]:
    zones = []
    try:
        paths = sorted(THERMAL_ROOT.glob("thermal_zone*"))
    except OSError:
        return zones
    for zone in paths:
        try:
            kind = (zone / "type").read_text(encoding="utf-8", errors="replace").strip() or zone.name
            raw = _number((zone / "temp").read_text(encoding="utf-8", errors="replace").strip())
        except OSError:
            continue
        if raw is None:
            continue
        temperature = raw / 1000 if abs(raw) > 1000 else raw
        if not -40 <= temperature <= 150:
            continue
        zones.append({"name": kind[:100], "temperature_c": round(temperature, 1)})
    return zones


def configure_boot_autostart(enabled: Any, wake_lock: Any = False) -> dict[str, Any]:
    if not is_termux():
        raise ValueError("Autostart Android hanya tersedia di Termux.")
    if not isinstance(enabled, bool) or not isinstance(wake_lock, bool):
        raise ValueError("Pilihan autostart dan wake lock harus berupa boolean.")

    if not enabled:
        try:
            BOOT_SCRIPT.unlink()
        except FileNotFoundError:
            pass
        return {"enabled": False, "wake_lock": False, "script": str(BOOT_SCRIPT)}

    BOOT_SCRIPT.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(BOOT_SCRIPT.parent, 0o700)
    except OSError:
        pass
    prefix = Path(os.environ.get("PREFIX", "/data/data/com.termux/files/usr"))
    launcher = prefix / "bin" / "nexthira-home"
    lines = [
        "#!/data/data/com.termux/files/usr/bin/sh",
        "set -eu",
    ]
    if wake_lock:
        lines.extend([
            "if command -v termux-wake-lock >/dev/null 2>&1; then",
            "  termux-wake-lock || true",
            "fi",
        ])
    lines.append(f"exec {shlex.quote(str(launcher))} start")
    BOOT_SCRIPT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(BOOT_SCRIPT, 0o700)
    return {"enabled": True, "wake_lock": wake_lock, "script": str(BOOT_SCRIPT)}


def get_mobile_status() -> dict[str, Any]:
    if not is_termux():
        return {"mobile": False}

    mode = network_mode()
    lan_ip = get_private_lan_ipv4()
    desired_host = resolve_bind_host()
    active_host = os.environ.get("NEXTHIRA_HOST", LOCAL_HOST)
    port = os.environ.get("NEXTHIRA_PORT", "8787")
    try:
        port_number = max(1, min(65535, int(port)))
    except (TypeError, ValueError):
        port_number = 8787
    restart_required = desired_host != active_host
    if mode == "lan" and lan_ip:
        network_message = (
            "Mode LAN tersimpan. Restart NexthiraHome untuk menerapkan alamat Wi-Fi."
            if restart_required
            else "Dashboard terikat ke alamat privat Wi-Fi/Ethernet saat ini."
        )
        lan_url = f"http://{lan_ip}:{port_number}"
    elif mode == "lan":
        network_message = "Tidak ada alamat IPv4 privat Wi-Fi/Ethernet. Server tetap lokal sampai HP tersambung ke jaringan."
        lan_url = None
    else:
        network_message = "Akses dibatasi ke HP ini. Pilih Wi-Fi / LAN privat untuk mengizinkan perangkat satu jaringan."
        lan_url = None

    try:
        boot_text = BOOT_SCRIPT.read_text(encoding="utf-8")
        boot_enabled = True
    except OSError:
        boot_text = ""
        boot_enabled = False

    return {
        "mobile": True,
        "network_mode": mode,
        "listen_host": active_host,
        "desired_host": desired_host,
        "lan_ip": lan_ip,
        "lan_url": lan_url,
        "active_url": f"http://{active_host}:{port_number}",
        "restart_required": restart_required,
        "network_message": network_message,
        "boot_enabled": boot_enabled,
        "wake_lock_enabled": boot_enabled and "termux-wake-lock" in boot_text,
        "boot_script": str(BOOT_SCRIPT),
        "battery": read_battery_status(),
        "hardware_sensors": read_device_sensor_inventory(),
        "thermal_zones": read_android_thermal_zones(),
        "termux_api_command_available": bool(shutil.which("termux-battery-status")),
        "termux_sensor_command_available": bool(shutil.which("termux-sensor")),
    }


def build_mobile_router(
    require_auth: Any,
    require_post_origin: Any,
    json_body: Any,
):
    from fastapi import APIRouter, HTTPException, Request

    router = APIRouter(prefix="/api/mobile")

    @router.get("/status")
    async def mobile_status(request: Request):
        require_auth(request)
        return await asyncio.to_thread(get_mobile_status)

    @router.get("/sensors")
    async def mobile_sensor_sample(request: Request):
        require_auth(request)
        return await asyncio.to_thread(read_device_sensor_sample)

    @router.post("/network")
    async def mobile_network(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        try:
            result = await asyncio.to_thread(configure_network_mode, body.get("mode"))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"ok": True, **result}

    @router.post("/boot")
    async def mobile_boot(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        try:
            result = await asyncio.to_thread(
                configure_boot_autostart,
                body.get("enabled"),
                body.get("wake_lock", False),
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"ok": True, **result}

    return router
