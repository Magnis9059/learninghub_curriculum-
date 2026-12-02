"""DOAJ Open Access API adapter — Academic CC-licensed abstracts for SMA 12 & PT (D3/S1)."""

from __future__ import annotations

import logging
from urllib.parse import quote

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)


class DOAJAdapter(BaseSourceAdapter):
    source_key = "doaj"
    API_BASE = "https://doaj.org/api/search/articles"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        if node.jenjang not in ("PT", "SMA") or (node.jenjang == "SMA" and node.kelas != "12"):
            return []

        query = quote(f"{node.topic} english")
        try:
            data = self._get(f"{self.API_BASE}/{query}", params={"pageSize": 5}, timeout=15).json()
        except Exception as exc:
            logger.warning("DOAJ fetch failed for %s: %s", node.code, exc)
            return []

        results: list[NormalizedContentItem] = []
        for row in data.get("results", []):
            bib = row.get("bibjson", {})
            licenses = bib.get("license", [])
            cc_license = next(
                (lic for lic in licenses if "CC" in str(lic.get("type", "")).upper()),
                None,
            )
            if not cc_license:
                continue  # Strictly store only verified CC-licensed articles

            title = (bib.get("title") or "").strip()
            abstract = (bib.get("abstract") or "").strip()
            links = bib.get("link", [])
            article_url = next((l.get("url") for l in links if l.get("url")), None)
            if not title or len(abstract) < 150 or not article_url:
                continue

            authors = ", ".join(a.get("name", "") for a in bib.get("author", [])[:3] if a.get("name")) or "Journal Authors"
            journal = bib.get("journal", {}).get("title", "Open Access Journal")
            lic_type = cc_license.get("type", "CC BY")
            lic_url = cc_license.get("url") or "https://creativecommons.org/licenses/by/4.0/"

            body_md = (
                f"## Academic Abstract: {title}\n\n"
                f"**Journal:** {journal} | **Authors:** {authors}\n\n"
                f"{abstract}\n\n"
                f"---\n"
                f"*Open Access Article via DOAJ — Lisensi {lic_type} ({lic_url}). Full text: {article_url}*"
            )
            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="text_module",
                    title=f"Academic Reading: {title}",
                    summary=abstract[:280],
                    body_markdown=body_md,
                    url=article_url,
                    cefr_level=node.cefr_level,
                    language="en",
                    attribution=AttributionInfo(
                        source_key=self.source_key,
                        source_name=f"DOAJ ({journal})",
                        author_or_channel=authors,
                        source_url=article_url,
                        license_code=lic_type.replace(" ", "_").upper(),
                        license_url=lic_url,
                        attribution_text=(
                            f'Artikel jurnal "{title}" oleh {authors} ({journal}), '
                            f"lisensi {lic_type} via DOAJ ({article_url})."
                        ),
                        acquisition_method="cc_api",
                        requires_link_out=False,
                    ),
                    quality_score=85,
                    status="auto_approved",
                )
            )
            if len(results) >= max_items:
                break

        return results
