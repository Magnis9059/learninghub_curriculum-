"""Non-templated original quiz synthesis from open-licensed content & curriculum nodes."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Optional
import requests

from src.config import Settings
from src.models import CurriculumNode, GeneratedQuizQuestion, NormalizedContentItem

logger = logging.getLogger(__name__)

BLOOM_FOCUS_ANGLES = [
    "Reading comprehension (main idea & explicit details) + Vocabulary in context",
    "Inference, author's purpose & Structure/Grammar transformation",
    "Error identification, cohesive devices & functional usage",
]

DISTRACTOR_VOCAB_POOL = [
    "architecture", "temperature", "government", "celebration", "conservation",
    "communication", "environment", "electricity", "population", "tradition",
    "technology", "education", "instrument", "agriculture", "hospitality",
]


def _extract_clean_sentences(body_markdown: Optional[str]) -> list[str]:
    if not body_markdown:
        return []
    main_part = body_markdown.split("\n---", 1)[0]
    lines = [ln.strip() for ln in main_part.splitlines() if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("**")]
    joined = " ".join(lines)
    raw_sentences = re.split(r"(?<=[.!?])\s+", joined)
    return [s.strip() for s in raw_sentences if 45 <= len(s.strip()) <= 220 and len(s.split()) >= 8]


def _arrange_options(correct_text: str, distractors: list[str], seed_key: str) -> tuple[str, str, str, str, str]:
    """Deterministically rotate correct option across A/B/C/D based on seed_key."""
    slot_idx = int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest(), 16) % 4
    unique_distractors = [d for d in distractors if d.lower() != correct_text.lower()][:3]
    while len(unique_distractors) < 3:
        unique_distractors.append(f"Alternative option {len(unique_distractors) + 1}")
    opts = list(unique_distractors)
    opts.insert(slot_idx, correct_text)
    letters = ("A", "B", "C", "D")
    return opts[0], opts[1], opts[2], opts[3], letters[slot_idx]


class QuizSynthesizer:
    """
    Generates varied, non-templated MCQ questions with Indonesian explanations.
    LEGAL RULE: Synthesizes ONLY from open-licensed items (`requires_link_out == False`).
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate_for_node(
        self,
        node: CurriculumNode,
        source_item: Optional[NormalizedContentItem] = None,
        count: int = 2,
        cursor: int = 0,
    ) -> list[GeneratedQuizQuestion]:
        if source_item and source_item.attribution.requires_link_out:
            source_item = None

        if self.settings.llm_api_key:
            llm_questions = self._try_llm_synthesis(node, source_item, count, cursor=cursor)
            if llm_questions:
                return llm_questions

        return self._varied_passage_fallback(node, source_item, count, cursor=cursor)

    def _try_llm_synthesis(
        self,
        node: CurriculumNode,
        source_item: Optional[NormalizedContentItem],
        count: int,
        cursor: int = 0,
    ) -> list[GeneratedQuizQuestion]:
        passage = ""
        attribution = f"Kurikulum Merdeka ({node.jenjang} Kelas {node.kelas}) — OSEE Original Synthesis"
        if source_item and source_item.body_markdown:
            passage = source_item.body_markdown[:1800]
            attribution = source_item.attribution.attribution_text

        angle = BLOOM_FOCUS_ANGLES[cursor % len(BLOOM_FOCUS_ANGLES)]
        prompt = (
            f"Create {count} varied, non-repetitive multiple-choice English questions in JSON array format.\n"
            f"Pedagogical Angle: {angle}\n"
            f"Target level: {node.cefr_level} ({node.jenjang} Kelas {node.kelas}).\n"
            f"Topic: {node.topic}. Text Type: {node.text_type}. Grammar Focus: {node.grammar_focus}.\n"
            f"Reference passage (open-licensed):\n{passage or 'N/A — focus on authentic situational usage.'}\n\n"
            "Vary correct_option across A, B, C, D. Each JSON object MUST contain exact keys: "
            "skill_category (Reading|Structure|Vocabulary|Listening|Writing), "
            "question_text, option_a, option_b, option_c, option_d, "
            "correct_option (A|B|C|D), explanation_id (concise Indonesian explanation), "
            "tts_audio_text (short English sentence for pronunciation/listening TTS)."
        )

        try:
            resp = requests.post(
                f"{self.settings.llm_api_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.settings.llm_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.settings.llm_model,
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are an Indonesian Kurikulum Merdeka English assessment author. Reply ONLY with a valid JSON array.",
                        },
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.65,
                },
                timeout=30,
            )
            resp.raise_for_status()
            raw_content = resp.json()["choices"][0]["message"]["content"].strip()
            cleaned = re.sub(r"^```(?:json)?|```$", "", raw_content, flags=re.MULTILINE).strip()
            parsed = json.loads(cleaned)
            out: list[GeneratedQuizQuestion] = []
            for row in parsed[:count]:
                out.append(
                    GeneratedQuizQuestion(
                        curriculum_code=node.code,
                        content_dedup_hash=source_item.dedup_hash() if source_item else None,
                        skill_category=row.get("skill_category", "Reading"),
                        cefr_level=node.cefr_level,
                        question_text=row["question_text"],
                        option_a=row["option_a"],
                        option_b=row["option_b"],
                        option_c=row["option_c"],
                        option_d=row["option_d"],
                        correct_option=row["correct_option"],
                        explanation_id=row["explanation_id"],
                        tts_audio_text=row.get("tts_audio_text"),
                        source_attribution=attribution,
                        is_original_synth=True,
                        status="pending_review",
                    )
                )
            return out
        except Exception as exc:
            logger.warning("LLM quiz synthesis failed for %s (%s); using varied fallback.", node.code, exc)
            return []

    def _varied_passage_fallback(
        self,
        node: CurriculumNode,
        source_item: Optional[NormalizedContentItem],
        count: int,
        cursor: int = 0,
    ) -> list[GeneratedQuizQuestion]:
        attribution = (
            source_item.attribution.attribution_text
            if source_item
            else f"Soal orisinal Kurikulum Merdeka {node.jenjang} Kelas {node.kelas} ({node.code})"
        )
        sentences = _extract_clean_sentences(source_item.body_markdown if source_item else None)
        passage_words = list(
            dict.fromkeys(
                w.lower()
                for s in sentences
                for w in re.findall(r"\b[a-z]{5,11}\b", s.lower())
            )
        )

        questions: list[GeneratedQuizQuestion] = []

        # Pattern 1: Real Cloze / Vocabulary-in-Context from fetched open-licensed sentence
        if sentences:
            sent = sentences[cursor % len(sentences)]
            candidates = re.findall(r"\b[a-z]{5,11}\b", sent)
            if candidates:
                target_word = candidates[(len(candidates) // 2 + cursor) % len(candidates)]
                blanked = re.sub(rf"\b{re.escape(target_word)}\b", "______", sent, count=1)
                pool = [w for w in (passage_words + DISTRACTOR_VOCAB_POOL) if w != target_word.lower()]
                a, b, c, d, ans = _arrange_options(target_word.lower(), pool[:3], f"{node.code}-cloze-{sent}")
                questions.append(
                    GeneratedQuizQuestion(
                        curriculum_code=node.code,
                        content_dedup_hash=source_item.dedup_hash() if source_item else None,
                        skill_category="Vocabulary",
                        cefr_level=node.cefr_level,
                        question_text=f'Complete the sentence accurately: "{blanked}"',
                        option_a=a,
                        option_b=b,
                        option_c=c,
                        option_d=d,
                        correct_option=ans,
                        explanation_id=(
                            f"Berdasarkan konteks bacaan sumber, kata yang tepat melengkapi kalimat adalah "
                            f"'{target_word.lower()}'."
                        ),
                        tts_audio_text=sent[:150],
                        source_attribution=attribution,
                        is_original_synth=True,
                        status="pending_review",
                    )
                )

        # Pattern 2: Detail / Statement Verification from a second sentence in the passage
        if len(questions) < count and len(sentences) >= 2:
            detail_sent = sentences[(cursor + 1) % len(sentences)]
            distractors = [
                "The passage states that this concept was banned globally in 1800.",
                "No human community or real-world context is connected to this topic.",
                "The text argues exclusively about underwater volcanic mining.",
            ]
            a, b, c, d, ans = _arrange_options(detail_sent, distractors, f"{node.code}-detail-{detail_sent}")
            questions.append(
                GeneratedQuizQuestion(
                    curriculum_code=node.code,
                    content_dedup_hash=source_item.dedup_hash() if source_item else None,
                    skill_category="Reading",
                    cefr_level=node.cefr_level,
                    question_text=f"According to '{source_item.title}', which statement is directly supported by the text?",
                    option_a=a,
                    option_b=b,
                    option_c=c,
                    option_d=d,
                    correct_option=ans,
                    explanation_id=f"Pernyataan yang sesuai langsung dengan isi bacaan sumber adalah: \"{detail_sent}\"",
                    tts_audio_text=detail_sent[:150],
                    source_attribution=attribution,
                    is_original_synth=True,
                    status="pending_review",
                )
            )

        # Pattern 3: Structure / Grammar Focus with rotated options
        if len(questions) < count:
            grammar_label = node.grammar_focus or "English sentence structure"
            distractors = [
                "Unstructured word lists without verb tense agreement",
                "Classical Latin noun declension endings",
                "Non-standard shorthand abbreviations only",
            ]
            a, b, c, d, ans = _arrange_options(grammar_label, distractors, f"{node.code}-grammar-{cursor}")
            questions.append(
                GeneratedQuizQuestion(
                    curriculum_code=node.code,
                    content_dedup_hash=source_item.dedup_hash() if source_item else None,
                    skill_category="Structure",
                    cefr_level=node.cefr_level,
                    question_text=(
                        f"[{node.jenjang} Kelas {node.kelas} • {node.cefr_level}] "
                        f"Which grammatical pattern is essential when producing '{node.title}'?"
                    ),
                    option_a=a,
                    option_b=b,
                    option_c=c,
                    option_d=d,
                    correct_option=ans,
                    explanation_id=f"Pada modul '{node.title}', pola tata bahasa inti yang dilatihkan adalah '{grammar_label}'.",
                    tts_audio_text=f"In {node.title}, pay attention to {grammar_label}.",
                    source_attribution=attribution,
                    is_original_synth=True,
                    status="pending_review",
                )
            )

        # Pattern 4: Genre & Topic Alignment with rotated options
        if len(questions) < count:
            genre_label = node.text_type or "English communication"
            correct_choice = f"{node.topic} ({genre_label})"
            distractors = [
                "Pure numerical calculus proofs without text",
                "Ancient astronomical star-chart nomenclature",
                "Unrelated synthetic chemistry titration steps",
            ]
            a, b, c, d, ans = _arrange_options(correct_choice, distractors, f"{node.code}-genre-{cursor}")
            questions.append(
                GeneratedQuizQuestion(
                    curriculum_code=node.code,
                    content_dedup_hash=source_item.dedup_hash() if source_item else None,
                    skill_category="Writing",
                    cefr_level=node.cefr_level,
                    question_text=(
                        f"[{node.jenjang} Kelas {node.kelas} • {node.cefr_level}] "
                        f"Which topic and genre match the Kurikulum Merdeka objective of '{node.title}'?"
                    ),
                    option_a=a,
                    option_b=b,
                    option_c=c,
                    option_d=d,
                    correct_option=ans,
                    explanation_id=f"Modul '{node.title}' menargetkan topik '{node.topic}' dengan genre '{genre_label}'.",
                    tts_audio_text=f"This lesson develops skills in {node.topic}.",
                    source_attribution=attribution,
                    is_original_synth=True,
                    status="pending_review",
                )
            )

        return questions[:count]
