import hashlib
import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import requests

CONTENT_NS = (
    "http://purl.org/rss/1.0/modules/content/"
)

def clean_text(value, limit=1200):
    value = html.unescape(str(value or ""))

    value = re.sub(
        r"<(?:script|style)[^>]*>.*?</(?:script|style)>",
        " ",
        value,
        flags=re.IGNORECASE | re.DOTALL,
    )

    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    if len(value) > limit:
        value = (
            value[: max(0, limit - 1)]
            .rstrip()
            + "…"
        )

    return value

def clean_wordpress_summary(value, limit=1200):
    text = clean_text(value, limit=10000)

    # WordPress aggiunge automaticamente al riassunto:
    # … Leggi tutto "Titolo articolo"
    #
    # Rimuoviamo solo questa coda, mantenendo l'eventuale
    # ellissi generata dall'excerpt.
    text = re.sub(
        r'\s*Leggi\s+tutto\s+["“”«»]?.*?["“”«»]?\s*$',
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()

    if len(text) > limit:
        text = (
            text[: max(0, limit - 1)]
            .rstrip()
            + "…"
        )

    return text

def parse_rss_date(value):
    value = str(value or "").strip()

    if not value:
        return None

    try:
        dt = parsedate_to_datetime(value)

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(timezone.utc)

    except (TypeError, ValueError, OverflowError):
        return None


class WordPressNewsSource:
    def __init__(
        self,
        key,
        label,
        feed_url,
        enabled=True,
        summary_length=1000,
        timeout=15,
    ):
        self.key = str(key)
        self.label = str(label)
        self.feed_url = str(feed_url).strip()
        self.enabled = bool(enabled)

        self.summary_length = max(
            100,
            min(int(summary_length), 4000),
        )

        self.timeout = max(
            1,
            int(timeout),
        )

    @property
    def source_key(self):
        return f"wordpress:{self.key}"

    def fetch(self):
        response = requests.get(
            self.feed_url,
            timeout=self.timeout,
            headers={
                "User-Agent": "DRV-News-Bot/1.0",
                "Accept": (
                    "application/rss+xml,"
                    "application/xml,"
                    "text/xml;q=0.9,"
                    "*/*;q=0.8"
                ),
            },
        )

        response.raise_for_status()

        root = ElementTree.fromstring(
            response.content
        )

        items = []

        for raw in root.findall(
            "./channel/item"
        ):
            title = clean_text(
                raw.findtext("title"),
                300,
            )

            url = str(
                raw.findtext("link") or ""
            ).strip()

            guid = str(
                raw.findtext("guid") or ""
            ).strip()

            content_encoded = raw.findtext(
                f"{{{CONTENT_NS}}}encoded"
            )

            description = (
                raw.findtext("description")
                or ""
            )

            article_content = (
                content_encoded
                or description
            )

            published_at = parse_rss_date(
                raw.findtext("pubDate")
            )

            if not title or not url:
                continue

            stable_id = (
                guid
                or url
                or hashlib.sha256(
                    title.encode(
                        "utf-8",
                        errors="replace",
                    )
                ).hexdigest()
            )

            item_hash = hashlib.sha256(
                stable_id.encode(
                    "utf-8",
                    errors="replace",
                )
            ).hexdigest()

            items.append(
                {
                    "item_key": (
                        f"wordpress:"
                        f"{self.key}:"
                        f"{item_hash}"
                    ),
                    "guid": (
                        guid
                        or url
                    ),
                    "source_key":
                        self.source_key,
                    "source":
                        self.label,
                    "appid":
                        None,
                    "title":
                        title,
                    "url":
                        url,
                    "summary":
                        clean_wordpress_summary(
                            article_content,
                            self.summary_length,
                        ),
                    "image_url":
                        None,
                    "published_at":
                        published_at,
                    "feed_name":
                        self.key,
                    "feed_label":
                        self.label,
                }
            )

        items.sort(
            key=lambda x:
                x["published_at"]
                or datetime.min.replace(
                    tzinfo=timezone.utc
                )
        )

        return items