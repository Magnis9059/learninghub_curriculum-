# OSEE Learning Hub — Legal Content & Quiz Cron Engine

Mesin otomatis (*cron job*) berbasis Python untuk mengisi katalog **Kurikulum Merdeka Bahasa Inggris (SD Kelas 1 – Perguruan Tinggi)** pada **OSEE Learning Hub** dengan **3 tipe aset sekaligus**:
1. **Video Pembelajaran** (`video_embed` via YouTube Data API v3 — embed resmi `youtube-nocookie.com`, **tanpa mengunduh/re-host file MP4**).
2. **Modul Teks & Bacaan** (`text_module` & `pdf_link` dari sumber berlisensi terbuka: Simple/English Wikipedia CC BY-SA 4.0, VOA Learning English Public Domain, DOAJ Open Access CC, Project Gutenberg Public Domain, dan katalog resmi buku SIBI Kemendikbud).
3. **Bank Soal Kuis Orisinal** (`quiz_questions` disintesis orisinal dari materi berlisensi terbuka + pembahasan Bahasa Indonesia + siap ekspor ke CSV Bulk Upload `/admin`).

Setiap item konten dan soal **wajib** memiliki metadata hak cipta & atribusi hukum (`source_name`, `author_or_channel`, `source_url`, `license_code`, `attribution_text`).

## Quick Start (Lokal / Preview)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env

# Uji pipeline offline (SIBI + generator soal deterministik -> SQLite & CSV/JSON)
python -m src.runner --once --offline-only

# Uji pipeline live ke API publik (Wikipedia, VOA, BBC link-only, DOAJ, Gutenberg, YouTube jika key diisi)
python -m src.runner --once --max-nodes 3

# Jalankan automated test suite
pytest -v
```

Lihat panduan teknis lengkap untuk tim developer & deploy VPS di [DEVELOPER_WORKFLOW.md](./DEVELOPER_WORKFLOW.md).
