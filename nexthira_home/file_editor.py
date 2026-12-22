from __future__ import annotations

import hashlib
import os
import shutil
import stat
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

MAX_TEXT_FILE_BYTES = 1_048_576
MAX_BACKUPS_PER_FILE = 10


def _is_termux() -> bool:
    return bool(os.environ.get("TERMUX_VERSION")) or os.environ.get("PREFIX", "").startswith("/data/data/com.termux/")


def backup_root() -> Path:
    configured = os.environ.get("NEXTHIRA_FILE_BACKUP_DIR")
    if configured:
        return Path(configured).expanduser()
    if _is_termux():
        return Path.home() / ".local" / "share" / "nexthira-home" / "file-backups"
    return Path("/var/lib/nexthira-home/file-backups")


def resolve_text_file(raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise HTTPException(400, "File path is required.")
    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        raise HTTPException(400, "File path must be absolute.")
    try:
        if candidate.is_symlink():
            raise HTTPException(400, "Editing symbolic links is not supported.")
        target = candidate.resolve(strict=True)
    except FileNotFoundError:
        raise HTTPException(404, "File not found.")
    except OSError as exc:
        raise HTTPException(400, str(exc))
    if not target.is_file():
        raise HTTPException(400, "Path is not a regular file.")
    if _is_termux():
        home = Path.home().resolve()
        if target != home and home not in target.parents:
            raise HTTPException(403, "Termux file access is restricted to the application user home directory.")
    return target


def read_text_file(raw_path: str) -> dict[str, str]:
    target = resolve_text_file(raw_path)
    try:
        if target.stat().st_size > MAX_TEXT_FILE_BYTES:
            raise HTTPException(413, "Text preview is limited to 1 MB.")
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(415, "This file is not valid UTF-8 text.")
    except PermissionError:
        raise HTTPException(403, "Permission denied.")
    except OSError as exc:
        raise HTTPException(400, str(exc))
    return {"path": str(target), "content": content}


def _create_backup(target: Path, original: bytes) -> Path:
    root = backup_root()
    key = hashlib.sha256(str(target).encode("utf-8")).hexdigest()[:24]
    folder = root / key
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(root, 0o700)
        os.chmod(folder, 0o700)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        safe_name = target.name.replace("/", "_").replace("\\", "_")[:100]
        destination = folder / f"{timestamp}-{safe_name}.bak"
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(original)
            handle.flush()
            os.fsync(handle.fileno())
        backups = sorted(folder.glob("*.bak"), key=lambda item: item.name, reverse=True)
        for obsolete in backups[MAX_BACKUPS_PER_FILE:]:
            obsolete.unlink(missing_ok=True)
        return destination
    except OSError as exc:
        raise HTTPException(500, f"Could not create a safety backup; file was not changed: {exc}")


def write_text_file(raw_path: str, content: str) -> dict[str, bool]:
    target = resolve_text_file(raw_path)
    if not isinstance(content, str):
        raise HTTPException(400, "File content must be text.")
    encoded = content.encode("utf-8")
    if len(encoded) > MAX_TEXT_FILE_BYTES:
        raise HTTPException(413, "Text editing is limited to 1 MB.")
    try:
        info = target.stat()
        if info.st_size > MAX_TEXT_FILE_BYTES:
            raise HTTPException(413, "Text editing is limited to 1 MB.")
        original = target.read_bytes()
        if original == encoded:
            return {"backup_created": False, "unchanged": True}
        _create_backup(target, original)
        target.write_bytes(encoded)
    except PermissionError:
        raise HTTPException(403, "Permission denied.")
    except OSError as exc:
        raise HTTPException(400, str(exc))
    return {"backup_created": True, "unchanged": False}
