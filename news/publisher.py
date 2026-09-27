import os
import requests


def neutralize_mentions(text):
    return str(text or "").replace("@", "@\u200b")


def format_news_message(item, summary_limit=900):
    source = neutralize_mentions(item.get("source") or "News")
    title = neutralize_mentions(item.get("title") or "News")
    summary = neutralize_mentions(item.get("summary") or "").strip()
    if len(summary) > summary_limit:
        summary = summary[: summary_limit - 1].rstrip() + "…"

    lines = [f"📰 **{source}**", f"**{title}**"]
    if summary:
        lines += ["", summary]
    if item.get("url"):
        lines += ["", f"🔗 {item['url']}"]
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
        response = self.http.post(
            f"{self.api_base}/channels/{self.channel_id}/messages",
            json={
                "content": format_news_message(item),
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
