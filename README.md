# DRV Bot

Modular backend for the Drunken Reapers Veterans infrastructure.

This project replaces the monolithic `drv-monitor` script with a maintainable architecture:

- server monitoring for Arma 3, Reforger and TeamSpeak 3
- persistent event storage
- XP engine
- rating engine
- RSS/news ingestion with deduplication
- Fluxer publication through webhook
- JSON state export for a separate Fluxer presentation/bot layer
- systemd service
- PostgreSQL as the persistent database

## 1. Architecture

```text
                     ┌──────────────────────────┐
                     │       DRV Bot Core       │
                     │                          │
                     │  monitor / XP / rating   │
                     │  events / news / DB      │
                     └────────────┬─────────────┘
                                  │
                    ┌─────────────┼─────────────┐
                    │             │             │
                    ▼             ▼             ▼
              Game/TS APIs   PostgreSQL    state.json
              A2S / TSQuery       │             │
                                  │             │
                                  ▼             ▼
                             XP / rating    Fluxer bot
                                               │
                                               ▼
                                      Fluxer channels
```

The monitor is deliberately separated from presentation.

The backend detects facts such as:

- server online/offline
- player count changes
- TeamSpeak users joining/leaving
- news items appearing

The XP/rating layer consumes those facts. It does not depend on the formatting of a Fluxer message.

## 2. Important design choices

### PostgreSQL

PostgreSQL is used for persistent data because XP, rating, event history and news deduplication are long-lived application data.

Do **not** reuse Fluxer's internal PostgreSQL database. Create a separate database/user for DRV Bot.

### Webhook vs bot token

The current monitor used a Fluxer webhook to create/update one status message. That functionality is preserved.

A future/full Fluxer bot layer can read the same database/state and handle commands, roles and moderation. This repository does not pretend to know undocumented Fluxer API behavior.

### JSON state

`state/drv-state.json` is a presentation/cache artifact, not the authoritative database.

It allows another local process to consume the latest server state without requiring an HTTP server.

## 3. Directory structure

```text
/opt/drv-bot/
├── main.py
├── requirements.txt
├── .env.example
├── README.md
├── config/
│   └── config.yml
├── database/
│   ├── __init__.py
│   └── db.py
├── events/
│   ├── __init__.py
│   └── event_bus.py
├── monitor/
│   ├── __init__.py
│   ├── a2s.py
│   ├── teamspeak.py
│   └── service.py
├── xp/
│   ├── __init__.py
│   ├── levels.py
│   ├── engine.py
│   └── rating.py
├── news/
│   ├── __init__.py
│   └── rss.py
├── fluxer/
│   ├── __init__.py
│   └── webhook.py
├── state/
│   └── .gitkeep
└── systemd/
    └── drv-bot.service
```

## 4. Installation on the existing Oracle/Fluxer host

The examples assume:

```text
/opt/drv-bot
```

### Create the user

```bash
sudo useradd --system --home /opt/drv-bot --shell /usr/sbin/nologin drvbot
sudo mkdir -p /opt/drv-bot
sudo chown -R drvbot:drvbot /opt/drv-bot
```

If you are migrating from the old `/opt/drv-monitor`, do not delete it until the new service has been tested.

### Python virtual environment

```bash
cd /opt/drv-bot
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt
```

## 5. PostgreSQL

Create a dedicated database.

Example:

```bash
sudo -u postgres psql
```

Then:

```sql
CREATE USER drvbot WITH PASSWORD 'CHANGE_THIS_PASSWORD';
CREATE DATABASE drvbot OWNER drvbot;
\q
```

The application will create its own tables on first start.

Connection string:

```text
postgresql://drvbot:CHANGE_THIS_PASSWORD@127.0.0.1:5432/drvbot
```

If PostgreSQL is on another host, replace `127.0.0.1`.

## 6. Configuration

Copy:

```bash
cp .env.example .env
```

Edit:

```bash
nano .env
```

At minimum configure:

```dotenv
DATABASE_URL=postgresql://drvbot:CHANGE_THIS_PASSWORD@127.0.0.1:5432/drvbot

ARMA3_ENABLED=true
ARMA3_HOST=169.58.225.153
ARMA3_A2S_PORT=2303

REFORGER_ENABLED=true
REFORGER_HOST=169.58.225.153
REFORGER_A2S_PORT=2001

TS_ENABLED=true
TS_HOST=10.0.1.141
TS_QUERY_PORT=10011
TS_VOICE_PORT=9987

FLUXER_WEBHOOK_URL=https://YOUR-FLUXER-WEBHOOK

CHECK_INTERVAL=30
FAIL_THRESHOLD=3
```

### Reforger A2S note

The existing monitor used an A2S query. Keep the actual query port that responds in your environment. The game service listening on `2001` is not automatically proof that the A2S query port is also `2001`.

Test it before enabling production monitoring.

## 7. Test without systemd

```bash
cd /opt/drv-bot
set -a
source .env
set +a

./venv/bin/python main.py
```

You should see logs similar to:

```text
DRV Bot avviato
Arma 3: ONLINE
Reforger: ONLINE
TeamSpeak: ONLINE
```

The first successful cycle creates:

```text
state/drv-state.json
```

and, if configured, publishes the status to Fluxer.

Stop with:

```text
CTRL+C
```

## 8. systemd

Copy the service:

```bash
sudo cp systemd/drv-bot.service /etc/systemd/system/drv-bot.service
```

Reload:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now drv-bot
```

Check:

```bash
systemctl status drv-bot
```

Logs:

```bash
journalctl -u drv-bot -f
```

Restart:

```bash
sudo systemctl restart drv-bot
```

## 9. XP model

XP is intentionally independent from rating.

The initial rules are configurable in `config/config.yml`:

```yaml
xp:
  enabled: true
  join: 5
  leave: 0
  ts_session_minute: 1
  game_session_minute: 2
  daily_cap: 250
```

The engine stores every XP transaction in PostgreSQL.

This makes the system auditable.

Example:

```text
player: 123456
event: game_session
amount: +20
reason: Reforger session
timestamp: ...
```

### Anti-abuse

The first implementation applies a daily cap.

Do not award XP simply because a TeamSpeak connection exists. Presence is evidence of a session, not proof of useful activity.

For a clan environment, future rules can add:

- operation attendance
- training attendance
- mission completion
- staff-confirmed events
- cooldowns
- AFK detection
- per-game multipliers

## 10. Levels

The initial level curve is deliberately simple:

```text
Level 1 = 0 XP
Level 2 = 100 XP
Level 3 = 250 XP
Level 4 = 500 XP
Level 5 = 900 XP
...
```

The exact progression belongs in `xp/levels.py`.

Do not couple XP levels to administrative permissions.

Recommended separation:

```text
XP role        -> progression
Clan role      -> membership/function
Staff role     -> permissions
Game role      -> specialization
```

## 11. Rating

Rating is separate from XP.

The included engine uses a simple bounded score model:

```text
1000 = starting rating
```

and allows positive/negative deltas with bounds.

The current backend intentionally does not invent a gameplay skill rating from server presence alone.

A future rating implementation can use verified events such as:

- PvP match result
- squad objective
- operation attendance
- mission outcome
- staff evaluation

This avoids confusing activity with competence.

## 12. News feed

RSS sources are configured in:

```text
config/config.yml
```

Example:

```yaml
news:
  enabled: true
  interval: 300
  sources:
    - name: Example Source
      url: https://example.org/feed.xml
```

Every item is deduplicated by URL/guid hash in PostgreSQL.

Therefore restarting the service does not republish the same article.

The news module only fetches and stores items. Presentation can later be handled by the Fluxer bot.

## 13. Events

The event bus is the central separation point.

Examples:

```text
SERVER_ONLINE
SERVER_OFFLINE
PLAYER_JOINED
PLAYER_LEFT
TS_USER_JOINED
TS_USER_LEFT
NEWS_ITEM
```

Monitoring code emits events.

XP/rating/news/presentation consumers can subscribe independently.

This means adding a new feature does not require modifying the TeamSpeak parser or the A2S code.

## 14. TeamSpeak behavior

The existing monitor logic has been preserved conceptually:

- ServerQuery connection
- `use port=`
- `serverinfo`
- `channellist`
- `clientlist`
- ServerQuery clients excluded
- real rooms counted
- spacer channels excluded from the room count
- users mapped to their channel
- nickname/channel retained in state

This matches the behavior of the previous `/opt/drv-monitor` implementation.

## 15. Fluxer status message

The webhook publisher maintains one message.

A local file:

```text
state/fluxer_status_message_id
```

stores the message ID.

If the message is deleted, the publisher creates a new one automatically.

The status contains:

- Arma 3
- Reforger
- TeamSpeak
- online/offline state
- players
- map
- latency
- TeamSpeak users grouped by room

## 16. JSON state

Example structure:

```json
{
  "generated_at": "2026-09-25T15:00:00+00:00",
  "servers": {
    "ARMA3": {
      "online": true,
      "players": 4,
      "max_players": 16,
      "map": "Altis"
    },
    "REFORGER": {
      "online": true,
      "players": 3,
      "max_players": 16
    },
    "TEAMSPEAK": {
      "online": true,
      "players": 5,
      "channels": 7,
      "users": []
    }
  }
}
```

The JSON file is atomic: the application writes a temporary file and replaces the old file.

This prevents the presentation bot from reading half-written JSON.

## 17. Migration from drv-monitor

Do not run both services against the same Fluxer status webhook during migration.

Recommended sequence:

1. Stop old monitor.
2. Copy configuration values into `.env`.
3. Test `main.py` manually.
4. Verify Arma 3.
5. Verify Reforger.
6. Verify TeamSpeak.
7. Verify Fluxer status message.
8. Enable `drv-bot.service`.
9. Only after validation, archive `/opt/drv-monitor`.

Example:

```bash
sudo systemctl stop drv-monitor 2>/dev/null || true
sudo systemctl disable drv-monitor 2>/dev/null || true
```

## 18. Security

Protect `.env`:

```bash
chmod 600 /opt/drv-bot/.env
chown drvbot:drvbot /opt/drv-bot/.env
```

Never put:

- Fluxer webhook URLs
- bot tokens
- database passwords

inside Git or the README.

## 19. Next development phase

The backend is intentionally ready for the next layer:

```text
Fluxer Bot
├── /server
├── /players
├── /rank
├── /stats
├── /leaderboard
├── /member
├── role synchronization
├── news publication
├── moderation logs
└── tickets
```

The bot should read the same PostgreSQL database and/or `state/drv-state.json`.

No intermediate HTTP server is required when both processes run on the same Oracle machine.

