from __future__ import annotations

import asyncio
import os
import sqlite3
import time
import math
import re

import psutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

POWER_CAP_ROOT = Path(os.environ.get("NEXTHIRA_POWERCAP_ROOT", "/sys/class/powercap"))
HWMON_ROOT = Path(os.environ.get("NEXTHIRA_HWMON_ROOT", "/sys/class/hwmon"))
DEVICE_TREE_ROOT = Path(os.environ.get("NEXTHIRA_DEVICE_TREE_ROOT", "/proc/device-tree"))
CPUINFO_FILE = Path(os.environ.get("NEXTHIRA_CPUINFO_FILE", "/proc/cpuinfo"))
DEVICE_TREE_FALLBACK_ROOT = Path(os.environ.get("NEXTHIRA_DEVICE_TREE_FALLBACK_ROOT", "/sys/firmware/devicetree/base"))
SOC0_ROOT = Path(os.environ.get("NEXTHIRA_SOC0_ROOT", "/sys/devices/soc0"))
ARMBIAN_BOOT_DIR = Path(os.environ.get("NEXTHIRA_ARMBIAN_BOOT_DIR", "/boot"))
PROC_CMDLINE_FILE = Path(os.environ.get("NEXTHIRA_PROC_CMDLINE_FILE", "/proc/cmdline"))

# Reference profile for the FiberHome HG680P / Amlogic S905X class.
# It is a lightweight-use estimate, not a guaranteed maximum or an electrical measurement.
AUTO_POWER_PROFILES = {
    "amlogic-s905x-reference": {
        "name": "HG680P / Amlogic S905X",
        "idle_watts": 2.5,
        "peak_watts": 5.0,
        "confidence": "low",
        "note": (
            "Preset referensi S905X: sekitar 2–3 W saat idle dan mendekati 5 W "
            "pada beban layanan ringan. Varian board, adaptor, dan periferal dapat mengubah hasil."
        ),
    }
}
_DEFAULT_DB = (
    Path("/var/lib/nexthira-home/power.sqlite3")
    if hasattr(os, "geteuid") and os.geteuid() == 0
    else Path.home() / ".local/share/nexthira-home/power.sqlite3"
)
DB_FILE = Path(os.environ.get("NEXTHIRA_POWER_DB", str(_DEFAULT_DB)))
SAMPLE_INTERVAL = 30
SAMPLE_RETENTION_DAYS = 90
_power_monitor_task: asyncio.Task | None = None


def _read_text(path: Path) -> str | None:
    try:
        value = path.read_text(encoding="utf-8", errors="replace").strip()
        return value or None
    except OSError:
        return None


def _read_number(path: Path) -> float | None:
    value = _read_text(path)
    if value is None:
        return None
    try:
        number = float(value)
        return number if number >= 0 else None
    except ValueError:
        return None


def detect_auto_power_profile() -> dict[str, Any] | None:
    """Identify HG680P / S905X from Linux device tree and common Armbian board metadata."""
    identity_paths: list[Path] = []
    for root in dict.fromkeys((DEVICE_TREE_ROOT, DEVICE_TREE_FALLBACK_ROOT)):
        identity_paths.extend((root / "model", root / "compatible"))

    identity_paths.extend(
        SOC0_ROOT / name for name in ("machine", "family", "soc_id", "revision")
    )
    identity_paths.extend((
        CPUINFO_FILE,
        ARMBIAN_BOOT_DIR / "armbianEnv.txt",
        ARMBIAN_BOOT_DIR / "uEnv.txt",
        ARMBIAN_BOOT_DIR / "boot.ini",
        ARMBIAN_BOOT_DIR / "extlinux" / "extlinux.conf",
        PROC_CMDLINE_FILE,
    ))

    identity_parts = [_read_text(path) or "" for path in identity_paths]
    identity = " ".join(identity_parts).replace("\\x00", " ").lower()
    normalized = re.sub(r"[^a-z0-9]+", " ", identity)
    tokens = set(normalized.split())

    has_hg680p = "hg680p" in normalized.replace(" ", "")
    has_s905x = "s905x" in tokens
    has_p212 = "p212" in tokens
    has_gxl = "gxl" in tokens
    has_amlogic = "amlogic" in tokens or "meson" in tokens
    conflicting_soc = any(name in tokens for name in ("s905d", "s905w", "s912"))

    # Armbian's HG680P board uses the meson-gxl-s905x-p212 DTB. Some kernels
    # expose only compatible strings, while others expose the model or selected DTB.
    is_s905x_p212 = has_p212 and has_gxl and has_amlogic and not conflicting_soc
    if not (has_hg680p or has_s905x or is_s905x_p212):
        return None

    profile = dict(AUTO_POWER_PROFILES["amlogic-s905x-reference"])
    if has_hg680p:
        hardware_match = "FiberHome HG680P"
    elif has_s905x and has_p212:
        hardware_match = "Amlogic S905X / P212"
    elif has_s905x:
        hardware_match = "Amlogic S905X"
    else:
        hardware_match = "Amlogic GXL / P212 (S905X board profile)"
    profile.update({
        "id": "amlogic-s905x-reference",
        "source": "automatic",
        "hardware_match": hardware_match,
    })
    return profile


def discover_power_sources() -> list[dict[str, Any]]:
    """Discover independent Linux power readings without assuming they cover the whole host."""
    sources: list[dict[str, Any]] = []

    # Only top-level powercap domains are considered. Nested RAPL domains such as
    # core/uncore/DRAM can overlap with their parent package counter.
    try:
        energy_paths = sorted(POWER_CAP_ROOT.glob("*/energy_uj"))
    except OSError:
        energy_paths = []
    for energy_path in energy_paths:
        domain = energy_path.parent
        raw_value = _read_number(energy_path)
        if raw_value is None:
            continue
        domain_name = _read_text(domain / "name") or domain.name
        max_range = _read_number(domain / "max_energy_range_uj")
        domain_lower = domain_name.lower()
        package_scope = any(token in domain_lower for token in ("package", "pkg", "soc"))
        sources.append({
            "id": f"powercap:{domain.name}",
            "label": f"Powercap · {domain_name}",
            "provider": "Linux powercap",
            "kind": "energy_counter",
            "scope": "CPU / SoC package" if package_scope else "Powercap domain (hardware-specific)",
            "raw_value": raw_value,
            "max_range": max_range,
        })

    try:
        hwmon_dirs = sorted(HWMON_ROOT.glob("hwmon*"))
    except OSError:
        hwmon_dirs = []
    for hwmon_dir in hwmon_dirs:
        device_name = _read_text(hwmon_dir / "name") or hwmon_dir.name
        try:
            input_paths = sorted(hwmon_dir.glob("power*_input"))
        except OSError:
            input_paths = []
        for input_path in input_paths:
            raw_value = _read_number(input_path)
            if raw_value is None:
                continue
            label_path = hwmon_dir / f"{input_path.stem.removesuffix('_input')}_label"
            label_text = _read_text(label_path)
            sensor_label = label_text or input_path.stem.removesuffix("_input")
            sources.append({
                "id": f"hwmon:{device_name}:{sensor_label}:{hwmon_dir.name}",
                "label": f"{device_name} · {sensor_label}",
                "provider": "Linux hwmon",
                "kind": "instant_power",
                "scope": "Hardware sensor (coverage depends on its driver)",
                "raw_value": raw_value,
                "max_range": None,
            })

    return sources


def _open_database(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    db.executescript("""
        CREATE TABLE IF NOT EXISTS power_state (
            source_id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            provider TEXT NOT NULL,
            kind TEXT NOT NULL,
            scope TEXT NOT NULL,
            last_value REAL,
            last_watts REAL,
            last_ts REAL,
            total_wh REAL NOT NULL DEFAULT 0,
            first_seen REAL NOT NULL,
            last_seen REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS power_samples (
            ts REAL NOT NULL,
            source_id TEXT NOT NULL,
            watts REAL,
            delta_wh REAL NOT NULL DEFAULT 0,
            total_wh REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (ts, source_id)
        );
        CREATE INDEX IF NOT EXISTS idx_power_samples_source_ts
            ON power_samples(source_id, ts);
        CREATE TABLE IF NOT EXISTS power_estimate_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            enabled INTEGER NOT NULL DEFAULT 0,
            idle_watts REAL,
            peak_watts REAL,
            updated_at REAL NOT NULL
        );
    """)
    return db


def connect() -> sqlite3.Connection:
    candidates = [DB_FILE, Path.home() / ".local/share/nexthira-home/power.sqlite3"]
    last_error: Exception | None = None
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        try:
            return _open_database(candidate)
        except (OSError, sqlite3.Error) as exc:
            last_error = exc
    raise RuntimeError(f"Power monitoring storage is unavailable: {last_error}")


def get_estimate_config() -> dict[str, Any]:
    db = connect()
    try:
        row = db.execute("SELECT enabled,idle_watts,peak_watts FROM power_estimate_config WHERE id=1").fetchone()
        if row is None:
            return {"enabled": False, "configured": False, "idle_watts": None, "peak_watts": None}
        idle = float(row["idle_watts"]) if row["idle_watts"] is not None else None
        peak = float(row["peak_watts"]) if row["peak_watts"] is not None else None
        configured = idle is not None and peak is not None and 0 <= idle < peak <= 5000
        return {
            "enabled": bool(row["enabled"]),
            "configured": configured,
            "idle_watts": idle,
            "peak_watts": peak,
        }
    finally:
        db.close()


def resolve_estimate_profile(config: dict[str, Any] | None = None) -> dict[str, Any] | None:
    current = config if config is not None else get_estimate_config()
    if current.get("enabled") is True and current.get("configured") is True:
        return {
            "id": "manual-power-profile",
            "name": "Profil daya manual",
            "idle_watts": float(current["idle_watts"]),
            "peak_watts": float(current["peak_watts"]),
            "confidence": "user-configured",
            "source": "manual",
            "note": "Estimasi memakai profil daya manual yang disimpan pada perangkat ini.",
        }
    return detect_auto_power_profile()


def save_estimate_config(enabled: Any, idle_watts: Any, peak_watts: Any) -> dict[str, Any]:
    if not isinstance(enabled, bool):
        raise ValueError("Status mode estimasi harus berupa boolean.")

    def parse_watts(value: Any, label: str) -> float | None:
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"Nilai {label} tidak valid.")
        if not math.isfinite(number) or number < 0 or number > 5000:
            raise ValueError(f"{label} harus berada di antara 0 dan 5000 Watt.")
        return number

    idle = parse_watts(idle_watts, "daya idle")
    peak = parse_watts(peak_watts, "daya maksimum")
    if (idle is None) != (peak is None):
        raise ValueError("Isi kedua nilai daya, atau kosongkan keduanya.")
    if enabled and (idle is None or peak is None):
        raise ValueError("Isi daya idle dan daya maksimum untuk mengaktifkan estimasi.")
    if idle is not None and peak is not None and peak <= idle:
        raise ValueError("Daya maksimum harus lebih besar daripada daya idle.")

    db = connect()
    try:
        db.execute(
            """
            INSERT INTO power_estimate_config(id,enabled,idle_watts,peak_watts,updated_at)
            VALUES(1,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
                enabled=excluded.enabled,
                idle_watts=excluded.idle_watts,
                peak_watts=excluded.peak_watts,
                updated_at=excluded.updated_at
            """,
            (int(enabled), idle, peak, time.time()),
        )
        db.execute(
            "UPDATE power_state SET last_watts=NULL,last_ts=NULL WHERE source_id=?",
            ("estimate:cpu-load-profile",),
        )
        db.commit()
    finally:
        db.close()
    return get_estimate_config()


def record_estimated_power_sample(now: float | None = None, cpu_percent: float | None = None) -> int:
    timestamp = float(time.time() if now is None else now)
    profile = resolve_estimate_profile()
    if profile is None:
        return 0

    if cpu_percent is None:
        try:
            cpu_percent = float(psutil.cpu_percent(interval=0.1))
        except Exception:
            return 0
    try:
        load = float(cpu_percent)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(load):
        return 0
    load = max(0.0, min(100.0, load))
    idle = float(profile["idle_watts"])
    peak = float(profile["peak_watts"])
    watts = idle + ((peak - idle) * load / 100.0)

    source_id = "estimate:cpu-load-profile"
    profile_name = str(profile.get("name") or "Profil perangkat")
    profile_source = str(profile.get("source") or "reference")
    provider = "Profil otomatis · " + profile_name if profile_source == "automatic" else "Profil manual · " + profile_name
    scope = profile_name + " · estimasi referensi" if profile_source == "automatic" else "Perangkat · profil daya manual (estimasi)"
    db = connect()
    try:
        state = db.execute(
            "SELECT * FROM power_state WHERE source_id=?", (source_id,)
        ).fetchone()
        previous_watts = float(state["last_watts"]) if state and state["last_watts"] is not None else None
        previous_ts = float(state["last_ts"]) if state and state["last_ts"] is not None else None
        total_wh = float(state["total_wh"]) if state else 0.0
        first_seen = float(state["first_seen"]) if state else timestamp
        delta_wh = 0.0
        if previous_watts is not None and previous_ts is not None:
            elapsed = timestamp - previous_ts
            if 0 < elapsed <= SAMPLE_INTERVAL * 4:
                delta_wh = ((previous_watts + watts) / 2) * elapsed / 3600
        total_wh += delta_wh

        db.execute(
            """
            INSERT INTO power_state(
                source_id,label,provider,kind,scope,last_value,last_watts,
                last_ts,total_wh,first_seen,last_seen
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(source_id) DO UPDATE SET
                label=excluded.label,
                provider=excluded.provider,
                kind=excluded.kind,
                scope=excluded.scope,
                last_value=excluded.last_value,
                last_watts=excluded.last_watts,
                last_ts=excluded.last_ts,
                total_wh=excluded.total_wh,
                last_seen=excluded.last_seen
            """,
            (
                source_id,
                "Estimasi konsumsi perangkat · " + profile_name,
                provider,
                "software_estimate",
                scope,
                load,
                watts,
                timestamp,
                total_wh,
                first_seen,
                timestamp,
            ),
        )
        db.execute(
            """
            INSERT OR REPLACE INTO power_samples(ts,source_id,watts,delta_wh,total_wh)
            VALUES(?,?,?,?,?)
            """,
            (timestamp, source_id, watts, delta_wh, total_wh),
        )
        cutoff = timestamp - SAMPLE_RETENTION_DAYS * 86400
        db.execute("DELETE FROM power_samples WHERE ts < ?", (cutoff,))
        db.commit()
    finally:
        db.close()
    return 1


def _read_estimated_power_status(timestamp: float, profile: dict[str, Any]) -> dict[str, Any]:
    source_id = "estimate:cpu-load-profile"
    local_now = datetime.fromtimestamp(timestamp).astimezone()
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    db = connect()
    try:
        state = db.execute(
            "SELECT * FROM power_state WHERE source_id=?", (source_id,)
        ).fetchone()
        today = db.execute(
            "SELECT COALESCE(SUM(delta_wh),0) FROM power_samples WHERE source_id=? AND ts>=?",
            (source_id, day_start),
        ).fetchone()[0]
        month = db.execute(
            "SELECT COALESCE(SUM(delta_wh),0) FROM power_samples WHERE source_id=? AND ts>=?",
            (source_id, month_start),
        ).fetchone()[0]
        watts = float(state["last_watts"]) if state and state["last_watts"] is not None else None
        total_wh = float(state["total_wh"]) if state else 0.0
        first_seen = float(state["first_seen"]) if state else timestamp
        last_seen = float(state["last_seen"]) if state else timestamp
    finally:
        db.close()

    return {
        "available": True,
        "mode": "estimated",
        "estimate_config": get_estimate_config(),
        "estimate_profile": {
            "id": profile.get("id"),
            "name": profile.get("name"),
            "source": profile.get("source"),
            "confidence": profile.get("confidence"),
            "hardware_match": profile.get("hardware_match"),
        },
        "auto_profile": detect_auto_power_profile(),
        "message": (
            "Estimasi software, bukan pengukuran listrik aktual. Nilai dihitung "
            "dari beban CPU dengan profil " + str(profile.get("name") or "perangkat") + ". "
            + str(profile.get("note") or "")
        ),
        "readings": [{
            "id": source_id,
            "label": state["label"] if state else "Estimasi konsumsi perangkat",
            "provider": state["provider"] if state else "Estimasi software · beban CPU",
            "scope": state["scope"] if state else "Profil perangkat · estimasi",
            "watts": round(watts, 3) if watts is not None else None,
            "energy_kwh": round(total_wh / 1000, 6),
            "today_kwh": round(float(today) / 1000, 6),
            "month_kwh": round(float(month) / 1000, 6),
            "first_seen": datetime.fromtimestamp(first_seen).astimezone().isoformat(),
            "last_seen": datetime.fromtimestamp(last_seen).astimezone().isoformat(),
        }],
    }


def record_power_sample(now: float | None = None) -> int:
    timestamp = float(time.time() if now is None else now)
    sources = discover_power_sources()
    if not sources:
        return record_estimated_power_sample(timestamp)

    db = connect()
    try:
        db.execute(
            "UPDATE power_state SET last_watts=NULL,last_ts=NULL WHERE source_id=?",
            ("estimate:cpu-load-profile",),
        )
        for source in sources:
            state = db.execute(
                "SELECT * FROM power_state WHERE source_id=?", (source["id"],)
            ).fetchone()
            previous_value = float(state["last_value"]) if state and state["last_value"] is not None else None
            previous_watts = float(state["last_watts"]) if state and state["last_watts"] is not None else None
            previous_ts = float(state["last_ts"]) if state and state["last_ts"] is not None else None
            total_wh = float(state["total_wh"]) if state else 0.0
            first_seen = float(state["first_seen"]) if state else timestamp
            raw_value = float(source["raw_value"])
            watts: float | None = None
            delta_wh = 0.0

            if source["kind"] == "instant_power":
                # hwmon power*_input values are expressed in microwatts.
                watts = raw_value / 1_000_000
                if previous_watts is not None and previous_ts is not None:
                    elapsed = timestamp - previous_ts
                    # Do not extrapolate instantaneous power across long periods
                    # when the sampler was stopped or the machine was suspended.
                    if 0 < elapsed <= SAMPLE_INTERVAL * 4:
                        delta_wh = ((previous_watts + watts) / 2) * elapsed / 3600
            elif source["kind"] == "energy_counter":
                if previous_value is not None and previous_ts is not None:
                    elapsed = timestamp - previous_ts
                    if elapsed > 0:
                        delta_uj = raw_value - previous_value
                        max_range = source.get("max_range")
                        if delta_uj < 0 and max_range and max_range > previous_value:
                            delta_uj = (max_range - previous_value) + raw_value
                        if delta_uj >= 0:
                            delta_wh = delta_uj / 3_600_000_000
                            watts = (delta_uj / 1_000_000) / elapsed

            total_wh += delta_wh
            db.execute(
                """
                INSERT INTO power_state(
                    source_id,label,provider,kind,scope,last_value,last_watts,
                    last_ts,total_wh,first_seen,last_seen
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(source_id) DO UPDATE SET
                    label=excluded.label,
                    provider=excluded.provider,
                    kind=excluded.kind,
                    scope=excluded.scope,
                    last_value=excluded.last_value,
                    last_watts=excluded.last_watts,
                    last_ts=excluded.last_ts,
                    total_wh=excluded.total_wh,
                    last_seen=excluded.last_seen
                """,
                (
                    source["id"], source["label"], source["provider"], source["kind"],
                    source["scope"], raw_value, watts, timestamp, total_wh,
                    first_seen, timestamp,
                ),
            )
            db.execute(
                """
                INSERT OR REPLACE INTO power_samples(ts,source_id,watts,delta_wh,total_wh)
                VALUES(?,?,?,?,?)
                """,
                (timestamp, source["id"], watts, delta_wh, total_wh),
            )

        cutoff = timestamp - SAMPLE_RETENTION_DAYS * 86400
        db.execute("DELETE FROM power_samples WHERE ts < ?", (cutoff,))
        db.commit()
    finally:
        db.close()
    return len(sources)


def read_power_status(now: float | None = None) -> dict[str, Any]:
    timestamp = float(time.time() if now is None else now)
    sources = discover_power_sources()
    if not sources:
        config = get_estimate_config()
        profile = resolve_estimate_profile(config)
        if profile is not None:
            return _read_estimated_power_status(timestamp, profile)
        return {
            "available": False,
            "mode": "unavailable",
            "estimate_config": config,
            "auto_profile": None,
            "message": "Sensor daya tidak tersedia dan belum ada profil otomatis untuk perangkat ini.",
            "readings": [],
        }

    local_now = datetime.fromtimestamp(timestamp).astimezone()
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    db = connect()
    readings: list[dict[str, Any]] = []
    try:
        for source in sources:
            state = db.execute(
                "SELECT * FROM power_state WHERE source_id=?", (source["id"],)
            ).fetchone()
            if state:
                total_wh = float(state["total_wh"])
                watts = float(state["last_watts"]) if state["last_watts"] is not None else None
                first_seen = float(state["first_seen"])
                last_seen = float(state["last_seen"])
            else:
                total_wh = 0.0
                watts = (
                    float(source["raw_value"]) / 1_000_000
                    if source["kind"] == "instant_power" else None
                )
                first_seen = timestamp
                last_seen = timestamp

            today = db.execute(
                "SELECT COALESCE(SUM(delta_wh),0) FROM power_samples WHERE source_id=? AND ts>=?",
                (source["id"], day_start),
            ).fetchone()[0]
            month = db.execute(
                "SELECT COALESCE(SUM(delta_wh),0) FROM power_samples WHERE source_id=? AND ts>=?",
                (source["id"], month_start),
            ).fetchone()[0]
            readings.append({
                "id": source["id"],
                "label": source["label"],
                "provider": source["provider"],
                "scope": source["scope"],
                "watts": round(watts, 3) if watts is not None else None,
                "energy_kwh": round(total_wh / 1000, 6),
                "today_kwh": round(float(today) / 1000, 6),
                "month_kwh": round(float(month) / 1000, 6),
                "first_seen": datetime.fromtimestamp(first_seen).astimezone().isoformat(),
                "last_seen": datetime.fromtimestamp(last_seen).astimezone().isoformat(),
            })
    finally:
        db.close()

    return {
        "available": True,
        "mode": "measured",
        "estimate_config": get_estimate_config(),
        "auto_profile": detect_auto_power_profile(),
        "message": "Pembacaan dari sensor perangkat. Setiap sensor ditampilkan terpisah dan tidak dijumlahkan untuk menghindari hitung ganda.",
        "readings": readings,
    }


async def power_monitor_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(record_power_sample)
        except Exception:
            pass
        await asyncio.sleep(SAMPLE_INTERVAL)


def register_power_monitor(app: Any) -> None:
    @app.on_event("startup")
    async def _start_power_monitor() -> None:
        global _power_monitor_task
        if _power_monitor_task is None or _power_monitor_task.done():
            _power_monitor_task = asyncio.create_task(power_monitor_loop())

    @app.on_event("shutdown")
    async def _stop_power_monitor() -> None:
        global _power_monitor_task
        if _power_monitor_task:
            _power_monitor_task.cancel()
            try:
                await _power_monitor_task
            except asyncio.CancelledError:
                pass
            _power_monitor_task = None


def build_power_router(
    require_auth: Callable,
    require_post_origin: Callable,
    json_body: Callable,
) -> Any:
    from fastapi import APIRouter, HTTPException, Request

    router = APIRouter(prefix="/api/power")

    @router.get("")
    async def power_overview(request: Request):
        require_auth(request)
        await asyncio.to_thread(record_power_sample)
        return await asyncio.to_thread(read_power_status)

    @router.post("/estimate")
    async def configure_estimate(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        try:
            config = await asyncio.to_thread(
                save_estimate_config,
                body.get("enabled"),
                body.get("idle_watts"),
                body.get("peak_watts"),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if config["enabled"]:
            await asyncio.to_thread(record_power_sample)
        return {"ok": True, "estimate_config": config}

    return router
