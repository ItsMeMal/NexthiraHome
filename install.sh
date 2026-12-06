#!/usr/bin/env bash
set -Eeuo pipefail

APP_NAME="nexthira-home"
APP_DIR="/opt/nexthira-home"
CONFIG_DIR="/etc/nexthira-home"
ENV_FILE="/etc/default/nexthira-home"
SERVICE_FILE="/etc/systemd/system/nexthira-home.service"
SOURCE_DIR="$(dirname "$(readlink -f "$0")")"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run this installer with sudo: sudo bash install.sh"
  exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
  echo "This installer currently supports Debian/Ubuntu/Armbian systems using APT."
  exit 1
fi

echo "[1/6] Installing system dependencies..."
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y python3 python3-venv python3-pip python3-dev build-essential util-linux iproute2 procps systemd smartmontools

echo "[2/6] Installing application files..."
install -d -m 0755 "$APP_DIR"
rm -rf "$APP_DIR/nexthira_home" "$APP_DIR/web"
cp -a "$SOURCE_DIR/nexthira_home" "$APP_DIR/"
cp -a "$SOURCE_DIR/web" "$APP_DIR/"
cp "$SOURCE_DIR/requirements.txt" "$APP_DIR/requirements.txt"
chown -R root:root "$APP_DIR"
chmod -R go-w "$APP_DIR"

echo "[3/6] Creating Python environment..."
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install --no-cache-dir -r "$APP_DIR/requirements.txt"

echo "[4/6] Creating dashboard credentials..."
install -d -m 0700 "$CONFIG_DIR"
if [[ ! -s "$CONFIG_DIR/password.hash" ]]; then
  ADMIN_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  SALT="$(python3 -c 'import secrets; print(secrets.token_hex(16))')"
  HASH="$(python3 - "$ADMIN_PASSWORD" "$SALT" <<'PY'
import hashlib, sys
password, salt = sys.argv[1], bytes.fromhex(sys.argv[2])
print(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000).hex())
PY
)"
  printf '%s$%s\n' "$SALT" "$HASH" > "$CONFIG_DIR/password.hash"
  chmod 0600 "$CONFIG_DIR/password.hash"
  echo
  echo "============================================================"
  echo "NEXTHIRA HOME ADMIN PASSWORD (shown once - save this now):"
  echo "$ADMIN_PASSWORD"
  echo "============================================================"
  echo
else
  echo "Existing dashboard password retained."
fi

if [[ ! -s "$CONFIG_DIR/session.secret" ]]; then
  python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > "$CONFIG_DIR/session.secret"
  chmod 0600 "$CONFIG_DIR/session.secret"
fi
chown -R root:root "$CONFIG_DIR"
chmod 0700 "$CONFIG_DIR"

echo "[4.5/6] Recording installed application build..."
BUILD_DIR="/var/lib/nexthira-home"
install -d -o root -g root -m 0750 "$BUILD_DIR"
BUILD_SHA="unknown"
if command -v git >/dev/null 2>&1 && git -C "$SOURCE_DIR" rev-parse --verify HEAD >/dev/null 2>&1; then
  BUILD_SHA="$(git -C "$SOURCE_DIR" rev-parse HEAD)"
fi
printf '{"commit":"%s","installed_at":"%s"}\n' "$BUILD_SHA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$BUILD_DIR/build.json"
chmod 0640 "$BUILD_DIR/build.json"

echo "[5/6] Configuring service..."
if [[ ! -f "$ENV_FILE" ]]; then
  cat > "$ENV_FILE" <<'EOF'
NEXTHIRA_HOST=0.0.0.0
NEXTHIRA_PORT=8787
NEXTHIRA_TERMINAL_SHELL=/bin/zsh
NEXTHIRA_COOKIE_SECURE=0
EOF
  chmod 0600 "$ENV_FILE"
fi

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Nexthira Home Server Dashboard
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
Group=root
WorkingDirectory=$APP_DIR
EnvironmentFile=-$ENV_FILE
ExecStart=$APP_DIR/.venv/bin/uvicorn nexthira_home.server:app --host \${NEXTHIRA_HOST} --port \${NEXTHIRA_PORT} --workers 1
Restart=on-failure
RestartSec=3
UMask=0077
KillSignal=SIGINT
TimeoutStopSec=15

[Install]
WantedBy=multi-user.target
EOF

echo "[6/6] Starting Nexthira Home..."
systemctl daemon-reload
systemctl enable --now "$APP_NAME"
sleep 2
if ! systemctl is-active --quiet "$APP_NAME"; then
  systemctl --no-pager --full status "$APP_NAME" || true
  journalctl -u "$APP_NAME" -n 80 --no-pager || true
  exit 1
fi

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "Nexthira Home is running."
echo "Open: http://$IP:8787"
echo "Service: systemctl status nexthira-home"
echo "Logs:    journalctl -u nexthira-home -f"
echo
echo "Remote access: use Tailscale. Do not port-forward 8787 to the public internet."
