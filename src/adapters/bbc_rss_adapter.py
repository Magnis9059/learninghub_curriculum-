"""BBC Learning English RSS adapter — STRICTLY metadata + canonical link-out only."""

from __future__ import annotations

import logging
import re
import feedparser

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class BBCRSSAdapter(BaseSourceAdapter):
    """
    BBC Learning English is copyrighted by the BBC.
    To stay 100% compliant with copyright and BBC Terms of Use, this adapter stores ONLY:
      - episode title
      - short RSS teaser snippet (<= 220 chars)
      - official canonical link back to bbc.co.uk
    It NEVER scrapes or copies full articles/transcripts into our database.
    """

    source_key = "bbc_rss"
    FEED_URL = "https://podcasts.files.bbci.co.uk/p02pc9tn.rss"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        if node.jenjang == "SD":
            return []

        try:
            resp = self._get(self.FEED_URL, timeout=15)
            parsed = feedparser.parse(resp.text)
        except Exception as exc:
            logger.warning("BBC RSS fetch failed: %s", exc)
            return []

        results: list[NormalizedContentItem] = []
        for entry in parsed.entries[:20]:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            raw_desc = re.sub(r"<[^>]+>", " ", entry.get("summary") or "").strip()
            short_teaser = (raw_desc[:217] + "...") if len(raw_desc) > 220 else raw_desc

            if not title or not link:
                continue

            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="external_link",
                    title=f"BBC 6 Minute English: {title}",
                    summary=short_teaser,
                    body_markdown=None,  # Strictly forbidden for proprietary link-only sources
                    url=link,
                    cefr_level=node.cefr_level,
                    language="en",
                    attribution=AttributionInfo(
                        source_key=self.source_key,
                        source_name="BBC Learning English",
                        author_or_channel="BBC (British Broadcasting Corporation)",
                        source_url=link,
                        license_code="PROPRIETARY_LINK_ONLY",
                        license_url="https://www.bbc.co.uk/usingthebbc/terms/",
                        attribution_text=(
                            f"© BBC Learning English. Materi asli dibuka langsung di situs resmi BBC: {link}"
                        ),
                        acquisition_method="metadata_link_only",
                        requires_link_out=True,
                    ),
                    quality_score=75,
                    status="pending_review",
                )
            )
            if len(results) >= max_items:
                break

        return results
