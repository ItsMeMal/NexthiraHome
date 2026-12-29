# NexthiraHome Monitoring Bot

**Implementation status:** Read-only commands and threshold-alert delivery are implemented in `feature/monitoring-bot-mvp`; the broader configuration and extra alert sources remain planned until their own tests are added.

## Goal

Provide a conventional NexthiraHome monitoring bot that reports the phone/server state and delivers useful alerts without becoming a remote shell or exposing private device data.

The first implementation reuses the existing Messaging Gateway, monitoring collector, alert database, Android runtime, and OS compatibility layer. It does not introduce a second bot token, chat registry, metric collector, or remote shell.

## Integration

- Reuse the existing Messaging Gateway and its Telegram Bot API / WhatsApp Web connections.
- Reuse existing chat pairing approval, allowlists, connection settings, and per-chat sessions. Do not create a second bot-token store, pairing flow, or chat registry.
- Route recognized monitoring commands before the existing AI-assistant fallback. Ordinary chat continues to use the configured assistant.
- Read metrics from the existing monitoring, mobile-runtime, psutil, and OS compatibility modules. Do not create a second metrics collector.
- Keep subscriptions in the existing Messaging Gateway configuration and alert delivery deduplication in the existing monitoring SQLite database.
- Run the alert dispatcher as a managed Messaging Gateway background task; it checks for transitions every 15 seconds.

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
| `/subscribe` | Subscribe this approved chat to alert/recovery notifications | Own chat |
| `/unsubscribe` | Stop notifications for this approved chat | Own chat |

Every response must identify unavailable metrics instead of returning fabricated or estimated sensor readings. Sensor sampling from chat must stay on-demand; never start an always-on all-sensor stream.

## Alert rules

Initial candidates:
- CPU, memory, disk, and temperature cross configured thresholds.
- Android battery is critically low, overheating, or reports unhealthy status.
- A managed service becomes unavailable and later recovers.
- NexthiraHome becomes unreachable and later responds again.
- Storage crosses a configurable low-space threshold.

Delivery behavior:
- Implemented first: deliver existing CPU, memory, disk, and temperature threshold alerts from the monitoring database.
- Notify only on state transitions, not on every polling cycle.
- Send one recovery notice when a condition clears, but only when the corresponding alert was previously delivered to that chat.
- Deduplicate raised/recovered events per recipient in the existing monitoring SQLite database.
- Require explicit `/subscribe`; `/unsubscribe` stops notifications. New/unpaired chats never receive telemetry or alerts.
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

1. **Read-only MVP — implemented:** `/help`, `/status`, `/cpu`, `/ram`, `/disk`, `/temperature`, `/battery`, `/sensors`, `/network`, `/services`, `/alerts`, and `/uptime`. All use existing approved Telegram/WhatsApp connections. Sensor sampling is one-shot and rate-limited per chat.
2. **Basic alert dispatcher — implemented:** existing CPU/memory/disk/temperature threshold transitions and recovery messages, with explicit per-chat subscriptions and persistent deduplication.
3. **Expanded alert sources — planned:** battery critical/overheat/unhealthy, service-down/recovery, and host unreachable/recovered checks.
4. **Configuration — planned:** owner-only threshold edits, quiet hours, notification routing controls, and daily digest.
5. **Hardening — ongoing:** authorization, sensor-unavailable, alert persistence, and subscription tests; add flood/reconnect/restart/recovery tests before expanding actions.

## Acceptance criteria

- No duplicate gateway, token store, pairing, allowlist, or metrics collector.
- Unapproved chats cannot read telemetry, change settings, or receive private alerts.
- Bot readings match the dashboard source values.
- Unsupported sensors are clearly reported as unavailable.
- One persistent fault produces one alert until resolved, then one recovery notice.
- The first release exposes no arbitrary shell or destructive device/server action.
