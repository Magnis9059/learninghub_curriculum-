-- ============================================================================
-- OSEE Learning Hub — Curriculum Tree, Legal Content Catalog & Attribution
-- Kompatibel dengan PostgreSQL (stack Rust Axum + Inertia.js + PostgreSQL)
-- ============================================================================

-- 1. Pohon Kurikulum Merdeka (Jenjang -> Fase -> Kelas -> Semester -> Modul)
CREATE TABLE IF NOT EXISTS curriculum_nodes (
    id                  SERIAL PRIMARY KEY,
    code                VARCHAR(80) UNIQUE NOT NULL,        -- e.g. 'SMP-8-S1-01', 'SMK-HTL-11-01'
    jenjang             VARCHAR(20) NOT NULL,               -- 'SD', 'SMP', 'SMA', 'SMK_GENERAL', 'SMK_ESP', 'PT'
    fase                VARCHAR(10) NOT NULL,               -- 'A', 'B', 'C', 'D', 'E', 'F', 'PT'
    kelas               VARCHAR(20) NOT NULL,               -- '1'..'12', 'Sem 1-2', etc.
    semester            SMALLINT NOT NULL DEFAULT 1,
    smk_major           VARCHAR(60),                        -- NULL atau 'TIK','PARIWISATA','KESEHATAN','BISNIS','TEKNIK','AGRIBISNIS'
    module_order        INT NOT NULL DEFAULT 1,
    title               VARCHAR(200) NOT NULL,
    topic               VARCHAR(200) NOT NULL,
    text_type           VARCHAR(80),                        -- 'Descriptive', 'Recount', 'Narrative', 'Academic', etc.
    grammar_focus       VARCHAR(160),
    cefr_level          VARCHAR(15) NOT NULL,               -- 'Pre-A1', 'A1', 'A2', 'B1', 'B2', 'C1'
    affiliate_product   VARCHAR(50),                        -- NULL, 'TOEFL_JUNIOR', 'TOEFL_ITP', 'TOEFL_IBT', 'TOEIC', 'IELTS'
    search_keywords     JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_curriculum_jenjang_kelas
    ON curriculum_nodes (jenjang, kelas, semester);

-- 2. Katalog Materi Konten (Video Embed, Modul Teks Reader, External Link Card)
--    WAJIB menyertakan metadata copyright & atribusi hukum yang tampil di UI Murid.
CREATE TABLE IF NOT EXISTS content_items (
    id                  SERIAL PRIMARY KEY,
    curriculum_node_id  INT REFERENCES curriculum_nodes(id) ON DELETE SET NULL,
    content_type        VARCHAR(30) NOT NULL,               -- 'video_embed' | 'text_module' | 'external_link' | 'pdf_link'
    title               TEXT NOT NULL,
    summary             TEXT,
    body_markdown       TEXT,                               -- Untuk 'text_module' (Reader Teks & Teori)
    url                 TEXT NOT NULL,                      -- Watch URL atau canonical URL
    embed_url           TEXT,                               -- Untuk 'video_embed' (youtube-nocookie.com/embed/...)
    thumbnail_url       TEXT,
    duration_sec        INT,
    cefr_level          VARCHAR(15),
    language            VARCHAR(10) NOT NULL DEFAULT 'en',

    -- Kolom Kepatuhan Legal & Atribusi Sumber (MANDATORY)
    source_key          VARCHAR(50) NOT NULL,               -- 'youtube_api', 'simple_wikipedia', 'voa_rss', 'bbc_rss', 'doaj', 'gutenberg', 'sibi'
    source_name         VARCHAR(150) NOT NULL,              -- e.g. 'Simple English Wikipedia', 'YouTube (engVid)'
    author_or_channel   VARCHAR(200) NOT NULL,              -- Nama penulis, channel YouTube, atau penerbit
    source_url          TEXT NOT NULL,                      -- Tautan asli yang wajib diklik user
    license_code        VARCHAR(60) NOT NULL,               -- 'YOUTUBE_STANDARD_EMBED', 'CC_BY_SA_4.0', 'CC_BY_4.0', 'PUBLIC_DOMAIN', 'PROPRIETARY_LINK_ONLY', 'KEMENDIKBUD_EDU'
    license_url         TEXT,
    attribution_text    TEXT NOT NULL,                      -- Teks siap tampil di footer Reader / Video Player
    acquisition_method  VARCHAR(40) NOT NULL,               -- 'official_api_embed', 'cc_api', 'public_domain_rss', 'metadata_link_only'
    requires_link_out   BOOLEAN NOT NULL DEFAULT FALSE,     -- TRUE untuk situs berhak cipta penuh (BBC/British Council/ETS)

    dedup_hash          CHAR(64) UNIQUE NOT NULL,           -- SHA256(source_key + canonical url + curriculum_node_id)
    quality_score       INT NOT NULL DEFAULT 0,
    status              VARCHAR(25) NOT NULL DEFAULT 'pending_review', -- 'auto_approved' | 'pending_review' | 'approved' | 'rejected'
    fetched_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_at         TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_content_node_status
    ON content_items (curriculum_node_id, status, content_type);

-- 3. Bank Soal Kuis Orisinal (Terhubung ke Materi & Kompatibel dengan Quiz Engine /murid)
CREATE TABLE IF NOT EXISTS quiz_questions (
    id                  SERIAL PRIMARY KEY,
    curriculum_node_id  INT REFERENCES curriculum_nodes(id) ON DELETE CASCADE,
    content_item_id     INT REFERENCES content_items(id) ON DELETE SET NULL,
    skill_category      VARCHAR(40) NOT NULL,               -- 'Reading', 'Structure', 'Vocabulary', 'Listening', 'Writing'
    cefr_level          VARCHAR(15) NOT NULL,
    question_text       TEXT NOT NULL,
    option_a            TEXT NOT NULL,
    option_b            TEXT NOT NULL,
    option_c            TEXT NOT NULL,
    option_d            TEXT NOT NULL,
    correct_option      CHAR(1) NOT NULL CHECK (correct_option IN ('A', 'B', 'C', 'D')),
    explanation_id      TEXT NOT NULL,                      -- Pembahasan dalam Bahasa Indonesia
    tts_audio_text      TEXT,                               -- Opsional untuk tombol 'Dengar Audio' di Quiz Engine
    source_attribution  TEXT NOT NULL,                      -- Referensi materi asal soal disusun
    is_original_synth   BOOLEAN NOT NULL DEFAULT TRUE,      -- TRUE = disusun orisinal dari sumber terbuka/CC
    dedup_hash          CHAR(64) UNIQUE NOT NULL,
    status              VARCHAR(25) NOT NULL DEFAULT 'pending_review',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Log Eksekusi Cron Job (Observability untuk Developer & Admin)
CREATE TABLE IF NOT EXISTS cron_runs (
    id                  SERIAL PRIMARY KEY,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at         TIMESTAMPTZ,
    status              VARCHAR(20) NOT NULL DEFAULT 'running', -- 'running' | 'success' | 'partial_error' | 'failed'
    nodes_processed     INT NOT NULL DEFAULT 0,
    items_fetched       INT NOT NULL DEFAULT 0,
    items_inserted      INT NOT NULL DEFAULT 0,
    questions_generated INT NOT NULL DEFAULT 0,
    error_summary       TEXT
);
