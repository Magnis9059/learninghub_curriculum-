"""LibriVox Official Public Domain Audiobook API adapter (Source #50)."""

from __future__ import annotations

import logging
from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class LibriVoxAdapter(BaseSourceAdapter):
    """Fetches Public Domain English audiobooks & short stories via official LibriVox JSON API."""

    source_key = "librivox"
    API_URL = "https://librivox.org/api/feed/audiobooks"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1, cursor: int = 0) -> list[NormalizedContentItem]:
        if node.jenjang not in ("SD", "SMP", "SMA", "PT"):
            return []

        titles_by_level = {
            "SD": ["Aesop", "Fairy", "Alice"],
            "SMP": ["Aesop", "Fables", "Treasure Island"],
            "SMA": ["Short Stories", "Sherlock", "Poe"],
            "PT": ["Philosophy", "Essays", "Rhetoric"],
        }
        candidates = titles_by_level.get(node.jenjang, ["Aesop"])
        term = candidates[cursor % len(candidates)]

        try:
            data = self._get(
                self.API_URL,
                params={"format": "json", "title": f"^{term}", "limit": 5},
                timeout=12,
            ).json()
        except Exception as exc:
            logger.warning("LibriVox fetch failed for %s: %s", node.code, exc)
            return []

        books = data.get("books", [])
        if isinstance(books, dict):
            books = list(books.values())

        results: list[NormalizedContentItem] = []
        for book in books:
            title = (book.get("title") or "").strip()
            book_url = (book.get("url_librivox") or "").strip()
            lang = (book.get("language") or "English").strip()
            if not title or not book_url or lang.lower() != "english":
                continue

            authors = ", ".join(
                f"{a.get('first_name', '')} {a.get('last_name', '')}".strip()
                for a in book.get("authors", [])[:2]
            ).strip() or "Public Domain Author"

            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="external_link",
                    title=f"Public Domain Audiobook (LibriVox): {title}",
                    summary=f"Audiobook & teks klasik berbahasa Inggris ({book.get('totaltime', 'Audio')}) oleh {authors}.",
                    url=book_url,
                    cefr_level=node.cefr_level,
                    language="en",
                    attribution=AttributionInfo(
                        source_key=self.source_key,
                        source_name="LibriVox Audiobooks",
                        author_or_channel=authors,
                        source_url=book_url,
                        license_code="PUBLIC_DOMAIN",
                        license_url="https://librivox.org/pages/public-domain/",
                        attribution_text=(
                            f'Audiobook Public Domain "{title}" oleh {authors} via LibriVox ({book_url}).'
                        ),
                        acquisition_method="public_domain_api",
                        requires_link_out=False,
                    ),
                    quality_score=76,
                    status="auto_approved",
                )
            )
            if len(results) >= max_items:
                break

        return results
