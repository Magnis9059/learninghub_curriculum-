"""Autonomous Source Discovery Agent & Freshness Rotator.

Discovers new, relevant English-learning RSS/podcast sources dynamically via public
catalog APIs so content never stagnates on the same static websites.
All newly discovered third-party feeds default to `requires_link_out=True`
(metadata + attribution + canonical link only) to stay 100% legally safe.
"""

from __future__ import annotations

import logging
import re
from typing import Optional
import feedparser
import requests
from pydantic import BaseModel, Field

from src.adapters.base import BaseSourceAdapter
from src.config import Settings
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


DISCOVERY_NICHES: list[tuple[str, str, list[str]]] = [
    ("english stories for kids", "SD", ["kids", "stories", "a1"]),
    ("learn english vocabulary grammar", "SMP,SMA", ["grammar", "vocab", "a2", "b1"]),
    ("ielts toefl preparation english", "SMA,PT", ["ielts", "toefl", "academic", "b2"]),
    ("business english toeic workplace", "SMK_GENERAL,SMK_ESP,PT", ["toeic", "business", "career"]),
    ("hospitality tourism english", "SMK_ESP", ["pariwisata", "hotel", "service"]),
    ("medical nursing english", "SMK_ESP,PT", ["kesehatan", "medical", "ielts"]),
    ("technology software engineering english", "SMK_ESP,PT", ["tik", "it", "tech"]),
]


class DiscoveredSource(BaseModel):
    source_key: str
    source_type: str
    title: str
    feed_or_api_url: str
    homepage_url: Optional[str] = None
    publisher_name: str
    target_jenjang: str = "SMP,SMA,SMK,PT"
    topic_tags: list[str] = Field(default_factory=list)
    license_code: str = "PROPRIETARY_LINK_ONLY"
    requires_link_out: bool = True


class SourceDiscoveryAgent:
    """Discovers fresh English educational podcast/RSS sources via Apple Podcasts Search API."""

    ITUNES_SEARCH_URL = "https://itunes.apple.com/search"

    def __init__(self, settings: Settings, session: Optional[requests.Session] = None) -> None:
        self.settings = settings
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": settings.http_user_agent})

    def discover_new_sources(self, niche_cursor: int = 0, limit_per_niche: int = 3) -> list[DiscoveredSource]:
        term, target_jenjang, tags = DISCOVERY_NICHES[niche_cursor % len(DISCOVERY_NICHES)]
        try:
            resp = self.session.get(
                self.ITUNES_SEARCH_URL,
                params={
                    "term": term,
                    "media": "podcast",
                    "entity": "podcast",
                    "limit": limit_per_niche * 2,
                },
                timeout=12,
            )
            resp.raise_for_status()
            rows = resp.json().get("results", [])
        except Exception as exc:
            logger.warning("Discovery API failed for term '%s': %s", term, exc)
            return []

        discovered: list[DiscoveredSource] = []
        for row in rows:
            feed_url = (row.get("feedUrl") or "").strip()
            title = (row.get("collectionName") or "").strip()
            publisher = (row.get("artistName") or "Podcast Creator").strip()
            cid = row.get("collectionId")
            if not feed_url or not title or not cid:
                continue

            discovered.append(
                DiscoveredSource(
                    source_key=f"podcast_{cid}",
                    source_type="podcast_rss",
                    title=title,
                    feed_or_api_url=feed_url,
                    homepage_url=row.get("collectionViewUrl"),
                    publisher_name=publisher,
                    target_jenjang=target_jenjang,
                    topic_tags=tags,
                    license_code="PROPRIETARY_LINK_ONLY",
                    requires_link_out=True,
                )
            )
            if len(discovered) >= limit_per_niche:
                break

        return discovered


class DiscoveredPodcastRSSAdapter(BaseSourceAdapter):
    """Fetches episodes from dynamically discovered podcast RSS feeds (strict link-only)."""

    source_key = "discovered_podcast"

    def __init__(
        self,
        settings: Settings,
        sources: list[DiscoveredSource],
        session: Optional[requests.Session] = None,
    ) -> None:
        super().__init__(settings, session=session)
        self.sources = sources

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        matching = [
            s for s in self.sources
            if node.jenjang in s.target_jenjang.split(",") or "ALL" in s.target_jenjang
        ]
        if not matching:
            matching = self.sources
        if not matching:
            return []

        # Rotate source per node order/semester so each module gets varied podcasts
        chosen = matching[(node.module_order + node.semester) % len(matching)]
        try:
            resp = self._get(chosen.feed_or_api_url, timeout=12)
            parsed = feedparser.parse(resp.text)
        except Exception as exc:
            logger.warning("Dynamic podcast RSS failed (%s): %s", chosen.source_key, exc)
            return []

        results: list[NormalizedContentItem] = []
        for entry in parsed.entries[:10]:
            ep_title = (entry.get("title") or "").strip()
            ep_link = (entry.get("link") or chosen.homepage_url or chosen.feed_or_api_url).strip()
            raw_desc = re.sub(r"<[^>]+>", " ", entry.get("summary") or entry.get("description") or "").strip()
            short_teaser = (raw_desc[:217] + "...") if len(raw_desc) > 220 else raw_desc
            if not ep_title or not ep_link:
                continue

            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="external_link",
                    title=f"Listening Podcast ({chosen.title}): {ep_title}",
                    summary=short_teaser or f"Episode audio belajar bahasa Inggris oleh {chosen.publisher_name}.",
                    body_markdown=None,
                    url=ep_link,
                    cefr_level=node.cefr_level,
                    language="en",
                    attribution=AttributionInfo(
                        source_key=chosen.source_key,
                        source_name=chosen.title,
                        author_or_channel=chosen.publisher_name,
                        source_url=ep_link,
                        license_code=chosen.license_code,
                        license_url=chosen.homepage_url,
                        attribution_text=(
                            f'Audio episode oleh "{chosen.publisher_name}" ({chosen.title}). '
                            f"Sumber resmi: {ep_link}"
                        ),
                        acquisition_method="metadata_link_only",
                        requires_link_out=True,
                    ),
                    quality_score=74,
                    status="pending_review",
                )
            )
            if len(results) >= max_items:
                break

        return results


def apply_diversity_ranking(
    items: list[NormalizedContentItem],
    recent_source_keys: list[str],
) -> list[NormalizedContentItem]:
    """Boost novel sources and penalize over-represented sources so modules stay varied."""
    recent_set = set(recent_source_keys)
    for item in items:
        if item.attribution.source_key in recent_set:
            item.quality_score = max(1, item.quality_score - 15)
        else:
            item.quality_score += 15
    return sorted(items, key=lambda x: x.quality_score, reverse=True)
