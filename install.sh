#!/usr/bin/env bash
set -Eeuo pipefail
SOURCE_DIR="$(cd -- "$(dirname -- "$0")" && pwd -P)"
APP_NAME="nexthira-home"

is_android_runtime() {
  if [[ -n "${ANDROID_ROOT:-}" || -n "${ANDROID_DATA:-}" || -n "${ANDROID_ART_ROOT:-}" ]]; then
    return 0
  fi
  local getprop_bin sdk
  getprop_bin="$(command -v getprop 2>/dev/null || true)"
  if [[ -x /system/bin/getprop ]]; then getprop_bin="/system/bin/getprop"; fi
  if [[ -n "$getprop_bin" ]]; then
    sdk="$("$getprop_bin" ro.build.version.sdk 2>/dev/null || true)"
    [[ "$sdk" =~ ^[0-9]+$ ]] && return 0
  fi
  return 1
}

resolve_termux_prefix() {
  local candidate pkg_path
  if [[ -n "${PREFIX:-}" && "${PREFIX}" == */com.termux/files/usr && -x "${PREFIX}/bin/pkg" ]]; then
    printf '%s' "$PREFIX"
    return 0
  fi
  pkg_path="$(command -v pkg 2>/dev/null || true)"
  if [[ "$pkg_path" == */com.termux/files/usr/bin/pkg ]]; then
    printf '%s' "${pkg_path%/bin/pkg}"
    return 0
  fi
  for candidate in /data/data/com.termux/files/usr /data/user/0/com.termux/files/usr; do
    if [[ -x "$candidate/bin/pkg" ]]; then
      printf '%s' "$candidate"
      return 0
    fi
  done
  return 1
}

is_termux() {
  local detected_prefix
  detected_prefix="$(resolve_termux_prefix 2>/dev/null || true)"
  [[ -n "$detected_prefix" ]] || return 1
  PREFIX="$detected_prefix"
  export PREFIX
  return 0
}
read_os_value() {
  local key="$1"
  if [[ -r /etc/os-release ]]; then
    . /etc/os-release
    case "$key" in ID) printf '%s' "$ID";; ID_LIKE) printf '%s' "$ID_LIKE";; esac
  fi
}
install_application() {
  local python_bin="$1"
  install -d -m 0755 "$APP_DIR"
  rm -rf "$APP_DIR/nexthira_home" "$APP_DIR/web"
  cp -a "$SOURCE_DIR/nexthira_home" "$APP_DIR/"
  cp -a "$SOURCE_DIR/web" "$APP_DIR/"
  cp "$SOURCE_DIR/requirements.txt" "$APP_DIR/requirements.txt"
  if ! "$python_bin" -m venv "$APP_DIR/.venv"; then
    rm -rf "$APP_DIR/.venv"
    if command -v virtualenv >/dev/null 2>&1; then
      virtualenv -p "$python_bin" "$APP_DIR/.venv"
    else
      echo "Could not create a Python virtual environment. Install python3-venv or virtualenv for this OS."
      exit 1
    fi
  fi
  "$APP_DIR/.venv/bin/python" -m pip install --upgrade pip
  "$APP_DIR/.venv/bin/python" -m pip install --no-cache-dir -r "$APP_DIR/requirements.txt"
}

get_node_major() {
  local version="${1:-}"
  version="${version#v}"
  version="${version%%.*}"
  if [[ "$version" =~ ^[0-9]+$ ]]; then printf '%s' "$version"; else printf '0'; fi
}

node_runtime_ready() {
  local version major
  command -v node >/dev/null 2>&1 || return 1
  command -v npm >/dev/null 2>&1 || return 1
  version="$(node --version 2>/dev/null || true)"
  major="$(get_node_major "$version")"
  [[ "$major" -ge 20 ]]
}

NODE_RUNTIME_STATUS="Not installed"
ensure_node_runtime() {
  local arch
  if node_runtime_ready; then
    NODE_RUNTIME_STATUS="$(node --version) + npm"
    echo "[NexthiraHome] Node.js runtime already available: $NODE_RUNTIME_STATUS."
    return 0
  fi

  echo "[NexthiraHome] Installing Node.js 24 LTS and npm for the WhatsApp bridge..."
  case "$PACKAGE_MANAGER" in
    pkg)
      pkg install -y nodejs-lts npm || true
      ;;
    apt-get)
      apt-get install -y ca-certificates curl || true
      arch="$(dpkg --print-architecture 2>/dev/null || true)"
      if [[ "$arch" == "amd64" || "$arch" == "arm64" ]]; then
        if command -v curl >/dev/null 2>&1 && curl -fsSL https://deb.nodesource.com/setup_24.x | bash -; then
          apt-get install -y nodejs || true
        else
          apt-get install -y nodejs npm || true
        fi
      else
        apt-get install -y nodejs npm || true
      fi
      ;;
    dnf)
      dnf install -y ca-certificates curl || true
      if command -v curl >/dev/null 2>&1 && curl -fsSL https://rpm.nodesource.com/setup_24.x | bash -; then
        dnf install -y nodejs || true
      else
        dnf install -y nodejs npm || true
      fi
      ;;
    pacman)
      pacman -Sy --noconfirm --needed nodejs npm || true
      ;;
    apk)
      apk add --no-cache nodejs npm || true
      ;;
    *)
      echo "[NexthiraHome] Node.js was not installed: unsupported package manager."
      ;;
  esac

  if node_runtime_ready; then
    NODE_RUNTIME_STATUS="$(node --version) + npm"
    echo "[NexthiraHome] Node.js runtime ready: $NODE_RUNTIME_STATUS."
  else
    NODE_RUNTIME_STATUS="Unavailable — WhatsApp bridge disabled"
    echo "[NexthiraHome] WARNING: Node.js 20+ and npm could not be installed."
    echo "[NexthiraHome] The dashboard will still work, but WhatsApp requires Node.js 20+ and npm."
  fi
  return 0
}
INITIAL_ADMIN_PASSWORD=""
INITIAL_ADMIN_PASSWORD_CREATED=0

create_credentials() {
  if [[ ! -s "$CONFIG_DIR/password.hash" ]]; then
    ADMIN_PASSWORD="$("$APP_DIR/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(24))')"
    SALT="$("$APP_DIR/.venv/bin/python" -c 'import secrets; print(secrets.token_hex(16))')"
    HASH="$("$APP_DIR/.venv/bin/python" - "$ADMIN_PASSWORD" "$SALT" <<'PY'
import hashlib, sys
password, salt = sys.argv[1], bytes.fromhex(sys.argv[2])
print(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000).hex())
PY
)"
    printf '%s$%s\n' "$SALT" "$HASH" > "$CONFIG_DIR/password.hash"
    chmod 0600 "$CONFIG_DIR/password.hash"
    INITIAL_ADMIN_PASSWORD="$ADMIN_PASSWORD"
    INITIAL_ADMIN_PASSWORD_CREATED=1
    unset ADMIN_PASSWORD SALT HASH
  else
    echo "Existing dashboard password retained."
  fi
  if [[ ! -s "$CONFIG_DIR/session.secret" ]]; then
    "$APP_DIR/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(48))' > "$CONFIG_DIR/session.secret"
    chmod 0600 "$CONFIG_DIR/session.secret"
  fi
}

show_install_summary() {
  local install_mode="$1"
  local dashboard_url="$2"
  local service_hint="$3"

  printf '\n'
  printf '+==========================================================+\n'
  printf '|              NEXTHIRAHOME - INSTALL SELESAI              |\n'
  printf '+==========================================================+\n'
  printf '  Mode       : %s\n' "$install_mode"
  printf '  Dashboard  : %s\n' "$dashboard_url"
  printf '  Service    : %s\n' "$service_hint"
  printf '  Python     : %s\n' "${PYTHON_RUNTIME_VERSION:-installed}"
  printf '  Node.js    : %s\n' "${NODE_RUNTIME_STATUS:-not checked}"
  printf '\n'

  if [[ "$INITIAL_ADMIN_PASSWORD_CREATED" -eq 1 ]]; then
    printf '  [!!!] PASSWORD LOGIN BARU - SALIN SEKARANG [!!!]\n'
    printf '  >>> %s <<<\n' "$INITIAL_ADMIN_PASSWORD"
    printf '\n'
    printf '  Simpan password ini sekarang. Password hanya ditampilkan\n'
    printf '  pada instalasi pertama dan tidak disimpan sebagai teks biasa.\n'
    unset INITIAL_ADMIN_PASSWORD
    INITIAL_ADMIN_PASSWORD_CREATED=0
  else
    printf '  Password admin lama tetap dipakai; tidak dibuat ulang.\n'
  fi

  printf '+==========================================================+\n'
  printf '\n'
}

installer_exit_notice() {
  local exit_code=$?
  trap - EXIT
  if [[ "$exit_code" -ne 0 && "$INITIAL_ADMIN_PASSWORD_CREATED" -eq 1 ]]; then
    printf '\nINSTALLER BERHENTI SEBELUM SELESAI - PASSWORD LOGIN YANG SUDAH DIBUAT:\n'
    printf '  >>> %s <<<\n' "$INITIAL_ADMIN_PASSWORD"
    printf 'Simpan password ini sebelum memperbaiki error instalasi.\n'
    unset INITIAL_ADMIN_PASSWORD
    INITIAL_ADMIN_PASSWORD_CREATED=0
  fi
  return "$exit_code"
}
trap installer_exit_notice EXIT
write_termux_environment() {
  cat > "$CONFIG_DIR/environment.sh" <<EOF
export NEXTHIRA_CONFIG_DIR="$CONFIG_DIR"
export NEXTHIRA_SOURCE_DIR="$SOURCE_DIR"
export NEXTHIRA_DATA_DIR="$DATA_DIR"
export NEXTHIRA_LOG_DIR="$LOG_DIR"
export NEXTHIRA_SYSTEM_BACKUP_DIR="$BACKUP_DIR/system"
export NEXTHIRA_DATABASE_BACKUP_DIR="$BACKUP_DIR/databases"
export NEXTHIRA_BACKUP_SCHEDULE_FILE="$DATA_DIR/backup-schedules.json"
export NEXTHIRA_MONITOR_DB="$DATA_DIR/monitoring.sqlite3"
export NEXTHIRA_BUILD_FILE="$DATA_DIR/build.json"
export NEXTHIRA_APP_DATA_DIR="$DATA_DIR/apps"
export NEXTHIRA_APP_LOG_DIR="$LOG_DIR/apps"
export NEXTHIRA_HOST="$NEXTHIRA_BIND_HOST"
export NEXTHIRA_PORT="$NEXTHIRA_BIND_PORT"
export NEXTHIRA_TERMINAL_SHELL="$(command -v bash || command -v sh)"
EOF
  chmod 0600 "$CONFIG_DIR/environment.sh"
}
create_termux_launcher() {
  local launcher="$PREFIX/bin/nexthira-home"
  cat > "$launcher" <<EOF
#!$PREFIX/bin/bash
set -Eeuo pipefail
APP_DIR="$APP_DIR"
CONFIG_DIR="$CONFIG_DIR"
LOG_DIR="$LOG_DIR"
PID_FILE="$DATA_DIR/nexthira-home.pid"
source "$CONFIG_DIR/environment.sh"
start_app() {
  mkdir -p "$LOG_DIR"
  if [[ -s "\$PID_FILE" ]] && kill -0 "\$(cat "\$PID_FILE")" 2>/dev/null; then
    echo "NexthiraHome is already running (PID \$(cat "\$PID_FILE"))."; return 0
  fi
  cd "\$APP_DIR"
  local bind_host
  bind_host="\$("\$APP_DIR/.venv/bin/python" -c 'from nexthira_home.mobile_runtime import resolve_bind_host; print(resolve_bind_host())' 2>/dev/null || printf '127.0.0.1')"
  export NEXTHIRA_HOST="\$bind_host"
  nohup "\$APP_DIR/.venv/bin/uvicorn" nexthira_home.server:app --host "\$NEXTHIRA_HOST" --port "\$NEXTHIRA_PORT" --workers 1 >> "\$LOG_DIR/nexthira-home.log" 2>&1 </dev/null &
  echo \$! > "\$PID_FILE"
  sleep 2
  if kill -0 "\$(cat "\$PID_FILE")" 2>/dev/null; then echo "NexthiraHome started (PID \$(cat "\$PID_FILE"))."; else echo "Startup failed. Check: $LOG_DIR/nexthira-home.log"; return 1; fi
}
stop_app() {
  if [[ -s "\$PID_FILE" ]] && kill -0 "\$(cat "\$PID_FILE")" 2>/dev/null; then
    kill "\$(cat "\$PID_FILE")"
    rm -f "\$PID_FILE"
    echo "NexthiraHome stopped."
  else
    rm -f "\$PID_FILE"; echo "NexthiraHome is not running."
  fi
}
cmd="status"
if [[ "\$#" -gt 0 ]]; then cmd="\$1"; fi
case "\$cmd" in
  start) start_app ;;
  stop) stop_app ;;
  restart) stop_app; start_app ;;
  status) if [[ -s "\$PID_FILE" ]] && kill -0 "\$(cat "\$PID_FILE")" 2>/dev/null; then echo "Running (PID \$(cat "\$PID_FILE"))."; else echo "Stopped."; exit 1; fi ;;
  logs) tail -n 100 -f "$LOG_DIR/nexthira-home.log" ;;
  *) echo "Usage: nexthira-home {start|stop|restart|status|logs}"; exit 2 ;;
esac
EOF
  chmod 0755 "$launcher"
}

if is_android_runtime && ! is_termux; then
  echo "[NexthiraHome] Android detected, but a valid Termux package environment was not found."
  echo "[NexthiraHome] Refusing to run the Linux installer on Android. Install/launch Termux and run this installer there."
  exit 1
fi

if is_termux; then
  echo "[NexthiraHome] Android / Termux detected."
  pkg update -y
  pkg install -y python bash clang make git procps iproute2 inetutils termux-api
  PACKAGE_MANAGER="pkg"
  ensure_node_runtime
  PYTHON_BIN="$(command -v python || true)"
  if [[ -z "$PYTHON_BIN" ]]; then echo "[NexthiraHome] Python installation failed in Termux."; exit 1; fi
  APP_DIR="$HOME/.local/share/nexthira-home/app"
  CONFIG_DIR="$HOME/.config/nexthira-home"
  DATA_DIR="$HOME/.local/share/nexthira-home"
  LOG_DIR="$HOME/.local/state/nexthira-home/logs"
  BACKUP_DIR="$HOME/NexthiraHome-Backups"
  NEXTHIRA_BIND_HOST="127.0.0.1"
  NEXTHIRA_BIND_PORT="8787"
  mkdir -p "$APP_DIR" "$CONFIG_DIR" "$DATA_DIR" "$LOG_DIR" "$BACKUP_DIR"
  install_application "$PYTHON_BIN"
  PYTHON_RUNTIME_VERSION="$("$APP_DIR/.venv/bin/python" --version 2>&1 | awk '{print $2}')"
  write_termux_environment
  create_credentials
  BUILD_SHA="unknown"
  if command -v git >/dev/null 2>&1 && git -C "$SOURCE_DIR" rev-parse --verify HEAD >/dev/null 2>&1; then BUILD_SHA="$(git -C "$SOURCE_DIR" rev-parse HEAD)"; fi
  printf '{"commit":"%s","installed_at":"%s"}\n' "$BUILD_SHA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$DATA_DIR/build.json"
  chmod 0640 "$DATA_DIR/build.json"
  create_termux_launcher
  if [[ -s "$DATA_DIR/nexthira-home.pid" ]] && kill -0 "$(cat "$DATA_DIR/nexthira-home.pid")" 2>/dev/null; then
    "$PREFIX/bin/nexthira-home" restart
  else
    "$PREFIX/bin/nexthira-home" start
  fi
  echo
  echo "NexthiraHome installed for Termux."
  echo "Start:   $PREFIX/bin/nexthira-home start"
  echo "Status:  $PREFIX/bin/nexthira-home status"
  echo "Logs:    $PREFIX/bin/nexthira-home logs"
  echo "Network: Settings > Android Phone Server"
  echo "Open:    http://127.0.0.1:8787 (local-only by default)"
  echo "Termux uses Mobile mode; host administration features are marked unsupported."
  show_install_summary "Android / Termux" "http://127.0.0.1:8787" "nexthira-home launcher"
  exit 0
fi

if is_android_runtime; then
  echo "[NexthiraHome] Android runtime detected without a usable Termux context; refusing Linux installation."
  exit 1
fi
if [[ "$(id -u)" -ne 0 ]]; then echo "Run this installer as root: sudo bash install.sh"; exit 1; fi
if [[ "$(uname -s)" != "Linux" ]]; then echo "Unsupported OS: $(uname -s). Supported targets are Linux distributions and Android/Termux."; exit 1; fi
OS_ID="$(read_os_value ID)"
PACKAGE_MANAGER=""
if command -v apt-get >/dev/null 2>&1; then PACKAGE_MANAGER="apt-get"
elif command -v dnf >/dev/null 2>&1; then PACKAGE_MANAGER="dnf"
elif command -v pacman >/dev/null 2>&1; then PACKAGE_MANAGER="pacman"
elif command -v apk >/dev/null 2>&1; then PACKAGE_MANAGER="apk"
fi
if [[ -z "$PACKAGE_MANAGER" ]]; then echo "No supported package manager detected (APT, DNF, Pacman, APK)."; exit 1; fi

case "$PACKAGE_MANAGER" in
  apt-get)
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y python3 python3-venv python3-pip python3-dev build-essential util-linux iproute2 procps systemd smartmontools iputils-ping git curl ca-certificates gnupg
    ;;
  dnf) dnf install -y python3 python3-pip python3-devel gcc gcc-c++ make util-linux iproute procps-ng systemd smartmontools iputils git curl ca-certificates ;;
  pacman) pacman -Sy --noconfirm --needed python python-pip base-devel util-linux iproute2 procps-ng systemd smartmontools iputils git curl ca-certificates ;;
  apk) apk add --no-cache python3 py3-pip py3-virtualenv build-base util-linux iproute2 procps openrc smartmontools iputils git curl ca-certificates ;;
esac

ensure_node_runtime
PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "$PYTHON_BIN" ]]; then echo "[NexthiraHome] Python 3 installation failed."; exit 1; fi

APP_DIR="/opt/nexthira-home"
CONFIG_DIR="/etc/nexthira-home"
DATA_DIR="/var/lib/nexthira-home"
LOG_DIR="/var/log/nexthira-home"
BACKUP_DIR="/var/backups/nexthira-home"
ENV_FILE="/etc/default/nexthira-home"
NEXTHIRA_BIND_HOST="0.0.0.0"
NEXTHIRA_BIND_PORT="8787"
mkdir -p "$APP_DIR" "$CONFIG_DIR" "$DATA_DIR" "$LOG_DIR" "$BACKUP_DIR/system" "$BACKUP_DIR/databases" /etc/default
install_application "$PYTHON_BIN"
PYTHON_RUNTIME_VERSION="$("$APP_DIR/.venv/bin/python" --version 2>&1 | awk '{print $2}')"

cat > "$ENV_FILE" <<EOF
NEXTHIRA_CONFIG_DIR=$CONFIG_DIR
NEXTHIRA_SOURCE_DIR="$SOURCE_DIR"
NEXTHIRA_DATA_DIR=$DATA_DIR
NEXTHIRA_LOG_DIR=$LOG_DIR
NEXTHIRA_SYSTEM_BACKUP_DIR=$BACKUP_DIR/system
NEXTHIRA_DATABASE_BACKUP_DIR=$BACKUP_DIR/databases
NEXTHIRA_BACKUP_SCHEDULE_FILE=$DATA_DIR/backup-schedules.json
NEXTHIRA_MONITOR_DB=$DATA_DIR/monitoring.sqlite3
NEXTHIRA_BUILD_FILE=$DATA_DIR/build.json
NEXTHIRA_APP_DATA_DIR=$DATA_DIR/apps
NEXTHIRA_APP_LOG_DIR=$LOG_DIR/apps
NEXTHIRA_HOST=$NEXTHIRA_BIND_HOST
NEXTHIRA_PORT=$NEXTHIRA_BIND_PORT
NEXTHIRA_TERMINAL_SHELL=$(command -v bash || command -v sh)
EOF
chmod 0600 "$ENV_FILE"
create_credentials
install -d -m 0750 "$DATA_DIR"
BUILD_SHA="unknown"
if command -v git >/dev/null 2>&1 && git -C "$SOURCE_DIR" rev-parse --verify HEAD >/dev/null 2>&1; then BUILD_SHA="$(git -C "$SOURCE_DIR" rev-parse HEAD)"; fi
printf '{"commit":"%s","installed_at":"%s"}\n' "$BUILD_SHA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$DATA_DIR/build.json"
chmod 0640 "$DATA_DIR/build.json"

cat > "$APP_DIR/run.sh" <<EOF
#!/bin/sh
set -a
. "$ENV_FILE"
set +a
cd "$APP_DIR"
exec "$APP_DIR/.venv/bin/uvicorn" nexthira_home.server:app --host "\$NEXTHIRA_HOST" --port "\$NEXTHIRA_PORT" --workers 1
EOF
chmod 0755 "$APP_DIR/run.sh"

if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
  cat > /etc/systemd/system/nexthira-home.service <<EOF
[Unit]
Description=Nexthira Home Server Dashboard
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=$APP_DIR
EnvironmentFile=$ENV_FILE
ExecStart=$APP_DIR/.venv/bin/uvicorn nexthira_home.server:app --host $NEXTHIRA_BIND_HOST --port $NEXTHIRA_BIND_PORT --workers 1
Restart=on-failure
RestartSec=3
UMask=0077
KillSignal=SIGINT
TimeoutStopSec=15

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable "$APP_NAME"
  if systemctl is-active --quiet "$APP_NAME"; then
    systemctl restart "$APP_NAME"
  else
    systemctl start "$APP_NAME"
  fi
elif command -v rc-update >/dev/null 2>&1 && command -v rc-service >/dev/null 2>&1; then
  cat > /etc/init.d/nexthira-home <<EOF
#!/sbin/openrc-run
description="Nexthira Home Server Dashboard"
command="$APP_DIR/run.sh"
command_background="yes"
pidfile="/run/nexthira-home.pid"
output_log="$LOG_DIR/nexthira-home.log"
error_log="$LOG_DIR/nexthira-home.log"
EOF
  chmod 0755 /etc/init.d/nexthira-home
  rc-update add nexthira-home default
  if rc-service nexthira-home status >/dev/null 2>&1; then
    rc-service nexthira-home restart
  else
    rc-service nexthira-home start
  fi
else
  echo "No supported init manager detected. Use: $APP_DIR/run.sh"
fi

if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
  sleep 2
  systemctl is-active --quiet "$APP_NAME" || { systemctl --no-pager --full status "$APP_NAME" || true; exit 1; }
elif command -v rc-service >/dev/null 2>&1; then
  rc-service nexthira-home status || true
fi

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
if [[ -z "$OS_ID" ]]; then OS_ID="Linux"; fi
if [[ -z "$IP" ]]; then IP="127.0.0.1"; fi
echo "OS-dependent features are shown in System > Host details."
echo "Do not expose port 8787 directly to the public internet."
show_install_summary "$OS_ID ($PACKAGE_MANAGER)" "http://$IP:8787" "$APP_NAME"
