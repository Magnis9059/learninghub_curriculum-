"""Official SIBI Kemendikbud (buku.kemdikbud.go.id) Kurikulum Merdeka textbook mapper."""

from __future__ import annotations

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

# Katalog resmi Buku Teks Utama Bahasa Inggris Kurikulum Merdeka (SIBI Kemendikdasmen)
# Disimpan sebagai referensi katalog resmi + tautan langsung ke portal buku.kemdikbud.go.id
OFFICIAL_SIBI_BOOKS = {
    ("SD", "1"): ("My Next Words Grade 1 — Student's Book", "https://buku.kemdikbud.go.id/katalog/my-next-words-grade-1-students-book"),
    ("SD", "2"): ("My Next Words Grade 2 — Student's Book", "https://buku.kemdikbud.go.id/katalog/my-next-words-grade-2-students-book"),
    ("SD", "3"): ("My Next Words Grade 3 — Student's Book", "https://buku.kemdikbud.go.id/katalog/my-next-words-grade-3-students-book"),
    ("SD", "4"): ("My Next Words Grade 4 — Student's Book", "https://buku.kemdikbud.go.id/katalog/my-next-words-grade-4-students-book"),
    ("SD", "5"): ("My Next Words Grade 5 — Student's Book", "https://buku.kemdikbud.go.id/katalog/my-next-words-grade-5-students-book"),
    ("SD", "6"): ("My Next Words Grade 6 — Student's Book", "https://buku.kemdikbud.go.id/katalog/my-next-words-grade-6-students-book"),
    ("SMP", "7"): ("English for Nusantara untuk SMP/MTs Kelas VII", "https://buku.kemdikbud.go.id/katalog/english-for-nusantara-untuk-smpmts-kelas-vii"),
    ("SMP", "8"): ("English for Nusantara untuk SMP/MTs Kelas VIII", "https://buku.kemdikbud.go.id/katalog/english-for-nusantara-untuk-smpmts-kelas-viii"),
    ("SMP", "9"): ("English for Nusantara untuk SMP/MTs Kelas IX", "https://buku.kemdikbud.go.id/katalog/english-for-nusantara-untuk-smpmts-kelas-ix"),
    ("SMA", "10"): ("Bahasa Inggris: Work in Progress untuk SMA/SMK/MA Kelas X", "https://buku.kemdikbud.go.id/katalog/bahasa-inggris-work-in-progress-untuk-smasmkma-kelas-x"),
    ("SMA", "11"): ("Bahasa Inggris: English for Change untuk SMA/MA Kelas XI", "https://buku.kemdikbud.go.id/katalog/bahasa-inggris-english-for-change-untuk-smama-kelas-xi"),
    ("SMA", "12"): ("Bahasa Inggris: Life Today untuk SMA/MA Kelas XII", "https://buku.kemdikbud.go.id/katalog/bahasa-inggris-life-today-untuk-smama-kelas-xii"),
    ("SMK_GENERAL", "11"): ("Bahasa Inggris untuk SMK/MAK Kelas XI (Kurikulum Merdeka)", "https://buku.kemdikbud.go.id/katalog"),
    ("SMK_GENERAL", "12"): ("Bahasa Inggris untuk SMK/MAK Kelas XII (Kurikulum Merdeka)", "https://buku.kemdikbud.go.id/katalog"),
}


class SIBIKemendikbudAdapter(BaseSourceAdapter):
    source_key = "sibi_kemendikbud"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 1) -> list[NormalizedContentItem]:
        if node.module_order != 1:
            return []

        lookup = OFFICIAL_SIBI_BOOKS.get((node.jenjang, node.kelas))
        if not lookup:
            return []

        book_title, book_url = lookup
        return [
            NormalizedContentItem(
                curriculum_code=node.code,
                content_type="pdf_link",
                title=f"Buku Resmi Kemendikbud: {book_title}",
                summary=(
                    f"Buku teks utama Kurikulum Merdeka resmi dari Sistem Informasi Perbukuan Indonesia (SIBI) "
                    f"untuk {node.jenjang} Kelas {node.kelas}."
                ),
                url=book_url,
                cefr_level=node.cefr_level,
                language="id",
                attribution=AttributionInfo(
                    source_key=self.source_key,
                    source_name="SIBI Kemendikbudristek / Kemendikdasmen",
                    author_or_channel="Pusat Perbukuan — Kementerian Pendidikan RI",
                    source_url=book_url,
                    license_code="KEMENDIKBUD_OFFICIAL_OER",
                    license_url="https://buku.kemdikbud.go.id/",
                    attribution_text=(
                        f'Buku Teks Resmi "{book_title}" diterbitkan oleh Pusat Perbukuan Kemendikbudristek RI '
                        f"untuk penggunaan pendidikan non-komersial ({book_url})."
                    ),
                    acquisition_method="official_edu_catalog",
                    requires_link_out=False,
                ),
                quality_score=95,
                status="auto_approved",
            )
        ][:max_items]
