"""Delivers ready-to-copy Thai TikTok/Reels captions after publishing.

Writes a formatted copy block to GitHub Actions Step Summary (`GITHUB_STEP_SUMMARY`)
and optionally sends two clean Telegram messages (status + pure copy-only caption bubble)
when `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import requests

from engine.explainer_script_generator import _infer_seo_hashtags
from engine.script_generator import ProcessedStory

logger = logging.getLogger(__name__)


def build_tiktok_copy_caption(story: ProcessedStory) -> str:
    """Builds a clean copy-ready caption + SEO hashtags for mobile TikTok pasting."""
    base = (story.caption or "").strip()
    if not base:
        tags = " ".join(_infer_seo_hashtags(story.title, story.summary))
        return (
            f"🚨 {story.title.strip()}\n\n"
            f"{story.summary.strip()}\n\n"
            f"🔗 คำนวณตัวเลขของคุณเองได้ที่ลิงก์หน้าโปรไฟล์ (คิดให้คุ้ม.online)\n\n"
            f"{tags}"
        ).strip()

    extra_tags = _infer_seo_hashtags(story.title, story.summary)
    existing_lower = base.lower()
    missing_tags = [t for t in extra_tags if t.lower() not in existing_lower]
    if missing_tags:
        return f"{base} {' '.join(missing_tags[:3])}"
    return base


def write_github_step_summary(
    story: ProcessedStory,
    facebook_url: str,
    youtube_url: str,
    tiktok_status: str,
    copy_caption: str,
) -> bool:
    """Appends publish status and copyable caption block to GITHUB_STEP_SUMMARY."""
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not summary_path:
        return False
    block = (
        f"\n## 📱 สรุปผลการโพสต์: {story.title}\n"
        f"- **Facebook:** {facebook_url}\n"
        f"- **YouTube Shorts:** {youtube_url}\n"
        f"- **TikTok:** {tiktok_status}\n\n"
        f"### 📋 แคปชัน + SEO Tags สำหรับ TikTok (คัดลอกวางได้เลย)\n"
        f"```text\n{copy_caption}\n```\n"
    )
    try:
        with Path(summary_path).open("a", encoding="utf-8") as fh:
            fh.write(block)
        return True
    except Exception as exc:
        logger.warning("Failed writing GITHUB_STEP_SUMMARY: %s", exc)
        return False


def send_telegram_caption_notification(
    story: ProcessedStory,
    facebook_url: str,
    youtube_url: str,
    tiktok_status: str,
    copy_caption: str,
    timeout: int = 15,
) -> bool:
    """Sends status + a pure copy-only caption bubble to Telegram if configured."""
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (bot_token and chat_id):
        return False

    api_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    status_msg = (
        f"🎬 คลิปใหม่พร้อมแล้ว: {story.title}\n"
        f"📘 Facebook: {facebook_url}\n"
        f"▶️ YouTube: {youtube_url}\n"
        f"🎵 TikTok: {tiktok_status}\n\n"
        f"👇 กดค้างคัดลอกข้อความถัดไปเพื่อวางใน TikTok ได้เลยครับ"
    )
    for text in (status_msg, copy_caption):
        resp = requests.post(
            api_url,
            json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            timeout=timeout,
        )
        if not resp.ok:
            raise RuntimeError(f"Telegram sendMessage failed ({resp.status_code}): {resp.text[:250]}")
    logger.info("Sent copy-ready TikTok caption notification to Telegram chat %s", chat_id)
    return True


def notify_published_caption(
    story: ProcessedStory,
    facebook_url: str,
    youtube_url: str,
    tiktok_status: str,
) -> None:
    """Best-effort delivery of copyable TikTok caption via GitHub Summary & Telegram."""
    copy_caption = build_tiktok_copy_caption(story)
    write_github_step_summary(story, facebook_url, youtube_url, tiktok_status, copy_caption)
    try:
        send_telegram_caption_notification(
            story, facebook_url, youtube_url, tiktok_status, copy_caption
        )
    except Exception as exc:
        logger.warning("Telegram caption notification failed: %s", exc)
