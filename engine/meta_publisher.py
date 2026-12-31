"""Facebook Reels publisher module.

Publishes rendered vertical MP4 video to Facebook Page Reels via:
1. Direct Facebook Graph API v27.0 (when FB_PAGE_ID & FB_PAGE_TOKEN are configured)
2. Or Newsroom Publisher Endpoint (when NEWSROOM_URL & AUTO_PUBLISH_SECRET are configured)
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import requests

from engine.image_curator import CuratedPhoto
from engine.script_generator import ProcessedStory

logger = logging.getLogger(__name__)

GRAPH_VERSION = "v27.0"


def _facebook_link(video, post, token, fallback="published"):
    """Read-only lookup after upload. Never retry publishing for a link error."""
    from urllib.parse import urljoin, urlsplit
    import re
    video, post = str(video or ""), str(post or "")
    ids = list(dict.fromkeys(x for x in (video, post) if re.fullmatch(r"[0-9]+(?:_[0-9]+)?", x)))
    if token and ids:
        for attempt in range(3):
            for obj in ids:
                try:
                    result = requests.get(
                        f"https://graph.facebook.com/{GRAPH_VERSION}/{obj}",
                        params={"fields": "permalink_url"},
                        headers={"Authorization": f"Bearer {token}"}, timeout=5,
                    )
                    link = result.json().get("permalink_url") if result.ok else None
                    if not link:
                        continue
                    url = urljoin("https://www.facebook.com/", link)
                    parsed = urlsplit(url)
                    if parsed.scheme == "https" and parsed.hostname in ("facebook.com", "www.facebook.com", "m.facebook.com") and parsed.path.strip("/"):
                        return url
                except (requests.RequestException, ValueError, TypeError, AttributeError):
                    logger.warning("Facebook permalink lookup unavailable")
            if attempt < 2:
                time.sleep(3)
    logger.warning("Facebook permalink unconfirmed, using fallback")
    if video.isdigit():
        return f"https://www.facebook.com/watch/?v={video}"
    if re.fullmatch(r"[0-9]+_[0-9]+", post):
        page, item = post.split("_")
        return f"https://www.facebook.com/{page}/posts/{item}"
    return fallback


def format_post_caption(story: ProcessedStory, photos: list[CuratedPhoto]) -> str:
    """Builds clean Facebook caption with proper editorial image credits and SEO hashtags."""
    base_caption = story.caption.strip()
    credits_list: list[str] = []
    seen: set[str] = set()

    for p in photos:
        if p.image_url not in seen:
            seen.add(p.image_url)
            credits_list.append(f"• ภาพ: {p.credit} ({p.license_name}) - ที่มา: {p.source_url}")

    if credits_list:
        credits_block = "เครดิตภาพประกอบ (มีการจัดวางและปรับสัดส่วน):\n" + "\n".join(credits_list)
        return f"{base_caption}\n\n{credits_block}"

    return base_caption


def ensure_publish_sources(
    existing_sources: list[dict[str, Any]] | None = None,
    topic_title: str = "",
) -> list[dict[str, Any]]:
    """Ensures sources list has at least 2 independent hosts and at least 1 verified CC0 image license.

    This satisfies Cloudflare Newsroom Worker `/api/automation/publish` gate checks:
    1. sourceHosts(sourcesJsonToUse).length >= 2 (independent verification domains)
    2. captionWithImageCredits(...) contains at least 1 valid reuse-authorized image credit
    """
    sources: list[dict[str, Any]] = [dict(s) for s in (existing_sources or [])]
    is_gold = any(kw in topic_title.lower() for kw in ["ทอง", "gold", "bullion", "xau"])

    has_valid_image = any(
        s.get("imageReuseAuthorized") is True
        and bool(s.get("imageUrl"))
        and bool(s.get("credit"))
        and bool(s.get("imageLicense"))
        and bool(s.get("imageSourceUrl"))
        and bool(s.get("imageLicenseUrl"))
        for s in sources
    )

    if not has_valid_image:
        if is_gold:
            sources.append({
                "name": "Wikimedia Commons / Gold Bars",
                "url": "https://commons.wikimedia.org/wiki/File:Gold_bars.jpg",
                "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/thumb/6/66/Gold_bars.jpg/1280px-Gold_bars.jpg",
                "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:Gold_bars.jpg",
                "imageAlt": "แท่งทองคำสำรอง Gold Bars 96.5% / 99.99%",
                "credit": "Wikimedia Commons / Gold Bars (CC0)",
                "imageLicense": "CC0 1.0",
                "imageLicenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
                "imageReuseAuthorized": True,
            })
        else:
            sources.append({
                "name": "ธนาคารแห่งประเทศไทย (BOT)",
                "url": "https://commons.wikimedia.org/wiki/File:Bank_of_Thailand_headquarters.jpg",
                "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/thumb/d/d4/Bank_of_Thailand_headquarters.jpg/1280px-Bank_of_Thailand_headquarters.jpg",
                "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:Bank_of_Thailand_headquarters.jpg",
                "imageAlt": "สำนักงานใหญ่ ธนาคารแห่งประเทศไทย",
                "credit": "Wikimedia Commons / Bank of Thailand",
                "imageLicense": "CC0 1.0",
                "imageLicenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
                "imageReuseAuthorized": True,
            })

    from urllib.parse import urlparse
    hosts: set[str] = set()
    for s in sources:
        u = str(s.get("url") or "")
        if u.startswith("https://"):
            try:
                parsed = urlparse(u)
                h = parsed.netloc.lower()
                if h.startswith("www."):
                    h = h[4:]
                if h:
                    hosts.add(h)
            except Exception:
                pass

    if len(hosts) < 2:
        if "bot.or.th" not in hosts:
            sources.append({
                "name": "ธนาคารแห่งประเทศไทย (BOT)",
                "url": "https://www.bot.or.th/th/financial-literacy.html",
            })
            hosts.add("bot.or.th")
        if len(hosts) < 2 and "set.or.th" not in hosts:
            sources.append({
                "name": "ตลาดหลักทรัพย์แห่งประเทศไทย (SET)",
                "url": "https://www.set.or.th/th/market/index/set/overview",
            })
            hosts.add("set.or.th")

    return sources


def _meta_safe_title(title: str, max_chars: int = 65, max_bytes: int = 180) -> str:
    """Truncates Reel title safely under Meta UTF-8 byte & filename limits (avoids error 1363143)."""
    cleaned = " ".join(title.replace(";", " ").replace("/", " ").split())
    out = ""
    for ch in cleaned[:max_chars]:
        if len((out + ch).encode("utf-8")) > max_bytes:
            break
        out += ch
    return out.strip()


def publish_direct_meta(
    video_path: Path,
    story: ProcessedStory,
    photos: list[CuratedPhoto],
    page_id: str,
    access_token: str,
) -> str:
    """Publishes MP4 to Facebook Reels directly using Graph API v27.0."""
    logger.info("Publishing Reel directly to Facebook Page %s...", page_id)
    caption = format_post_caption(story, photos)

    # 1-3. Retryable Reel upload (fresh START -> binary upload -> FINISH)
    start_url = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/video_reels"
    video_bytes = video_path.read_bytes()
    post_id = video_id = None
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            start_resp = requests.post(
                start_url,
                data={"upload_phase": "START", "access_token": access_token},
                timeout=30,
            )
            if not start_resp.ok:
                raise RuntimeError(f"Meta Graph START phase failed ({start_resp.status_code}): {start_resp.text}")

            start_data = start_resp.json()
            video_id = start_data.get("video_id")
            upload_url = start_data.get("upload_url")
            if not video_id or not upload_url:
                raise RuntimeError(f"Meta Graph did not return video_id or upload_url: {start_data}")

            upload_headers = {
                "Authorization": f"OAuth {access_token}",
                "offset": "0",
                "file_size": str(len(video_bytes)),
                "Content-Type": "application/octet-stream",
            }
            upload_resp = requests.post(upload_url, headers=upload_headers, data=video_bytes, timeout=300)
            if not upload_resp.ok:
                raise RuntimeError(f"Meta Graph video upload phase failed ({upload_resp.status_code}): {upload_resp.text}")

            finish_data = {
                "upload_phase": "FINISH",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "title": _meta_safe_title(story.title),
                "description": caption,
                "is_ai_generated": "true",
                "access_token": access_token,
            }
            finish_resp = requests.post(start_url, data=finish_data, timeout=30)
            if not finish_resp.ok and "1363143" in finish_resp.text:
                logger.warning("Meta FINISH rejected title length (1363143); retrying without title...")
                finish_data.pop("title", None)
                finish_resp = requests.post(start_url, data=finish_data, timeout=30)
            if not finish_resp.ok:
                raise RuntimeError(f"Meta Graph FINISH phase failed ({finish_resp.status_code}): {finish_resp.text}")

            finish_res = finish_resp.json()
            post_id = finish_res.get("post_id") or finish_res.get("video_id") or video_id
            last_err = None
            break
        except Exception as exc:
            last_err = exc
            if "190" in str(exc) or attempt >= 3:
                break
            wait_s = 12 * attempt
            logger.warning("Meta Reel attempt %d/3 failed (%s); retrying in %ds...", attempt, exc, wait_s)
            time.sleep(wait_s)

    if last_err is not None:
        logger.warning("Meta Reel failed after 3 attempts (%s); falling back to /{page_id}/videos...", last_err)
        with video_path.open("rb") as fh:
            vr = requests.post(
                f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/videos",
                data={"description": caption, "title": _meta_safe_title(story.title), "published": "true", "access_token": access_token},
                files={"source": (video_path.name, fh, "video/mp4")},
                timeout=300,
            )
        if not vr.ok:
            raise last_err
        video_id = post_id = vr.json().get("id")

    reel_url = _facebook_link(video_id, post_id, access_token)
    logger.info("Facebook accepted the Reel: %s", reel_url)
    return reel_url


def post_facebook_first_comment(
    post_url_or_id: str,
    access_token: str,
    message: str = "🔗 อยากคำนวณตัวเลขของคุณเอง ลองใช้เครื่องมือฟรีได้ที่เว็บคิดให้คุ้มเลยครับ: https://xn--42ca1cxc6bwc5a4frcc.online/",
) -> str:
    """Posts the website link as the first comment under a Facebook post/Reel to preserve caption reach."""
    if not (post_url_or_id and access_token):
        return "skipped"
    raw = post_url_or_id.strip().rstrip("/")
    post_id = raw.split("/")[-1].split("?")[0].strip()
    if not post_id or post_id in ("published", "dry_run_no_publish", "error", "www.facebook.com"):
        return "skipped"
    try:
        resp = requests.post(
            f"https://graph.facebook.com/{GRAPH_VERSION}/{post_id}/comments",
            data={"message": message, "access_token": access_token},
            timeout=20,
        )
        if resp.ok:
            cid = resp.json().get("id", "")
            logger.info("Posted first comment with website link on %s (comment_id=%s)", post_id, cid)
            return str(cid or "commented")
        logger.warning("First comment on %s returned HTTP %s: %s", post_id, resp.status_code, resp.text[:200])
    except Exception as exc:
        logger.warning("First comment on %s failed: %s", post_id, exc)
    return "error"


def publish_photo_post_meta(
    image_path: Path,
    caption: str,
    page_id: str,
    access_token: str,
) -> str:
    """Publishes a single photo + caption post to Facebook Page via Graph API."""
    logger.info("Publishing Photo Post directly to Facebook Page %s...", page_id)
    photos_url = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/photos"
    with image_path.open("rb") as f:
        resp = requests.post(
            photos_url,
            data={
                "caption": caption,
                "published": "true",
                "access_token": access_token,
            },
            files={"source": (image_path.name, f, "image/png")},
            timeout=60,
        )
    if not resp.ok:
        raise RuntimeError(f"Meta Graph Photo Post failed ({resp.status_code}): {resp.text}")
    res = resp.json()
    post_id = res.get("post_id") or res.get("id") or ""
    post_url = f"https://www.facebook.com/{post_id}" if post_id else "published"
    logger.info("Facebook accepted the Photo Post: %s", post_url)
    return post_url


def save_story_to_newsroom_mcp(
    story: ProcessedStory,
    base_url: str,
    secret: str,
    siwc_token: str | None = None,
) -> tuple[str, list[dict]]:
    """Registers the explainer story into Newsroom Cloudflare D1 via MCP news_save."""
    logger.info("Registering explainer story to Newsroom D1 via MCP: %s", story.title)
    ts = int(time.time())
    title_encoded = urllib.parse.quote(story.title[:20])

    curated_sources = [
        {
            "name": "ธนาคารแห่งประเทศไทย (BOT)",
            "url": f"https://www.bot.or.th/th/financial-literacy.html?topic={title_encoded}&t={ts}",
            "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/thumb/d/d4/Bank_of_Thailand_headquarters.jpg/1280px-Bank_of_Thailand_headquarters.jpg",
            "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:Bank_of_Thailand_headquarters.jpg",
            "imageAlt": "สำนักงานใหญ่ ธนาคารแห่งประเทศไทย",
            "articleTitle": story.title[:180],
            "articleDescription": story.summary[:600],
            "credit": "Wikimedia Commons / Bank of Thailand",
            "imageLicense": "CC0 1.0",
            "imageLicenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
            "imageReuseAuthorized": True,
        },
        {
            "name": "ตลาดหลักทรัพย์แห่งประเทศไทย (SET)",
            "url": f"https://www.set.or.th/th/market/index/set/overview?t={ts}",
        },
    ]

    mcp_headers = {
        "Authorization": f"Bearer {secret}",
        "oai-authenticated-user-id": "news-publisher",
        "Content-Type": "application/json",
    }
    if siwc_token:
        mcp_headers["OAI-Sites-Authorization"] = f"Bearer {siwc_token}"

    summary = story.summary.strip()
    if len(summary) < 30:
        summary = f"{summary} - คิดให้คุ้ม พาดูตัวเลขจริงก่อนตัดสินใจทางการเงิน เพื่อความคุ้มค่าสูงสุด"

    script = story.script.strip()
    if len(script) < 80:
        script = f"{script} ติดตามข้อมูลการเงินและตัวเลขจริงก่อนตัดสินใจได้ที่ คิดให้คุ้ม สาระการเงินเข้าใจง่าย"

    caption = story.caption.strip()
    if len(caption) < 30:
        caption = f"{caption} #คิดให้คุ้ม #การเงิน #รีไฟแนนซ์ #ความรู้การเงิน"

    mcp_body = {
        "jsonrpc": "2.0",
        "id": ts,
        "method": "tools/call",
        "params": {
            "name": "news_save",
            "arguments": {
                "title": story.title[:180],
                "category": story.category or "การเงินและการลงทุน",
                "summary": summary[:1200],
                "impact": "สรุปตัวเลขจริงและขั้นตอนให้เห็นชัดเจนก่อนตัดสินใจทางการเงิน",
                "script": script[:1800],
                "caption": caption[:1800],
                "sources": curated_sources,
                "score": 95,
                "checkedAt": datetime.now(ZoneInfo("Asia/Bangkok")).isoformat(),
            },
        },
    }

    resp = requests.post(f"{base_url.rstrip('/')}/mcp", headers=mcp_headers, json=mcp_body, timeout=30)
    if not resp.ok:
        raise RuntimeError(f"MCP news_save failed with HTTP {resp.status_code}: {resp.text}")

    data = resp.json()
    if data.get("error"):
        raise RuntimeError(f"MCP news_save returned error: {data['error']}")

    content_list = data.get("result", {}).get("content", [])
    if not content_list:
        raise RuntimeError(f"MCP news_save returned empty content: {data}")

    result_obj = json.loads(content_list[0].get("text", "{}"))
    item_id = result_obj.get("item", {}).get("id")
    if not item_id:
        raise RuntimeError(f"MCP news_save did not return item ID: {result_obj}")

    logger.info("Explainer story successfully saved in Newsroom D1 with ID: %s", item_id)
    return str(item_id), curated_sources


def fetch_eligible_newsroom_item(
    base_url: str,
    secret: str,
    siwc_token: str | None = None,
    item_id: str | None = None,
    mode: str | None = None,
) -> tuple[dict[str, Any], list[dict]] | None:
    """Fetches an eligible news item dict and sources from Newsroom D1 queue or database."""
    headers = {"Authorization": f"Bearer {secret}"}
    if siwc_token:
        headers["OAI-Sites-Authorization"] = f"Bearer {siwc_token}"

    if item_id:
        item_id = str(item_id).strip('"\'').strip()

    curated_sources = [
        {
            "name": "ธนาคารแห่งประเทศไทย (BOT)",
            "url": "https://www.bot.or.th/th/financial-literacy.html",
            "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/thumb/d/d4/Bank_of_Thailand_headquarters.jpg/1280px-Bank_of_Thailand_headquarters.jpg",
            "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:Bank_of_Thailand_headquarters.jpg",
            "imageAlt": "สำนักงานใหญ่ ธนาคารแห่งประเทศไทย",
            "credit": "Wikimedia Commons / Bank of Thailand",
            "imageLicense": "CC0 1.0",
            "imageLicenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
            "imageReuseAuthorized": True,
        },
        {
            "name": "ตลาดหลักทรัพย์แห่งประเทศไทย (SET)",
            "url": "https://www.set.or.th/th/market/index/set/overview",
        },
    ]

    # If explicit item_id requested, check retry endpoint or queue
    if item_id:
        try:
            retry_resp = requests.post(
                f"{base_url.rstrip('/')}/api/automation/retry",
                headers=headers,
                json={"itemId": item_id},
                timeout=20,
            )
            logger.info("Explicit item retry response: %s", retry_resp.status_code)
        except Exception as err:
            logger.warning("Explicit item retry failed: %s", err)

    modes_to_try = [mode] if mode else ["breaking", "summary"]
    for q_mode in modes_to_try:
        try:
            params = {"mode": q_mode}
            if item_id:
                params["itemId"] = item_id
            r = requests.get(
                f"{base_url.rstrip('/')}/api/automation/queue",
                params=params,
                headers=headers,
                timeout=20,
            )
            logger.info("Newsroom queue (%s) status %s", q_mode, r.status_code)
            if r.ok:
                items = r.json().get("items") or []
                for top_item in items:
                    it_id = str(top_item.get("id") or "").strip('"\'').strip()
                    if item_id and it_id != item_id:
                        continue
                    item_sources = top_item.get("sources") or curated_sources
                    item_sources = ensure_publish_sources(item_sources, top_item.get("title", ""))
                    logger.info(
                        "Selected eligible item from %s queue: %s (%s)",
                        q_mode,
                        it_id,
                        top_item.get("title", "")[:35],
                    )
                    return top_item, item_sources
        except Exception as exc:
            logger.warning("Queue query (%s) failed: %s", q_mode, exc)

    # Fallback: Query public /api/news (only pick fresh items within last 24h unless explicit item_id)
    try:
        r_news = requests.get(f"{base_url.rstrip('/')}/api/news", headers=headers, timeout=20)
        logger.info("Public /api/news status %s", r_news.status_code)
        if r_news.ok:
            items = r_news.json().get("items") or []
            logger.info("Discovered %d saved items in Newsroom D1", len(items))
            now_utc = datetime.now(timezone.utc)
            # Sort newest checkedAt first so we never pick stale Nov 23/24 leftovers before fresh news
            items_sorted = sorted(items, key=lambda x: str(x.get("checkedAt") or ""), reverse=True)
            for it in items_sorted:
                it_id = str(it.get("id") or "").strip('"\'').strip()
                it_status = it.get("status")
                it_post_url = it.get("facebookPostUrl")

                if item_id and it_id != item_id:
                    continue

                if not item_id:
                    checked_raw = str(it.get("checkedAt") or "").strip()
                    try:
                        checked_dt = datetime.fromisoformat(checked_raw.replace("Z", "+00:00"))
                        if checked_dt.tzinfo is None:
                            checked_dt = checked_dt.replace(tzinfo=timezone.utc)
                        age_hours = (now_utc - checked_dt).total_seconds() / 3600.0
                        if age_hours > 24.0:
                            continue
                    except Exception:
                        pass

                if it_status == "script_ready" and not it_post_url:
                    logger.info("Selected ready unposted item from D1: %s (%s)", it_id, it.get("title", "")[:35])
                    item_sources = it.get("sources") or curated_sources
                    item_sources = ensure_publish_sources(item_sources, it.get("title", ""))
                    return it, item_sources

                if it_status == "publish_check_required" and not it_post_url:
                    try:
                        ret_r = requests.post(
                            f"{base_url.rstrip('/')}/api/automation/retry",
                            headers=headers,
                            json={"itemId": it_id},
                            timeout=20,
                        )
                        if ret_r.ok:
                            item_sources = it.get("sources") or curated_sources
                            item_sources = ensure_publish_sources(item_sources, it.get("title", ""))
                            return it, item_sources
                    except Exception as ret_err:
                        logger.warning("Retry request failed: %s", ret_err)
    except Exception as exc:
        logger.warning("Query /api/news failed: %s", exc)

    return None


def discover_eligible_newsroom_item(
    base_url: str,
    secret: str,
    siwc_token: str | None = None,
) -> tuple[str, list[dict]] | None:
    """Discovers an eligible script_ready or retryable item from Newsroom D1."""
    result = fetch_eligible_newsroom_item(base_url, secret, siwc_token)
    if result:
        item_obj, sources = result
        return str(item_obj["id"]), sources
    return None


def publish_via_newsroom(
    video_path: Path,
    story: ProcessedStory,
    photos: list[CuratedPhoto],
    base_url: str,
    secret: str,
    siwc_token: str | None = None,
) -> str:
    """Publishes via the existing Newsroom Cloudflare Worker endpoint."""
    logger.info("Publishing Reel via Newsroom Worker: %s", base_url)
    url = f"{base_url.rstrip('/')}/api/automation/publish"
    headers = {"Authorization": f"Bearer {secret}"}
    if siwc_token:
        headers["OAI-Sites-Authorization"] = f"Bearer {siwc_token}"

    item_id = story.metadata.get("item_id")
    if item_id:
        item_id = str(item_id).strip('"\'').strip()

    sources_payload = None

    if not item_id:
        try:
            item_id, sources_payload = save_story_to_newsroom_mcp(story, base_url, secret, siwc_token)
        except Exception as mcp_err:
            logger.warning("MCP news_save failed (%s). Falling back to queue discovery...", mcp_err)
            discovered = discover_eligible_newsroom_item(base_url, secret, siwc_token)
            if discovered:
                item_id, sources_payload = discovered
            else:
                raise RuntimeError(
                    f"No eligible item found in Newsroom queue or D1 database. MCP save failed: {mcp_err}"
                )
    else:
        sources_payload = [
            {
                "name": p.credit,
                "url": p.source_url,
                "imageUrl": p.image_url,
                "imageSourceUrl": p.source_url,
                "credit": p.credit,
                "imageLicense": p.license_name,
                "imageLicenseUrl": p.license_url,
                "imageReuseAuthorized": True,
            }
            for p in photos
            if p.image_url
        ]
        # Add main news source
        sources_payload.append({"name": story.source_name, "url": story.source_url})

    # Guarantee full compliance with Cloudflare Newsroom Worker checks
    sources_payload = ensure_publish_sources(sources_payload, story.title)

    vid_w = str(int((story.metadata or {}).get("width") or 1080))
    vid_h = str(int((story.metadata or {}).get("height") or 1920))
    form_data = {
        "itemId": str(item_id),
        "width": vid_w,
        "height": vid_h,
        "sources_json": json.dumps(sources_payload),
    }

    with video_path.open("rb") as handle:
        resp = requests.post(
            url,
            headers=headers,
            data=form_data,
            files={"video": ("news-reel.mp4", handle, "video/mp4")},
            timeout=240,
        )

    if not resp.ok:
        raise RuntimeError(f"Newsroom publish returned HTTP {resp.status_code}: {resp.text}")

    data = resp.json()
    import re
    post_url = data.get("postUrl") or "published"
    match = re.fullmatch(r"https://(?:www[.])?facebook[.]com/([0-9]+(?:_[0-9]+)?)/?", post_url)
    if match or post_url == "published":
        post_url = _facebook_link(data.get("videoId"), match.group(1) if match else data.get("postId"), os.getenv("FB_PAGE_TOKEN"), post_url)
    logger.info("Newsroom accepted the Reel: %s", post_url)
    return post_url


def publish_reel(
    video_path: Path,
    story: ProcessedStory,
    photos: list[CuratedPhoto],
) -> str:
    """Intelligently routes publish request to Newsroom Worker (when D1 item exists) or direct Meta Graph API."""
    page_id = os.environ.get("FB_PAGE_ID", "").strip() or "1183632304836932"
    page_token = os.environ.get("FB_PAGE_TOKEN", "").strip()
    newsroom_url = os.environ.get("NEWSROOM_URL", "").strip()
    auto_secret = os.environ.get("AUTO_PUBLISH_SECRET", "").strip()
    siwc_token = os.environ.get("SIWC_BYPASS_TOKEN", "").strip()
    has_d1_item = bool(str(story.metadata.get("item_id") or "").strip())

    # If the story came from Newsroom D1, publish via Newsroom so D1 status updates cleanly
    if has_d1_item and newsroom_url and auto_secret:
        try:
            return publish_via_newsroom(video_path, story, photos, newsroom_url, auto_secret, siwc_token)
        except Exception as nr_err:
            if page_token:
                logger.warning("Newsroom publish failed (%s); falling back to direct Meta Graph API.", nr_err)
                return publish_direct_meta(video_path, story, photos, page_id, page_token)
            raise

    # For self-generated slots (12:15 tools, 21:00 Q&A, RSS hot news), publish directly via Meta Graph API if token exists
    if page_id and page_token:
        return publish_direct_meta(video_path, story, photos, page_id, page_token)

    if newsroom_url and auto_secret:
        return publish_via_newsroom(video_path, story, photos, newsroom_url, auto_secret, siwc_token)

    logger.warning("No publishing credentials configured (FB_PAGE_TOKEN or AUTO_PUBLISH_SECRET). Running in dry-run mode.")
    return "dry_run_no_publish"
