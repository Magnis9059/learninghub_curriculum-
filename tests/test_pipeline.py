"""Automated tests verifying legal copyright guardrails, deduplication, and pipeline exports."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock
import pytest

from src.adapters.bbc_rss_adapter import BBCRSSAdapter
from src.adapters.curated_catalog_adapter import Curated50CatalogAdapter
from src.adapters.librivox_adapter import LibriVoxAdapter
from src.adapters.openalex_adapter import OpenAlexAdapter, reconstruct_abstract
from src.adapters.wikipedia_adapter import SimpleWikipediaAdapter
from src.adapters.youtube_adapter import YouTubeEmbedAdapter
from src.config import Settings
from src.discovery_agent import (
    DiscoveredPodcastRSSAdapter,
    DiscoveredSource,
    SourceDiscoveryAgent,
    apply_diversity_ranking,
)
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem
from src.quiz_generator import QuizSynthesizer
from src.runner import run_pipeline_once


def _sample_node(jenjang: str = "SMP", kelas: str = "8", cefr: str = "B1") -> CurriculumNode:
    return CurriculumNode(
        code="SMP-8-S1-01",
        jenjang=jenjang,
        fase="D",
        kelas=kelas,
        semester=1,
        module_order=1,
        title="Recount & Narrative Text",
        topic="Folktales and fables",
        text_type="Recount & Narrative",
        grammar_focus="Simple Past vs Past Continuous",
        cefr_level=cefr,
        search_keywords=["recount text kelas 8 smp"],
    )


def _test_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        youtube_api_key="dummy-yt-key",
        llm_api_base_url="https://example.invalid/v1",
        llm_api_key="",
        llm_model="gemini-2.5-flash",
        http_user_agent="OSEETestBot/1.0",
        output_dir=tmp_path / "output",
        telegram_bot_token="",
        telegram_chat_id="",
        cron_timezone="Asia/Jakarta",
    )


def test_copyright_guard_forbids_body_on_link_only_source():
    with pytest.raises(ValueError, match="Copyright guard violation"):
        NormalizedContentItem(
            curriculum_code="SMP-8-S1-01",
            content_type="external_link",
            title="BBC Test",
            body_markdown="ILLEGAL FULL COPY OF COPYRIGHTED ARTICLE",
            url="https://www.bbc.co.uk/learningenglish/example",
            attribution=AttributionInfo(
                source_key="bbc_rss",
                source_name="BBC Learning English",
                author_or_channel="BBC",
                source_url="https://www.bbc.co.uk/learningenglish/example",
                license_code="PROPRIETARY_LINK_ONLY",
                attribution_text="© BBC",
                acquisition_method="metadata_link_only",
                requires_link_out=True,
            ),
        )


def test_youtube_adapter_produces_nocookie_embed_and_attribution(tmp_path: Path):
    settings = _test_settings(tmp_path)
    mock_session = MagicMock()
    search_resp = MagicMock()
    search_resp.json.return_value = {"items": [{"id": {"videoId": "abc123XYZ"}}]}
    videos_resp = MagicMock()
    videos_resp.json.return_value = {
        "items": [
            {
                "id": "abc123XYZ",
                "status": {"embeddable": True, "license": "youtube"},
                "contentDetails": {"duration": "PT8M30S"},
                "statistics": {"viewCount": "120000"},
                "snippet": {
                    "title": "Simple Past vs Past Continuous",
                    "channelTitle": "engVid",
                    "description": "Learn past tenses clearly.",
                    "thumbnails": {"high": {"url": "https://img.youtube.com/vi/abc123XYZ/hqdefault.jpg"}},
                },
            }
        ]
    }
    mock_session.get.side_effect = [search_resp, videos_resp]

    adapter = YouTubeEmbedAdapter(settings, session=mock_session)
    items = adapter.fetch_for_node(_sample_node(), max_items=1)
    assert len(items) == 1
    item = items[0]
    assert item.content_type == "video_embed"
    assert item.embed_url == "https://www.youtube-nocookie.com/embed/abc123XYZ"
    assert item.status == "auto_approved"
    assert "engVid" in item.attribution.attribution_text
    assert item.duration_sec == 510


def test_bbc_rss_adapter_never_stores_body_markdown(tmp_path: Path):
    settings = _test_settings(tmp_path)
    mock_session = MagicMock()
    rss_resp = MagicMock()
    rss_resp.text = """<?xml version="1.0" encoding="UTF-8" ?>
    <rss version="2.0"><channel><title>BBC 6 Minute English</title>
    <item>
      <title>Why do we dream?</title>
      <link>https://www.bbc.co.uk/learningenglish/english/features/6-minute-english/ep-240101</link>
      <description>Rob and Sam talk about dreams and vocabulary.</description>
    </item></channel></rss>"""
    mock_session.get.return_value = rss_resp

    adapter = BBCRSSAdapter(settings, session=mock_session)
    items = adapter.fetch_for_node(_sample_node(), max_items=1)
    assert len(items) == 1
    assert items[0].body_markdown is None
    assert items[0].attribution.requires_link_out is True
    assert items[0].attribution.license_code == "PROPRIETARY_LINK_ONLY"


def test_wikipedia_adapter_includes_cc_by_sa_attribution(tmp_path: Path):
    settings = _test_settings(tmp_path)
    mock_session = MagicMock()
    s_resp = MagicMock()
    s_resp.json.return_value = {"query": {"search": [{"title": "Fable"}]}}
    e_resp = MagicMock()
    e_resp.json.return_value = {
        "query": {
            "pages": {
                "123": {
                    "title": "Fable",
                    "fullurl": "https://simple.wikipedia.org/wiki/Fable",
                    "extract": "A fable is a short story that teaches a moral lesson. " * 10,
                }
            }
        }
    }
    mock_session.get.side_effect = [s_resp, e_resp]

    adapter = SimpleWikipediaAdapter(settings, session=mock_session)
    items = adapter.fetch_for_node(_sample_node(), max_items=1)
    assert len(items) == 1
    assert items[0].attribution.license_code == "CC_BY_SA_4.0"
    assert "CC BY-SA 4.0" in (items[0].body_markdown or "")


def test_end_to_end_offline_pipeline_is_idempotent_and_exports_csv(tmp_path: Path):
    settings = _test_settings(tmp_path)
    first = run_pipeline_once(settings=settings, only_offline=True, export_csv=True)
    assert first["status"] == "success"
    assert first["nodes_processed"] >= 20
    assert first["items_inserted"] >= 10
    assert first["questions_generated"] >= 40

    # Re-running advances rotation cursor: static SIBI items deduplicate (0 dupes)
    # while Curated50CatalogAdapter surfaces the next curated source per node cleanly.
    second = run_pipeline_once(settings=settings, only_offline=True, export_csv=True)
    assert second["status"] == "success"
    assert second["items_inserted"] == 27

    json_path = Path(second["exports"][0])
    csv_path = Path(second["exports"][1])
    assert json_path.exists()
    assert csv_path.exists()

    exported_items = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(exported_items) == first["items_inserted"] + second["items_inserted"]
    assert len({(r["curriculum_code"], r["source_key"], r["url"]) for r in exported_items}) == len(exported_items)
    assert all(row["attribution_text"] and row["license_code"] for row in exported_items)

    with csv_path.open("r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == first["questions_generated"] + second["questions_generated"]
    assert all(r["source_attribution"] and r["explanation_id"] for r in rows)


def test_discovery_agent_and_dynamic_podcast_link_only(tmp_path: Path):
    settings = _test_settings(tmp_path)
    mock_session = MagicMock()

    itunes_resp = MagicMock()
    itunes_resp.json.return_value = {
        "results": [
            {
                "collectionId": 998877,
                "collectionName": "All Ears English Podcast",
                "artistName": "Lindsay McMahon",
                "feedUrl": "https://feeds.example.org/allears.xml",
                "collectionViewUrl": "https://podcasts.apple.com/id998877",
            }
        ]
    }
    rss_resp = MagicMock()
    rss_resp.text = """<?xml version="1.0" encoding="UTF-8" ?>
    <rss version="2.0"><channel><title>All Ears English</title>
    <item>
      <title>How to Use Polite Modals at Hotels</title>
      <link>https://allears.example.org/ep-hotel</link>
      <description>Learn polite requests for hospitality English and business conversations.</description>
    </item></channel></rss>"""
    mock_session.get.side_effect = [itunes_resp, rss_resp]

    agent = SourceDiscoveryAgent(settings, session=mock_session)
    discovered = agent.discover_new_sources(niche_cursor=4, limit_per_niche=1)
    assert len(discovered) == 1
    assert discovered[0].requires_link_out is True
    assert isinstance(discovered[0], DiscoveredSource)

    adapter = DiscoveredPodcastRSSAdapter(settings, discovered, session=mock_session)
    items = adapter.fetch_for_node(_sample_node(), max_items=1)
    assert len(items) == 1
    assert items[0].body_markdown is None
    assert items[0].attribution.requires_link_out is True
    assert "Lindsay McMahon" in items[0].attribution.attribution_text


def test_openalex_abstract_reconstruction_and_varied_non_template_quiz(tmp_path: Path):
    settings = _test_settings(tmp_path)
    inv = {"Academic": [0], "writing": [1], "requires": [2], "clear": [3], "evidence": [4]}
    assert reconstruct_abstract(inv) == "Academic writing requires clear evidence"

    open_item = NormalizedContentItem(
        curriculum_code="SMP-8-S1-01",
        content_type="text_module",
        title="Reading Text: Borobudur",
        summary="Borobudur is a famous temple located in Central Java Indonesia.",
        body_markdown=(
            "## Reading Passage: Borobudur\n\n"
            "Borobudur is a ninth-century Buddhist temple located in Central Java, Indonesia. "
            "Thousands of visitors admire the stone reliefs and peaceful architecture every year.\n\n"
            "---\n*CC BY-SA 4.0*"
        ),
        url="https://simple.wikipedia.org/wiki/Borobudur",
        cefr_level="B1",
        attribution=AttributionInfo(
            source_key="simple_wikipedia",
            source_name="Simple English Wikipedia",
            author_or_channel="Contributors",
            source_url="https://simple.wikipedia.org/wiki/Borobudur",
            license_code="CC_BY_SA_4.0",
            attribution_text="CC BY-SA 4.0 Simple Wikipedia",
            acquisition_method="cc_api",
            requires_link_out=False,
        ),
        quality_score=80,
        status="auto_approved",
    )

    quizzer = QuizSynthesizer(settings)
    questions = quizzer.generate_for_node(_sample_node(), source_item=open_item, count=4, cursor=0)
    assert len(questions) == 4
    skills = {q.skill_category for q in questions}
    assert {"Vocabulary", "Reading", "Structure", "Writing"}.issubset(skills)
    assert "______" in questions[0].question_text

    # Diversity penalty pushes already-used source below fresh source
    fresh_item = open_item.model_copy(
        update={
            "url": "https://en.wikibooks.org/wiki/English_Grammar",
            "attribution": open_item.attribution.model_copy(update={"source_key": "wikibooks"}),
        }
    )
    ranked = apply_diversity_ranking([open_item, fresh_item], recent_source_keys=["simple_wikipedia"])
    assert ranked[0].attribution.source_key == "wikibooks"


def test_curated_50_sources_registry_and_librivox_adapter(tmp_path: Path):
    settings = _test_settings(tmp_path)
    catalog_path = Path(__file__).resolve().parent.parent / "config" / "curated_50_sources.json"
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    sources = raw["sources"]

    assert len(sources) == 50
    assert [s["rank"] for s in sources] == list(range(1, 51))
    assert len({s["source_key"] for s in sources}) == 50

    curated_adapter = Curated50CatalogAdapter(settings, catalog_path=catalog_path, offline_mode=True)
    week1 = curated_adapter.fetch_for_node(_sample_node(), max_items=2, cursor=0)
    week2 = curated_adapter.fetch_for_node(_sample_node(), max_items=2, cursor=2)
    assert len(week1) == 2 and len(week2) == 2
    assert all(item.body_markdown is None and item.attribution.requires_link_out for item in week1 + week2)
    assert {item.attribution.source_key for item in week1} != {item.attribution.source_key for item in week2}

    mock_session = MagicMock()
    lv_resp = MagicMock()
    lv_resp.json.return_value = {
        "books": [
            {
                "title": "Aesop's Fables Volume 1",
                "url_librivox": "https://librivox.org/aesops-fables-volume-1/",
                "language": "English",
                "totaltime": "01:12:00",
                "authors": [{"first_name": "", "last_name": "Aesop"}],
            }
        ]
    }
    mock_session.get.return_value = lv_resp
    lv_items = LibriVoxAdapter(settings, session=mock_session).fetch_for_node(_sample_node(), max_items=1)
    assert len(lv_items) == 1
    assert lv_items[0].attribution.license_code == "PUBLIC_DOMAIN"
    assert "LibriVox" in lv_items[0].attribution.attribution_text

