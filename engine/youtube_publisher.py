"""YouTube Shorts publisher via YouTube Data API v3 (OAuth 2.0 + Resumable Upload).

Designed to cross-post vertical 9:16 MP4 Reels from the Khidhaikhum pipeline
straight to YouTube Shorts using only `requests` (zero heavy Google SDK deps).
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from engine.script_generator import ProcessedStory

logger = logging.getLogger(__name__)
YOUTUBE_MANUAL_PAUSE = True  # Paused indefinitely at user request (2026-12-29); set False to resume
YOUTUBE_PAUSE_UNTIL_UTC = datetime.fromisoformat("2026-12-24T03:08:00+00:00")  # 2026-12-24 10:08 ICT

GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_RESUMABLE_UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)
DEFAULT_CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB (multiple of 256 KiB required by Google)
VALID_PRIVACY_STATUSES = {"public", "unlisted", "private"}


def _sanitize_youtube_text(text: str) -> str:
    """Replaces characters rejected by YouTube Data API snippet validation (< and >)."""
    return text.replace("<", "‹").replace(">", "›").strip()


def _truncate_text(text: str, limit: int) -> str:
    """Truncates text cleanly to at most `limit` characters."""
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    if limit <= 1:
        return clean[:limit]
    return clean[: limit - 1].rstrip() + "…"


def _is_longform_landscape(story: ProcessedStory) -> bool:
    meta = story.metadata or {}
    aspect = str(meta.get("aspect_ratio") or "").strip()
    dur = float(meta.get("duration_sec") or 0.0)
    return aspect == "16:9" or dur >= 180.0


def _extract_tags(story: ProcessedStory, max_total_chars: int = 420) -> list[str]:
    """Builds deduplicated YouTube tags within YouTube's 500-character limit."""
    base_tags = [
        "คิดให้คุ้ม",
        "การเงิน",
        "การเงินส่วนบุคคล",
        "วางแผนการเงิน",
        "ความรู้การเงิน",
        "ข่าวเศรษฐกิจ",
    ]
    if not _is_longform_landscape(story):
        base_tags.insert(0, "Shorts")
    hashtag_matches = re.findall(r"#([A-Za-z0-9_\u0E00-\u0E7F]+)", story.caption or "")
    if story.category:
        hashtag_matches.append(_sanitize_youtube_text(story.category))

    seen: set[str] = set()
    tags: list[str] = []
    total_len = 0
    for raw_tag in [*base_tags, *hashtag_matches]:
        tag = _sanitize_youtube_text(raw_tag).strip("#").strip()
        if not tag or len(tag) > 40:
            continue
        key = tag.lower()
        if key in seen:
            continue
        # YouTube counts comma/quote overhead roughly per tag; keep a conservative budget.
        added_len = len(tag) + 3
        if total_len + added_len > max_total_chars:
            break
        seen.add(key)
        tags.append(tag)
        total_len += added_len
    return tags


def build_youtube_metadata(
    story: ProcessedStory,
    privacy_status: str = "public",
    category_id: str = "27",
) -> dict[str, Any]:
    """Constructs validated YouTube Data API v3 `snippet` + `status` metadata."""
    privacy = (privacy_status or "public").strip().lower()
    if privacy not in VALID_PRIVACY_STATUSES:
        privacy = "public"

    raw_title = _sanitize_youtube_text(story.title or "คิดให้คุ้ม - สรุปตัวเลขการเงิน")
    title = _truncate_text(raw_title, 100)

    body_source = _sanitize_youtube_text(story.caption or story.summary or raw_title)
    desc_lines = [body_source]
    if not _is_longform_landscape(story) and "#shorts" not in body_source.lower():
        desc_lines.append("")
        desc_lines.append("#Shorts")
    if "คิดให้คุ้ม.online" not in body_source and "xn--42ca1cxc6bwc5a4frcc" not in body_source:
        desc_lines.append("🔗 คำนวณตัวเลขของคุณเอง: https://xn--42ca1cxc6bwc5a4frcc.online/")
    description = "\n".join(desc_lines).strip()
    if len(description) > 4900:
        description = description[:4897].rstrip() + "..."

    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": _extract_tags(story),
            "categoryId": str(category_id or "27"),
            "defaultLanguage": "th",
            "defaultAudioLanguage": "th",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }


def get_youtube_credentials() -> tuple[str, str, str] | None:
    """Returns `(client_id, client_secret, refresh_token)` if all are configured."""
    client_id = os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (client_id and client_secret and refresh_token):
        return None
    return (client_id, client_secret, refresh_token)


def is_youtube_configured() -> bool:
    """Returns True when all required YouTube OAuth2 env vars are present."""
    return get_youtube_credentials() is not None


def refresh_access_token(
    client_id: str,
    client_secret: str,
    refresh_token: str,
    timeout: int = 30,
) -> str:
    """Exchanges a Google OAuth2 refresh token for a fresh access token."""
    resp = requests.post(
        GOOGLE_OAUTH_TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(
            f"YouTube OAuth token refresh failed ({resp.status_code}): {resp.text[:300]}"
        )
    payload = resp.json()
    token = payload.get("access_token", "").strip()
    if not token:
        raise RuntimeError(f"YouTube OAuth response missing access_token: {payload}")
    return token


def _initiate_resumable_session(
    access_token: str,
    file_size: int,
    metadata: dict[str, Any],
    timeout: int = 30,
) -> str:
    """Starts a YouTube Data API v3 resumable upload session and returns upload URI."""
    resp = requests.post(
        YOUTUBE_RESUMABLE_UPLOAD_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=metadata,
        timeout=timeout,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(
            f"YouTube upload session init failed ({resp.status_code}): {resp.text[:400]}"
        )
    upload_uri = resp.headers.get("Location") or resp.headers.get("location")
    if not upload_uri:
        raise RuntimeError("YouTube upload session init succeeded without Location header")
    return upload_uri


def _upload_video_chunks(
    upload_uri: str,
    video_path: Path,
    file_size: int,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    timeout: int = 120,
) -> dict[str, Any]:
    """Streams MP4 bytes to YouTube resumable upload URI and returns video resource JSON."""
    offset = 0
    with video_path.open("rb") as fh:
        while offset < file_size:
            fh.seek(offset)
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            end = offset + len(chunk) - 1
            headers = {
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {offset}-{end}/{file_size}",
                "Content-Type": "video/mp4",
            }
            resp = requests.put(upload_uri, headers=headers, data=chunk, timeout=timeout)
            if resp.status_code in (200, 201):
                return resp.json()
            if resp.status_code == 308:
                range_hdr = resp.headers.get("Range", "")
                match = re.search(r"bytes=0-(\d+)", range_hdr)
                offset = int(match.group(1)) + 1 if match else end + 1
                continue
            raise RuntimeError(
                f"YouTube chunk upload failed at byte {offset} ({resp.status_code}): {resp.text[:400]}"
            )
    raise RuntimeError("YouTube chunk upload finished stream without HTTP 200/201 confirmation")


def publish_youtube_short(
    video_path: Path,
    story: ProcessedStory,
    privacy_status: str | None = None,
    category_id: str | None = None,
) -> str:
    """Uploads an MP4 Reel as a YouTube Short and returns its public Shorts URL."""
    creds = get_youtube_credentials()
    if not creds:
        raise RuntimeError("YouTube credentials (YT_CLIENT_ID/YT_CLIENT_SECRET/YT_REFRESH_TOKEN) missing")
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found for YouTube upload: {video_path}")

    file_size = video_path.stat().st_size
    if file_size <= 0:
        raise RuntimeError(f"Video file is empty: {video_path}")

    privacy = privacy_status or os.environ.get("YT_PRIVACY_STATUS", "public")
    category = category_id or os.environ.get("YT_CATEGORY_ID", "27")
    metadata = build_youtube_metadata(story, privacy_status=privacy, category_id=category)

    client_id, client_secret, refresh_token = creds
    access_token = refresh_access_token(client_id, client_secret, refresh_token)
    upload_uri = _initiate_resumable_session(access_token, file_size, metadata)
    result = _upload_video_chunks(upload_uri, video_path, file_size)

    video_id = result.get("id", "").strip()
    if not video_id:
        raise RuntimeError(f"YouTube upload returned without video ID: {result}")
    short_url = f"https://www.youtube.com/shorts/{video_id}"
    logger.info("YouTube Short published (%s): %s", metadata["status"]["privacyStatus"], short_url)
    return short_url


def publish_youtube_short_if_configured(video_path: Path, story: ProcessedStory) -> str:
    """Uploads to YouTube Shorts when credentials exist; never breaks Facebook pipeline."""
    if not is_youtube_configured():
        logger.info("YouTube upload skipped (YT_CLIENT_ID/YT_CLIENT_SECRET/YT_REFRESH_TOKEN not set)")
        return "skipped"
    if YOUTUBE_MANUAL_PAUSE and os.environ.get("YT_RESUME") != "1":
        logger.info("YouTube upload paused by user request (Facebook/TikTok unaffected)")
        return "paused_by_user"
    if os.environ.get("YT_DISABLE_PAUSE") != "1" and datetime.now(timezone.utc) < YOUTUBE_PAUSE_UNTIL_UTC:
        logger.info("YouTube upload paused until %s (72h cooldown; Facebook unaffected)", YOUTUBE_PAUSE_UNTIL_UTC.isoformat())
        return "paused_72h"
    try:
        return publish_youtube_short(video_path, story)
    except Exception as exc:
        logger.error("YouTube Shorts upload failed (Facebook Reel unaffected): %s", exc)
        return f"error: {exc}"
