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
- SMART disk health checks and persistent mounts managed through a guarded /etc/fstab entry
- Scheduled file and MariaDB/PostgreSQL backups with retention; system archive restore rejects overwrites and unsafe paths
- Network diagnostics for ping, DNS resolution, default routes and resolver configuration
- Persistent 30-second monitoring history, configurable thresholds and alert history
- NexthiraHome update checker comparing the installed build with the GitHub main branch
- Curated App Store for selected ARM64/AMD64 container apps, with install, lifecycle controls, logs, and persistent app data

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



## App Store

The App Store provides a small, curated catalog of self-hosted applications: Uptime Kuma, Vaultwarden, Syncthing, Jellyfin, and qBittorrent. It uses Docker Engine for these applications only; Docker is not required by the rest of NexthiraHome and is not installed automatically with the dashboard.

- Install Docker Engine on supported APT-based systems from the App Store when you choose to use it.
- The catalog checks the host architecture before enabling an app. The current catalog targets AMD64 and ARM64 images; unsupported devices are shown as incompatible rather than attempting installation.
- App data is stored separately per application. The default location is `/var/lib/nexthira-home/apps`; mounted drives under `/mnt` or `/media` can be selected to store app data in a `nexthira-apps` directory on that drive.
- The App Store supports install, start, stop, restart, container logs, and uninstall. Uninstall removes the container but deliberately preserves its data directory.
- Jellyfin can optionally receive an existing media directory mounted read-only.
- Published application ports are reachable through the host network. Keep them on a trusted home network and do not expose them directly to the public internet. The catalog does not modify router or firewall rules.

## Storage health and persistent mounts

Install `smartmontools` (the installer includes it) to inspect SMART health on supported disks. Persistent mount configuration is restricted to mountpoints under `/mnt` and uses UUID-based entries marked as managed by Nexthira Home. The dashboard validates the fstab file before accepting changes.

## System file backup

The Backup Center creates compressed file archives under `/var/backups/nexthira-home/system` and can schedule either directory/file backups or backups of a READY MariaDB/PostgreSQL database. Database archives remain in the Database Manager backup directory and can be downloaded or restored from the Databases page. Scheduled jobs run while Nexthira Home is running and apply retention to the scheduled target. System restore rejects path traversal, symbolic links and special files, and never overwrites existing paths. Keep a separate off-host copy of important backups.

## Monitoring and network diagnostics

Host metrics are stored in a local SQLite database under `/var/lib/nexthira-home` and sampled every 30 seconds. Alerts are generated on threshold crossings. Network diagnostics run local `ping`, `getent`, and `ip route` commands; they do not change firewall or interface configuration.

## NexthiraHome application update checker

The System page compares the installed source commit (recorded by `install.sh`) with the latest commit on the repository's `main` branch. When an update is available, the dashboard shows the update command. It does not pull code or restart services automatically.
