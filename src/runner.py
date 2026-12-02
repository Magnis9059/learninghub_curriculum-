"""CLI & APScheduler entrypoint for OSEE Learning Hub Content & Discovery Cron Engine."""

from __future__ import annotations

import argparse
import inspect
import json
import logging
from pathlib import Path
from typing import Optional
import requests
from apscheduler.schedulers.blocking import BlockingScheduler

from src.adapters import (
    BBCRSSAdapter,
    Curated50CatalogAdapter,
    DOAJAdapter,
    GutenbergAdapter,
    LibriVoxAdapter,
    OpenAlexAdapter,
    SIBIKemendikbudAdapter,
    SimpleWikipediaAdapter,
    VOARSSAdapter,
    WikibooksAdapter,
    YouTubeEmbedAdapter,
)
from src.adapters.base import BaseSourceAdapter
from src.config import Settings
from src.db import CatalogRepository
from src.discovery_agent import (
    DiscoveredPodcastRSSAdapter,
    DiscoveredSource,
    SourceDiscoveryAgent,
    apply_diversity_ranking,
)
from src.exporters import export_catalog_artifacts
from src.models import CurriculumNode, NormalizedContentItem
from src.quiz_generator import QuizSynthesizer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("osee.cron")


def load_curriculum_nodes(map_path: Path, jenjang_filter: Optional[str] = None) -> list[CurriculumNode]:
    raw = json.loads(map_path.read_text(encoding="utf-8"))
    nodes = [CurriculumNode(**row) for row in raw.get("nodes", [])]
    if jenjang_filter:
        target = jenjang_filter.upper()
        nodes = [n for n in nodes if n.jenjang.upper() == target]
    return nodes


def sync_curated_50_registry(repo: CatalogRepository, catalog_path: Optional[Path] = None) -> int:
    """Register all 50 curated masterplan sources in `discovered_sources`."""
    path = catalog_path or (Path(__file__).resolve().parent.parent / "config" / "curated_50_sources.json")
    if not path.exists():
        return 0
    raw = json.loads(path.read_text(encoding="utf-8"))
    added = 0
    for src in raw.get("sources", []):
        if src.get("acquisition_strategy") == "adapter_managed":
            continue  # Handled by dedicated API adapters, avoid duplicate podcast crawling
        ds = DiscoveredSource(
            source_key=src["source_key"],
            source_type="curated_rss" if src.get("rss_url") else "curated_directory",
            title=src["name"],
            feed_or_api_url=src.get("rss_url") or src["url"],
            homepage_url=src["url"],
            publisher_name=src["publisher"],
            target_jenjang=",".join(src.get("target_jenjang", [])),
            topic_tags=src.get("content_kinds", []),
            license_code=src.get("license_code", "PROPRIETARY_LINK_ONLY"),
            requires_link_out=bool(src.get("requires_link_out", True)),
        )
        if repo.upsert_discovered_source(ds):
            added += 1
    return added


def build_adapters(
    settings: Settings,
    discovered_sources: Optional[list[DiscoveredSource]] = None,
    only_offline: bool = False,
) -> list[BaseSourceAdapter]:
    if only_offline:
        return [SIBIKemendikbudAdapter(settings), Curated50CatalogAdapter(settings, offline_mode=True)]

    adapters: list[BaseSourceAdapter] = [
        SIBIKemendikbudAdapter(settings),
        SimpleWikipediaAdapter(settings),
        WikibooksAdapter(settings),
        OpenAlexAdapter(settings),
        VOARSSAdapter(settings),
        BBCRSSAdapter(settings),
        DOAJAdapter(settings),
        GutenbergAdapter(settings),
        LibriVoxAdapter(settings),
        Curated50CatalogAdapter(settings),
        YouTubeEmbedAdapter(settings),
    ]
    if discovered_sources:
        rss_only = [s for s in discovered_sources if s.source_type == "podcast_rss"]
        if rss_only:
            adapters.append(DiscoveredPodcastRSSAdapter(settings, rss_only))
    return adapters


def send_telegram_digest(settings: Settings, summary_text: str) -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json={"chat_id": settings.telegram_chat_id, "text": summary_text},
            timeout=10,
        )
    except Exception as exc:
        logger.warning("Failed sending Telegram digest: %s", exc)


def run_pipeline_once(
    settings: Settings,
    map_path: Optional[Path] = None,
    jenjang_filter: Optional[str] = None,
    max_nodes: Optional[int] = None,
    only_offline: bool = False,
    enable_discovery: bool = True,
    export_csv: bool = True,
) -> dict:
    curriculum_file = map_path or (Path(__file__).resolve().parent.parent / "config" / "curriculum_map.json")
    nodes = load_curriculum_nodes(curriculum_file, jenjang_filter=jenjang_filter)
    if max_nodes:
        nodes = nodes[:max_nodes]

    repo = CatalogRepository(settings.database_url)
    repo.init_schema()
    previous_runs = repo.count_cron_runs()
    run_id = repo.start_cron_run()

    curated_synced = sync_curated_50_registry(repo)
    newly_discovered_count = 0
    if enable_discovery and not only_offline:
        agent = SourceDiscoveryAgent(settings)
        new_sources = agent.discover_new_sources(niche_cursor=previous_runs, limit_per_niche=3)
        for src in new_sources:
            if repo.upsert_discovered_source(src):
                newly_discovered_count += 1

    active_discovered = [] if only_offline else repo.list_active_discovered_sources()
    adapters = build_adapters(settings, discovered_sources=active_discovered, only_offline=only_offline)
    quizzer = QuizSynthesizer(settings)

    items_fetched = 0
    items_inserted = 0
    questions_generated = 0
    errors: list[str] = []

    try:
        for node in nodes:
            node_id = repo.upsert_curriculum_node(node)
            cursor, recent_sources, _ = repo.get_rotation_state(node_id)

            candidate_items: list[NormalizedContentItem] = []
            for adapter in adapters:
                try:
                    sig = inspect.signature(adapter.fetch_for_node)
                    if "cursor" in sig.parameters:
                        fetched = adapter.fetch_for_node(node, max_items=1, cursor=cursor)
                    else:
                        fetched = adapter.fetch_for_node(node, max_items=1)
                    candidate_items.extend(fetched)
                except Exception as exc:
                    msg = f"{adapter.source_key}@{node.code}: {exc}"
                    logger.warning("Adapter error: %s", msg)
                    errors.append(msg)

            ranked_items = apply_diversity_ranking(candidate_items, recent_sources)
            items_fetched += len(ranked_items)

            first_open_text_item: Optional[NormalizedContentItem] = None
            first_open_text_id: Optional[int] = None
            used_sources_this_run: list[str] = []

            for item in ranked_items:
                item_id, is_new = repo.insert_content_item(node_id, item)
                used_sources_this_run.append(item.attribution.source_key)
                if is_new:
                    items_inserted += 1
                if (
                    first_open_text_item is None
                    and item.content_type == "text_module"
                    and not item.attribution.requires_link_out
                ):
                    first_open_text_item = item
                    first_open_text_id = item_id

            questions = quizzer.generate_for_node(
                node,
                source_item=first_open_text_item,
                count=2,
                cursor=cursor,
            )
            for q in questions:
                if repo.insert_quiz_question(node_id, first_open_text_id, q):
                    questions_generated += 1

            repo.advance_rotation_state(
                node_id=node_id,
                next_cursor=cursor + 1,
                used_source_keys=recent_sources + used_sources_this_run,
            )

        repo.refresh_catalog_view()

        status = "partial_error" if errors else "success"
        repo.finish_cron_run(
            run_id=run_id,
            status=status,
            nodes_processed=len(nodes),
            items_fetched=items_fetched,
            items_inserted=items_inserted,
            questions_generated=questions_generated,
            error_summary="; ".join(errors[:10]) if errors else None,
        )

        export_paths: tuple[str, str] | None = None
        if export_csv:
            contents, quizzes = repo.fetch_all_for_export()
            c_path, q_path = export_catalog_artifacts(settings.output_dir, contents, quizzes)
            export_paths = (str(c_path), str(q_path))

        summary = {
            "status": status,
            "nodes_processed": len(nodes),
            "curated_50_synced": curated_synced,
            "new_sources_discovered": newly_discovered_count,
            "active_discovered_sources": len(active_discovered),
            "items_fetched": items_fetched,
            "items_inserted": items_inserted,
            "questions_generated": questions_generated,
            "error_count": len(errors),
            "exports": export_paths,
        }
        send_telegram_digest(
            settings,
            f"[OSEE Learning Hub Cron] Status: {status}\n"
            f"Nodes: {len(nodes)} | New Sources: {newly_discovered_count} | "
            f"New Items: {items_inserted} | New Quizzes: {questions_generated}",
        )
        logger.info("Cron run finished: %s", summary)
        return summary
    except Exception as exc:
        repo.finish_cron_run(
            run_id=run_id,
            status="failed",
            nodes_processed=0,
            items_fetched=items_fetched,
            items_inserted=items_inserted,
            questions_generated=questions_generated,
            error_summary=str(exc),
        )
        raise
    finally:
        repo.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="OSEE Learning Hub Legal Content & Discovery Cron Engine")
    parser.add_argument("--once", action="store_true", help="Run pipeline once and exit")
    parser.add_argument("--schedule", action="store_true", help="Run weekly scheduler daemon (Sunday 02:00 WIB)")
    parser.add_argument("--jenjang", type=str, default=None, help="Filter by jenjang (SD, SMP, SMA, SMK_GENERAL, SMK_ESP, PT)")
    parser.add_argument("--max-nodes", type=int, default=None, help="Limit number of curriculum nodes")
    parser.add_argument("--offline-only", action="store_true", help="Skip network calls")
    parser.add_argument("--no-discovery", action="store_true", help="Skip dynamic source discovery agent")
    parser.add_argument("--no-export", action="store_true", help="Skip writing CSV/JSON exports")
    args = parser.parse_args()

    settings = Settings.from_env()
    if args.schedule:
        scheduler = BlockingScheduler(timezone=settings.cron_timezone)
        scheduler.add_job(
            run_pipeline_once,
            "cron",
            day_of_week="sun",
            hour=2,
            minute=0,
            kwargs={
                "settings": settings,
                "enable_discovery": not args.no_discovery,
                "export_csv": not args.no_export,
            },
        )
        logger.info("Scheduler started (every Sunday 02:00 %s)", settings.cron_timezone)
        scheduler.start()
        return

    run_pipeline_once(
        settings=settings,
        jenjang_filter=args.jenjang,
        max_nodes=args.max_nodes,
        only_offline=args.offline_only,
        enable_discovery=not args.no_discovery,
        export_csv=not args.no_export,
    )


if __name__ == "__main__":
    main()
