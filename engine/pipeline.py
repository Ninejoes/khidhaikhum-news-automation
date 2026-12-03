"""Master pipeline orchestrator.

Coordinates news fetching, script generation, image curation, voice synthesis,
video rendering, and Facebook Reels publishing into unified automated pipelines:
1. News Reels Engine (30-40s breaking economic news)
2. Whiteboard Explainer Engine (1.5-2.5m doodly educational financial explainer)
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from engine.explainer_script_generator import (
    ExplainerTopic,
    build_evening_digest_explainer,
    convert_news_to_explainer_topic,
    generate_explainer_topic,
    get_scheduled_slot_topic,
)
from engine.slot_topics import get_curated_slot_episode, get_scheduled_slot_kind
from engine.image_curator import (
    FALLBACK_EDITORIAL_PHOTOS,
    CuratedPhoto,
    curate_photos_for_scenes,
    search_wikimedia_photo,
)
from engine.lofi_synthesizer import generate_lofi_background_music
from engine.caption_notifier import notify_published_caption
from engine.meta_publisher import ensure_publish_sources, fetch_eligible_newsroom_item, publish_reel
from engine.tiktok_publisher import publish_tiktok_video_if_configured
from engine.youtube_publisher import publish_youtube_short_if_configured
from engine.news_fetcher import RawNewsItem, fetch_latest_news, is_duplicate_topic
from engine.script_generator import ProcessedStory, generate_story_script
from engine.video_renderer import render_full_video
from engine.voice_synthesizer import synthesize_all_beats_consistent, synthesize_narration
from engine.whiteboard_renderer import render_complete_whiteboard_explainer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def _publish_video_channels(
    video_path: Path,
    story: ProcessedStory,
    photos: list[CuratedPhoto],
) -> tuple[str, str, str]:
    """Publishes to Facebook Reels (required), YouTube Shorts, and TikTok (optional)."""
    fb_error: Exception | None = None
    post_url = "error"
    try:
        post_url = publish_reel(video_path, story, photos)
        logger.info("Facebook publish result: %s", post_url)
    except Exception as exc:
        fb_error = exc

    youtube_url = publish_youtube_short_if_configured(video_path, story)
    logger.info("YouTube publish result: %s", youtube_url)

    tiktok_status = publish_tiktok_video_if_configured(video_path, story)
    logger.info("TikTok publish result: %s", tiktok_status)

    notify_published_caption(story, post_url, youtube_url, tiktok_status)

    if fb_error is not None:
        raise fb_error
    return post_url, youtube_url, tiktok_status


def _fetch_posted_titles_cross_platform(newsroom_url: str, siwc_token: str) -> list[str]:
    """Collects recent posted titles from Facebook Page + Newsroom D1 to block duplicate topics."""
    import requests as _req

    titles: list[str] = []
    fb_page_id = os.environ.get("FB_PAGE_ID", "").strip()
    fb_token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    if fb_page_id and fb_token:
        try:
            r = _req.get(
                f"https://graph.facebook.com/v27.0/{fb_page_id}/video_reels",
                params={"fields": "title,description", "limit": 25, "access_token": fb_token},
                timeout=10,
            )
            if r.ok:
                for row in r.json().get("data", []):
                    for field_val in (row.get("title"), row.get("description")):
                        if field_val:
                            first_line = str(field_val).splitlines()[0].strip()
                            if first_line:
                                titles.append(first_line)
        except Exception as exc:
            logger.debug("FB recent reel dedup check skipped: %s", exc)

    if newsroom_url:
        try:
            hdrs = {"OAI-Sites-Authorization": f"Bearer {siwc_token}"} if siwc_token else {}
            resp = _req.get(f"{newsroom_url.rstrip('/')}/api/news", headers=hdrs, timeout=8)
            if resp.ok:
                rows = resp.json() if isinstance(resp.json(), list) else (resp.json().get("items") or [])
                for row in rows[:30]:
                    t = str(row.get("title", "")).strip()
                    if t:
                        titles.append(t)
        except Exception as exc:
            logger.debug("Newsroom recent titles check skipped: %s", exc)
    return titles


def run_explainer_pipeline(
    topic_prompt: str | None = None,
    output_path: Path | None = None,
    publish: bool = False,
    item_id: str | None = None,
    mode: str | None = None,
) -> dict[str, str]:
    """Runs the Whiteboard Doodly Explainer video pipeline matching reference #4742958775935653."""
    if item_id:
        item_id = str(item_id).strip('"\'').strip()
    if topic_prompt:
        topic_prompt = str(topic_prompt).strip('"\'').strip()

    with tempfile.TemporaryDirectory(prefix="khidhaikhum-explainer-") as temp_dir_str:
        temp_dir = Path(temp_dir_str)
        work_dir = temp_dir / "work"
        work_dir.mkdir(parents=True, exist_ok=True)

        newsroom_url = os.environ.get("NEWSROOM_URL", "").strip()
        auto_secret = os.environ.get("AUTO_PUBLISH_SECRET", "").strip()
        siwc_token = os.environ.get("SIWC_BYPASS_TOKEN", "").strip()
        gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()

        active_item_id: str | None = None
        active_sources: list[dict] = []
        news_source_name = "คิดให้คุ้ม (Original Explainer)"
        news_source_url = "https://facebook.com/1183632304836932"

        logger.info("Stage 1: Preparing Explainer topic and 5-beat storyboard...")
        slot_kind = get_scheduled_slot_kind()
        posted_titles = _fetch_posted_titles_cross_platform(newsroom_url, siwc_token)
        if posted_titles:
            logger.info("Loaded %d recently posted titles for cross-platform deduplication.", len(posted_titles))

        if topic_prompt:
            logger.info("Using explicit user topic prompt: %s", topic_prompt)
            topic = generate_explainer_topic(topic_prompt, api_key=gemini_key)
        else:
            news_item_dict = None
            # Step A: Query Newsroom D1 queue first (if unposted & not duplicate on FB)
            if newsroom_url and auto_secret:
                logger.info("Checking Newsroom D1 queue for eligible news story...")
                try:
                    eligible = fetch_eligible_newsroom_item(
                        newsroom_url, auto_secret, siwc_token, item_id=item_id, mode=mode
                    )
                    if eligible:
                        cand_dict, cand_sources = eligible
                        cand_title = str(cand_dict.get("title", ""))
                        if not item_id and is_duplicate_topic(cand_title, posted_titles):
                            logger.info("Skipping duplicate D1 topic already on Page: %s", cand_title[:50])
                        else:
                            news_item_dict, active_sources = cand_dict, cand_sources
                            active_item_id = str(news_item_dict.get("id"))
                            logger.info(
                                "Discovered eligible news item from D1: %s (%s)",
                                active_item_id,
                                cand_title[:40],
                            )
                except Exception as d1_err:
                    logger.warning("Failed querying Newsroom queue: %s", d1_err)

            # Step B: Query Google Trends Thailand + hot SEO Thai finance/economy RSS feeds across ALL slots
            evening_digest_items: list[dict] = []
            if not news_item_dict or slot_kind == "evening_news":
                logger.info("Ranking hottest & highest-SEO live news & Google Trends TH [%s]...", slot_kind)
                try:
                    rss_items = fetch_latest_news()
                    fresh_rss = [c for c in rss_items if not is_duplicate_topic(c.title, posted_titles)]
                    pool = fresh_rss or rss_items
                    if slot_kind == "evening_news" and len(pool) >= 2:
                        picked: list = []
                        picked_titles: list[str] = []
                        if news_item_dict:
                            picked.append(news_item_dict)
                            picked_titles.append(str(news_item_dict.get("title", "")))
                        for cand in pool:
                            if is_duplicate_topic(cand.title, picked_titles):
                                continue
                            picked.append({
                                "id": f"rss_{int(time.time())}_{len(picked)}",
                                "title": cand.title,
                                "summary": cand.summary,
                                "impact": "กระทบต่อต้นทุน ค่าครองชีพ และเงินในกระเป๋าที่เราต้องวางแผนล่วงหน้า",
                                "script": cand.summary,
                                "category": cand.category,
                                "sources": [{"name": cand.source_name, "url": cand.link}],
                            })
                            picked_titles.append(cand.title)
                            if len(picked) >= 3:
                                break
                        evening_digest_items = picked
                        if picked and not active_sources:
                            active_sources = [s for it in picked for s in it.get("sources", [])][:4]
                            news_source_name = picked[0]["sources"][0]["name"]
                            news_source_url = picked[0]["sources"][0]["url"]
                    elif not news_item_dict and pool:
                        top_rss = pool[0]
                        news_item_dict = {
                            "id": f"rss_{int(time.time())}",
                            "title": top_rss.title,
                            "summary": top_rss.summary,
                            "impact": "กระทบต่อต้นทุน ค่าครองชีพ และเงินในกระเป๋าที่เราต้องวางแผนล่วงหน้า",
                            "script": top_rss.summary,
                            "category": top_rss.category,
                            "sources": [{"name": top_rss.source_name, "url": top_rss.link}],
                        }
                        active_sources = news_item_dict["sources"]
                        news_source_name = top_rss.source_name
                        news_source_url = top_rss.link
                        logger.info(
                            "Selected hottest SEO news (score=%s): %s",
                            top_rss.metadata.get("hot_score", "?"),
                            top_rss.title[:55],
                        )
                except Exception as rss_err:
                    logger.warning("Failed fetching live RSS news: %s", rss_err)

            # Step C: Convert evening 3-story digest, single live news, OR non-duplicate curated fallback
            if slot_kind == "evening_news" and len(evening_digest_items) >= 2:
                logger.info("Building long-form 3-story Evening Digest (%d hot stories)...", len(evening_digest_items))
                topic = build_evening_digest_explainer(evening_digest_items, api_key=gemini_key)
            elif news_item_dict:
                topic = convert_news_to_explainer_topic(news_item_dict, api_key=gemini_key)
                if active_sources:
                    news_source_name = active_sources[0].get("name", news_source_name)
                    news_source_url = active_sources[0].get("url", news_source_url)
            else:
                curated_cand = get_curated_slot_episode(slot_kind)
                if curated_cand and not is_duplicate_topic(curated_cand.title, posted_titles):
                    topic = curated_cand
                else:
                    slot_topic = get_scheduled_slot_topic()
                    topic = generate_explainer_topic(slot_topic, api_key=gemini_key)

        logger.info("Topic ready: %s (%d beats)", topic.title, len(topic.beats))

        # Stage 1b: Curate 4 distinct rights-cleared editorial photos matching exact story subject
        def _topic_photo_queries(title_text: str) -> list[tuple[str, str, str]]:
            t = title_text.lower()
            if any(k in t for k in ("ทอง", "gold")):
                return [
                    ("hook", "Gold bullion bars", "ราคาทองคำตลาดโลก"),
                    ("mechanism", "Gold coins investment", "กลไกราคาทองคำ"),
                    ("warning", "Gold jewelry shop", "จังหวะซื้อขายทอง"),
                    ("math", "Gold ingots", "เทียบผลตอบแทนทอง"),
                ]
            if any(k in t for k in ("รถ", "ev", "ยานยนต์", "ดีเซล", "เบนซิน", "น้ำมัน")):
                return [
                    ("hook", "Electric vehicle charging station", "ตลาดรถยนต์และพลังงาน"),
                    ("mechanism", "Bangkok traffic road", "ต้นทุนการเดินทาง"),
                    ("warning", "Gasoline fuel pump", "เทียบค่าน้ำมัน vs ไฟฟ้า"),
                    ("math", "Car dealership showroom", "ตัวเลขคุ้มค่าใช้จ่าย"),
                ]
            if any(k in t for k in ("ไฟ", "พลังงาน", "แอร์", "โซลาร์")):
                return [
                    ("hook", "Electrical substation", "ต้นทุนค่าไฟฟ้า"),
                    ("mechanism", "Solar panels roof", "ทางเลือกประหยัดพลังงาน"),
                    ("warning", "Electric meter", "วิธีคำนวณหน่วยไฟ"),
                    ("math", "Power transmission tower", "ประหยัดค่าไฟรายเดือน"),
                ]
            if any(k in t for k in ("บ้าน", "คอนโด", "รีไฟแนนซ์", "อสังหา", "กู้บ้าน")):
                return [
                    ("hook", "Modern residential house", "ตลาดที่อยู่อาศัย"),
                    ("mechanism", "Mortgage contract keys", "กลไกดอกเบี้ยบ้าน"),
                    ("warning", "House construction", "ค่าใช้จ่ายแฝงวันโอน"),
                    ("math", "Thai baht banknotes", "คำนวณค่างวดจริง"),
                ]
            if any(k in t for k in ("ภาษี", "ลดหย่อน", "ประกันสังคม", "เงินเดือน")):
                return [
                    ("hook", "Income tax form calculator", "วางแผนภาษีและรายได้"),
                    ("mechanism", "Office desk documents", "สิทธิประโยชน์ลดหย่อน"),
                    ("warning", "Receipt invoice paper", "เอกสารที่ต้องเก็บ"),
                    ("math", "Thai baht banknotes", "ตัวเลขเงินออมสุทธิ"),
                ]
            if any(k in t for k in ("มิจฉาชีพ", "ดูดเงิน", "สแกม", "ไซเบอร์", "แอป")):
                return [
                    ("hook", "Smartphone mobile banking security", "ภัยไซเบอร์และการเงิน"),
                    ("mechanism", "Cybersecurity padlock screen", "กลลวงมิจฉาชีพ"),
                    ("warning", "Warning sign alert", "สัญญาณอันตราย"),
                    ("math", "Bank of Thailand Bangkok", "วิธีป้องกันบัญชี"),
                ]
            if any(k in t for k in ("ฝุ่น", "pm2.5", "พายุ", "น้ำท่วม", "ฝน", "อากาศ", "แผ่นดินไหว")):
                return [
                    ("hook", "Bangkok air pollution smog", "สถานการณ์ล่าสุดในไทย"),
                    ("mechanism", "Weather radar storm", "สาเหตุและพื้นที่กระทบ"),
                    ("warning", "Flood street rain", "จุดที่ต้องเฝ้าระวัง"),
                    ("math", "Medical face mask health", "วิธีป้องกันและรับมือ"),
                ]
            if any(k in t for k in ("กฎหมาย", "ตำรวจ", "ปรับ", "ใบขับขี่", "จราจร", "จับ")):
                return [
                    ("hook", "Thailand police traffic", "ประเด็นกฎหมายและสังคม"),
                    ("mechanism", "Courthouse gavel law", "สาระสำคัญกฎใหม่"),
                    ("warning", "Warning sign alert", "โทษปรับและข้อควรระวัง"),
                    ("math", "Thai driver license road", "ผลกระทบต่อคนทั่วไป"),
                ]
            if any(k in t for k in ("ai", "ชิป", "คอม", "เทคโนโลยี", "หุ้น", "iphone", "มือถือ", "tiktok", "line", "facebook")):
                return [
                    ("hook", "Smartphone technology digital", "กระแสเทคโนโลยีและโซเชียล"),
                    ("mechanism", "Microchip semiconductor", "สิ่งที่เปลี่ยนไปล่าสุด"),
                    ("warning", "Cybersecurity padlock screen", "ข้อควรระวังผู้ใช้งาน"),
                    ("math", "Stock market trading", "ตัวเลขและผลกระทบ"),
                ]
            return [
                ("hook", "Bangkok skyline business district", topic.category or "ประเด็นเศรษฐกิจ"),
                ("mechanism", "Bank of Thailand Bangkok", "กลไกกระทบเงินในกระเป๋า"),
                ("warning", "Thai baht banknotes", "ข้อควรระวังค่าครองชีพ"),
                ("math", "Financial chart graph", "เทียบตัวเลขจริง"),
            ]

        curated_explainer_photos: list[CuratedPhoto] = []
        try:
            photos_dir = work_dir / "photos"
            photos_dir.mkdir(parents=True, exist_ok=True)
            for idx, (beat_id_target, query, cap) in enumerate(
                _topic_photo_queries(f"{topic.title} {topic.category} {topic.summary}"),
                start=1,
            ):
                p = search_wikimedia_photo(query, photos_dir, idx)
                if p:
                    curated_explainer_photos.append(p)
                    for b in topic.beats:
                        if b.beat_id == beat_id_target:
                            b.photo_path = p.local_path
                            b.photo_caption = cap
                            break
        except Exception as photo_err:
            logger.warning("Real photo curation skipped: %s", photo_err)

        # Synthesize narration across all beats with 100% single-voice consistency & 1-call quota efficiency
        logger.info("Stage 2: Synthesizing consistent neural Thai narration across all beats...")
        beat_audios: list[Path] = [
            work_dir / f"beat_{idx:02d}_{beat.beat_id}.wav"
            for idx, beat in enumerate(topic.beats)
        ]
        synthesize_all_beats_consistent(
            scripts=[beat.spoken_script for beat in topic.beats],
            output_paths=beat_audios,
            work_dir=work_dir,
            api_key=gemini_key,
        )

        # Calculate total duration
        import subprocess
        total_voice_dur = 0.0
        for ba in beat_audios:
            out = subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(ba)],
                text=True,
            ).strip()
            total_voice_dur += float(out)

        logger.info("Total explainer voice duration: %.1fs", total_voice_dur)

        # Stage 3: Synthesize warm lo-fi BGM loop
        logger.info("Stage 3: Procedurally generating warm lo-fi background music...")
        bgm_path = work_dir / "lofi_bgm.wav"
        generate_lofi_background_music(total_voice_dur + 5.0, bgm_path)

        # Stage 4: Render complete whiteboard explainer video
        logger.info("Stage 4: Rendering 1080x1920 Whiteboard Doodly Explainer Reel...")
        temp_video = work_dir / "whiteboard_reel.mp4"
        render_complete_whiteboard_explainer(topic, beat_audios, bgm_path, temp_video, work_dir)

        final_output = output_path or (Path.cwd() / "outputs" / "whiteboard-explainer.mp4")
        final_output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(temp_video, final_output)
        logger.info("Whiteboard Explainer Reel saved: %s (%.1f MB)", final_output, final_output.stat().st_size / (1024 * 1024))

        # Stage 5: Publish if requested
        post_url = "render_only"
        youtube_url = "render_only"
        tiktok_url = "render_only"
        if publish:
            logger.info("Stage 5: Publishing Explainer Reel to Facebook, YouTube Shorts & TikTok...")
            story_metadata = {}
            if active_item_id:
                story_metadata["item_id"] = active_item_id

            explainer_story = ProcessedStory(
                title=topic.title,
                category=topic.category,
                summary=topic.summary,
                script=" ".join(b.spoken_script for b in topic.beats),
                caption=topic.caption,
                scenes=[],
                source_name=news_source_name,
                source_url=news_source_url,
                metadata=story_metadata,
            )

            final_sources = ensure_publish_sources(
                active_sources or [{"name": news_source_name, "url": news_source_url}],
                topic.title,
            )

            photos = curated_explainer_photos or [
                CuratedPhoto(
                    local_path=final_output,
                    image_url=s.get("imageUrl", FALLBACK_EDITORIAL_PHOTOS[0]["imageUrl"]),
                    source_url=s.get("imageSourceUrl") or s.get("url", news_source_url),
                    credit=s.get("credit", "Wikimedia Commons / CC0"),
                    license_name=s.get("imageLicense", "CC0 1.0"),
                    license_url=s.get("imageLicenseUrl", "https://creativecommons.org/publicdomain/zero/1.0/"),
                    reuse_authorized=True,
                )
                for s in final_sources
                if s.get("imageUrl")
            ]
            post_url, youtube_url, tiktok_url = _publish_video_channels(final_output, explainer_story, photos)

        return {
            "title": topic.title,
            "video_path": str(final_output),
            "video_size": str(final_output.stat().st_size),
            "duration": f"{total_voice_dur:.1f}s",
            "publish_url": post_url,
            "youtube_url": youtube_url,
            "tiktok_url": tiktok_url,
        }


def run_pipeline(
    output_path: Path | None = None,
    publish: bool = False,
    custom_story: ProcessedStory | None = None,
) -> dict[str, str]:
    """Runs the news Reel pipeline."""
    with tempfile.TemporaryDirectory(prefix="khidhaikhum-engine-") as temp_dir_str:
        temp_dir = Path(temp_dir_str)
        work_dir = temp_dir / "work"
        work_dir.mkdir(parents=True, exist_ok=True)

        if custom_story:
            story = custom_story
            logger.info("Using provided custom story: %s", story.title)
        else:
            logger.info("Stage 1: Ingesting fresh news...")
            news_items = fetch_latest_news()
            if not news_items:
                raise RuntimeError("No news items retrieved from sources")
            top_item = news_items[0]
            logger.info("Selected top story: %s", top_item.title)

            logger.info("Stage 2: Generating AI script and scenes with Gemini...")
            story = generate_story_script(top_item)

        logger.info("Story prepared: %s (%d scenes)", story.title, len(story.scenes))

        logger.info("Stage 3: Curating verified CC0 editorial photos...")
        photos_dir = work_dir / "photos"
        photos = curate_photos_for_scenes(story.scenes, photos_dir)

        logger.info("Stage 4a: Synthesizing Thai voice narration...")
        audio_path = work_dir / "narration.wav"
        synthesize_narration(story.script, audio_path)

        logger.info("Stage 4b: Rendering 1080x1920 video Reel...")
        temp_video = work_dir / "rendered_reel.mp4"
        frames_dir = work_dir / "frames"
        render_full_video(story, photos, audio_path, temp_video, frames_dir)

        final_output = output_path or (Path.cwd() / "outputs" / "latest-reel.mp4")
        final_output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(temp_video, final_output)

        post_url = "render_only"
        youtube_url = "render_only"
        tiktok_url = "render_only"
        if publish:
            logger.info("Stage 5: Publishing Reel to Facebook, YouTube Shorts & TikTok...")
            post_url, youtube_url, tiktok_url = _publish_video_channels(final_output, story, photos)

        return {
            "title": story.title,
            "video_path": str(final_output),
            "video_size": str(final_output.stat().st_size),
            "publish_url": post_url,
            "youtube_url": youtube_url,
            "tiktok_url": tiktok_url,
        }
