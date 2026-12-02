"""VOA Learning English RSS adapter (Public Domain U.S. Gov work with attribution)."""

from __future__ import annotations

import logging
import re
import feedparser

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


def _strip_html(raw: str) -> str:
    return re.sub(r"<[^>]+>", " ", raw or "").replace("  ", " ").strip()


class VOARSSAdapter(BaseSourceAdapter):
    source_key = "voa_rss"
    # Official VOA Learning English RSS feed (As It Is / General)
    RSS_FEEDS = (
        "https://learningenglish.voanews.com/api/epiqq",
        "https://learningenglish.voanews.com/api/zkm-qem_ti",
    )

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        if node.jenjang == "SD" and node.kelas in ("1", "2", "3"):
            return []

        keywords = [w.lower() for w in (node.topic.split() + [node.text_type or ""]) if len(w) > 3]
        entries: list[dict] = []

        for feed_url in self.RSS_FEEDS:
            try:
                resp = self._get(feed_url, timeout=15)
                parsed = feedparser.parse(resp.text)
                entries.extend(parsed.entries[:25])
                if entries:
                    break
            except Exception as exc:
                logger.warning("VOA RSS fetch failed (%s): %s", feed_url, exc)

        results: list[NormalizedContentItem] = []
        for entry in entries:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            summary = _strip_html(entry.get("summary") or entry.get("description") or "")
            if not title or not link or len(summary) < 80:
                continue

            blob = f"{title} {summary}".lower()
            matched = any(kw in blob for kw in keywords)
            if not matched and results:
                continue

            body_md = (
                f"## VOA Learning English: {title}\n\n"
                f"{summary}\n\n"
                f"Baca & dengarkan audio resmi selengkapnya di: {link}\n\n"
                f"---\n"
                f"*Sumber: VOA Learning English (Public Domain materi teks VOA; "
                f"materi pihak ketiga/foto tetap tunduk pada hak cipta masing-masing).*"
            )
            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="text_module",
                    title=f"VOA News Reading: {title}",
                    summary=summary[:280],
                    body_markdown=body_md,
                    url=link,
                    cefr_level=node.cefr_level,
                    language="en",
                    attribution=AttributionInfo(
                        source_key=self.source_key,
                        source_name="VOA Learning English",
                        author_or_channel="Voice of America (U.S. Agency for Global Media)",
                        source_url=link,
                        license_code="PUBLIC_DOMAIN_US_GOV",
                        license_url="https://www.voanews.com/p/5338.html",
                        attribution_text=(
                            f'Materi berita edukasi oleh VOA Learning English (Public Domain VOA). '
                            f"Sumber resmi: {link}"
                        ),
                        acquisition_method="public_domain_rss",
                        requires_link_out=False,
                    ),
                    quality_score=80 if matched else 65,
                    status="auto_approved",
                )
            )
            if len(results) >= max_items:
                break

        return results
