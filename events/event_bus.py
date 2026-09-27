from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable


@dataclass
class Event:
    event_type: str
    event_key: str
    payload: dict[str, Any]
    created_at: datetime


class EventBus:
    def __init__(self):
        self.handlers: list[Callable[[Event], None]] = []

    def subscribe(self, handler):
        self.handlers.append(handler)

    def emit(self, event_type, event_key, payload):
        event = Event(
            event_type=event_type,
            event_key=event_key,
            payload=payload,
            created_at=datetime.now(timezone.utc),
        )

        for handler in self.handlers:
            try:
                handler(event)
            except Exception:
                # A broken consumer must not stop monitoring.
                import logging
                logging.getLogger("drv-bot").exception(
                    "Event handler failed: %s", event_type
                )

        return event
