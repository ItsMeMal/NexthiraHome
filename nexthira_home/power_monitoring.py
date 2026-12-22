from __future__ import annotations

import asyncio
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

POWER_CAP_ROOT = Path(os.environ.get("NEXTHIRA_POWERCAP_ROOT", "/sys/class/powercap"))
HWMON_ROOT = Path(os.environ.get("NEXTHIRA_HWMON_ROOT", "/sys/class/hwmon"))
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


def record_power_sample(now: float | None = None) -> int:
    timestamp = float(time.time() if now is None else now)
    sources = discover_power_sources()
    if not sources:
        return 0

    db = connect()
    try:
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
        return {
            "available": False,
            "message": "Perangkat tidak mengekspos sensor daya Linux yang dapat dibaca.",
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
        "message": "Setiap sensor ditampilkan terpisah. Cakupan daya mengikuti sensor dan driver; angka dari beberapa sensor tidak dijumlahkan.",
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


def build_power_router(require_auth: Callable) -> Any:
    from fastapi import APIRouter, Request

    router = APIRouter(prefix="/api/power")

    @router.get("")
    async def power_overview(request: Request):
        require_auth(request)
        await asyncio.to_thread(record_power_sample)
        return await asyncio.to_thread(read_power_status)

    return router
