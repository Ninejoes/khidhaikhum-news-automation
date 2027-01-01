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
    ensure_five_seo_hashtags,
    generate_explainer_topic,
    get_scheduled_slot_topic,
)
from engine.slot_topics import get_curated_slot_episode, get_scheduled_slot_kind
from engine.image_curator import (
    FALLBACK_EDITORIAL_PHOTOS,
    CuratedPhoto,
    curate_photos_for_scenes,
    download_article_photo,
    search_wikimedia_photo,
)
from engine.lofi_synthesizer import generate_lofi_background_music
from engine.caption_notifier import notify_published_caption
from engine.meta_publisher import (
    ensure_publish_sources,
    fetch_eligible_newsroom_item,
    publish_photo_post_meta,
    publish_reel,
)
from engine.photo_post import render_news_photo_card
from engine.tiktok_publisher import publish_tiktok_video_if_configured
from engine.youtube_publisher import publish_youtube_short_if_configured
from engine.news_fetcher import (
    RawNewsItem,
    fetch_economy_news,
    fetch_general_hot_news,
    fetch_latest_news,
    fetch_world_impact_news,
    is_duplicate_topic,
    is_gold_price_news,
)
from engine.script_generator import ProcessedStory, generate_story_script
from engine.video_renderer import render_full_video
from engine.voice_synthesizer import synthesize_all_beats_consistent, synthesize_narration
from engine.whiteboard_renderer import render_complete_whiteboard_explainer

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)



def _prepare_discussion(item, history, publishing):
    """Compare final titles before TTS. Avoid repeating a closing prompt on nearby posts."""
    import re
    import unicodedata
    from dataclasses import replace
    from difflib import SequenceMatcher

    def key(value):
        value = unicodedata.normalize("NFKC", str(value or "")).casefold()
        value = re.sub(r"(?<=\d),(?=\d{3}\b)", "", value)
        value = re.sub(r"(?<!\d)\.|\.(?!\d)", "", value)
        return "".join(c for c in value if unicodedata.category(c)[0] in "LMN" or c in "+-−×÷%/=.")

    title = key(item.title)
    previous = list(dict.fromkeys(key(t) for t in history if t))
    if publishing:
        for old in previous:
            if not old:
                continue
            same_values = re.findall(r"\d+|[+−×÷%/=.-]", title) == re.findall(r"\d+|[+−×÷%/=.-]", old)
            if title == old or (same_values and min(len(title), len(old)) >= 18 and
                                SequenceMatcher(None, title, old, autojunk=False).ratio() >= 0.94):
                print("Skipped duplicate before rendering:", item.title)
                raise SystemExit(0)

    def clean(value):
        value = re.sub(r"\s*\(?พิมพ์(?:คำว่า)?\s*['“\"]?สาธุ[^)\n]*\)?", "", str(value or ""))
        return re.sub(r"(?:กดลิงก์|ดูลิงก์|ลิงก์[^\n]{0,25})ในคอมเมนต์แรก[^\n]*|(?:ลอง)?พิมพ์(?:ตอบ|คุยกัน|ความเห็น|มุมมอง)[^\n]*|กดติดตาม[^\n]*", "", value).strip()

    caption = clean(item.caption) or item.summary or item.title
    beats = list(item.beats)
    if not beats:
        raise ValueError("Empty video script")
    last = beats[-1]
    closing = clean(last.spoken_script) or item.summary or item.title
    prompts = {"น้ำมัน|เดินทาง":"ถ้าต้องลดค่าเดินทาง คุณจะปรับอะไรเป็นอย่างแรก?","ค่าไฟ|ไฟฟ้า":"ที่บ้านคุณลดค่าไฟได้จริงจากการปรับอะไรบ้าง?","ดอกเบี้ย|ผ่อน|กู้":"ถ้าต้องเลือกระหว่างค่างวดต่ำกับดอกเบี้ยรวมน้อย คุณจะเทียบอะไรบ้าง?","ทองคำ|ราคาทอง":"เวลาเทียบราคาทอง คุณดูค่าใช้จ่ายส่วนไหนเพิ่มอีกบ้าง?",".*":"คนกลุ่มไหนจะรู้สึกถึงผลกระทบนี้ก่อน เพราะอะไร?"}
    focus = next(q for pattern, q in prompts.items() if re.search(pattern, item.title))
    choices = [focus, "ถ้าต้องปรับแผนรายเดือน คุณจะเริ่มดูค่าใช้จ่ายส่วนไหน?", "ก่อนตัดสินใจ คุณอยากเห็นตัวเลขอะไรเพิ่มอีก?", ""]
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("Asia/Bangkok"))
    slots = [438, 739, 1064]  # 07:18, 12:19, 17:44 ICT
    slot = min(range(len(slots)), key=lambda n: abs(slots[n] - now.hour * 60 - now.minute))
    question = choices[(now.toordinal() + slot) % len(choices)]
    if any(mark in closing for mark in ("?", "？", "ไหม", "หรือเปล่า", "อย่างไรบ้าง", "ยังไงบ้าง")) or re.search(r"บทสวด|คาถา|อธิษฐาน", item.title + str(getattr(item, "category", ""))):
        question = ""
    # Ignore URLs and hashtags when detecting an existing discussion prompt.
    prose = re.sub(r"https?://\S+|#\S+", "", caption).strip()
    asked = re.search(r"[?？]|(?:ไหม|มั้ย|หรือเปล่า|อย่างไร|ยังไง|แบบไหน|วิธีไหน|เท่าไร|เท่าไหร่|ใครบ้าง|ตรงไหน)(?:กัน|บ้าง|ดี|นะ|ครับ|คะ|ค่ะ|จ๊ะ|จ้ะ)*\s*$", prose, re.MULTILINE)
    if question and not asked and key(question) not in key(caption):
        if len(closing) + len(question) < 180:
            closing += " " + question
        body, sep, tags = caption.partition("\n#")
        caption = body.rstrip() + "\n\n" + question + ("\n\n#" + tags if sep else "")
    fields = {"spoken_script": closing}
    for field in ("headline", "bullet", "tag"):
        if hasattr(last, field):
            fields[field] = clean(getattr(last, field))
    if hasattr(last, "highlight_lines") and last.highlight_lines:
        fields["highlight_lines"] = [text for line in last.highlight_lines if (text := clean(line))]
    beats[-1] = replace(last, **fields)
    return replace(item, caption=caption, beats=beats)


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
        for edge, fields in (("video_reels", "title,description"), ("posts", "message")):
            try:
                r = _req.get(
                    f"https://graph.facebook.com/v27.0/{fb_page_id}/{edge}",
                    params={"fields": fields, "limit": 20, "access_token": fb_token},
                    timeout=10,
                )
                if r.ok:
                    for row in r.json().get("data", []):
                        for k in fields.split(","):
                            field_val = row.get(k)
                            if field_val:
                                first_line = str(field_val).splitlines()[0].strip()
                                if first_line:
                                    titles.append(first_line)
            except Exception as exc:
                logger.debug("FB recent %s dedup check skipped: %s", edge, exc)

    if newsroom_url:
        try:
            hdrs = {"OAI-Sites-Authorization": f"Bearer {siwc_token}"} if siwc_token else {}
            resp = _req.get(f"{newsroom_url.rstrip('/')}/api/news", headers=hdrs, timeout=8)
            if resp.ok:
                rows = resp.json() if isinstance(resp.json(), list) else (resp.json().get("items") or [])
                for row in rows[:30]:
                    # Only treat ACTUALLY published Newsroom items as posted (never drafts/unposted queue items)
                    is_published = (
                        bool(str(row.get("postUrl") or "").strip())
                        or bool(str(row.get("publishedAt") or "").strip())
                        or str(row.get("status") or "").strip().lower() == "published"
                    )
                    if not is_published:
                        continue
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
            is_curated_slot = slot_kind in ("midday_tool", "evening_news", "night_qa")
            # Step A: Query Newsroom D1 queue when explicit item_id is given OR during news-digest slots (07:30 morning_news).
            # Curated slots (12:15 midday_tool, 19:30 evening_news SEO VS, 21:00 night_qa) stay strictly on-brand unless item_id is forced.
            if newsroom_url and auto_secret and (item_id or not is_curated_slot):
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

            # Step B: Strict 3-slot editorial separation (zero gold/finance spam!):
            # - 07:18 (morning_news): 3 Thai economy/finance stories (gold/rates allowed ONCE/day ONLY in morning)
            # - 12:19 (midday_tool): Practical Thai everyday money calculations & web tools (NO gold news!)
            # - 17:44 (evening_world): 3 WORLD/geopolitics/tech/energy stories impacting Thailand (STRICTLY NO gold-price repeat!)
            is_curated_slot = slot_kind in ("midday_tool", "evening_news", "night_qa")
            curated_priority = (
                get_curated_slot_episode(slot_kind, posted_titles=posted_titles)
                if is_curated_slot and not news_item_dict
                else None
            )
            if curated_priority:
                topic = curated_priority
                evening_digest_items = []
                logger.info("Selected curated slot [%s]: %s", slot_kind, topic.title[:60])
            else:
                evening_digest_items = []
                is_digest_slot = slot_kind in ("morning_news", "evening_world")
                if not news_item_dict or is_digest_slot:
                    logger.info("Ranking live news [%s]...", slot_kind)
                    try:
                        if slot_kind == "morning_news":
                            rss_items = fetch_economy_news()
                        elif slot_kind == "evening_world":
                            rss_items = fetch_world_impact_news()
                        else:
                            rss_items = [x for x in fetch_latest_news() if not is_gold_price_news(x)]
                        fresh_rss = [c for c in rss_items if not is_duplicate_topic(c.title, posted_titles)]
                        pool = fresh_rss or rss_items
                        # Prefer candidates that carry a real news photograph URL
                        pool = sorted(
                            pool,
                            key=lambda it: (1 if it.metadata.get("image_url") else 0, float(it.metadata.get("hot_score", 0.0))),
                            reverse=True,
                        )
                        if is_digest_slot and len(pool) >= 2:
                            picked: list = []
                            picked_titles: list[str] = []
                            if news_item_dict:
                                picked.append(news_item_dict)
                                picked_titles.append(str(news_item_dict.get("title", "")))
                            for cand in pool:
                                if is_duplicate_topic(cand.title, picked_titles):
                                    continue
                                if slot_kind == "evening_world" and is_gold_price_news(cand):
                                    continue
                                picked.append({
                                    "id": f"rss_{int(time.time())}_{len(picked)}",
                                    "title": cand.title,
                                    "summary": cand.summary,
                                    "impact": (
                                        "แนวโน้มเศรษฐกิจและผลกระทบต่อกระเป๋าตังค์คนไทย"
                                        if slot_kind == "morning_news"
                                        else "ข่าวรอบโลกและผลกระทบต่อเศรษฐกิจและชีวิตประจำวันคนไทย"
                                    ),
                                    "script": cand.summary,
                                    "category": cand.category,
                                    "image_url": str(cand.metadata.get("image_url", "")),
                                    "article_url": cand.link,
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
                                "impact": "ประเด็นร้อนที่คนไทยต้องรู้ทันและเตรียมรับมือ",
                                "script": top_rss.summary,
                                "category": top_rss.category,
                                "image_url": str(top_rss.metadata.get("image_url", "")),
                                "article_url": top_rss.link,
                                "sources": [{"name": top_rss.source_name, "url": top_rss.link}],
                            }
                            active_sources = news_item_dict["sources"]
                            news_source_name = top_rss.source_name
                            news_source_url = top_rss.link
                            logger.info(
                                "Selected hottest SEO news (score=%s, has_img=%s): %s",
                                top_rss.metadata.get("hot_score", "?"),
                                bool(top_rss.metadata.get("image_url")),
                                top_rss.title[:55],
                            )
                    except Exception as rss_err:
                        logger.warning("Failed fetching live RSS news: %s", rss_err)

            # Step C: Convert 3-story morning economy forecast / evening world digest, single live news, OR curated fallback
            if "topic" in locals() and topic is not None:
                pass
            elif is_digest_slot and len(evening_digest_items) >= 2:
                d_mode = "morning_economy" if slot_kind == "morning_news" else "world"
                logger.info("Building 3-story digest [%s] mode=%s (%d stories)...", slot_kind, d_mode, len(evening_digest_items))
                topic = build_evening_digest_explainer(evening_digest_items, api_key=gemini_key, digest_mode=d_mode)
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

        topic = _prepare_discussion(topic, posted_titles, publish)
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
            if any(k in t for k in ("กราดยิง", "ยิง", "ไฟไหม้", "ระเบิด", "อาชญากรรม", "จับกุม", "ตำรวจ", "กฎหมาย", "ปรับ", "ใบขับขี่", "จราจร")):
                return [
                    ("hook", "Emergency police siren night", "ข่าวด่วน & เหตุการณ์สำคัญ"),
                    ("mechanism", "Thailand police traffic", "ลำดับเหตุการณ์และสาเหตุ"),
                    ("warning", "Warning sign alert", "จุดต้องระวังและวิธีเอาตัวรอด"),
                    ("math", "Courthouse gavel law", "ข้อเท็จจริงและมาตรการล่าสุด"),
                ]
            if any(k in t for k in ("สงคราม", "โจมตี", "รอบโลก", "ต่างประเทศ", "สหรัฐ", "จีน", "ทรัมป์", "อิสราเอล", "รัสเซีย", "ยูเครน")):
                return [
                    ("hook", "World globe geopolitics", "รู้ทันข่าวรอบโลก"),
                    ("mechanism", "United Nations assembly", "เบื้องหลังสถานการณ์โลก"),
                    ("warning", "Oil tanker ship ocean", "ผลกระทบต่อเศรษฐกิจและไทย"),
                    ("math", "Financial chart graph", "ตัวเลขสำคัญที่ต้องจับตา"),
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
            digest_list = evening_digest_items if not topic_prompt else []
            single_item = news_item_dict if not topic_prompt else None

            if len(digest_list) >= 2:
                # 3-story digest: attach EACH story's REAL news photo directly to its beat (hook/mechanism/warning/math/checklist)
                story_slots = [
                    ("hook", digest_list[0]),
                    ("mechanism", digest_list[0]),
                    ("warning", digest_list[1]),
                    ("math", digest_list[2] if len(digest_list) >= 3 else digest_list[1]),
                    ("checklist", digest_list[0]),
                ]
                downloaded_by_id: dict[str, CuratedPhoto] = {}
                for idx, (beat_id_target, st_item) in enumerate(story_slots, start=1):
                    st_key = str(st_item.get("id") or st_item.get("title") or idx)
                    st_src = ((st_item.get("sources") or [{}])[0]).get("name", "")
                    st_link = str(st_item.get("article_url") or ((st_item.get("sources") or [{}])[0]).get("url", ""))
                    st_img = str(st_item.get("image_url") or "")
                    p: CuratedPhoto | None = downloaded_by_id.get(st_key)
                    if p is None:
                        p = download_article_photo(st_link, st_img, photos_dir, idx, source_name=st_src)
                        if p:
                            downloaded_by_id[st_key] = p
                    if p is None:
                        q = _pick_photo_query_for_text(f"{st_item.get('title', '')} {st_item.get('category', '')}")
                        p = search_wikimedia_photo(q, photos_dir, idx)
                    if p:
                        curated_explainer_photos.append(p)
                        credit_lbl = p.credit or (f"ภาพข่าว: {st_src}" if st_src else "ภาพข่าวจริง")
                        for b in topic.beats:
                            if b.beat_id == beat_id_target:
                                b.photo_path = p.local_path
                                b.photo_caption = credit_lbl
                                break
            else:
                # Single-story / custom topic: prioritize real news article photo on hook, verified Wikipedia images on other beats
                real_article_photo: CuratedPhoto | None = None
                if single_item:
                    s_src = ((single_item.get("sources") or [{}])[0]).get("name", "")
                    s_link = str(single_item.get("article_url") or ((single_item.get("sources") or [{}])[0]).get("url", ""))
                    s_img = str(single_item.get("image_url") or "")
                    real_article_photo = download_article_photo(s_link, s_img, photos_dir, 0, source_name=s_src)
                for idx, (beat_id_target, query, cap) in enumerate(
                    _topic_photo_queries(f"{topic.title} {topic.category} {topic.summary}"),
                    start=1,
                ):
                    p = (
                        real_article_photo
                        if (beat_id_target == "hook" and real_article_photo is not None)
                        else search_wikimedia_photo(query, photos_dir, idx)
                    )
                    if not p and real_article_photo is not None:
                        p = real_article_photo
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

        # Stage 4: Render Studio Documentary Explainer (auto 9:16 < 3 min, 16:9 >= 3 min)
        from engine.studio_renderer import COVER_HOLD_SEC, resolve_video_dimensions

        est_total_dur = total_voice_dur + COVER_HOLD_SEC
        target_w, target_h, target_aspect = resolve_video_dimensions(est_total_dur)
        logger.info(
            "Stage 4: Rendering %s (%dx%d) Studio Explainer (duration %.1fs)...",
            target_aspect, target_w, target_h, est_total_dur,
        )
        temp_video = work_dir / "whiteboard_reel.mp4"
        render_complete_whiteboard_explainer(
            topic,
            beat_audios,
            bgm_path,
            temp_video,
            work_dir,
            source_name=news_source_name,
        )
        render_meta = getattr(topic, "_render_meta", None) or {
            "width": target_w,
            "height": target_h,
            "aspect_ratio": target_aspect,
            "duration_sec": est_total_dur,
        }

        final_output = output_path or (Path.cwd() / "outputs" / "whiteboard-explainer.mp4")
        final_output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(temp_video, final_output)
        logger.info(
            "Studio Explainer saved: %s (%.1f MB, %s %dx%d, %.1fs)",
            final_output,
            final_output.stat().st_size / (1024 * 1024),
            render_meta["aspect_ratio"],
            render_meta["width"],
            render_meta["height"],
            render_meta["duration_sec"],
        )

        # Stage 5: Publish if requested
        post_url = "render_only"
        youtube_url = "render_only"
        tiktok_url = "render_only"
        if publish:
            logger.info("Stage 5: Publishing Explainer (%s) to Facebook, YouTube & TikTok...", render_meta["aspect_ratio"])
            story_metadata = {
                "width": render_meta["width"],
                "height": render_meta["height"],
                "aspect_ratio": render_meta["aspect_ratio"],
                "duration_sec": render_meta["duration_sec"],
            }
            if active_item_id:
                story_metadata["item_id"] = active_item_id

            # Preserve source notes and credits, remove standalone promotional lines.
            copy_lines = [line.strip() for line in (topic.caption or "").splitlines()
                          if line.strip() and not line.lstrip().startswith(("🔗", "💬", "🔔", "กดติดตาม"))]
            lead = "\n".join(dict.fromkeys(copy_lines)) or topic.title
            if topic.summary and topic.summary.strip() not in lead:
                lead += "\n\n" + topic.summary.strip()
            if news_source_name and news_source_name not in lead and news_source_name != "คิดให้คุ้ม (Original Explainer)":
                lead += "\n\nแหล่งข้อมูลประกอบ • " + news_source_name
            lead = ensure_five_seo_hashtags(lead, title=topic.title, summary=topic.summary, category=topic.category)
            explainer_story = ProcessedStory(
                title=topic.title,
                category=topic.category,
                summary=topic.summary,
                script=" ".join(b.spoken_script for b in topic.beats),
                caption=lead,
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


def _pick_photo_query_for_text(text: str) -> str:
    t = text.lower()
    if any(k in t for k in ("กราดยิง", "ยิง", "ไฟไหม้", "ระเบิด", "อาชญากรรม", "จับกุม", "ตำรวจ")):
        return "Emergency police siren night"
    if any(k in t for k in ("สงคราม", "โจมตี", "รอบโลก", "ต่างประเทศ", "สหรัฐ", "จีน", "ทรัมป์")):
        return "World globe geopolitics"
    if any(k in t for k in ("ฝุ่น", "pm2.5", "พายุ", "น้ำท่วม", "ฝน", "แผ่นดินไหว")):
        return "Weather radar storm"
    if any(k in t for k in ("ทอง", "gold")):
        return "Gold bullion bars"
    if any(k in t for k in ("น้ำมัน", "เบนซิน", "ดีเซล", "รถ", "ev")):
        return "Bangkok traffic road"
    if any(k in t for k in ("ไฟ", "พลังงาน", "โซลาร์")):
        return "Electrical substation"
    if any(k in t for k in ("ai", "ชิป", "หุ้น", "iphone", "มือถือ", "tiktok", "line", "facebook")):
        return "Smartphone technology digital"
    return "Bangkok skyline business district"


def run_photo_post_pipeline(
    topic_prompt: str | None = None,
    output_path: Path | None = None,
    publish: bool = False,
) -> dict[str, str]:
    """Render and optionally publish a daily 1080x1350 Facebook News Photo Post."""
    newsroom_url = os.environ.get("NEWSROOM_URL", "").strip()
    siwc_token = os.environ.get("SIWC_BYPASS_TOKEN", "").strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    posted_titles = _fetch_posted_titles_cross_platform(newsroom_url, siwc_token)

    with tempfile.TemporaryDirectory(prefix="khidhaikhum-photo-") as temp_dir_str:
        work_dir = Path(temp_dir_str)
        if topic_prompt:
            topic = generate_explainer_topic(topic_prompt, api_key=gemini_key)
            source_name = "คิดให้คุ้ม"
            curated = search_wikimedia_photo(
                _pick_photo_query_for_text(f"{topic.title} {topic.category} {topic.summary}"),
                work_dir,
                1,
            )
        else:
            slot_kind = get_scheduled_slot_kind()
            is_afternoon_photo = slot_kind == "afternoon_alert"
            # Always prioritize REAL LIVE news for Photo Posts (never stuck repeating the same 2 static templates!)
            rss_items = fetch_general_hot_news() if is_afternoon_photo else fetch_economy_news()
            fresh = [c for c in rss_items if not is_duplicate_topic(c.title, posted_titles)]
            pool = fresh or rss_items
            is_warn_photo = False
            if pool:
                # Try up to top 6 fresh stories (RSS-image items first) so Photo Posts almost ALWAYS carry a REAL news photo!
                ranked_candidates = sorted(
                    pool,
                    key=lambda it: (1 if it.metadata.get("image_url") else 0, float(it.metadata.get("hot_score", 0.0))),
                    reverse=True,
                )
                chosen = ranked_candidates[0]
                curated = None
                for cand in ranked_candidates[:6]:
                    got_photo = download_article_photo(
                        cand.link,
                        str(cand.metadata.get("image_url", "")),
                        work_dir,
                        1,
                        source_name=cand.source_name,
                    )
                    if got_photo is not None:
                        chosen = cand
                        curated = got_photo
                        break
                is_warn_photo = bool(chosen.metadata.get("is_warning"))
                cat_lbl = (
                    ("เตือนภัย & ข้อควรระวัง" if is_warn_photo else "ข่าวเด่นวันนี้")
                    if is_afternoon_photo
                    else "เศรษฐกิจ & คาดการณ์เช้า"
                )
                impact_lbl = (
                    ("ระวังและเตรียมรับมือ — แชร์ประสบการณ์หรือเตือนคนรอบข้างในคอมเมนต์!" if is_warn_photo else "ข่าวเด่นที่คนไทยพูดถึงมากที่สุดวันนี้")
                    if is_afternoon_photo
                    else "วิเคราะห์แนวโน้มเศรษฐกิจและผลกระทบต่อกระเป๋าตังค์คุณ"
                )
                news_dict = {
                    "id": f"photo_{int(time.time())}",
                    "title": chosen.title,
                    "summary": chosen.summary,
                    "impact": impact_lbl,
                    "script": chosen.summary,
                    "category": cat_lbl,
                    "sources": [{"name": chosen.source_name, "url": chosen.link}],
                }
                topic = convert_news_to_explainer_topic(news_dict, api_key=gemini_key)
                if not topic.category or topic.category == "การเงินและเศรษฐกิจ":
                    topic.category = cat_lbl
                source_name = chosen.source_name
                if curated is None:
                    curated = search_wikimedia_photo(
                        _pick_photo_query_for_text(f"{topic.title} {topic.category} {topic.summary}"),
                        work_dir,
                        1,
                    )
            else:
                curated_photo_topic = get_curated_slot_episode(slot_kind, posted_titles=posted_titles)
                topic = curated_photo_topic or generate_explainer_topic("ข่าวเศรษฐกิจไทยวันนี้", api_key=gemini_key)
                source_name = "คิดให้คุ้ม"
                curated = search_wikimedia_photo(
                    _pick_photo_query_for_text(f"{topic.title} {topic.category} {topic.summary}"),
                    work_dir,
                    1,
                )
        bullets = [c for b in topic.beats[1:4] for c in (b.callouts or [b.subtitle]) if c][:3]
        if not bullets:
            bullets = [topic.summary[:95]]

        final_output = output_path or (Path.cwd() / "outputs" / "news-photo-post.png")
        render_news_photo_card(
            title=topic.title,
            category=topic.category or "รู้ทันข่าวร้อน",
            summary=topic.summary,
            bullets=bullets,
            source_name=source_name,
            photo_path=curated.local_path if curated else None,
            output_path=final_output,
        )

        bullet_lines = "\n".join(f"• {b}" for b in bullets)
        from engine.explainer_script_generator import _infer_seo_hashtags

        tags_str = " ".join(_infer_seo_hashtags(topic.title, topic.summary)[:3])
        warning = not topic_prompt and is_afternoon_photo and is_warn_photo
        section = "จุดที่ควรระวัง" if warning else "ประเด็นที่กระทบคนอ่าน"
        caption_parts = [topic.title.strip(), topic.summary.strip()]
        if bullet_lines:
            caption_parts.append(f"{section}\n{bullet_lines}")
        if source_name:
            caption_parts.append(f"ที่มา • {source_name}")
        caption_parts.append(tags_str)
        if curated:
            caption_parts.append(f"เครดิตภาพ: {curated.credit} ({curated.license_name})")
        caption = "\n\n".join(p for p in caption_parts if p).strip()

        post_url = "render_only"
        if publish:
            page_id = os.environ.get("FB_PAGE_ID", "").strip()
            page_token = os.environ.get("FB_PAGE_TOKEN", "").strip()
            if not page_id or not page_token:
                raise RuntimeError("FB_PAGE_ID and FB_PAGE_TOKEN are required for photo-post publish.")
            post_url = publish_photo_post_meta(final_output, caption, page_id, page_token)
            try:
                photo_story = ProcessedStory(
                    title=topic.title,
                    category=topic.category or "รู้ทันข่าวร้อน",
                    summary=topic.summary,
                    script=topic.summary,
                    caption=caption,
                    scenes=[],
                    source_name=source_name,
                    source_url="https://facebook.com/1183632304836932",
                )
                notify_published_caption(
                    photo_story,
                    post_url,
                    "Facebook Photo Post",
                    "Facebook Only",
                )
            except Exception as exc:
                logger.warning("Photo post Telegram notification skipped: %s", exc)

        return {
            "title": topic.title,
            "video_path": str(final_output),
            "video_size": str(final_output.stat().st_size),
            "publish_url": post_url,
        }
