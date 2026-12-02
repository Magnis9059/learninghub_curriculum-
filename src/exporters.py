"""Export normalized content catalog & Bank Soal CSV compatible with /admin CMS."""

from __future__ import annotations

import csv
import json
from pathlib import Path


def export_catalog_artifacts(
    output_dir: Path,
    contents: list[dict],
    quizzes: list[dict],
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)

    content_json_path = output_dir / "content_catalog_export.json"
    content_json_path.write_text(
        json.dumps(contents, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    quiz_csv_path = output_dir / "bank_soal_bulk_upload.csv"
    fieldnames = [
        "curriculum_code",
        "jenjang",
        "kelas",
        "skill_category",
        "cefr_level",
        "question_text",
        "option_a",
        "option_b",
        "option_c",
        "option_d",
        "correct_option",
        "explanation_id",
        "tts_audio_text",
        "source_attribution",
        "status",
    ]
    with quiz_csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in quizzes:
            writer.writerow({k: row.get(k, "") for k in fieldnames})

    return content_json_path, quiz_csv_path
