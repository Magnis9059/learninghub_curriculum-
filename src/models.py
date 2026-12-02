"""Domain models enforcing mandatory copyright attribution on all content & quizzes."""

from __future__ import annotations

import hashlib
from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator


ContentType = Literal["video_embed", "text_module", "external_link", "pdf_link"]
AcquisitionMethod = Literal[
    "official_api_embed",
    "cc_api",
    "public_domain_api",
    "public_domain_rss",
    "metadata_link_only",
    "official_edu_catalog",
]


class AttributionInfo(BaseModel):
    """Metadata hukum & atribusi yang wajib muncul pada UI Learning Hub."""

    source_key: str
    source_name: str
    author_or_channel: str
    source_url: str
    license_code: str
    license_url: Optional[str] = None
    attribution_text: str
    acquisition_method: AcquisitionMethod
    requires_link_out: bool = False

    @model_validator(mode="after")
    def validate_non_empty_legal_fields(self) -> "AttributionInfo":
        for field_name in ("source_name", "author_or_channel", "source_url", "license_code", "attribution_text"):
            val = getattr(self, field_name)
            if not val or not str(val).strip():
                raise ValueError(f"Legal attribution field '{field_name}' must not be empty.")
        return self


class CurriculumNode(BaseModel):
    code: str
    jenjang: str
    fase: str
    kelas: str
    semester: int = 1
    smk_major: Optional[str] = None
    module_order: int = 1
    title: str
    topic: str
    text_type: Optional[str] = None
    grammar_focus: Optional[str] = None
    cefr_level: str
    affiliate_product: Optional[str] = None
    search_keywords: list[str] = Field(default_factory=list)
    reading_topics: list[str] = Field(default_factory=list)


class NormalizedContentItem(BaseModel):
    curriculum_code: str
    content_type: ContentType
    title: str
    summary: Optional[str] = None
    body_markdown: Optional[str] = None
    url: str
    embed_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_sec: Optional[int] = None
    cefr_level: Optional[str] = None
    language: str = "en"
    attribution: AttributionInfo
    quality_score: int = 0
    status: Literal["auto_approved", "pending_review", "approved", "rejected"] = "pending_review"

    @model_validator(mode="after")
    def enforce_legal_content_rules(self) -> "NormalizedContentItem":
        if self.attribution.requires_link_out and self.body_markdown:
            raise ValueError(
                f"Copyright guard violation: source '{self.attribution.source_key}' is link-only "
                "and must not store full body_markdown."
            )
        if self.content_type == "video_embed" and not self.embed_url:
            raise ValueError("video_embed content must provide an official embed_url.")
        return self

    def dedup_hash(self) -> str:
        raw = f"{self.attribution.source_key}|{self.url.strip()}|{self.curriculum_code}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class GeneratedQuizQuestion(BaseModel):
    curriculum_code: str
    content_dedup_hash: Optional[str] = None
    skill_category: Literal["Reading", "Structure", "Vocabulary", "Listening", "Writing"]
    cefr_level: str
    question_text: str
    option_a: str
    option_b: str
    option_c: str
    option_d: str
    correct_option: Literal["A", "B", "C", "D"]
    explanation_id: str
    tts_audio_text: Optional[str] = None
    source_attribution: str
    is_original_synth: bool = True
    status: Literal["auto_approved", "pending_review"] = "pending_review"

    def dedup_hash(self) -> str:
        raw = f"{self.curriculum_code}|{self.question_text.strip().lower()}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()
