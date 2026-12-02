"""YouTube Data API v3 adapter — official embed URL only (no video downloading)."""

from __future__ import annotations

import logging
import re
from typing import Optional

from src.adapters.base import BaseSourceAdapter
from src.models import AttributionInfo, CurriculumNode, NormalizedContentItem

logger = logging.getLogger(__name__)

# Trusted educational channels receive higher quality_score and auto_approved status
TRUSTED_EDU_CHANNELS = {
    "engVid": 25,
    "Learn English with engVid": 25,
    "English with Lucy": 20,
    "BBC Learning English": 25,
    "VOA Learning English": 25,
    "TST Prep TOEFL": 20,
    "TST Prep": 20,
    "IELTS Liz": 20,
    "Speak English With Vanessa": 15,
    "Learn English With TV Series": 15,
    "JamesESL English Lessons (engVid)": 25,
    "TED-Ed": 20,
    "British Council": 25,
    "Kampung Inggris LC": 15,
}


def parse_iso8601_duration(duration: str) -> Optional[int]:
    match = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", duration or "")
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


class YouTubeEmbedAdapter(BaseSourceAdapter):
    source_key = "youtube_api"
    SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
    VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

    def fetch_for_node(self, node: CurriculumNode, max_items: int = 2, cursor: int = 0) -> list[NormalizedContentItem]:
        if not self.settings.youtube_api_key:
            logger.info("YOUTUBE_API_KEY not configured; skipping YouTube fetch for %s", node.code)
            return []

        angles = ["lesson", "examples and exercises", "real life conversation", "common mistakes"]
        if node.search_keywords:
            base_query = node.search_keywords[cursor % len(node.search_keywords)]
        else:
            base_query = f"{node.topic} english lesson"
        query = f"{base_query} {angles[cursor % len(angles)]}" if cursor > 0 else base_query
        search_resp = self._get(
            self.SEARCH_URL,
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "videoEmbeddable": "true",
                "videoCategoryId": "27",  # Education
                "safeSearch": "strict",
                "maxResults": min(max_items * 2, 8),
                "key": self.settings.youtube_api_key,
            },
        ).json()

        video_ids = [
            item["id"]["videoId"]
            for item in search_resp.get("items", [])
            if item.get("id", {}).get("videoId")
        ]
        if not video_ids:
            return []

        details_resp = self._get(
            self.VIDEOS_URL,
            params={
                "part": "snippet,contentDetails,status,statistics",
                "id": ",".join(video_ids),
                "key": self.settings.youtube_api_key,
            },
        ).json()

        results: list[NormalizedContentItem] = []
        for video in details_resp.get("items", []):
            status_obj = video.get("status", {})
            if not status_obj.get("embeddable", False):
                continue

            vid = video["id"]
            snippet = video.get("snippet", {})
            channel_title = snippet.get("channelTitle", "YouTube Creator")
            title = snippet.get("title", "").strip()
            watch_url = f"https://www.youtube.com/watch?v={vid}"
            embed_url = f"https://www.youtube-nocookie.com/embed/{vid}"

            yt_license = status_obj.get("license", "youtube")
            if yt_license == "creativeCommon":
                license_code = "CC_BY_3.0_YOUTUBE"
                license_url = "https://creativecommons.org/licenses/by/3.0/"
            else:
                license_code = "YOUTUBE_STANDARD_EMBED"
                license_url = "https://www.youtube.com/t/terms"

            duration_sec = parse_iso8601_duration(video.get("contentDetails", {}).get("duration", ""))
            view_count = int(video.get("statistics", {}).get("viewCount", 0) or 0)

            score = 50
            if channel_title in TRUSTED_EDU_CHANNELS:
                score += TRUSTED_EDU_CHANNELS[channel_title]
            if view_count >= 50_000:
                score += 15
            if duration_sec and 120 <= duration_sec <= 1200:
                score += 10

            is_trusted = channel_title in TRUSTED_EDU_CHANNELS or yt_license == "creativeCommon"
            results.append(
                NormalizedContentItem(
                    curriculum_code=node.code,
                    content_type="video_embed",
                    title=title,
                    summary=(snippet.get("description") or "")[:400].strip(),
                    url=watch_url,
                    embed_url=embed_url,
                    thumbnail_url=snippet.get("thumbnails", {}).get("high", {}).get("url")
                    or snippet.get("thumbnails", {}).get("medium", {}).get("url"),
                    duration_sec=duration_sec,
                    cefr_level=node.cefr_level,
                    language="id" if "kurikulum merdeka" in query.lower() or "kelas" in query.lower() else "en",
                    attribution=AttributionInfo(
                        source_key=self.source_key,
                        source_name="YouTube (Official Embed)",
                        author_or_channel=channel_title,
                        source_url=watch_url,
                        license_code=license_code,
                        license_url=license_url,
                        attribution_text=(
                            f'Video oleh "{channel_title}" via YouTube Embed Resmi '
                            f"({license_code}). Sumber: {watch_url}"
                        ),
                        acquisition_method="official_api_embed",
                        requires_link_out=False,
                    ),
                    quality_score=score,
                    status="auto_approved" if is_trusted else "pending_review",
                )
            )
            if len(results) >= max_items:
                break

        return results
