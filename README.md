# Nexthira Home

A custom, lightweight homelab control panel for Armbian devices such as the HG680P. Built with FastAPI, psutil, and a vanilla HTML/CSS/JavaScript interface.

## Features

- Live CPU, memory, temperature, uptime, network, and storage metrics
- Disk and mount overview
- systemd service controls
- Recent system journal and process list
- Browser terminal over an authenticated WebSocket
- User account administration
- Package updates, reboot, and shutdown controls
- Cookie-based login with a password generated during installation

## Install on Armbian / Debian Bookworm

    git clone https://github.com/ItsMeMal/NexthiraHome.git
    cd NexthiraHome
    sudo bash install.sh

The installer creates a random administrator password and prints it once. Save it. The dashboard listens on port 8787 by default.

Open http://SERVER-IP:8787 from your LAN. For remote access, use Tailscale; do not expose port 8787 directly to the public internet. A convenient private HTTPS endpoint is:

    sudo tailscale serve --bg 443 http://127.0.0.1:8787

Then open the HTTPS device name shown by tailscale serve status.

## Security notes

The backend runs as root because the dashboard provides service, user, package, power, and terminal administration. Protect access with the generated password, keep it on a trusted LAN or Tailscale network, and never configure public port forwarding for 8787. Use a dedicated Tailscale ACL/device policy where possible.

## Service management

    sudo systemctl status nexthira-home
    sudo systemctl restart nexthira-home
    sudo journalctl -u nexthira-home -f

## Configuration

Edit /etc/default/nexthira-home:

- NEXTHIRA_HOST (default 0.0.0.0)
- NEXTHIRA_PORT (default 8787)
- NEXTHIRA_TERMINAL_SHELL (default /bin/zsh, falls back to /bin/bash)

Restart after changing configuration:

    sudo systemctl restart nexthira-home


## Database management

The authenticated dashboard includes a Database page for MariaDB/MySQL-compatible servers and PostgreSQL on Debian, Ubuntu, and Armbian systems using APT.

- Install MariaDB server/client or PostgreSQL server/client from the dashboard. Package installation runs as a background task and writes to `/var/log/nexthira-home-database-install.log`.
- Create and remove databases, create login users, change passwords, and assign read-only, read-write, or database-admin privileges.
- Remote listener configuration is disabled by default. PostgreSQL requires a specific trusted CIDR; unrestricted networks are rejected. MySQL/MariaDB accounts should use exact source hosts instead of `%`.
- The dashboard does not modify UFW/nftables rules or expose database ports automatically. Keep database access on a trusted LAN or VPN; do not publish database ports directly to the internet.
- Database dumps are stored under `/var/backups/nexthira-home/databases` with restricted permissions. MariaDB uses SQL dumps; PostgreSQL uses custom-format dumps. Restore requires typing the exact target database name.
- Database administration uses the host's local administrative socket (MariaDB/MySQL) and the local `postgres` OS account (PostgreSQL). If local administrative access is unavailable, the page reports the engine error instead of storing database administrator passwords in dashboard settings.

Backups are not a substitute for an off-host copy. Copy important backups to separate storage.
