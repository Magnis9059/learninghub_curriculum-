-- ============================================================================
-- OSEE Learning Hub — High-Concurrency Performance & Autonomous Source Discovery
-- Dirancang agar webapp Rust Axum + PostgreSQL tetap ringan (< 10 ms query)
-- meski diakses ribuan guru & murid secara bersamaan.
-- ============================================================================

-- 1. Vertical Split untuk Teks Panjang:
--    Endpoint list (/guru kalender, /murid dashboard, katalog modul) HANYA membaca
--    `content_items` yang ramping (tanpa kolom teks ribuan karakter), sehingga muat di RAM/buffer PostgreSQL.
--    `content_bodies` hanya di-JOIN saat murid benar-benar membuka Reader (/murid/reader/:id).
CREATE TABLE IF NOT EXISTS content_bodies (
    content_item_id     INT PRIMARY KEY REFERENCES content_items(id) ON DELETE CASCADE,
    body_markdown       TEXT NOT NULL,
    word_count          INT NOT NULL DEFAULT 0,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Pindahkan body_markdown yang sudah ada jika belum ada di content_bodies
INSERT INTO content_bodies (content_item_id, body_markdown, word_count)
SELECT id, body_markdown, array_length(regexp_split_to_array(trim(body_markdown), '\s+'), 1)
FROM content_items
WHERE body_markdown IS NOT NULL
ON CONFLICT (content_item_id) DO NOTHING;

-- 2. Partial Covering Indexes khusus trafik publik murid (hanya data tayang)
CREATE INDEX IF NOT EXISTS idx_published_content_fast
    ON content_items (curriculum_node_id, content_type, quality_score DESC)
    INCLUDE (title, summary, url, embed_url, thumbnail_url, duration_sec, license_code, requires_link_out)
    WHERE status IN ('auto_approved', 'approved');

CREATE INDEX IF NOT EXISTS idx_published_quiz_fast
    ON quiz_questions (curriculum_node_id, skill_category, cefr_level)
    WHERE status IN ('auto_approved', 'approved');

-- 3. Materialized View untuk Katalog Modul & Kalender Guru (pre-aggregated counts)
--    Di-refresh secara CONCURRENTLY oleh cron di akhir eksekusi tanpa mengunci read traffic!
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_published_module_catalog AS
SELECT
    cn.id AS curriculum_node_id,
    cn.code,
    cn.jenjang,
    cn.fase,
    cn.kelas,
    cn.semester,
    cn.smk_major,
    cn.module_order,
    cn.title,
    cn.topic,
    cn.text_type,
    cn.grammar_focus,
    cn.cefr_level,
    cn.affiliate_product,
    COUNT(DISTINCT ci.id) FILTER (WHERE ci.content_type = 'video_embed') AS video_count,
    COUNT(DISTINCT ci.id) FILTER (WHERE ci.content_type IN ('text_module', 'pdf_link', 'external_link')) AS reading_count,
    COUNT(DISTINCT qq.id) AS quiz_count,
    MAX(ci.fetched_at) AS latest_content_at
FROM curriculum_nodes cn
LEFT JOIN content_items ci
    ON ci.curriculum_node_id = cn.id
    AND ci.status IN ('auto_approved', 'approved')
LEFT JOIN quiz_questions qq
    ON qq.curriculum_node_id = cn.id
    AND qq.status IN ('auto_approved', 'approved')
GROUP BY cn.id;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_catalog_node_id
    ON mv_published_module_catalog (curriculum_node_id);

CREATE INDEX IF NOT EXISTS idx_mv_catalog_filter
    ON mv_published_module_catalog (jenjang, kelas, semester, module_order);

-- 4. Registry Sumber Baru yang Ditemukan Otomatis oleh Source Discovery Agent
CREATE TABLE IF NOT EXISTS discovered_sources (
    id                  SERIAL PRIMARY KEY,
    source_key          VARCHAR(80) UNIQUE NOT NULL,        -- e.g. 'podcast_123456', 'wikibooks'
    source_type         VARCHAR(40) NOT NULL,               -- 'podcast_rss' | 'youtube_channel' | 'oer_api'
    title               VARCHAR(250) NOT NULL,
    feed_or_api_url     TEXT NOT NULL,
    homepage_url        TEXT,
    publisher_name      VARCHAR(200) NOT NULL,
    target_jenjang      VARCHAR(60) NOT NULL DEFAULT 'SMP,SMA,SMK,PT',
    topic_tags          JSONB NOT NULL DEFAULT '[]'::jsonb,
    license_code        VARCHAR(60) NOT NULL DEFAULT 'PROPRIETARY_LINK_ONLY',
    requires_link_out   BOOLEAN NOT NULL DEFAULT TRUE,      -- Default aman: link-only sampai diverifikasi admin
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    discovered_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_crawled_at     TIMESTAMPTZ
);

-- 5. State Rotasi Keyword & Keberagaman Sumber per Node Kurikulum
--    Mencegah cron menarik keyword & sumber yang sama berulang-ulang tiap minggu.
CREATE TABLE IF NOT EXISTS node_rotation_state (
    curriculum_node_id  INT PRIMARY KEY REFERENCES curriculum_nodes(id) ON DELETE CASCADE,
    keyword_cursor      INT NOT NULL DEFAULT 0,
    last_source_keys    JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_runs          INT NOT NULL DEFAULT 0,
    last_rotated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
