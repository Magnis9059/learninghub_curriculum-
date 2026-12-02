"""Database repository supporting PostgreSQL (production VPS) and SQLite (local preview/testing)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from src.discovery_agent import DiscoveredSource
from src.models import CurriculumNode, GeneratedQuizQuestion, NormalizedContentItem


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS curriculum_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    jenjang TEXT NOT NULL,
    fase TEXT NOT NULL,
    kelas TEXT NOT NULL,
    semester INTEGER NOT NULL DEFAULT 1,
    smk_major TEXT,
    module_order INTEGER NOT NULL DEFAULT 1,
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    text_type TEXT,
    grammar_focus TEXT,
    cefr_level TEXT NOT NULL,
    affiliate_product TEXT,
    search_keywords TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    curriculum_node_id INTEGER REFERENCES curriculum_nodes(id) ON DELETE SET NULL,
    content_type TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    body_markdown TEXT,
    url TEXT NOT NULL,
    embed_url TEXT,
    thumbnail_url TEXT,
    duration_sec INTEGER,
    cefr_level TEXT,
    language TEXT NOT NULL DEFAULT 'en',
    source_key TEXT NOT NULL,
    source_name TEXT NOT NULL,
    author_or_channel TEXT NOT NULL,
    source_url TEXT NOT NULL,
    license_code TEXT NOT NULL,
    license_url TEXT,
    attribution_text TEXT NOT NULL,
    acquisition_method TEXT NOT NULL,
    requires_link_out INTEGER NOT NULL DEFAULT 0,
    dedup_hash TEXT UNIQUE NOT NULL,
    quality_score INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending_review',
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_bodies (
    content_item_id INTEGER PRIMARY KEY REFERENCES content_items(id) ON DELETE CASCADE,
    body_markdown TEXT NOT NULL,
    word_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quiz_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    curriculum_node_id INTEGER REFERENCES curriculum_nodes(id) ON DELETE CASCADE,
    content_item_id INTEGER REFERENCES content_items(id) ON DELETE SET NULL,
    skill_category TEXT NOT NULL,
    cefr_level TEXT NOT NULL,
    question_text TEXT NOT NULL,
    option_a TEXT NOT NULL,
    option_b TEXT NOT NULL,
    option_c TEXT NOT NULL,
    option_d TEXT NOT NULL,
    correct_option TEXT NOT NULL,
    explanation_id TEXT NOT NULL,
    tts_audio_text TEXT,
    source_attribution TEXT NOT NULL,
    is_original_synth INTEGER NOT NULL DEFAULT 1,
    dedup_hash TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_review',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cron_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    nodes_processed INTEGER NOT NULL DEFAULT 0,
    items_fetched INTEGER NOT NULL DEFAULT 0,
    items_inserted INTEGER NOT NULL DEFAULT 0,
    questions_generated INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT
);

CREATE TABLE IF NOT EXISTS discovered_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT UNIQUE NOT NULL,
    source_type TEXT NOT NULL,
    title TEXT NOT NULL,
    feed_or_api_url TEXT NOT NULL,
    homepage_url TEXT,
    publisher_name TEXT NOT NULL,
    target_jenjang TEXT NOT NULL DEFAULT 'SMP,SMA,SMK,PT',
    topic_tags TEXT NOT NULL DEFAULT '[]',
    license_code TEXT NOT NULL DEFAULT 'PROPRIETARY_LINK_ONLY',
    requires_link_out INTEGER NOT NULL DEFAULT 1,
    is_active INTEGER NOT NULL DEFAULT 1,
    discovered_at TEXT NOT NULL,
    last_crawled_at TEXT
);

CREATE TABLE IF NOT EXISTS node_rotation_state (
    curriculum_node_id INTEGER PRIMARY KEY REFERENCES curriculum_nodes(id) ON DELETE CASCADE,
    keyword_cursor INTEGER NOT NULL DEFAULT 0,
    last_source_keys TEXT NOT NULL DEFAULT '[]',
    total_runs INTEGER NOT NULL DEFAULT 0,
    last_rotated_at TEXT NOT NULL
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class CatalogRepository:
    def __init__(self, database_url: str, migrations_dir: Optional[Path] = None) -> None:
        self.database_url = database_url
        self.is_sqlite = database_url.startswith("sqlite:///")
        self.migrations_dir = migrations_dir or (Path(__file__).resolve().parent.parent / "migrations")

        if self.is_sqlite:
            db_path = Path(database_url.replace("sqlite:///", "", 1))
            db_path.parent.mkdir(parents=True, exist_ok=True)
            self._sqlite_conn = sqlite3.connect(str(db_path))
            self._sqlite_conn.row_factory = sqlite3.Row
            self._pg_conn = None
        else:
            import psycopg

            parsed = urlparse(database_url)
            if parsed.scheme not in ("postgres", "postgresql"):
                raise ValueError(f"Unsupported DATABASE_URL scheme: {parsed.scheme}")
            self._pg_conn = psycopg.connect(database_url)
            self._sqlite_conn = None

    def close(self) -> None:
        if self._sqlite_conn:
            self._sqlite_conn.close()
        if self._pg_conn:
            self._pg_conn.close()

    def init_schema(self) -> None:
        if self.is_sqlite:
            self._sqlite_conn.executescript(SQLITE_SCHEMA)
            self._sqlite_conn.commit()
            return

        for migration_name in ("001_curriculum_and_catalog.sql", "002_performance_and_discovery.sql"):
            sql_file = self.migrations_dir / migration_name
            if sql_file.exists():
                with self._pg_conn.cursor() as cur:
                    cur.execute(sql_file.read_text(encoding="utf-8"))
        self._pg_conn.commit()

    def upsert_curriculum_node(self, node: CurriculumNode) -> int:
        now = _now_iso()
        kw_json = json.dumps(node.search_keywords, ensure_ascii=False)
        if self.is_sqlite:
            cur = self._sqlite_conn.cursor()
            cur.execute(
                """
                INSERT INTO curriculum_nodes (
                    code, jenjang, fase, kelas, semester, smk_major, module_order,
                    title, topic, text_type, grammar_focus, cefr_level, affiliate_product,
                    search_keywords, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    title=excluded.title,
                    topic=excluded.topic,
                    text_type=excluded.text_type,
                    grammar_focus=excluded.grammar_focus,
                    cefr_level=excluded.cefr_level,
                    affiliate_product=excluded.affiliate_product,
                    search_keywords=excluded.search_keywords,
                    updated_at=excluded.updated_at
                """,
                (
                    node.code, node.jenjang, node.fase, node.kelas, node.semester,
                    node.smk_major, node.module_order, node.title, node.topic,
                    node.text_type, node.grammar_focus, node.cefr_level,
                    node.affiliate_product, kw_json, now, now,
                ),
            )
            self._sqlite_conn.commit()
            row = cur.execute("SELECT id FROM curriculum_nodes WHERE code = ?", (node.code,)).fetchone()
            return int(row["id"])

        with self._pg_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO curriculum_nodes (
                    code, jenjang, fase, kelas, semester, smk_major, module_order,
                    title, topic, text_type, grammar_focus, cefr_level, affiliate_product,
                    search_keywords
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (code) DO UPDATE SET
                    title = EXCLUDED.title,
                    topic = EXCLUDED.topic,
                    text_type = EXCLUDED.text_type,
                    grammar_focus = EXCLUDED.grammar_focus,
                    cefr_level = EXCLUDED.cefr_level,
                    affiliate_product = EXCLUDED.affiliate_product,
                    search_keywords = EXCLUDED.search_keywords,
                    updated_at = NOW()
                RETURNING id
                """,
                (
                    node.code, node.jenjang, node.fase, node.kelas, node.semester,
                    node.smk_major, node.module_order, node.title, node.topic,
                    node.text_type, node.grammar_focus, node.cefr_level,
                    node.affiliate_product, kw_json,
                ),
            )
            node_id = int(cur.fetchone()[0])
        self._pg_conn.commit()
        return node_id

    def insert_content_item(self, node_id: int, item: NormalizedContentItem) -> tuple[Optional[int], bool]:
        """Insert metadata into content_items and full text into content_bodies (vertical split)."""
        d_hash = item.dedup_hash()
        attr = item.attribution
        word_count = len((item.body_markdown or "").split())

        if self.is_sqlite:
            cur = self._sqlite_conn.cursor()
            existing = cur.execute("SELECT id FROM content_items WHERE dedup_hash = ?", (d_hash,)).fetchone()
            if existing:
                return int(existing["id"]), False
            cur.execute(
                """
                INSERT INTO content_items (
                    curriculum_node_id, content_type, title, summary, body_markdown,
                    url, embed_url, thumbnail_url, duration_sec, cefr_level, language,
                    source_key, source_name, author_or_channel, source_url, license_code,
                    license_url, attribution_text, acquisition_method, requires_link_out,
                    dedup_hash, quality_score, status, fetched_at
                ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id, item.content_type, item.title, item.summary,
                    item.url, item.embed_url, item.thumbnail_url, item.duration_sec,
                    item.cefr_level, item.language, attr.source_key, attr.source_name,
                    attr.author_or_channel, attr.source_url, attr.license_code,
                    attr.license_url, attr.attribution_text, attr.acquisition_method,
                    int(attr.requires_link_out), d_hash, item.quality_score, item.status, _now_iso(),
                ),
            )
            item_id = int(cur.lastrowid)
            if item.body_markdown:
                cur.execute(
                    "INSERT INTO content_bodies (content_item_id, body_markdown, word_count, updated_at) VALUES (?, ?, ?, ?)",
                    (item_id, item.body_markdown, word_count, _now_iso()),
                )
            self._sqlite_conn.commit()
            return item_id, True

        with self._pg_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO content_items (
                    curriculum_node_id, content_type, title, summary, body_markdown,
                    url, embed_url, thumbnail_url, duration_sec, cefr_level, language,
                    source_key, source_name, author_or_channel, source_url, license_code,
                    license_url, attribution_text, acquisition_method, requires_link_out,
                    dedup_hash, quality_score, status
                ) VALUES (
                    %s, %s, %s, %s, NULL, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (dedup_hash) DO NOTHING
                RETURNING id
                """,
                (
                    node_id, item.content_type, item.title, item.summary,
                    item.url, item.embed_url, item.thumbnail_url, item.duration_sec,
                    item.cefr_level, item.language, attr.source_key, attr.source_name,
                    attr.author_or_channel, attr.source_url, attr.license_code,
                    attr.license_url, attr.attribution_text, attr.acquisition_method,
                    attr.requires_link_out, d_hash, item.quality_score, item.status,
                ),
            )
            row = cur.fetchone()
            if not row:
                cur.execute("SELECT id FROM content_items WHERE dedup_hash = %s", (d_hash,))
                existing = cur.fetchone()
                self._pg_conn.commit()
                return (int(existing[0]) if existing else None), False
            item_id = int(row[0])
            if item.body_markdown:
                cur.execute(
                    """
                    INSERT INTO content_bodies (content_item_id, body_markdown, word_count)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (content_item_id) DO NOTHING
                    """,
                    (item_id, item.body_markdown, word_count),
                )
        self._pg_conn.commit()
        return item_id, True

    def insert_quiz_question(
        self,
        node_id: int,
        content_item_id: Optional[int],
        q: GeneratedQuizQuestion,
    ) -> bool:
        d_hash = q.dedup_hash()
        if self.is_sqlite:
            cur = self._sqlite_conn.cursor()
            existing = cur.execute("SELECT id FROM quiz_questions WHERE dedup_hash = ?", (d_hash,)).fetchone()
            if existing:
                return False
            cur.execute(
                """
                INSERT INTO quiz_questions (
                    curriculum_node_id, content_item_id, skill_category, cefr_level,
                    question_text, option_a, option_b, option_c, option_d,
                    correct_option, explanation_id, tts_audio_text, source_attribution,
                    is_original_synth, dedup_hash, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    node_id, content_item_id, q.skill_category, q.cefr_level,
                    q.question_text, q.option_a, q.option_b, q.option_c, q.option_d,
                    q.correct_option, q.explanation_id, q.tts_audio_text,
                    q.source_attribution, int(q.is_original_synth), d_hash, q.status, _now_iso(),
                ),
            )
            self._sqlite_conn.commit()
            return True

        with self._pg_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO quiz_questions (
                    curriculum_node_id, content_item_id, skill_category, cefr_level,
                    question_text, option_a, option_b, option_c, option_d,
                    correct_option, explanation_id, tts_audio_text, source_attribution,
                    is_original_synth, dedup_hash, status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (dedup_hash) DO NOTHING
                """,
                (
                    node_id, content_item_id, q.skill_category, q.cefr_level,
                    q.question_text, q.option_a, q.option_b, q.option_c, q.option_d,
                    q.correct_option, q.explanation_id, q.tts_audio_text,
                    q.source_attribution, q.is_original_synth, d_hash, q.status,
                ),
            )
            inserted = cur.rowcount > 0
        self._pg_conn.commit()
        return inserted

    def upsert_discovered_source(self, src: DiscoveredSource) -> bool:
        tags_json = json.dumps(src.topic_tags)
        if self.is_sqlite:
            cur = self._sqlite_conn.cursor()
            existing = cur.execute("SELECT id FROM discovered_sources WHERE source_key = ?", (src.source_key,)).fetchone()
            cur.execute(
                """
                INSERT INTO discovered_sources (
                    source_key, source_type, title, feed_or_api_url, homepage_url,
                    publisher_name, target_jenjang, topic_tags, license_code,
                    requires_link_out, is_active, discovered_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(source_key) DO UPDATE SET
                    feed_or_api_url=excluded.feed_or_api_url,
                    title=excluded.title
                """,
                (
                    src.source_key, src.source_type, src.title, src.feed_or_api_url,
                    src.homepage_url, src.publisher_name, src.target_jenjang, tags_json,
                    src.license_code, int(src.requires_link_out), _now_iso(),
                ),
            )
            self._sqlite_conn.commit()
            return existing is None

        with self._pg_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO discovered_sources (
                    source_key, source_type, title, feed_or_api_url, homepage_url,
                    publisher_name, target_jenjang, topic_tags, license_code, requires_link_out
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                ON CONFLICT (source_key) DO UPDATE SET
                    feed_or_api_url = EXCLUDED.feed_or_api_url,
                    title = EXCLUDED.title
                RETURNING (xmax = 0) AS inserted_new
                """,
                (
                    src.source_key, src.source_type, src.title, src.feed_or_api_url,
                    src.homepage_url, src.publisher_name, src.target_jenjang, tags_json,
                    src.license_code, src.requires_link_out,
                ),
            )
            inserted_new = bool(cur.fetchone()[0])
        self._pg_conn.commit()
        return inserted_new

    def list_active_discovered_sources(self) -> list[DiscoveredSource]:
        sql = (
            "SELECT source_key, source_type, title, feed_or_api_url, homepage_url, "
            "publisher_name, target_jenjang, topic_tags, license_code, requires_link_out "
            "FROM discovered_sources WHERE is_active = TRUE ORDER BY id DESC LIMIT 30"
        )
        if self.is_sqlite:
            rows = self._sqlite_conn.execute(sql.replace("TRUE", "1")).fetchall()
            out: list[DiscoveredSource] = []
            for r in rows:
                d = dict(r)
                d["topic_tags"] = json.loads(d.get("topic_tags") or "[]")
                d["requires_link_out"] = bool(d["requires_link_out"])
                out.append(DiscoveredSource(**d))
            return out

        with self._pg_conn.cursor() as cur:
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            return [DiscoveredSource(**dict(zip(cols, row))) for row in cur.fetchall()]

    def get_rotation_state(self, node_id: int) -> tuple[int, list[str], int]:
        if self.is_sqlite:
            row = self._sqlite_conn.execute(
                "SELECT keyword_cursor, last_source_keys, total_runs FROM node_rotation_state WHERE curriculum_node_id = ?",
                (node_id,),
            ).fetchone()
            if not row:
                return 0, [], 0
            return int(row["keyword_cursor"]), json.loads(row["last_source_keys"] or "[]"), int(row["total_runs"])

        with self._pg_conn.cursor() as cur:
            cur.execute(
                "SELECT keyword_cursor, last_source_keys, total_runs FROM node_rotation_state WHERE curriculum_node_id = %s",
                (node_id,),
            )
            row = cur.fetchone()
            if not row:
                return 0, [], 0
            return int(row[0]), list(row[1] or []), int(row[2])

    def advance_rotation_state(self, node_id: int, next_cursor: int, used_source_keys: list[str]) -> None:
        recent = json.dumps(used_source_keys[-6:])
        if self.is_sqlite:
            self._sqlite_conn.execute(
                """
                INSERT INTO node_rotation_state (curriculum_node_id, keyword_cursor, last_source_keys, total_runs, last_rotated_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(curriculum_node_id) DO UPDATE SET
                    keyword_cursor = excluded.keyword_cursor,
                    last_source_keys = excluded.last_source_keys,
                    total_runs = node_rotation_state.total_runs + 1,
                    last_rotated_at = excluded.last_rotated_at
                """,
                (node_id, next_cursor, recent, _now_iso()),
            )
            self._sqlite_conn.commit()
            return

        with self._pg_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO node_rotation_state (curriculum_node_id, keyword_cursor, last_source_keys, total_runs)
                VALUES (%s, %s, %s::jsonb, 1)
                ON CONFLICT (curriculum_node_id) DO UPDATE SET
                    keyword_cursor = EXCLUDED.keyword_cursor,
                    last_source_keys = EXCLUDED.last_source_keys,
                    total_runs = node_rotation_state.total_runs + 1,
                    last_rotated_at = NOW()
                """,
                (node_id, next_cursor, recent),
            )
        self._pg_conn.commit()

    def refresh_catalog_view(self) -> None:
        """Refresh materialized catalog view concurrently so read traffic is never blocked."""
        if self.is_sqlite:
            return
        with self._pg_conn.cursor() as cur:
            cur.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_published_module_catalog")
        self._pg_conn.commit()

    def count_cron_runs(self) -> int:
        if self.is_sqlite:
            return int(self._sqlite_conn.execute("SELECT COUNT(*) FROM cron_runs").fetchone()[0])
        with self._pg_conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM cron_runs")
            return int(cur.fetchone()[0])

    def start_cron_run(self) -> int:
        if self.is_sqlite:
            cur = self._sqlite_conn.cursor()
            cur.execute("INSERT INTO cron_runs (started_at, status) VALUES (?, 'running')", (_now_iso(),))
            self._sqlite_conn.commit()
            return int(cur.lastrowid)
        with self._pg_conn.cursor() as cur:
            cur.execute("INSERT INTO cron_runs (status) VALUES ('running') RETURNING id")
            run_id = int(cur.fetchone()[0])
        self._pg_conn.commit()
        return run_id

    def finish_cron_run(
        self,
        run_id: int,
        status: str,
        nodes_processed: int,
        items_fetched: int,
        items_inserted: int,
        questions_generated: int,
        error_summary: Optional[str] = None,
    ) -> None:
        if self.is_sqlite:
            self._sqlite_conn.execute(
                """
                UPDATE cron_runs SET finished_at=?, status=?, nodes_processed=?,
                items_fetched=?, items_inserted=?, questions_generated=?, error_summary=?
                WHERE id=?
                """,
                (
                    _now_iso(), status, nodes_processed, items_fetched,
                    items_inserted, questions_generated, error_summary, run_id,
                ),
            )
            self._sqlite_conn.commit()
            return
        with self._pg_conn.cursor() as cur:
            cur.execute(
                """
                UPDATE cron_runs SET finished_at=NOW(), status=%s, nodes_processed=%s,
                items_fetched=%s, items_inserted=%s, questions_generated=%s, error_summary=%s
                WHERE id=%s
                """,
                (
                    status, nodes_processed, items_fetched, items_inserted,
                    questions_generated, error_summary, run_id,
                ),
            )
        self._pg_conn.commit()

    def fetch_all_for_export(self) -> tuple[list[dict], list[dict]]:
        """Fetch lightweight catalog summary + quiz questions for CSV/JSON export."""
        content_sql = """
            SELECT cn.code AS curriculum_code, cn.jenjang, cn.kelas, cn.cefr_level AS node_cefr,
                   cn.affiliate_product, ci.content_type, ci.title, ci.summary, ci.url,
                   ci.embed_url, ci.source_key, ci.source_name, ci.author_or_channel,
                   ci.license_code, ci.attribution_text, ci.requires_link_out, ci.quality_score,
                   COALESCE(cb.word_count, 0) AS word_count, ci.status
            FROM content_items ci
            JOIN curriculum_nodes cn ON cn.id = ci.curriculum_node_id
            LEFT JOIN content_bodies cb ON cb.content_item_id = ci.id
            ORDER BY cn.jenjang, cn.kelas, ci.quality_score DESC, ci.id
        """
        quiz_sql = """
            SELECT cn.code AS curriculum_code, cn.jenjang, cn.kelas,
                   qq.skill_category, qq.cefr_level, qq.question_text,
                   qq.option_a, qq.option_b, qq.option_c, qq.option_d,
                   qq.correct_option, qq.explanation_id, qq.tts_audio_text,
                   qq.source_attribution, qq.status
            FROM quiz_questions qq
            JOIN curriculum_nodes cn ON cn.id = qq.curriculum_node_id
            ORDER BY cn.jenjang, cn.kelas, qq.id
        """
        if self.is_sqlite:
            cur = self._sqlite_conn.cursor()
            contents = [dict(r) for r in cur.execute(content_sql).fetchall()]
            quizzes = [dict(r) for r in cur.execute(quiz_sql).fetchall()]
            return contents, quizzes

        with self._pg_conn.cursor() as cur:
            cur.execute(content_sql)
            c_cols = [d[0] for d in cur.description]
            contents = [dict(zip(c_cols, row)) for row in cur.fetchall()]

            cur.execute(quiz_sql)
            q_cols = [d[0] for d in cur.description]
            quizzes = [dict(zip(q_cols, row)) for row in cur.fetchall()]
            return contents, quizzes
