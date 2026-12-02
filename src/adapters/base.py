"""Base adapter with polite rate-limiting, User-Agent header, and legal defaults."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Optional
import requests

from src.config import Settings
from src.models import CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class BaseSourceAdapter(ABC):
    source_key: str = ""
    rate_limit_delay_sec: float = 0.35

    def __init__(self, settings: Settings, session: Optional[requests.Session] = None) -> None:
        self.settings = settings
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": settings.http_user_agent})
        self._last_request_ts = 0.0

    def _get(self, url: str, params: Optional[dict] = None, timeout: int = 15) -> requests.Response:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.rate_limit_delay_sec:
            time.sleep(self.rate_limit_delay_sec - elapsed)
        resp = self.session.get(url, params=params, timeout=timeout)
        self._last_request_ts = time.monotonic()
        resp.raise_for_status()
        return resp

    @abstractmethod
    def fetch_for_node(self, node: CurriculumNode, max_items: int = 2) -> list[NormalizedContentItem]:
        """Fetch legal, attribution-tagged items for a curriculum node."""
