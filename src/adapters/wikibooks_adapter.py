"""Wikibooks MediaWiki API adapter (CC BY-SA 4.0) for grammar & ESL textbook modules."""

from __future__ import annotations

import logging
import re

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class WikibooksAdapter(BaseSourceAdapter):
    """Fetches open-licensed English Grammar / ESL textbook sections under CC BY-SA 4.0."""

    source_key = "wikibooks"
    API_URL = "https://en.wikibooks.org/w/api.php"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        if node.jenjang == "SD" and node.kelas in ("1", "2"):
            return []

        focus = (node.grammar_focus or node.topic).split(",")[0].strip()
        clean_focus = re.sub(r"[^a-zA-Z0-9\s]", " ", focus).strip()
        query = f'intitle:"English Grammar" OR ("English" {clean_focus})'

        try:
            search_data = self._get(
                self.API_URL,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": 4,
                    "format": "json",
                },
                timeout=12,
            ).json()
        except Exception as exc:
            logger.warning("Wikibooks search failed for %s: %s", node.code, exc)
            return []

        results: list[NormalizedContentItem] = []
        for hit in search_data.get("query", {}).get("search", []):
            title = hit.get("title") or ""
            if not title or "wikipedia" in title.lower() or "conlang" in title.lower():
                continue
            extract_data = self._get(
                self.API_URL,
                params={
                    "action": "query",
                    "prop": "extracts|info",
                    "titles": title,
                    "explaintext": True,
                    "exchars": 2200,
                    "inprop": "url",
                    "format": "json",
                },
                timeout=12,
            ).json()

            for page in extract_data.get("query", {}).get("pages", {}).values():
                extract = (page.get("extract") or "").strip()
                if len(extract) < 220:
                    continue
                canonical_url = page.get("fullurl") or f"https://en.wikibooks.org/wiki/{title.replace(' ', '_')}"
                body_md = (
                    f"## Wikibooks Reference: {title}\n\n"
                    f"{extract}\n\n"
                    f"---\n"
                    f"*Sumber: Wikibooks Contributors — lisensi [CC BY-SA 4.0]"
                    f"(https://creativecommons.org/licenses/by-sa/4.0/). URL: {canonical_url}*"
                )
                results.append(
                    NormalizedContentItem(
                        curriculum_code=node.code,
                        content_type="text_module",
                        title=f"Grammar & Usage Guide: {title}",
                        summary=extract[:280].replace("\n", " "),
                        body_markdown=body_md,
                        url=canonical_url,
                        cefr_level=node.cefr_level,
                        language="en",
                        attribution=AttributionInfo(
                            source_key=self.source_key,
                            source_name="Wikibooks (Open Textbooks)",
                            author_or_channel="Wikibooks Contributors",
                            source_url=canonical_url,
                            license_code="CC_BY_SA_4.0",
                            license_url="https://creativecommons.org/licenses/by-sa/4.0/",
                            attribution_text=(
                                f'Modul terbuka "{title}" oleh Wikibooks Contributors, '
                                f"lisensi CC BY-SA 4.0 ({canonical_url})."
                            ),
                            acquisition_method="cc_api",
                            requires_link_out=False,
                        ),
                        quality_score=78,
                        status="auto_approved",
                    )
                )
                if len(results) >= max_items:
                    return results
        return results
