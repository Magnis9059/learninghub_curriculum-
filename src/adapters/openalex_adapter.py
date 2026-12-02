"""OpenAlex Open Access API adapter — discovers fresh CC-BY academic & ESP papers."""

from __future__ import annotations

import logging
from typing import Optional

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


def reconstruct_abstract(inverted_index: Optional[dict[str, list[int]]]) -> str:
    """Reconstruct readable text from OpenAlex abstract_inverted_index."""
    if not inverted_index:
        return ""
    positions: dict[int, str] = {}
    for word, idxs in inverted_index.items():
        for idx in idxs:
            positions[idx] = word
    return " ".join(positions[i] for i in sorted(positions.keys()))


class OpenAlexAdapter(BaseSourceAdapter):
    """Fetches freshly published CC-licensed academic abstracts for SMA 12, SMK ESP, and D3/S1."""

    source_key = "openalex"
    API_URL = "https://api.openalex.org/works"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        if node.jenjang not in ("PT", "SMK_ESP", "SMA"):
            return []
        if node.jenjang == "SMA" and node.kelas != "12":
            return []

        search_q = node.reading_topics[0] if node.reading_topics else node.topic
        try:
            data = self._get(
                self.API_URL,
                params={
                    "search": f"{search_q} english",
                    "filter": "is_oa:true,has_abstract:true,language:en,primary_location.license:cc-by",
                    "sort": "publication_date:desc",
                    "per-page": 5,
                },
                timeout=15,
            ).json()
        except Exception as exc:
            logger.warning("OpenAlex fetch failed for %s: %s", node.code, exc)
            return []

        results: list[NormalizedContentItem] = []
        for work in data.get("results", []):
            title = (work.get("title") or "").strip()
            abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
            loc = work.get("primary_location") or {}
            landing_url = loc.get("landing_page_url") or work.get("doi") or work.get("id")
            if not title or len(abstract) < 160 or not landing_url:
                continue

            authors = ", ".join(
                (a.get("author") or {}).get("display_name", "")
                for a in work.get("authorships", [])[:3]
                if (a.get("author") or {}).get("display_name")
            ) or "OpenAlex Authors"
            source_name = ((loc.get("source") or {}).get("display_name")) or "Open Access Repository"

            body_md = (
                f"## Open Access Reading: {title}\n\n"
                f"**Published in:** {source_name} | **Authors:** {authors}\n\n"
                f"{abstract}\n\n"
                f"---\n"
                f"*Lisensi: CC BY 4.0 (OpenAlex Verified OA). Sumber asli: {landing_url}*"
            )
            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="text_module",
                    title=f"Academic & ESP Digest: {title}",
                    summary=abstract[:280],
                    body_markdown=body_md,
                    url=landing_url,
                    cefr_level=node.cefr_level,
                    language="en",
                    attribution=AttributionInfo(
                        source_key=self.source_key,
                        source_name=f"OpenAlex ({source_name})",
                        author_or_channel=authors,
                        source_url=landing_url,
                        license_code="CC_BY_4.0",
                        license_url="https://creativecommons.org/licenses/by/4.0/",
                        attribution_text=(
                            f'Karya ilmiah terbuka "{title}" oleh {authors} ({source_name}), '
                            f"lisensi CC BY 4.0 via OpenAlex ({landing_url})."
                        ),
                        acquisition_method="cc_api",
                        requires_link_out=False,
                    ),
                    quality_score=84,
                    status="auto_approved",
                )
            )
            if len(results) >= max_items:
                break

        return results
