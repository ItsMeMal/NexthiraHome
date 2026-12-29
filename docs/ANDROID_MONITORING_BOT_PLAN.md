# NexthiraHome Monitoring Bot

**Implementation status:** A dedicated Telegram bot service is implemented on the standalone Monitoring Bot and Agent branch. It is separate from the AI Agent Messaging Gateway. It has its own BotFather token, configuration file, polling worker, pairing approvals, subscriptions, and alert dispatcher.

## Product behavior

The bot is designed as a conventional Telegram bot, not a plain command-only endpoint:
- /start sends a welcome message with an inline keyboard.
- Inline buttons open an overview and individual CPU, RAM, disk, temperature, battery, sensor, network, service, alert, and uptime reports.
- /menu reopens the controls; BotFather command suggestions are registered when a token is saved.
- Reports use readable headings, emoji, labels, and formatted values.
- Alert and recovery notifications have separate visual formats.
- The dashboard shows connection state, pending pairing requests, approved chats, and subscription counts.

## Independent integration

Configure it from **Monitoring → NexthiraHome Monitoring Bot**:
1. Create a new Telegram bot with BotFather. Do not reuse the AI Agent bot token.
2. Enter the new token in the Monitoring Bot panel and save it.
3. Send /start to the bot in a private chat.
4. Approve the pairing request from the NexthiraHome dashboard.
5. Use /menu or the inline buttons. Select Subscribe to receive alert notifications.

The bot stores its credentials and chat registry separately from the AI Agent Messaging Gateway, under monitoring-bot.json in the NexthiraHome config directory. The token is never returned to the frontend and is written with restrictive permissions. Removing a chat also clears its subscription. The bot accepts private chats only.

## Commands and data

| Command | Purpose |
|---|---|
| /start, /menu, /help | Welcome and interactive menu |
| /status | Host overview |
| /cpu, /ram, /disk | Resource usage |
| /temperature | Available thermal readings |
| /battery | Android battery telemetry when exposed by Termux:API |
| /sensors | One-shot Android sensor sample |
| /network | Interface state and IPv4 addresses |
| /services | systemd/OpenRC status where supported |
| /alerts | Active and recent monitoring alerts |
| /uptime | System uptime |
| /subscribe, /unsubscribe | Enable or pause notifications |

Metrics come from the existing NexthiraHome monitoring collector, psutil, Android mobile runtime, and OS compatibility layer. It does not introduce a second metric collector. Missing sensor or service data must be reported as unavailable, never fabricated. Android sensor sampling is one-shot and rate-limited.

## Notifications

The first standalone version sends existing CPU, memory, disk, and temperature threshold transitions and a single recovery notice. Subscriptions are explicit and per approved chat. Delivery is deduplicated in the existing monitoring database using a recipient key scoped to this standalone bot.

Still planned:
- Critical battery, battery overheat, and battery-health notifications.
- Service-down and service-recovered notifications.
- Host-unreachable and host-recovered notifications.
- Quiet hours, notification routing controls, and daily digest.
- Chat-managed threshold configuration and alert acknowledgement.

## Security boundaries

- No telemetry is shared before dashboard approval.
- Group chats are ignored.
- Bot commands are read-only. No shell execution, filesystem browsing, credential access, service mutation, reboot, or shutdown is exposed.
- Monitoring Bot token, pairing list, and subscriptions are never shared with AI Agent Messaging Gateway.
- AI Gateway API keys and provider routing are unrelated to this Telegram bot.
- Telegram Bot API long polling is used; no public webhook endpoint is required.

## Validation and remaining work

Unit tests cover token secrecy/permissions, inline keyboard structure, HTML escaping, pairing approval, chat subscription lifecycle, and approved/unapproved message flow. CI must pass before merge. A real Telegram account and a physical Android phone are still required for end-to-end checks outside CI. WhatsApp transport for this dedicated monitor bot is not implemented in this release.
