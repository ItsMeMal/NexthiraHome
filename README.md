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
- Multi-server Proxmox VE manager using API tokens, with QEMU/LXC inventory, guest power actions, and snapshot management
- LAN device discovery for directly connected private IPv4 subnets (up to 256 addresses), including MAC/neighbor status and Wake-on-LAN
- Persistent 30-second monitoring history, configurable thresholds and alert history
- NexthiraHome update checker comparing the installed build with the GitHub main branch
- Curated App Store for selected ARM64/AMD64 container apps, with install, lifecycle controls, logs, and persistent app data
- In-browser UTF-8 text editor (up to 1 MB), with syntax highlighting where editor assets are available and automatic backups before saving
- Installable Progressive Web App (PWA) shell for supported browsers; offline cache is limited to static UI assets and never caches API responses
- OpenAI-compatible multi-provider AI Gateway with provider fallback and separately managed client API keys
- NexthiraHome AI Agent with persistent memory, reusable text skills, read-only host/service/app inspection tools, and approval-gated App Store install proposals
- AI Agent Messaging Gateway for Telegram Bot API long polling and WhatsApp Web through Baileys (no Meta Cloud API), with independent per-chat sessions and dashboard pairing approval
- Standalone Telegram Monitoring Bot with its own token, chat approvals, inline keyboard menu, formatted reports, and alert/recovery notifications

## OS-aware installation

The installer detects Android/Termux before selecting a Linux package path, then detects the OS family, package manager, init system, architecture and available host commands. Android detection fails closed: if Android is detected but a usable Termux package environment is not found, installation stops instead of attempting Linux package commands. Supported package manager paths are APT (Debian, Ubuntu, Armbian), DNF (Fedora / RHEL-family), Pacman (Arch-family), APK (Alpine), and pkg (Android / Termux).

The installer provisions Python and the OS packages needed by the dashboard when they are missing. It also ensures Node.js 20+ and npm for the optional WhatsApp bridge, targeting Node.js 24 LTS; Debian/Ubuntu/Armbian APT systems use the official NodeSource 24.x repository when their bundled Node.js is too old. If Node.js cannot be provisioned on a platform, the dashboard still installs, but the WhatsApp bridge remains unavailable until Node.js 20+ and npm are installed. WhatsApp's JavaScript packages are installed on demand from the Messaging Gateway setup panel. The installer does not install Docker or database servers automatically because those are optional services. It uses an already active systemd/OpenRC init system rather than replacing or installing a new init system.

### Linux — one command

    curl -fsSL https://raw.githubusercontent.com/ItsMeMal/NexthiraHome/main/install-curl.sh | sudo bash

Linux installation requires root because host administration features manage services, users, disks and power controls. The curl bootstrap keeps a source checkout at /opt/nexthira-home-source, then runs the OS-aware installer. Service startup uses systemd or OpenRC when active; unsupported init environments receive a manual run command.

### Android / Termux — one command

    curl -fsSL https://raw.githubusercontent.com/ItsMeMal/NexthiraHome/main/install-curl.sh | bash

The Termux bootstrap keeps a source checkout under ~/.local/share/nexthira-home/source and installs NexthiraHome as the regular Android app user. The dashboard listens on http://127.0.0.1:8787 by default. In Settings → Android Phone Server, you can explicitly switch to a private Wi-Fi/Ethernet IPv4 address for access from other devices on the same LAN; the server never binds to every interface for this option. Run nexthira-home restart in Termux after changing the network mode. The same panel reads battery telemetry through Termux:API, lists the hardware sensors exposed by Android, provides an on-demand one-shot sample of all exposed sensors, displays readable kernel thermal zones, and can create a Termux:Boot startup script. Sensor availability depends on phone hardware, firmware, kernel/HAL, and Android permissions; unavailable readings are not estimated. Install the matching Termux:API and Termux:Boot companion apps from the same source as Termux; open Termux:Boot once before relying on boot startup. Use nexthira-home status, nexthira-home logs, and nexthira-home stop to manage it. Termux Mobile mode does not provide Linux host user administration, host service management, disk mounting, SMART, database administration, Docker App Store, or host power control.

### Manual installation

The Git clone method remains available: clone this repository, enter the directory, then run sudo bash install.sh on Linux or bash install.sh on Termux.

The System page displays the detected OS mode and individual feature availability. Unsupported controls are hidden or disabled, and the API rejects unsupported privileged operations.

See docs/OS_COMPATIBILITY.md for the full capability matrix and platform-specific behavior.

## File editor, PWA and AI Gateway

The dashboard interface is available in English (default) and Bahasa Indonesia. Select the display language in Settings; the preference is stored in the browser and applies to static pages, dialogs, and dynamically rendered dashboard controls.

The File Manager editor handles UTF-8 text files up to 1 MB. Before a changed file is overwritten, NexthiraHome creates a private backup (directory mode 0700; files mode 0600), keeping the 10 most recent versions per file. Symbolic-link targets are rejected. CodeMirror provides syntax highlighting when its browser assets load; a plain-text fallback remains available.

NexthiraHome includes a Progressive Web App manifest, 192px and 512px app icons, a service worker, and an **Install** control in the dashboard header. Chromium browsers can launch the native install prompt when the origin meets browser requirements; iOS Safari uses the Share → Add to Home Screen flow. Installation requires HTTPS or localhost/loopback; ordinary HTTP on a LAN IP is not a secure context in modern browsers. The service worker caches only the static application shell and assets. API responses, authenticated data, AI messages, and Gateway calls are never cached. The dashboard still needs a live connection to its NexthiraHome server for monitoring and management.

The AI Gateway accepts OpenAI-compatible requests:

- Base endpoint: \`https://YOUR-NEXTHIRAHOME-HOST/v1\`
- Chat completions: \`POST /v1/chat/completions\`
- Model alias: \`nexthira/default\`
- Model discovery: \`GET /v1/models\`
- Authentication: \`Authorization: Bearer YOUR_NEXTHIRA_GATEWAY_KEY\`

Configure the default provider in the Asisten AI page and add additional providers there. The configured default is tried first; other enabled providers are fallback candidates for rate limits, timeouts, and upstream server errors. Gateway API keys are generated separately from the dashboard login, stored as hashes, shown only once, and can be revoked from the dashboard. The first version supports non-streaming chat completions. Keep the Gateway on a trusted LAN or private network and do not publish it without HTTPS and an access policy.

The AI assistant can inspect the curated App Store and prepare an install proposal when asked to deploy one of those apps. A proposal shows the app, port and storage target and expires after 15 minutes. The server runs the existing App Store installation function only after the user presses **Setujui & deploy**. The agent cannot run arbitrary shell commands, install arbitrary images, deploy Git repositories or Docker Compose projects, provision VMs/LXCs, or remove apps. Those operations are not enabled in this initial version.

## Security notes

On Linux, the host backend runs as root because some dashboard controls administer services, users, packages, disks and power. Termux runs unprivileged as the Android app user and binds to localhost by default. Its optional LAN mode binds only to a detected private Wi-Fi/Ethernet IPv4 address and still requires the dashboard password. Use a trusted network and never configure public port forwarding for 8787. Android battery optimization and manufacturer process management may still stop background work; a Termux:Boot script and optional wake lock improve availability but cannot guarantee 24/7 uptime.

## Monitoring Bot

NexthiraHome has a **standalone Telegram Monitoring Bot** with its own BotFather token, configuration file, pairing approvals, and alert subscriptions. It is separate from the AI Agent's Telegram/WhatsApp Messaging Gateway. Create a dedicated Telegram bot and configure it from **Monitoring → NexthiraHome Monitoring Bot**; do not reuse the AI Agent bot token.

The Telegram bot uses an inline keyboard menu and formatted reports for server overview, CPU, RAM, disk, temperature, Android battery and one-shot sensors, network interfaces, services, alerts, and uptime. It supports /menu, /status, /cpu, /ram, /disk, /temperature, /battery, /sensors, /network, /services, /alerts, and /uptime. /subscribe and /unsubscribe control alert/recovery notifications. Only approved private chats receive telemetry. The bot is read-only and cannot execute shell commands, browse files, read credentials, or control host services/power.

The first standalone release delivers existing CPU, memory, disk, and temperature threshold transitions plus recovery notices. Battery/service failure alerts, host-unreachable alerts, configurable quiet hours, daily digests, and chat-managed thresholds remain later work.

See [docs/ANDROID_MONITORING_BOT_PLAN.md](docs/ANDROID_MONITORING_BOT_PLAN.md) for supported behavior and remaining phases.

## AI Agent Workspace

The NexthiraHome AI Agent runs independently from the AI Gateway API. It uses the configured AI providers, but has its own persistent memory and text-based skills workspace. Memory and skills are stored in a local SQLite database with restricted permissions. The agent can explicitly remember/search/forget facts and list/read/create text skills when asked. Credential-like content is rejected from memory. Skills are prompt instructions only; they are not executable code.

The current tool surface includes curated App Store discovery and approval-gated installation proposals. Installation still requires a dashboard approval. The agent does not have unrestricted shell access or arbitrary server-file editing. Its Telegram/WhatsApp interface is configured under **AI Assistant → Messaging Gateway**; this is the AI Agent's chat channel, not the standalone Monitoring Bot.

## Service management

On systemd hosts, each web terminal session runs in its own transient
`nexthira-terminals.slice` scope. Commands and background daemons launched from
the terminal therefore do not become children of `nexthira-home.service` and are
not killed when the dashboard is restarted. Use dedicated systemd service units
for daemons that must start automatically after a host reboot.

On systemd hosts:

    sudo systemctl status nexthira-home
    sudo systemctl restart nexthira-home
    sudo journalctl -u nexthira-home -f

On OpenRC hosts:

    sudo rc-service nexthira-home status
    sudo rc-service nexthira-home restart

On Termux use the nexthira-home launcher commands documented above.

## Configuration

On Linux, edit /etc/default/nexthira-home. On Termux, edit ~/.config/nexthira-home/environment.sh.

- NEXTHIRA_HOST (Linux default 0.0.0.0; Termux default 127.0.0.1)
- NEXTHIRA_PORT (default 8787)
- NEXTHIRA_TERMINAL_SHELL (detected from the installed shell)

Restart the service/launcher after changing configuration.


## Proxmox Manager

Add one or more Proxmox VE servers from the dashboard using an HTTPS URL and a dedicated API token. NexthiraHome tests the connection before saving it, then reads cluster VM/LXC resources and can request start, shutdown, reboot, or force-stop actions. The guest list also provides snapshot listing, creation, deletion, and rollback for QEMU VMs and LXC containers. Snapshot operations run as Proxmox tasks; check the Proxmox task log for completion or errors.

- Use a dedicated Proxmox user/token with only the required audit, VM power-management, and snapshot privileges; do not use the root account token.
- Inventory and snapshot listing require `VM.Audit`; guest power actions require `VM.PowerMgmt`; creating/deleting snapshots requires `VM.Snapshot`. Snapshot rollback requires `VM.Snapshot.Rollback` or `VM.Snapshot` depending on the installed Proxmox VE version. Assign only the additional privileges needed for the actions you plan to use.
- Token secrets are stored in the NexthiraHome config directory in a file with mode 0600 (config directory mode 0700). Secrets are never returned to the browser.
- TLS certificate verification is enabled by default. Disable it only for a self-signed certificate on a trusted network.
- The API token must have the appropriate Proxmox ACL permissions for the selected inventory, power, and snapshot actions. Snapshot storage must support snapshots; NexthiraHome does not create an external backup.

## Proxmox Monitoring

The separate Proxmox Monitoring page reads node status, node RRD history, VM/LXC resource usage, and per-node storage inventory directly from each configured Proxmox API connection. It supports 1-hour, 24-hour, 7-day, and 30-day RRD windows. It does not replace the existing host monitoring history and does not install Prometheus or Grafana.

The configured API token needs read-only `Sys.Audit`, `VM.Audit`, and `Datastore.Audit` permissions propagated to the relevant resources. Monitoring performs read-only API requests; existing guest power actions remain in Proxmox Manager.

## LAN Device Discovery

The LAN page scans only private IPv4 subnets directly attached to the NexthiraHome host, with a maximum of 256 addresses per scan. It uses ping responses and the local neighbor table to report discovered IP/MAC information. Devices with a known MAC address can receive a Wake-on-LAN packet on UDP port 9.

- Requires the host's `ip` (iproute2) and `ping` commands.
- Devices that block ping and do not appear in the neighbor table may not be discovered.
- Wake-on-LAN requires support and configuration in the target NIC, firmware/BIOS and operating system. It works best within the same local network.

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

The App Store provides a curated catalog of self-hosted applications: Uptime Kuma, Vaultwarden, Syncthing, Jellyfin, qBittorrent, Gitea, Mealie, and ChangeDetection.io. It uses Docker Engine for these applications only; Docker is not required by the rest of NexthiraHome and is not installed automatically with the dashboard.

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


## Power monitoring

The Monitoring page reads supported Linux power sources without requiring an additional package:

- The Linux hwmon interface exposes power sensor readings through power*_input values, expressed in microwatts. Each hardware sensor is shown separately.
- Top-level Linux powercap energy_uj counters are sampled to calculate CPU/SoC-domain Watt and accumulated kWh. Nested counters are skipped to avoid overlapping package/core measurements.
- Daily and monthly kWh values are accumulated only while NexthiraHome can sample the source. The monitoring history is stored locally in power.sqlite3.
- Different sensors are never added together because their measurement scope may overlap or cover only part of the device.
- Devices and kernels without readable power sensors show Sensor tidak tersedia. No guessed Watt values are displayed. Termux and ARM boards use the same discovery path, but availability depends on the device kernel and drivers.

A reading is not guaranteed to represent whole-system wall power. A CPU/SoC energy counter covers that package; a hwmon reading covers only what its hardware driver reports. An external meter is still required to measure the complete device at the electrical outlet.


## NexthiraHome application update checker

The System page compares the installed source commit (recorded by `install.sh`) with the latest commit on the repository's `main` branch. When an update is available, the dashboard shows the update command. It does not pull code or restart services automatically.


## AI Agent Messaging Channels

The AI Agent can be reached through Telegram and WhatsApp using **AI Assistant → Messaging Gateway**. Telegram uses Bot API long polling, so the host does not need a public webhook endpoint. Use a Telegram bot token dedicated to the AI Agent; keep it different from the standalone Monitoring Bot token.

WhatsApp uses Baileys to link an existing WhatsApp account through **Linked devices**. It does not use the Meta Cloud API. The WhatsApp adapter requires Node.js 20 or later and npm; install those with the host OS package manager, then use **Install bridge dependencies** in the dashboard. The bridge pins Baileys 7.3.1.

New chats are untrusted until approved from the dashboard. Only approved one-to-one chats can reach the AI Agent. Sessions are stored separately per chat with restrictive file permissions. The /reset command clears one chat's history. Agent memory and skills are maintained in the separate Agent Workspace.

WhatsApp Web automation through Baileys is unofficial and may be affected by protocol changes or WhatsApp account restrictions. Use only an account you control and do not use the integration for unsolicited or bulk messaging. Groups and media/voice messages are not processed in this initial version.
