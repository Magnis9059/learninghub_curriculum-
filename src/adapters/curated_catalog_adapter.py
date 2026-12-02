"""Curated 50-Source Registry Adapter — connects Tier 1-3 sources legally & rotates per run."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Optional
import feedparser

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class Curated50CatalogAdapter(BaseSourceAdapter):
    """
    Integrates all 50 curated educational sources from `config/curated_50_sources.json`:
      - For `rss_metadata_link` (e.g., Business English Pod): fetches fresh RSS episodes safely as `requires_link_out=True`.
      - For `curated_directory_link` (British Council, ETS, Cambridge, IELTS.org, Test-English, ELLLO, ESLflow, OpenStax, etc.):
        emits level-matched official study reference cards (`requires_link_out=True`, zero proprietary scraping),
        rotating across matching sources each cron run via `cursor`.
    """

    source_key = "curated_50_catalog"

    def __init__(
        self,
        settings,
        catalog_path: Optional[Path] = None,
        offline_mode: bool = False,
        session=None,
    ) -> None:
        super().__init__(settings, session=session)
        path = catalog_path or (Path(__file__).resolve().parent.parent.parent / "config" / "curated_50_sources.json")
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.all_sources: list[dict] = raw.get("sources", [])
        self.offline_mode = offline_mode

    def fetch_for_node(
        self,
        node: CurriculumNode,
        max_items: int = 2,
        cursor: int = 0,
    ) -> list[NormalizedContentItem]:
        eligible = [
            s for s in self.all_sources
            if s.get("acquisition_strategy") in ("rss_metadata_link", "curated_directory_link")
            and node.jenjang in s.get("target_jenjang", [])
        ]
        if not eligible:
            return []

        results: list[NormalizedContentItem] = []
        n = len(eligible)
        for offset in range(min(max_items, n)):
            src = eligible[(cursor + offset + node.module_order) % n]
            if not self.offline_mode and src.get("acquisition_strategy") == "rss_metadata_link" and src.get("rss_url"):
                rss_item = self._fetch_rss_card(node, src)
                if rss_item:
                    results.append(rss_item)
                    continue
            results.append(self._build_directory_card(node, src))

        return results[:max_items]

    def _fetch_rss_card(self, node: CurriculumNode, src: dict) -> Optional[NormalizedContentItem]:
        try:
            resp = self._get(src["rss_url"], timeout=10)
            parsed = feedparser.parse(resp.text)
            if not parsed.entries:
                return None
            entry = parsed.entries[0]
            ep_title = (entry.get("title") or "").strip()
            ep_link = (entry.get("link") or src["url"]).strip()
            raw_desc = re.sub(r"<[^>]+>", " ", entry.get("summary") or entry.get("description") or "").strip()
            teaser = (raw_desc[:217] + "...") if len(raw_desc) > 220 else raw_desc
            if not ep_title:
                return None

            return NormalizedContentItem(
                curriculum_code=node.code,
                content_type="external_link",
                title=f"{src['name']}: {ep_title}",
                summary=teaser or f"Materi audio/artikel resmi dari {src['name']}.",
                body_markdown=None,
                url=ep_link,
                cefr_level=node.cefr_level,
                language="en",
                attribution=AttributionInfo(
                    source_key=src["source_key"],
                    source_name=src["name"],
                    author_or_channel=src["publisher"],
                    source_url=ep_link,
                    license_code=src["license_code"],
                    license_url=src["url"],
                    attribution_text=f"© {src['publisher']} ({src['name']}). Sumber resmi: {ep_link}",
                    acquisition_method="metadata_link_only",
                    requires_link_out=True,
                ),
                quality_score=80 if src["tier"] == 1 else 74,
                status="pending_review",
            )
        except Exception as exc:
            logger.warning("RSS fetch failed for curated source %s: %s", src["source_key"], exc)
            return None

    def _build_directory_card(self, node: CurriculumNode, src: dict) -> NormalizedContentItem:
        kinds = ", ".join(src.get("content_kinds", ["practice"]))
        license_code = src.get("license_code", "PROPRIETARY_LINK_ONLY")
        is_tier1 = src.get("tier") == 1
        return NormalizedContentItem(
            curriculum_code=node.code,
            content_type="external_link",
            title=f"Referensi Terkurasi ({src['name']}): {node.topic}",
            summary=(
                f"Latihan & referensi resmi ({kinds}) dari {src['name']} yang sesuai untuk "
                f"{node.jenjang} Kelas {node.kelas} (CEFR {node.cefr_level})."
            ),
            body_markdown=None,
            url=src["url"],
            cefr_level=node.cefr_level,
            language="en",
            attribution=AttributionInfo(
                source_key=src["source_key"],
                source_name=src["name"],
                author_or_channel=src["publisher"],
                source_url=src["url"],
                license_code=license_code,
                license_url=src["url"],
                attribution_text=(
                    f"Referensi resmi oleh {src['publisher']} ({src['name']}, lisensi {license_code}). "
                    f"Akses langsung di: {src['url']}"
                ),
                acquisition_method="metadata_link_only",
                requires_link_out=True,
            ),
            quality_score=82 if is_tier1 else 72,
            status="auto_approved" if is_tier1 else "pending_review",
        )
