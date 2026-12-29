from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


PACKAGE_MANAGERS = ("apt-get", "dnf", "pacman", "apk", "pkg")


def _parse_os_release(content: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in content.splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _read_os_release() -> dict[str, str]:
    for candidate in (Path("/etc/os-release"), Path("/usr/lib/os-release")):
        try:
            return _parse_os_release(candidate.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return {}


def _is_termux_runtime(env: dict[str, str]) -> bool:
    if not sys.platform.startswith("linux"):
        return False

    prefix = env.get("PREFIX", "")
    if prefix and prefix.endswith("/com.termux/files/usr") and (Path(prefix) / "bin" / "pkg").is_file():
        return True

    pkg_path = shutil.which("pkg") or ""
    if "/com.termux/files/usr/bin/pkg" in pkg_path:
        return True
    if env.get("TERMUX_VERSION") and pkg_path:
        return True

    for candidate in (
        Path("/data/data/com.termux/files/usr"),
        Path("/data/user/0/com.termux/files/usr"),
    ):
        if (candidate / "bin" / "pkg").is_file():
            return True
    return False


def detect_environment() -> dict[str, Any]:
    env = os.environ
    termux = _is_termux_runtime(env)
    system = platform.system()
    release = _read_os_release()
    os_id = "android" if termux else release.get("ID", system.lower() or "unknown")
    os_name = "Android (Termux)" if termux else release.get("PRETTY_NAME") or release.get("NAME") or system
    os_version = release.get("VERSION_ID") or release.get("BUILD_ID") or ""
    id_like = release.get("ID_LIKE", "").lower().split()
    family = "android" if termux else (
        "debian" if os_id in {"debian", "ubuntu", "raspbian", "armbian", "linuxmint", "pop"} or "debian" in id_like
        else "fedora" if os_id in {"fedora", "rhel", "rocky", "almalinux", "centos"} or any(x in id_like for x in ("fedora", "rhel"))
        else "arch" if os_id in {"arch", "manjaro", "endeavouros"} or "arch" in id_like
        else "alpine" if os_id == "alpine" or "alpine" in id_like
        else "other"
    )

    which = shutil.which
    package_manager = "pkg" if termux and which("pkg") else next((name for name in PACKAGE_MANAGERS if which(name)), None)
    if termux and package_manager != "pkg":
        package_manager = None

    if termux:
        init_system = "termux-services" if which("sv") and env.get("SVDIR") else "none"
    elif system == "Linux" and which("systemctl") and Path("/run/systemd/system").exists():
        init_system = "systemd"
    elif system == "Linux" and which("rc-service"):
        init_system = "openrc"
    else:
        init_system = "none"

    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    linux_host = system == "Linux"
    has_pty = os.name == "posix" and hasattr(os, "openpty")
    shell = env.get("NEXTHIRA_TERMINAL_SHELL") or which("bash") or which("sh")
    commands = {
        "useradd": which("useradd"), "usermod": which("usermod"),
        "userdel": which("userdel"), "chpasswd": which("chpasswd"),
        "lsblk": which("lsblk"), "mount": which("mount"), "umount": which("umount"),
        "smartctl": which("smartctl"), "docker": which("docker"),
        "journalctl": which("journalctl"), "getent": which("getent"), "ip": which("ip"), "ping": which("ping"),
    }
    service_management = init_system in {"systemd", "openrc"}
    package_updates = bool(package_manager) and (is_root or termux)
    user_management = not termux and is_root and all(commands[key] for key in ("useradd", "usermod", "userdel", "chpasswd"))
    storage_management = linux_host and not termux and is_root and all(commands[key] for key in ("lsblk", "mount", "umount"))
    smart_health = storage_management and bool(commands["smartctl"])
    database_management = linux_host and family == "debian" and is_root and package_manager == "apt-get" and init_system == "systemd"
    app_store = linux_host and not termux and bool(commands["docker"])
    app_store_install = linux_host and family == "debian" and is_root and package_manager == "apt-get" and init_system == "systemd"
    power_management = linux_host and is_root and init_system in {"systemd", "openrc"}

    capabilities: dict[str, dict[str, Any]] = {
        "system_metrics": {"supported": linux_host, "reason": "Host metrics are available through psutil." if linux_host else "Host metrics adapter is not available on this operating system."},
        "terminal": {"supported": has_pty and bool(shell), "reason": "PTY terminal is available." if has_pty and shell else "A POSIX PTY and a usable shell are required."},
        "mobile_server": {"supported": termux, "reason": "Android phone server controls are available in Termux." if termux else "Available only in Android / Termux mode."},
        "battery_monitoring": {"supported": termux and bool(which("termux-battery-status")), "reason": "Termux:API battery command is available; its companion Android app must also be installed." if termux and which("termux-battery-status") else "Install the termux-api package and the matching Termux:API companion app." if termux else "Available only in Android / Termux mode."},
        "sensor_monitoring": {"supported": termux and bool(which("termux-sensor")), "reason": "Android hardware sensor inventory and on-demand readings are available through termux-sensor." if termux and which("termux-sensor") else "Install the termux-api package and matching Termux:API companion app." if termux else "Available only in Android / Termux mode."},
        "boot_startup": {"supported": termux, "reason": "Can create a Termux:Boot startup script; install and open the Termux:Boot companion app first." if termux else "Available only in Android / Termux mode."},
        "package_updates": {"supported": package_updates, "reason": f"Updates use {package_manager}." if package_updates else "No supported package manager or required privileges were detected."},
        "service_management": {"supported": service_management, "reason": f"Service controls use {init_system}." if service_management else "No supported service manager is active."},
        "system_logs": {"supported": bool(commands["journalctl"]) or Path(os.environ.get("NEXTHIRA_LOG_DIR", "/var/log")).is_dir(), "reason": "System journal or readable log files are available." if commands["journalctl"] or Path("/var/log").is_dir() else "No supported system log source was detected."},
        "user_management": {"supported": user_management, "reason": "Root access and user administration commands are available." if user_management else "Requires root access and useradd/usermod/userdel/chpasswd."},
        "storage_management": {"supported": storage_management, "reason": "Block-device and mount controls are available." if storage_management else "Requires a non-Android Linux host, root access, lsblk, mount and umount."},
        "smart_health": {"supported": smart_health, "reason": "smartmontools is installed." if smart_health else "Requires supported storage controls and smartctl."},
        "database_management": {"supported": database_management, "reason": "The current database adapter supports APT-based Debian-family systems with systemd." if database_management else "Database administration currently requires Debian-family APT with systemd."},
        "app_store": {"supported": app_store or app_store_install, "reason": "Docker is installed or this host supports the managed Docker installer." if app_store or app_store_install else "Requires a supported Linux Docker host; Android/Termux is not supported."},
        "app_store_install": {"supported": app_store_install, "reason": "Automatic Docker installation requires Debian-family APT with systemd and root privileges." if app_store_install else "Automatic Docker installation is not supported on this OS/init combination."},
        "power_management": {"supported": power_management, "reason": "Host power controls are available." if power_management else "Requires root access and systemd or OpenRC on a Linux host."},
        "network_diagnostics": {"supported": bool(commands["ip"] and commands["ping"]), "reason": "IP route, DNS lookup and ping commands are available." if commands["ip"] and commands["ping"] else "Install iproute2 and ping to enable all network diagnostics."},
        "backup_restore": {"supported": os.access(Path.home(), os.W_OK), "reason": "The current user can write to its home directory." if os.access(Path.home(), os.W_OK) else "A writable data directory is required."},
    }
    mode = "mobile" if termux else "full" if linux_host and all(
        capabilities[key]["supported"] for key in ("terminal", "package_updates", "service_management", "user_management", "storage_management")
    ) else "partial" if linux_host else "unsupported"
    return {
        "mode": mode, "os_name": os_name, "os_id": os_id, "os_family": family,
        "os_version": os_version, "kernel": platform.release(), "architecture": platform.machine(),
        "python": platform.python_version(), "package_manager": package_manager or "none",
        "package_manager_path": which(package_manager) if package_manager else None,
        "init_system": init_system, "is_termux": termux, "is_root": is_root,
        "capabilities": capabilities, "commands": commands,
    }


def supports(capability: str) -> bool:
    return bool(detect_environment()["capabilities"].get(capability, {}).get("supported"))


def package_update_script() -> str:
    manager = detect_environment()["package_manager"]
    scripts = {
        "apt-get": "apt-get update && apt-get upgrade -y",
        "dnf": "dnf upgrade -y",
        "pacman": "pacman -Syu --noconfirm",
        "apk": "apk upgrade",
        "pkg": "pkg update -y && pkg upgrade -y",
    }
    if manager not in scripts:
        raise RuntimeError("No supported package manager is available.")
    return scripts[manager]


def package_update_environment() -> dict[str, str]:
    env = os.environ.copy()
    if detect_environment()["package_manager"] == "apt-get":
        env["DEBIAN_FRONTEND"] = "noninteractive"
    return env


def service_backend() -> str:
    return detect_environment()["init_system"]


def list_services() -> list[dict[str, str]]:
    backend = service_backend()
    if backend == "systemd":
        result = subprocess.run(["systemctl", "list-units", "--type=service", "--all", "--no-legend", "--no-pager"], capture_output=True, text=True, timeout=15, check=False)
        rows = []
        for line in result.stdout.splitlines():
            parts = line.split(None, 4)
            if len(parts) < 4:
                continue
            rows.append({"name": parts[0], "load": parts[1], "active": parts[2], "sub": parts[3], "description": parts[4] if len(parts) > 4 else ""})
        return rows
    if backend == "openrc":
        result = subprocess.run(["rc-status", "--all"], capture_output=True, text=True, timeout=15, check=False)
        rows = []
        for line in result.stdout.splitlines():
            match = re.match(r"^\s*([A-Za-z0-9_.@+-]+)\s+\[\s*(started|stopped|crashed|inactive)\s*\]", line, re.I)
            if match:
                state = match.group(2).lower()
                rows.append({"name": match.group(1), "load": "loaded", "active": "active" if state == "started" else "inactive", "sub": state, "description": ""})
        return rows
    return []


def service_action(name: str, action: str) -> tuple[bool, str]:
    backend = service_backend()
    if action not in {"start", "stop", "restart"}:
        return False, "Unsupported service action."
    if backend == "systemd":
        if not re.fullmatch(r"[A-Za-z0-9_.@:-]+\.service", name):
            return False, "Invalid systemd service name."
        exists = subprocess.run(["systemctl", "show", name, "--property=LoadState", "--value"], capture_output=True, text=True, timeout=8, check=False)
        if exists.returncode or exists.stdout.strip() in {"", "not-found"}:
            return False, "Service not found."
        args = ["systemctl", action, name]
    elif backend == "openrc":
        if not re.fullmatch(r"[A-Za-z0-9_.@+-]+", name):
            return False, "Invalid OpenRC service name."
        args = ["rc-service", name, action]
    else:
        return False, "Service management is unavailable on this OS/runtime."
    result = subprocess.run(args, capture_output=True, text=True, timeout=35, check=False)
    return result.returncode == 0, result.stderr.strip() or result.stdout.strip()


def power_command(action: str) -> list[str]:
    environment = detect_environment()
    if not environment["capabilities"]["power_management"]["supported"]:
        raise RuntimeError(environment["capabilities"]["power_management"]["reason"])
    if action not in {"reboot", "shutdown"}:
        raise RuntimeError("Unsupported power action.")
    if environment["init_system"] == "systemd":
        return ["systemctl", "reboot" if action == "reboot" else "poweroff"]
    return ["reboot"] if action == "reboot" else ["poweroff"]
