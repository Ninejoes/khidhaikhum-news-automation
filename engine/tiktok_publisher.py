"""TikTok publisher via TikTok Content Posting API v2 (OAuth 2.0 + FILE_UPLOAD).

Supports both:
- `inbox` mode (`video.upload` scope -> `/v2/post/publish/inbox/video/init/`, works immediately for unaudited apps)
- `direct` mode (`video.publish` scope -> `/v2/post/publish/video/init/`, supports `SELF_ONLY` before audit or `PUBLIC_TO_EVERYONE` after audit)
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import requests

from engine.script_generator import ProcessedStory

logger = logging.getLogger(__name__)

TIKTOK_OAUTH_TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
TIKTOK_DIRECT_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
TIKTOK_INBOX_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
TIKTOK_STATUS_URL = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"

SINGLE_CHUNK_MAX_BYTES = 64 * 1024 * 1024
MULTI_CHUNK_SIZE = 10 * 1024 * 1024
VALID_MODES = {"inbox", "direct"}
VALID_PRIVACY_LEVELS = {
    "PUBLIC_TO_EVERYONE",
    "MUTUAL_FOLLOW_FRIENDS",
    "FOLLOWER_OF_CREATOR",
    "SELF_ONLY",
}


def get_tiktok_credentials() -> tuple[str, str, str] | None:
    """Returns `(client_key, client_secret, refresh_token)` if all are set."""
    client_key = os.environ.get("TIKTOK_CLIENT_KEY", "").strip()
    client_secret = os.environ.get("TIKTOK_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("TIKTOK_REFRESH_TOKEN", "").strip()
    if not (client_key and client_secret and refresh_token):
        return None
    return (client_key, client_secret, refresh_token)


def is_tiktok_configured() -> bool:
    """Returns True when all required TikTok OAuth2 env vars are present."""
    return get_tiktok_credentials() is not None


def _persist_rotated_refresh_token(new_refresh_token: str) -> None:
    """Best-effort update of GitHub secret `TIKTOK_REFRESH_TOKEN` on CI after rotation."""
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    gh_token = (os.environ.get("GH_PAT") or os.environ.get("GH_TOKEN") or "").strip()
    gh_bin = shutil.which("gh")
    if not (new_refresh_token and repo and gh_token and gh_bin):
        return
    try:
        env = dict(os.environ, GH_TOKEN=gh_token)
        subprocess.run(
            [gh_bin, "secret", "set", "TIKTOK_REFRESH_TOKEN", "--repo", repo, "--body", new_refresh_token],
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
        logger.info("Persisted rotated TIKTOK_REFRESH_TOKEN to GitHub Secrets (%s)", repo)
    except Exception as exc:
        logger.warning("Could not persist rotated TIKTOK_REFRESH_TOKEN via gh CLI: %s", exc)


def refresh_tiktok_access_token(
    client_key: str,
    client_secret: str,
    refresh_token: str,
    timeout: int = 30,
) -> tuple[str, str]:
    """Exchanges a TikTok OAuth2 refresh token for `(access_token, rotated_refresh_token)`."""
    resp = requests.post(
        TIKTOK_OAUTH_TOKEN_URL,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "client_key": client_key,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(
            f"TikTok OAuth token refresh failed ({resp.status_code}): {resp.text[:300]}"
        )
    payload = resp.json()
    if payload.get("error"):
        raise RuntimeError(f"TikTok OAuth error ({payload.get('error')}): {payload.get('error_description')}")
    access_token = str(payload.get("access_token", "")).strip()
    if not access_token:
        raise RuntimeError(f"TikTok OAuth response missing access_token: {payload}")
    new_refresh = str(payload.get("refresh_token", "")).strip() or refresh_token
    return access_token, new_refresh


def compute_chunk_plan(file_size: int) -> tuple[int, int]:
    """Computes `(chunk_size, total_chunk_count)` per TikTok Content Posting API rules."""
    if file_size <= 0:
        raise ValueError("Video file size must be positive")
    if file_size <= SINGLE_CHUNK_MAX_BYTES:
        return file_size, 1
    chunk_size = MULTI_CHUNK_SIZE
    # TikTok expects floor division; remainder bytes are absorbed by the final chunk.
    total_chunks = max(1, file_size // chunk_size)
    return chunk_size, total_chunks


def build_tiktok_init_payload(
    story: ProcessedStory,
    file_size: int,
    mode: str = "inbox",
    privacy_level: str = "SELF_ONLY",
) -> dict[str, Any]:
    """Builds TikTok Content Posting API v2 `init` JSON payload."""
    chunk_size, total_chunk_count = compute_chunk_plan(file_size)
    source_info = {
        "source": "FILE_UPLOAD",
        "video_size": file_size,
        "chunk_size": chunk_size,
        "total_chunk_count": total_chunk_count,
    }
    norm_mode = (mode or "inbox").strip().lower()
    if norm_mode not in VALID_MODES:
        norm_mode = "inbox"

    if norm_mode == "inbox":
        return {"source_info": source_info}

    privacy = (privacy_level or "SELF_ONLY").strip().upper()
    if privacy not in VALID_PRIVACY_LEVELS:
        privacy = "SELF_ONLY"

    raw_title = " ".join((story.caption or story.title or "คิดให้คุ้ม").split())
    title = raw_title[:2199].rstrip() + "…" if len(raw_title) > 2200 else raw_title
    return {
        "post_info": {
            "title": title,
            "privacy_level": privacy,
            "disable_duet": False,
            "disable_comment": False,
            "disable_stitch": False,
        },
        "source_info": source_info,
    }


def _init_tiktok_upload(
    access_token: str,
    payload: dict[str, Any],
    mode: str,
    timeout: int = 30,
) -> tuple[str, str]:
    """Initializes a TikTok upload session and returns `(publish_id, upload_url)`."""
    endpoint = TIKTOK_INBOX_INIT_URL if mode == "inbox" else TIKTOK_DIRECT_INIT_URL
    resp = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        json=payload,
        timeout=timeout,
    )
    if resp.status_code not in (200, 201):
        raise RuntimeError(f"TikTok init failed ({resp.status_code}): {resp.text[:400]}")
    body = resp.json()
    err = body.get("error") or {}
    if err.get("code") and err.get("code") != "ok":
        raise RuntimeError(f"TikTok init error ({err.get('code')}): {err.get('message')}")
    data = body.get("data") or {}
    publish_id = str(data.get("publish_id", "")).strip()
    upload_url = str(data.get("upload_url", "")).strip()
    if not (publish_id and upload_url):
        raise RuntimeError(f"TikTok init missing publish_id/upload_url: {body}")
    return publish_id, upload_url


def _upload_tiktok_chunks(
    upload_url: str,
    video_path: Path,
    file_size: int,
    chunk_size: int,
    total_chunks: int,
    timeout: int = 120,
) -> None:
    """Streams MP4 binary chunks to TikTok `upload_url`."""
    offset = 0
    with video_path.open("rb") as fh:
        for idx in range(total_chunks):
            fh.seek(offset)
            # Final chunk absorbs any trailing remainder bytes (floor division rule).
            if idx == total_chunks - 1:
                chunk = fh.read(file_size - offset)
            else:
                chunk = fh.read(chunk_size)
            if not chunk:
                raise RuntimeError(f"Unexpected EOF reading {video_path} at offset {offset}")
            end = offset + len(chunk) - 1
            resp = requests.put(
                upload_url,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {offset}-{end}/{file_size}",
                },
                data=chunk,
                timeout=timeout,
            )
            if resp.status_code not in (200, 201, 204, 206):
                raise RuntimeError(
                    f"TikTok chunk upload failed at byte {offset} ({resp.status_code}): {resp.text[:400]}"
                )
            offset = end + 1


def publish_tiktok_video(
    video_path: Path,
    story: ProcessedStory,
    mode: str | None = None,
    privacy_level: str | None = None,
) -> str:
    """Uploads an MP4 Reel to TikTok (inbox draft or direct post) and returns status string."""
    creds = get_tiktok_credentials()
    if not creds:
        raise RuntimeError("TikTok credentials (TIKTOK_CLIENT_KEY/SECRET/REFRESH_TOKEN) missing")
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found for TikTok upload: {video_path}")

    file_size = video_path.stat().st_size
    if file_size <= 0:
        raise RuntimeError(f"Video file is empty: {video_path}")

    norm_mode = (mode or os.environ.get("TIKTOK_PUBLISH_MODE", "inbox")).strip().lower()
    if norm_mode not in VALID_MODES:
        norm_mode = "inbox"
    privacy = privacy_level or os.environ.get("TIKTOK_PRIVACY_LEVEL", "SELF_ONLY")

    client_key, client_secret, refresh_token = creds
    access_token, rotated_refresh = refresh_tiktok_access_token(
        client_key, client_secret, refresh_token
    )
    if rotated_refresh != refresh_token:
        _persist_rotated_refresh_token(rotated_refresh)

    payload = build_tiktok_init_payload(story, file_size, mode=norm_mode, privacy_level=privacy)
    chunk_size = payload["source_info"]["chunk_size"]
    total_chunks = payload["source_info"]["total_chunk_count"]

    publish_id, upload_url = _init_tiktok_upload(access_token, payload, mode=norm_mode)
    _upload_tiktok_chunks(upload_url, video_path, file_size, chunk_size, total_chunks)

    status_label = f"tiktok:{norm_mode}:{publish_id}"
    logger.info("TikTok upload complete (%s)", status_label)
    return status_label


def publish_tiktok_video_if_configured(video_path: Path, story: ProcessedStory) -> str:
    """Uploads to TikTok when credentials exist; never breaks Facebook/YouTube pipeline."""
    if not is_tiktok_configured():
        logger.info("TikTok upload skipped (TIKTOK_CLIENT_KEY/SECRET/REFRESH_TOKEN not set)")
        return "skipped"
    try:
        return publish_tiktok_video(video_path, story)
    except Exception as exc:
        logger.error("TikTok upload failed (Facebook/YouTube unaffected): %s", exc)
        return f"error: {exc}"
