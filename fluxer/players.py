"""Read-only presentation of the monitor's atomic JSON snapshot."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def safe_text(value):
    text = re.sub(r"[\r\n]+", " ", str(value or ""))
    text = text.replace("@", "＠")
    return re.sub(r"([\\`*_~|<>])", r"\\\1", text)[:120]


def players_text(path, args, prefix=".", max_age=120):
    names = {"arma3": "ARMA3", "reforger": "REFORGER", "ts": "TEAMSPEAK", "teamspeak": "TEAMSPEAK"}
    if len(args) > 1 or (args and args[0].casefold() not in names):
        return f"Uso: `{prefix}players [arma3|reforger|ts]`"
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
        generated = datetime.fromisoformat(state["generated_at"].replace("Z", "+00:00"))
        if generated.tzinfo is None or not isinstance(state["servers"], dict):
            raise ValueError("Invalid snapshot")
        age = (datetime.now(timezone.utc) - generated).total_seconds()
        if age < -60:
            raise ValueError("Future snapshot")
    except (OSError, ValueError, KeyError, TypeError):
        return "⚠️ Stato del monitor assente o non valido. Verifica drv-bot e STATE_FILE."
    selected = [names[args[0].casefold()]] if args else list(dict.fromkeys(names.values()))
    lines = ["👥 **Giocatori e utenti rilevati**", f"Rilevazione: `{generated.isoformat(timespec='seconds')}`"]
    if age > max_age:
        lines.append("⚠️ **Dati non aggiornati: questa è l'ultima rilevazione, non una conferma della presenza attuale.**")
    for key in selected:
        data = state["servers"].get(key)
        lines.extend(["", f"**{key}**"])
        if not isinstance(data, dict):
            lines.append("Monitoraggio non disponibile.")
        elif not data.get("online"):
            lines.append("🔴 Offline nell'ultima rilevazione.")
        elif key == "TEAMSPEAK":
            users = data.get("users") or []
            if not users:
                lines.append("Nessun utente rilevato.")
            for user in users[:30]:
                lines.append(f"• {safe_text(user.get('nickname'))} — {safe_text(user.get('channel') or 'N/D')}")
            if len(users) > 30:
                lines.append(f"… altri {len(users) - 30} utenti.")
        elif not data.get("player_query_ok"):
            lines.append(f"🟢 Online · giocatori: `{data.get('players', 'N/D')}` · nomi A2S non disponibili.")
        else:
            players = data.get("player_names") or []
            lines.append(f"🟢 Online · giocatori dichiarati: `{data.get('players', len(players))}`")
            lines.extend(f"• {safe_text(name)}" for name in players[:30])
            if not players:
                lines.append("Nessun nome rilevato.")
            if len(players) > 30:
                lines.append(f"… altri {len(players) - 30} nomi.")
    return "\n".join(lines)[:3800]
