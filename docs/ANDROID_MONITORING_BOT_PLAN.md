# Android Monitoring Bot — Design Plan

## Goal

Provide a conventional NexthiraHome monitoring bot that reports the phone/server state and delivers useful alerts without becoming a remote shell or exposing private device data.

This document is a plan only. It does not enable bot commands, notification rules, or new permissions.

## Integration

- Reuse the existing Messaging Gateway and its Telegram Bot API / WhatsApp Web connections.
- Reuse existing chat pairing approval, allowlists, connection settings, and per-chat sessions. Do not create a second bot-token store, pairing flow, or chat registry.
- Route recognized monitoring commands before the existing AI-assistant fallback. Ordinary chat continues to use the configured assistant.
- Read metrics from the existing monitoring, power-monitoring, mobile-runtime, and service modules. Do not create a second metrics collector.

## Commands

| Command | Purpose | Access |
|---|---|---|
| `/start`, `/help` | Welcome, command guide, server binding | Approved chat |
| `/status` | Uptime, CPU, RAM, disk, temperature, reachability | Read-only |
| `/cpu`, `/ram`, `/disk`, `/temperature` | Individual host metrics | Read-only |
| `/battery` | Charge level, temperature, health, voltage, current, charging state | Read-only |
| `/sensors` | Exposed hardware sensors and latest user-requested sample | Read-only |
| `/network` | LAN address, interface state, traffic counters | Read-only |
| `/services` | Managed service status | Read-only |
| `/alerts` | Active and recent alert list | Read-only |
| `/ack <id>` | Acknowledge an alert | Owner/admin |
| `/thresholds` | Show alert thresholds | Read-only |
| `/set-threshold <metric> <value>` | Change a threshold | Owner/admin |
| `/uptime` | Runtime duration and last restart | Read-only |

Every response must identify unavailable metrics instead of returning fabricated or estimated sensor readings. Sensor sampling from chat must stay on-demand; never start an always-on all-sensor stream.

## Alert rules

Initial candidates:
- CPU, memory, disk, and temperature cross configured thresholds.
- Android battery is critically low, overheating, or reports unhealthy status.
- A managed service becomes unavailable and later recovers.
- NexthiraHome becomes unreachable and later responds again.
- Storage crosses a configurable low-space threshold.

Delivery behavior:
- Notify only on state transitions, not on every polling cycle.
- Send one recovery notice when a condition clears.
- Deduplicate repeated events and apply a per-alert cooldown.
- Allow per-chat subscriptions, configurable quiet hours, and an optional daily digest.
- Critical thermal/battery notifications may bypass quiet hours only when the owner explicitly enables that behavior.
- Store alert state in the existing monitoring database; do not persist continuous sensor streams.

## Security and permissions

- Only paired and dashboard-approved chats can read telemetry or receive notifications.
- New chats remain blocked until approved in the dashboard.
- All initial commands are read-only. Acknowledge and threshold changes require owner/admin permission.
- No arbitrary shell execution, filesystem browsing, credential display, environment-variable dumps, private location, SMS, contacts, camera, microphone, or phone-control commands.
- Group chats remain disabled unless separately enabled and approved.
- Destructive actions such as restart, shutdown, or service mutation are out of scope for the first release. Any later addition requires explicit permission and a confirmation step.

## Delivery phases

1. **Read-only MVP:** `/help`, `/status`, `/battery`, `/sensors`, `/services`, and `/alerts` using existing approved Telegram/WhatsApp connections.
2. **Alert dispatcher:** threshold transitions, service-down/recovery, per-chat subscriptions, deduplication, and cooldowns.
3. **Configuration:** owner-only threshold edits, quiet hours, notification routing, and daily digest.
4. **Hardening:** authorization tests, sensor-unavailable tests, rate/flood tests, reconnect tests, and restart/recovery tests.

## Acceptance criteria

- No duplicate gateway, token store, pairing, allowlist, or metrics collector.
- Unapproved chats cannot read telemetry, change settings, or receive private alerts.
- Bot readings match the dashboard source values.
- Unsupported sensors are clearly reported as unavailable.
- One persistent fault produces one alert until resolved, then one recovery notice.
- The first release exposes no arbitrary shell or destructive device/server action.
