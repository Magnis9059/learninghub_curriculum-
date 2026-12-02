"""Environment settings and strict copyright compliance policy."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str
    youtube_api_key: str
    llm_api_base_url: str
    llm_api_key: str
    llm_model: str
    http_user_agent: str
    output_dir: Path
    telegram_bot_token: str
    telegram_chat_id: str
    cron_timezone: str

    @classmethod
    def from_env(cls) -> "Settings":
        root_dir = Path(__file__).resolve().parent.parent
        default_sqlite = f"sqlite:///{(root_dir / 'output' / 'local_preview.db').as_posix()}"
        out_dir = Path(os.getenv("OUTPUT_DIR", str(root_dir / "output")))
        return cls(
            database_url=os.getenv("DATABASE_URL", default_sqlite),
            youtube_api_key=os.getenv("YOUTUBE_API_KEY", "").strip(),
            llm_api_base_url=os.getenv(
                "LLM_API_BASE_URL",
                "https://generativelanguage.googleapis.com/v1beta/openai",
            ).rstrip("/"),
            llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
            llm_model=os.getenv("LLM_MODEL", "gemini-2.5-flash").strip(),
            http_user_agent=os.getenv(
                "HTTP_USER_AGENT",
                "OSEELearningHubBot/1.0 (+https://osee.co.id; contact@osee.co.id)",
            ),
            output_dir=out_dir,
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
            cron_timezone=os.getenv("CRON_TIMEZONE", "Asia/Jakarta"),
        )


# Sumber yang di-whitelist sebagai auto_approved bila lolos validasi atribusi & lisensi
AUTO_APPROVE_SOURCE_KEYS = frozenset({
    "youtube_api",
    "simple_wikipedia",
    "voa_rss",
    "doaj",
    "gutenberg",
    "sibi_kemendikbud",
})

# Sumber berhak cipta penuh yang HANYA boleh diambil metadata + canonical URL (requires_link_out=True)
LINK_ONLY_SOURCE_KEYS = frozenset({
    "bbc_rss",
    "british_council_rss",
    "ets_official_links",
    "ielts_official_links",
})
