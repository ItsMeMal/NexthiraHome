# OS Compatibility and Installation Modes

NexthiraHome detects the operating system, distribution family, CPU architecture, package manager, init system, privilege level, and available host commands at runtime. The installer and dashboard use that result to select an installation mode and to report which controls are actually available.

## Installer targets

| Environment | Installer path | Service startup |
|---|---|---|
| Debian / Ubuntu / Armbian | APT | systemd when active |
| Fedora / RHEL-family | DNF | systemd when active |
| Arch Linux / Manjaro | Pacman | systemd when active |
| Alpine Linux | APK | OpenRC when active |
| Android / Termux | pkg | Termux launcher command |
| Windows / macOS | Not supported | — |

Recommended one-command bootstrap installation:

Linux (run as root):

    curl -fsSL https://raw.githubusercontent.com/ItsMeMal/NexthiraHome/main/install-curl.sh | sudo bash

Android / Termux (run as the normal Termux user):

    curl -fsSL https://raw.githubusercontent.com/ItsMeMal/NexthiraHome/main/install-curl.sh | bash

The bootstrap installs Git when needed, keeps a persistent source checkout, and then invokes the same OS-aware install.sh. Linux source is stored at /opt/nexthira-home-source; Termux source is stored at ~/.local/share/nexthira-home/source. Existing source checkouts are updated with fast-forward-only pulls; local changes are not forcibly reset.

Manual installation from a Git checkout remains supported:

    sudo bash install.sh   # Linux
    bash install.sh        # Termux

Linux installation uses /opt/nexthira-home, /etc/nexthira-home, /var/lib/nexthira-home, /var/log/nexthira-home, and /var/backups/nexthira-home. Termux uses directories below the Termux user's home directory and does not request root access.

## Runtime modes

- **Full**: the detected host has the minimum set of host controls required by the current feature set.
- **Partial**: NexthiraHome can run, but one or more host-control capabilities are missing.
- **Mobile**: Termux mode. The dashboard binds to 127.0.0.1:8787 and runs as the regular Android app user.
- **Unsupported**: the current OS/runtime is not a supported Linux or Termux environment.

The System page shows each capability, its availability, and the reason when it is unavailable. The UI hides unsupported navigation items and disables unsupported update, user, and power actions. The API also rejects unsupported privileged operations instead of attempting commands that do not exist.

## Capability boundaries

| Capability | Linux | Android / Termux |
|---|---|---|
| Host metrics / monitoring | When supported by psutil | Available with Android process visibility limits |
| Web terminal | POSIX PTY and detected shell | Termux shell, running as the Termux user |
| Package updates | APT, DNF, Pacman, APK | pkg |
| Service management | systemd or OpenRC | Not exposed as Android host service management |
| System logs | journalctl or readable host logs | NexthiraHome application log |
| Linux user administration | Root plus user administration tools | Disabled |
| Disk mounting / persistent fstab | Root plus lsblk/mount tools | Disabled |
| SMART health | Supported block device plus smartctl | Disabled |
| Database Manager | Current adapter: Debian-family + APT + systemd | Disabled |
| Docker App Store | Existing Docker runtime; automatic install currently requires Debian-family + APT + systemd | Disabled |
| Host reboot / shutdown | Root plus systemd or OpenRC | Disabled |
| Power readings | Linux powercap / hwmon sensors; automatic reference profile for explicitly supported hardware; optional manual override for unknown devices | Same detection and automatic profile lookup when the board is recognized; optional manual override if no preset exists |
| File manager | Restricted by filesystem permissions | Restricted to the Termux user's home directory |
| Backup / restore | Writable configured paths | Termux-owned application paths |

A detected capability is not a guarantee that every device or kernel exposes the underlying hardware. For example, SMART data requires a supported disk/controller and permission to access it.

## Termux operation

After installation:

    nexthira-home start
    nexthira-home status
    nexthira-home logs
    nexthira-home stop

Open http://127.0.0.1:8787 in the same phone. The launcher stores the process ID and application logs under the Termux home directory. It is not an Android system service and does not automatically start after a reboot. Automatic startup can be configured separately with a compatible Termux boot add-on.

The Termux file manager is intentionally confined to the Termux user's home directory. It cannot administer Android's host users, system services, block devices, or power state. Docker-in-Docker and the cPanel-style host administration features are not part of this mobile mode.

## OS detection API

GET /api/system/info includes a platform object containing:

- mode, os_name, os_id, os_family, and os_version
- kernel, architecture, and python
- package_manager and init_system
- is_termux and is_root
- capabilities: individual supported flags with explanatory reason strings

Feature code should consult the capability map before invoking OS-specific commands. Do not infer support from the distribution name alone.


### Power monitoring modes

Power monitoring prefers readable hardware sources from Linux powercap and hwmon. If no actual sensor is available, NexthiraHome checks the device-tree model and CPU information for a built-in reference profile. Recognized hardware can receive an estimate without asking the user to enter Watt values.

The initial built-in profile covers FiberHome HG680P / Amlogic S905X devices. It uses a reference range of roughly 2.5 W at idle and 5 W as a light-load reference, then interpolates against CPU utilization. This is a low-confidence device-class estimate, not a guaranteed maximum or a physical measurement. Published references include a community HG680P setup reporting roughly 2–3 W idle and below 5 W under light DNS service load, plus two separate S905X TV-box power-meter reviews with idle measurements around 2.2–2.4 W:

- https://banghasan.com/post/2026/10/10/adguard-home-stb-hg680p/
- https://www.cnx-software.com/2016/08/05/nexbox-a95x-amlogic-s905x-tv-box-review-part-2-android-6-0-and-kodi-16-1/
- https://www.cnx-software.com/2016/07/30/mini-m8s-ii-tv-box-amlogic-s905x-review-part-2-android-6-0-firmware/

Other devices without a built-in profile remain unestimated until the user optionally configures a manual profile. A manual profile is an override, not a requirement for recognized hardware. Actual powercap / hwmon readings always take precedence over both automatic and manual estimates.

Manual profile behavior:

- **Idle power (W):** the expected whole-device draw while CPU utilization is low.
- **Peak power (W):** the user-entered reference at full CPU load; it must be greater than the idle value.
- Estimated watts are linearly interpolated between those two values using CPU utilization. Energy totals are accumulated from periodic samples and are not extrapolated across long gaps.
- The estimate does not automatically account for peripherals, displays, power-supply losses, or workloads not represented by CPU utilization. An adapter's maximum rating is not the device's actual idle or peak consumption.


Power monitoring prefers readable hardware sources from Linux powercap and hwmon. When no hardware power source is available, the dashboard can optionally use a software estimate based on CPU utilization and a user-entered device profile:

- **Idle power (W):** the expected whole-device draw while the CPU is idle.
- **Maximum power (W):** the expected whole-device draw under full CPU load; it must be greater than the idle value.
- Estimated watts are linearly interpolated between those two values using CPU utilization. Energy totals are accumulated from the periodic samples and are not extrapolated across long gaps.
- This is a model, not a physical measurement. It does not discover the true wattage of a device or automatically account for peripherals, displays, power-supply losses, or workloads not represented by CPU utilization. Configure values from device documentation or an external measurement; an adapter's maximum rating is not the device's actual idle or peak consumption.
- Actual hardware sensor readings always take precedence. Estimated values are shown only when no readable hardware power sensor is found and the estimate profile is enabled.
