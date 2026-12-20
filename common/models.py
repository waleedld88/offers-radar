from dataclasses import dataclass, field
from datetime import datetime

from common.urls import normalize_url


@dataclass
class RawItem:
    platform: str                   # matches platform_t in schema.sql
    collector: str
    external_key: str = ""          # filled from url if empty
    url: str | None = None
    author: str | None = None
    text: str | None = None
    media_urls: list[str] = field(default_factory=list)
    posted_at: datetime | None = None
    payload: dict | None = None

    def __post_init__(self):
        if not self.external_key:
            if not self.url:
                raise ValueError("RawItem needs external_key or url")
            self.external_key = normalize_url(self.url)

    def to_row(self) -> dict:
        return {
            "platform": self.platform,
            "collector": self.collector,
            "external_key": self.external_key,
            "url": self.url,
            "author": self.author,
            "text": (self.text or "")[:8000],
            "media_urls": self.media_urls,
            "posted_at": self.posted_at.isoformat() if self.posted_at else None,
            "payload": self.payload,
        }
