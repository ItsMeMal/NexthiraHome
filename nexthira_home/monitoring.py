from __future__ import annotations

import asyncio
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable

import psutil
from fastapi import APIRouter, HTTPException, Request

DB_FILE = Path(os.environ.get("NEXTHIRA_MONITOR_DB", "/var/lib/nexthira-home/monitoring.sqlite3"))
DEFAULT_THRESHOLDS = {"cpu": 90.0, "memory": 90.0, "disk": 90.0, "temperature": 85.0}
_monitor_task: asyncio.Task | None = None


def connect() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_FILE, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS samples (
            ts REAL PRIMARY KEY, cpu REAL NOT NULL, memory REAL NOT NULL,
            disk REAL NOT NULL, temperature REAL, rx REAL NOT NULL, tx REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS thresholds (metric TEXT PRIMARY KEY, value REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, metric TEXT NOT NULL,
            value REAL NOT NULL, threshold REAL NOT NULL, resolved_at REAL, acknowledged_at REAL
        );
        CREATE TABLE IF NOT EXISTS metric_state (metric TEXT PRIMARY KEY, above INTEGER NOT NULL);
    """)
    for name, value in DEFAULT_THRESHOLDS.items():
        db.execute("INSERT OR IGNORE INTO thresholds(metric,value) VALUES(?,?)", (name, value))
        db.execute("INSERT OR IGNORE INTO metric_state(metric,above) VALUES(?,0)", (name,))
    db.commit()
    return db


def temperature() -> float | None:
    for sensor in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            value = float(sensor.read_text().strip())
            value = value / 1000 if value > 1000 else value
            if 0 < value < 130:
                return round(value, 1)
        except (OSError, ValueError):
            continue
    return None


def collect_sample() -> dict[str, Any]:
    disk = psutil.disk_usage("/")
    counters = psutil.net_io_counters()
    return {
        "ts": time.time(),
        "cpu": float(psutil.cpu_percent(interval=0.05)),
        "memory": float(psutil.virtual_memory().percent),
        "disk": float(disk.percent),
        "temperature": temperature(),
        "rx": float(counters.bytes_recv),
        "tx": float(counters.bytes_sent),
    }


def record_sample() -> dict[str, Any]:
    row = collect_sample()
    db = connect()
    try:
        db.execute("INSERT INTO samples(ts,cpu,memory,disk,temperature,rx,tx) VALUES(:ts,:cpu,:memory,:disk,:temperature,:rx,:tx)", row)
        thresholds = {item["metric"]: float(item["value"]) for item in db.execute("SELECT metric,value FROM thresholds")}
        for metric, threshold in thresholds.items():
            value = row.get(metric)
            above = value is not None and value >= threshold
            previous = db.execute("SELECT above FROM metric_state WHERE metric=?", (metric,)).fetchone()
            was_above = bool(previous["above"]) if previous else False
            if above and not was_above:
                db.execute("INSERT INTO alerts(ts,metric,value,threshold) VALUES(?,?,?,?)", (row["ts"], metric, value, threshold))
            if value is not None and not above and was_above:
                db.execute("UPDATE alerts SET resolved_at=? WHERE metric=? AND resolved_at IS NULL", (row["ts"], metric))
            next_state = int(bool(above)) if value is not None else int(was_above)
            db.execute("INSERT INTO metric_state(metric,above) VALUES(?,?) ON CONFLICT(metric) DO UPDATE SET above=excluded.above", (metric, next_state))
        db.commit()
    finally:
        db.close()
    return row


async def monitor_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(record_sample)
        except Exception:
            pass
        await asyncio.sleep(30)


def register_monitor(app: Any) -> None:
    @app.on_event("startup")
    async def _start_monitor() -> None:
        global _monitor_task
        if _monitor_task is None or _monitor_task.done():
            _monitor_task = asyncio.create_task(monitor_loop())

    @app.on_event("shutdown")
    async def _stop_monitor() -> None:
        global _monitor_task
        if _monitor_task:
            _monitor_task.cancel()
            try:
                await _monitor_task
            except asyncio.CancelledError:
                pass
            _monitor_task = None


def read_monitoring(hours: int) -> dict[str, Any]:
    db = connect()
    try:
        cutoff = time.time() - hours * 3600
        samples = [dict(row) for row in db.execute("SELECT * FROM samples WHERE ts>=? ORDER BY ts ASC LIMIT 25000", (cutoff,))]
        alerts = [dict(row) for row in db.execute("SELECT * FROM alerts ORDER BY ts DESC LIMIT 100")]
        thresholds = {row["metric"]: row["value"] for row in db.execute("SELECT metric,value FROM thresholds")}
        return {"samples": samples, "alerts": alerts, "thresholds": thresholds}
    finally:
        db.close()


def update_thresholds(values: Any) -> dict[str, float]:
    if not isinstance(values, dict):
        raise HTTPException(400, "Thresholds must be an object.")
    db = connect()
    try:
        current = {row["metric"]: float(row["value"]) for row in db.execute("SELECT metric,value FROM thresholds")}
        for metric, raw in values.items():
            if metric not in DEFAULT_THRESHOLDS:
                raise HTTPException(400, f"Unsupported threshold: {metric}")
            try:
                value = float(raw)
            except (TypeError, ValueError):
                raise HTTPException(400, f"Invalid threshold for {metric}.")
            minimum, maximum = (30, 110) if metric == "temperature" else (1, 100)
            if not minimum <= value <= maximum:
                raise HTTPException(400, f"{metric} threshold must be between {minimum} and {maximum}.")
            current[metric] = value
        for metric, value in current.items():
            db.execute("INSERT INTO thresholds(metric,value) VALUES(?,?) ON CONFLICT(metric) DO UPDATE SET value=excluded.value", (metric, value))
        db.commit()
        return current
    finally:
        db.close()


def acknowledge_alert(alert_id: int) -> None:
    db = connect()
    try:
        cursor = db.execute("UPDATE alerts SET acknowledged_at=? WHERE id=?", (time.time(), alert_id))
        db.commit()
        if cursor.rowcount == 0:
            raise HTTPException(404, "Alert not found.")
    finally:
        db.close()


def build_monitoring_router(require_auth: Callable[[Request], None], require_post_origin: Callable[[Request], None], json_body: Callable[[Any], dict[str, Any]]) -> APIRouter:
    router = APIRouter(prefix="/api/monitoring")

    @router.get("")
    async def monitoring_overview(request: Request, hours: int = 24):
        require_auth(request)
        return await asyncio.to_thread(read_monitoring, max(1, min(hours, 720)))

    @router.post("/thresholds")
    async def monitoring_thresholds(request: Request):
        require_auth(request)
        require_post_origin(request)
        body = json_body(await request.json())
        return {"ok": True, "thresholds": await asyncio.to_thread(update_thresholds, body.get("thresholds"))}

    @router.post("/alerts/{alert_id}/acknowledge")
    async def monitoring_alert_acknowledge(alert_id: int, request: Request):
        require_auth(request)
        require_post_origin(request)
        await asyncio.to_thread(acknowledge_alert, alert_id)
        return {"ok": True}

    return router
