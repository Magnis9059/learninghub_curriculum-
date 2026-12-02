# Developer Handoff & End-to-End Deployment Workflow
**OSEE Learning Hub — Legal Content, Video, Text & Quiz Automation Engine**

Dokumen ini ditujukan untuk developer pengelola **OSEE Learning Hub** (stack **Rust Axum + Inertia.js + PostgreSQL**) agar dapat menghubungkan cron engine ini langsung ke database produksi di VPS, menampilkan materi secara legal beserta keterangan copyright-nya, serta men-deploy repo ini via GitHub.

---

## 1. Arsitektur End-to-End (Dari Sumber → Cron → PostgreSQL → Webapp)

```text
[config/curriculum_map.json]
  Kurikulum Merdeka 2026–2028 (SD 1-6, SMP 7-9, SMA 10-12, SMK General & 6 Kejuruan, D3/S1)
        │
        ▼ (Tiap Minggu 02:00 WIB / --once)
┌──────────────────────── LEGAL SOURCE ADAPTERS (src/adapters/) ─────────────────────────┐
│ 1. YouTubeEmbedAdapter    -> YouTube Data API v3 (Embed URL resmi, NO MP4 download)    │
│ 2. SimpleWikipediaAdapter -> MediaWiki API (CC BY-SA 4.0 full text + attribution)      │
│ 3. VOARSSAdapter          -> VOA Learning English RSS (Public Domain VOA + attribution)│
│ 4. DOAJAdapter            -> DOAJ API v4 (Verified CC-licensed academic abstracts)     │
│ 5. Gutenberg & LibriVox  -> Gutendex & LibriVox API (Public Domain books & audiobooks) │
│ 6. SIBIKemendikbudAdapter -> Katalog Resmi buku.kemdikbud.go.id (Official OER link)    │
│ 7. BBCRSSAdapter          -> BBC RSS (STRICT link-only card: title + <=220 char teaser)│
│ 8. Curated50CatalogAdapter-> 50 Sumber Terkurasi Tier 1-3 (`curated_50_sources.json`)  │
└────────────────────────────────────────────────────────────────────────────────────────┘
        │
        ▼
[Legal Guard & Normalization (src/models.py)]
  • Tolak item jika field atribusi kosong (source_name, author_or_channel, license_code, attribution_text)
  • Tolak body_markdown jika requires_link_out = TRUE (guard hak cipta situs komersial)
  • Hitung SHA-256 `dedup_hash` agar re-run bersifat idempoten
        │
        ├──▶ [QuizSynthesizer (src/quiz_generator.py)]
        │      Hanya memproses teks dari sumber terbuka (requires_link_out = FALSE)
        │      Menghasilkan MCQ + pembahasan Bahasa Indonesia + teks TTS (`quiz_questions`)
        │
        ▼
[PostgreSQL Production DB (migrations/001_curriculum_and_catalog.sql)]
  • curriculum_nodes  • content_items  • quiz_questions  • cron_runs
  • + Ekspor otomatis `output/bank_soal_bulk_upload.csv` & `content_catalog_export.json`
        │
        ▼
[Webapp OSEE Learning Hub (Rust Axum + Inertia.js)]
  • /admin  : Kurikulum Hierarchy + 1-klik Approve item `pending_review` + Bulk Upload CSV
  • /guru   : Drag & Drop node/modul ke Kalender Penugasan siswa
  • /murid  : Render Video YouTube Iframe, Reader Teks + Footer Copyright, Engine Kuis + TTS
```

---

## 2. Kepatuhan Hukum & Lisensi Per Sumber (Wajib Diterapkan di UI)

| Sumber | Tipe Konten | Metode Pengambilan Legal | Lisensi / Kode DB | Aturan Tampil di Webapp (`/murid`) |
|--------|-------------|--------------------------|-------------------|------------------------------------|
| **YouTube Data API v3** | `video_embed` | API resmi dengan filter `videoEmbeddable=true` | `YOUTUBE_STANDARD_EMBED` / `CC_BY_3.0_YOUTUBE` | Render via `<iframe src="https://www.youtube-nocookie.com/embed/{id}">` + tampilkan `attribution_text` di bawah player. **Dilarang keras mendownload/re-host MP4**. |
| **Simple / English Wikipedia** | `text_module` | MediaWiki Action API | `CC_BY_SA_4.0` | Teks boleh disimpan & ditampilkan penuh di **Reader Teks & Teori**, wajib tampilkan footer atribusi + tautan lisensi CC BY-SA 4.0 & URL artikel asli. |
| **VOA Learning English** | `text_module` | Official RSS Feed | `PUBLIC_DOMAIN_US_GOV` | Teks ringkasan/berita VOA dapat ditampilkan dengan atribusi ke VOA Learning English (tidak termasuk foto pihak ketiga seperti AP/Reuters). |
| **DOAJ** | `text_module` | DOAJ REST API | `CC_BY_*` (terverifikasi dari field `license`) | Hanya artikel berlisensi CC yang lolos. Tampilkan judul, penulis, jurnal, DOI/URL, dan lisensi CC. |
| **Project Gutenberg** | `external_link` | Gutendex Public API | `PUBLIC_DOMAIN` | Tautkan ke teks klasik domain publik beserta nama pengarang dan link Gutenberg. |
| **SIBI Kemendikbud** | `pdf_link` | Katalog resmi `buku.kemdikbud.go.id` | `KEMENDIKBUD_OFFICIAL_OER` | Tautkan ke buku teks Kurikulum Merdeka resmi Kemendikbudristek/Kemendikdasmen dengan atribusi non-komersial. |
| **BBC Learning English** *(serta situs komersial seperti ETS / Cambridge / IELTS.org)* | `external_link` (`requires_link_out=true`) | Official RSS / metadata publik **tanpa** scraping isi artikel/soal | `PROPRIETARY_LINK_ONLY` | Tampilkan **hanya** judul, cuplikan singkat (`<= 220` karakter), notice copyright (`© BBC Learning English`), dan tombol **"Buka di Situs Resmi"**. |

---

## 3. Integrasi ke Webapp Learning Hub (Rust Axum + Inertia.js + PostgreSQL)

Developer cukup melakukan 4 penyesuaian kecil di webapp utama:

1. **Jalankan Migrasi SQL:**
   Eksekusi `migrations/001_curriculum_and_catalog.sql` pada database PostgreSQL yang sama dengan webapp Learning Hub.
2. **Perbaiki Video Player di `/murid` (Mengatasi `ERR_BLOCKED_BY_ORB`):**
   Di komponen Video Player murid, bila `content_type == 'video_embed'` dan `embed_url` terisi, render `<iframe>` YouTube (`allowFullScreen`, `referrerPolicy="strict-origin-when-cross-origin"`) alih-alih tag `<video src="...mp4">`.
3. **Tampilkan Box Atribusi & Lisensi (Mandatory Footer):**
   Pada halaman **Reader Teks**, **Video Player**, dan **Hasil Kuis**, tampilkan komponen kecil:
   ```tsx
   <footer className="mt-4 rounded border bg-slate-50 p-3 text-xs text-slate-600">
     <span>Lisensi: <strong>{item.license_code}</strong></span> — {item.attribution_text}{' '}
     <a href={item.source_url} target="_blank" rel="noopener noreferrer" className="underline">
       Lihat Sumber Asli
     </a>
   </footer>
   ```
4. **Filter Status Konten Publik:**
   - Query ke `/murid` hanya mengambil `status IN ('auto_approved', 'approved')`.
   - Tab moderasi di `/admin` menampilkan item `status = 'pending_review'` agar admin dapat meninjau atau menyetujui 1-klik sebelum tayang ke murid.
   - Bila kolom `affiliate_product` pada `curriculum_nodes` tidak `NULL` (`TOEFL_JUNIOR`, `TOEFL_ITP`, `TOEFL_IBT`, `TOEIC`, `IELTS`), tampilkan kartu rekomendasi produk OSEE dengan kode referral guru kelas terkait.

---

## 4. Cara Upload ke GitHub & Deploy di VPS

### A. Upload ke GitHub dari Lokal
```bash
cd osee-learning-hub-cron-engine
git init
git add .
git commit -m "feat: legal English curriculum cron engine (video, text, quiz + attribution)"
git branch -M main
git remote add origin https://github.com/Magnis9059/learninghub_curriculum-.git
git push -u origin main
```
*(Pastikan file `.env` tidak ikut ter-push — sudah masuk `.gitignore`. Untuk update berikutnya, jalankan `.\scripts\auto_push.ps1 "pesan update"` agar otomatis test + commit + push ke `main`.)*

### B. Deploy di VPS (`43.134.101.230` atau server produksi)

**Opsi 1 — Docker Compose (Direkomendasikan)**
```bash
git clone https://github.com/Magnis9059/learninghub_curriculum-.git osee-learning-hub-cron-engine
cd osee-learning-hub-cron-engine
cp .env.example .env
nano .env   # Isi DATABASE_URL PostgreSQL produksi, YOUTUBE_API_KEY, dan opsional LLM_API_KEY

# Jalankan sekali untuk mengisi seed awal + tes koneksi PostgreSQL
docker compose run --rm cron-engine python -m src.runner --once --max-nodes 5

# Jika sukses, jalankan penuh semua node kurikulum
docker compose run --rm cron-engine python -m src.runner --once

# Nyalakan container scheduler mingguan (setiap Minggu 02:00 WIB)
docker compose up -d
```

**Opsi 2 — Systemd / Linux Crontab Native**
```bash
git clone https://github.com/Magnis9059/learninghub_curriculum-.git /opt/osee-learning-hub-cron-engine
cd /opt/osee-learning-hub-cron-engine
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env

# Tes run sekali
python -m src.runner --once

# Pasang jadwal mingguan
crontab -e
# Tempel isi dari file crontab.example
```

---

## 5. Checklist Go-Live untuk Developer
- [ ] `YOUTUBE_API_KEY` aktif di Google Cloud Console (kuota gratis 10.000 units/hari sudah mencukupi untuk ratusan query mingguan).
- [ ] `migrations/001_curriculum_and_catalog.sql` dan `migrations/002_performance_and_discovery.sql` sudah diterapkan di PostgreSQL.
- [ ] Komponen Video Player `/murid` sudah mendukung `embed_url` (`youtube-nocookie.com/embed/...`).
- [ ] Komponen Reader & Video sudah merender `attribution_text` + `source_url` + `license_code`.
- [ ] `LLM_API_KEY` (opsional) diisi jika ingin sintesis soal MCQ otomatis lebih variatif dari bacaan Wikipedia/Wikibooks/VOA/DOAJ/OpenAlex; jika kosong, generator non-template berbasis Cloze + Detail + Grammar tetap berjalan aman.

---

## 6. Optimasi Performa Tinggi (Agar Webapp Tetap Ringan untuk Ribuan User)

Menjalankan cron engine di VPS yang sama **tidak akan memperlambat webapp** bila menerapkan 5 aturan di `migrations/002_performance_and_discovery.sql`:

1. **Vertical Split (`content_items` vs `content_bodies`):**
   - Halaman `/guru` (Kalender Penugasan) dan `/murid` (Dashboard Tugas) hanya membaca kolom ringan dari `content_items` (`title`, `summary`, `embed_url`, `license_code`).
   - Kolom berat `body_markdown` dipisah ke tabel `content_bodies` dan hanya di-`JOIN` ketika murid benar-benar membuka halaman **Reader Teks**.
2. **Materialized View `mv_published_module_catalog` + Partial Covering Indexes:**
   - Daftar katalog modul & jumlah video/bacaan/kuis disajikan dari `mv_published_module_catalog` (response query `< 5 ms`, tidak melakukan `COUNT/JOIN` ulang setiap page load murid).
   - Cron memperbarui view di akhir run dengan `REFRESH MATERIALIZED VIEW CONCURRENTLY`, sehingga tidak mengunci operasi baca pengguna.
3. **Zero Video & PDF Bandwidth di VPS:**
   - Video diputar langsung dari CDN YouTube via `<iframe src="https://www.youtube-nocookie.com/embed/{id}">`, buku SIBI dari server Kemendikbud, dan materi BBC/Podcast dari situs sumber. VPS hanya melayani JSON ringan & HTML.
4. **Isolasi Resource Cron di VPS:**
   - Di Docker Compose / crontab, jalankan cron di jam off-peak (Minggu `02:00 WIB`) dengan prioritas CPU rendah (`nice -n 19 ionice -c3`) dan batas memori kontainer (`mem_limit: 512m`) agar tidak mengganggu worker Rust Axum maupun PostgreSQL.

---

## 7. Autonomous Source Discovery Agent & Anti-Template Rotation

Agar materi tidak berasal dari situs yang itu-itu saja atau soal menjadi seragam/template:
1. **`SourceDiscoveryAgent` (`src/discovery_agent.py`):** Tiap siklus cron, agen memutar 7 niche Kurikulum Merdeka (*kids stories, grammar/vocab, TOEFL/IELTS, TOEIC business, hospitality, medical/nursing, IT/tech*) ke API publik pencarian podcast/RSS, lalu mendaftarkan sumber baru yang relevan ke tabel `discovered_sources` dengan default aman `requires_link_out = TRUE`.
2. **`DiscoveredPodcastRSSAdapter`:** Mengambil episode terbaru dari sumber-sumber yang baru ditemukan dan merotasi sumber berbeda untuk tiap modul (`module_order + semester`), lengkap dengan atribusi penerbit & tautan resmi.
3. **`WikibooksAdapter` & `OpenAlexAdapter`:** Menambah variasi materi tata bahasa terbuka (`CC BY-SA 4.0`) dan riset akademik terbaru (`CC BY 4.0`) selain Wikipedia, VOA, DOAJ, dan SIBI.
4. **Keyword & Diversity Rotation (`node_rotation_state`):** `keyword_cursor` bertambah otomatis tiap siklus agar `SimpleWikipediaAdapter` dan `YouTubeEmbedAdapter` memakai sudut pencarian yang berbeda tiap minggu, sementara `apply_diversity_ranking()` menurunkan skor sumber yang sudah muncul di run sebelumnya (`-15`) dan menaikkan sumber baru (`+15`).

