"""Simple English Wikipedia & English Wikipedia MediaWiki API adapter (CC BY-SA 4.0)."""

from __future__ import annotations

import logging
import re

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class SimpleWikipediaAdapter(BaseSourceAdapter):
    """Fetches open-licensed reading passages legally under CC BY-SA 4.0."""

    source_key = "simple_wikipedia"
    SIMPLE_API = "https://simple.wikipedia.org/w/api.php"
    EN_API = "https://en.wikipedia.org/w/api.php"

    def _pick_endpoint(self, node: CurriculumNode) -> tuple[str, str]:
        if node.cefr_level in ("Pre-A1", "A1", "A2", "B1"):
            return self.SIMPLE_API, "Simple English Wikipedia"
        return self.EN_API, "English Wikipedia"

    def _build_queries(self, node: CurriculumNode, cursor: int = 0) -> list[str]:
        if node.reading_topics:
            n = len(node.reading_topics)
            return [node.reading_topics[(cursor + i) % n] for i in range(n)]
        stop_words = {
            "text", "about", "and", "the", "for", "with", "into", "from", "simple",
            "intro", "prep", "toefl", "ielts", "toeic", "itp", "ibt", "snbt", "english",
            "descriptive", "recount", "narrative", "procedure", "procedures", "report",
            "explanation", "analytical", "hortatory", "exposition", "discussion", "make",
        }
        tokens = [
            w for w in re.sub(r"[^a-zA-Z\s]", " ", node.topic).split()
            if len(w) > 3 and w.lower() not in stop_words
        ]
        queries: list[str] = []
        if tokens:
            queries.append(tokens[cursor % len(tokens)])
            queries.append(" ".join(tokens[:3]))
        else:
            queries.append("English language")
        return queries

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1, cursor: int = 0) -> list[NormalizedContentItem]:
        api_url, source_label = self._pick_endpoint(node)
        hits: list[dict] = []
        for query in self._build_queries(node, cursor=cursor):
            search_data = self._get(
                api_url,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": max(max_items * 2, 3),
                    "format": "json",
                },
            ).json()
            hits = search_data.get("query", {}).get("search", [])
            if hits:
                break
        items: list[NormalizedContentItem] = []

        for hit in hits:
            page_title = hit.get("title")
            if not page_title:
                continue

            extract_data = self._get(
                api_url,
                params={
                    "action": "query",
                    "prop": "extracts|info",
                    "titles": page_title,
                    "exintro": False,
                    "explaintext": True,
                    "exchars": 2200,
                    "inprop": "url",
                    "format": "json",
                },
            ).json()

            pages = extract_data.get("query", {}).get("pages", {})
            for page in pages.values():
                extract = (page.get("extract") or "").strip()
                if len(extract) < 250:
                    continue
                canonical_url = page.get("fullurl") or f"https://simple.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
                markdown_body = (
                    f"## Reading Passage: {page_title}\n\n"
                    f"{extract}\n\n"
                    f"---\n"
                    f"*Sumber: Kontributor {source_label} — dilisensikan di bawah "
                    f"[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). "
                    f"Artikel asli: {canonical_url}*"
                )
                items.append(
                    NormalizedContentItem(
                        curriculum_code=node.code,
                        content_type="text_module",
                        title=f"Reading Text: {page_title}",
                        summary=extract[:280].replace("\n", " "),
                        body_markdown=markdown_body,
                        url=canonical_url,
                        cefr_level=node.cefr_level,
                        language="en",
                        attribution=AttributionInfo(
                            source_key=self.source_key,
                            source_name=source_label,
                            author_or_channel=f"{source_label} Contributors",
                            source_url=canonical_url,
                            license_code="CC_BY_SA_4.0",
                            license_url="https://creativecommons.org/licenses/by-sa/4.0/",
                            attribution_text=(
                                f'Teks diadaptasi dari "{page_title}" oleh Kontributor {source_label}, '
                                f"lisensi CC BY-SA 4.0 ({canonical_url})."
                            ),
                            acquisition_method="cc_api",
                            requires_link_out=False,
                        ),
                        quality_score=75,
                        status="auto_approved",
                    )
                )
                if len(items) >= max_items:
                    return items
        return items
