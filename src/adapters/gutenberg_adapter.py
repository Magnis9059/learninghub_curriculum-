"""Gutendex / Project Gutenberg API adapter — Public Domain classic stories & fables."""

from __future__ import annotations

import logging

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class GutenbergAdapter(BaseSourceAdapter):
    source_key = "gutenberg"
    API_URL = "https://gutendex.com/books"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        if node.text_type not in ("Recount & Narrative", "Narrative", "Academic & Professional") and node.jenjang not in ("SMP", "SMA", "PT"):
            return []

        search_term = "Aesop Fables" if node.jenjang in ("SD", "SMP") else "English short stories"
        try:
            data = self._get(
                self.API_URL,
                params={"search": search_term, "languages": "en", "copyright": "false"},
                timeout=8,
            ).json()
        except Exception as exc:
            logger.warning("Gutendex fetch failed for %s: %s", node.code, exc)
            return []

        results: list[NormalizedContentItem] = []
        for book in data.get("results", []):
            title = (book.get("title") or "").strip()
            book_id = book.get("id")
            if not title or not book_id:
                continue

            book_url = f"https://www.gutenberg.org/ebooks/{book_id}"
            authors = ", ".join(a.get("name", "") for a in book.get("authors", [])[:2] if a.get("name")) or "Public Domain Author"
            formats = book.get("formats", {})
            read_url = formats.get("text/html") or formats.get("text/plain; charset=utf-8") or book_url

            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="external_link",
                    title=f"Extensive Reading (Public Domain): {title}",
                    summary=f"Karya sastra klasik berbahasa Inggris oleh {authors} untuk latihan membaca ekstensif.",
                    url=book_url,
                    cefr_level=node.cefr_level,
                    language="en",
                    attribution=AttributionInfo(
                        source_key=self.source_key,
                        source_name="Project Gutenberg",
                        author_or_channel=authors,
                        source_url=read_url,
                        license_code="PUBLIC_DOMAIN",
                        license_url="https://www.gutenberg.org/policy/license.html",
                        attribution_text=(
                            f'Karya Public Domain "{title}" oleh {authors} via Project Gutenberg ({book_url}).'
                        ),
                        acquisition_method="public_domain_api",
                        requires_link_out=False,
                    ),
                    quality_score=70,
                    status="auto_approved",
                )
            )
            if len(results) >= max_items:
                break

        return results
