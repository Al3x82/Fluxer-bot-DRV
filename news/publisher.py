import os
import requests
import re

STEAM_CLAN_IMAGE_BASE = "https://clan.cloudflare.steamstatic.com/images"


def extract_steam_image(text):
    text = str(text or "")

    match = re.search(
        r"\{STEAM_CLAN_IMAGE\}/([^\s\]\[\"'<>]+)",
        text,
        flags=re.IGNORECASE,
    )

    if not match:
        return None

    path = match.group(1).lstrip("/")
    return f"{STEAM_CLAN_IMAGE_BASE}/{path}"


def neutralize_mentions(text):
    return str(text or "").replace("@", "@\u200b")


def format_news_message(item, summary_limit=900):
    source = neutralize_mentions(item.get("source") or "News")
    title = neutralize_mentions(item.get("title") or "News")

    raw_summary = str(item.get("summary") or "")

    # Estrae eventuale immagine Steam prima di pulire il testo.
    image_url = extract_steam_image(raw_summary)

    # Rimuove il placeholder dell'immagine dal testo.
    summary = re.sub(
        r"\{STEAM_CLAN_IMAGE\}/[^\s\]\[\"'<>]+",
        "",
        raw_summary,
        flags=re.IGNORECASE,
    )

    summary = neutralize_mentions(summary)
    summary = re.sub(r"\s+", " ", summary).strip()

    if len(summary) > summary_limit:
        summary = summary[: summary_limit - 1].rstrip() + "…"

    news_url = str(item.get("url") or "").strip()

    lines = [
        f"📰 **{source}**",
        f"## {title}",
    ]

    if summary:
        lines += [
            "",
            summary,
        ]

    if news_url:
        lines += [
            "",
            f"🔗 [Leggi la notizia completa]({news_url})",
        ]

    # URL immagine separato per permettere a Fluxer
    # di generare l'anteprima.
    if image_url:
        lines += [
            "",
            image_url,
        ]

    return "\n".join(lines)[:1900]


class FluxerNewsPublisher:
    def __init__(self, channel_id=None):
        instance_url = os.getenv("FLUXER_INSTANCE_URL", "").strip().rstrip("/")
        self.token = os.getenv("FLUXER_BOT_TOKEN", "").strip()
        self.channel_id = str(channel_id or os.getenv("FLUXER_NEWS_CHANNEL_ID", "")).strip()
        self.api_base = os.getenv("FLUXER_BOT_API_BASE", "").strip().rstrip("/")

        if not self.api_base and instance_url:
            self.api_base = instance_url + "/api/v1"
        if not self.api_base:
            raise RuntimeError("FLUXER_INSTANCE_URL o FLUXER_BOT_API_BASE mancante")
        if not self.token:
            raise RuntimeError("FLUXER_BOT_TOKEN mancante")
        if not self.channel_id:
            raise RuntimeError("FLUXER_NEWS_CHANNEL_ID mancante")

        self.http = requests.Session()
        self.http.headers.update({
            "Authorization": f"Bot {self.token}",
            "Content-Type": "application/json",
            "User-Agent": "DRV-News-Bot/1.0",
        })

    def send(self, item):
        raw_summary = str(item.get("summary") or "")
        image_url = extract_steam_image(raw_summary)

        # Rimuove il placeholder Steam dal testo
        summary = re.sub(
            r"\{STEAM_CLAN_IMAGE\}/[^\s\]\[\"'<>]+",
            "",
            raw_summary,
            flags=re.IGNORECASE,
        )

        summary = neutralize_mentions(summary)
        summary = re.sub(r"\s+", " ", summary).strip()

        if len(summary) > 4000:
            summary = summary[:3999].rstrip() + "…"

        source = neutralize_mentions(item.get("source") or "News")
        title = neutralize_mentions(item.get("title") or "News")
        news_url = str(item.get("url") or "").strip()

        embed = {
            "type": "rich",
            "title": title[:256],
            "description": summary,
            "footer": {
                "text": source
            },
        }

        if news_url:
            embed["url"] = news_url

        if image_url:
            embed["image"] = {
                "url": image_url
            }

        response = self.http.post(
            f"{self.api_base}/channels/{self.channel_id}/messages",
            json={
                "content": f"📰 **{source}**",
                "embeds": [embed],
                "allowed_mentions": {"parse": []},
            },
            timeout=15,
        )

        if response.status_code >= 300:
            raise RuntimeError(
                f"Fluxer HTTP {response.status_code}: {response.text[:1000]}"
            )

        try:
            return response.json()
        except ValueError:
            return {"ok": True}