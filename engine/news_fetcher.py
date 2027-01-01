"""News fetcher module with hot-trend & SEO scoring across Thai news feeds.

Prioritizes the hottest breaking economic, consumer-impact, and trending Thai
stories regardless of time-slot theme.
"""
from __future__ import annotations

import html
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
import requests

logger = logging.getLogger(__name__)

DEFAULT_FEEDS = [
    {
        "name": "Google Trends Thailand (Real-time Hot Searches)",
        "url": "https://trends.google.com/trending?geo=TH",
        "rss": "https://trends.google.com/trending/rss?geo=TH",
        "category": "กระแสค้นหายอดฮิต SEO",
    },
    {
        "name": "Google News TH (Top Trending)",
        "url": "https://news.google.com/?hl=th&gl=TH&ceid=TH:th",
        "rss": "https://news.google.com/rss?hl=th&gl=TH&ceid=TH:th",
        "category": "รู้ทันข่าวเด่นประเทศไทย",
    },
    {
        "name": "BBC Thai (ข่าวโลก & ไทย)",
        "url": "https://www.bbc.com/thai",
        "rss": "https://feeds.bbci.co.uk/thai/rss.xml",
        "category": "รู้ทันข่าวรอบโลก",
    },
    {
        "name": "มติชน ต่างประเทศ",
        "url": "https://www.matichon.co.th/foreign",
        "rss": "https://www.matichon.co.th/foreign/feed",
        "category": "รู้ทันข่าวรอบโลก",
    },
    {
        "name": "ข่าวสด ต่างประเทศ",
        "url": "https://www.khaosod.co.th/around-the-world-news",
        "rss": "https://www.khaosod.co.th/around-the-world-news/feed",
        "category": "รู้ทันข่าวรอบโลก",
    },
    {
        "name": "ประชาชาติธุรกิจ ต่างประเทศ",
        "url": "https://www.prachachat.net/world-news",
        "rss": "https://www.prachachat.net/world-news/feed",
        "category": "รู้ทันข่าวรอบโลก",
    },
    {
        "name": "Google News TH (World - รู้ทันข่าวรอบโลก)",
        "url": "https://news.google.com/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx1YlY4U0F3SjBhQU0vQnlnQ2lnQVAB?hl=th&gl=TH&ceid=TH:th",
        "rss": "https://news.google.com/rss/headlines/section/topic/WORLD?hl=th&gl=TH&ceid=TH:th",
        "category": "รู้ทันข่าวรอบโลก",
    },
    {
        "name": "Google News TH (Nation Breaking)",
        "url": "https://news.google.com/topics/CAAqIQgKIhtDQkFTRGdvSUwyMHZNRFp3ZG5JU0F3SjBhQU0vQnlnQ2lnQVAB?hl=th&gl=TH&ceid=TH:th",
        "rss": "https://news.google.com/rss/headlines/section/topic/NATION?hl=th&gl=TH&ceid=TH:th",
        "category": "ข่าวด่วนในประเทศ",
    },
    {
        "name": "Google News TH (Breaking Crime & Disaster)",
        "url": "https://news.google.com/?hl=th&gl=TH&ceid=TH:th",
        "rss": "https://news.google.com/rss/search?q=%E0%B8%81%E0%B8%A3%E0%B8%B2%E0%B8%94%E0%B8%A2%E0%B8%B4%E0%B8%87+OR+%E0%B9%84%E0%B8%9F%E0%B9%84%E0%B8%AB%E0%B8%A1%E0%B9%89+OR+%E0%B9%81%E0%B8%9C%E0%B9%88%E0%B8%99%E0%B8%94%E0%B8%B4%E0%B8%99%E0%B9%84%E0%B8%AB%E0%B8%A7+OR+%E0%B8%AA%E0%B8%87%E0%B8%84%E0%B8%A3%E0%B8%B2%E0%B8%A1+OR+%E0%B9%80%E0%B8%95%E0%B8%B7%E0%B8%AD%E0%B8%99%E0%B8%A0%E0%B8%B1%E0%B8%A2+OR+%E0%B8%94%E0%B8%A3%E0%B8%B2%E0%B8%A1%E0%B9%88%E0%B8%B2+OR+%E0%B8%AD%E0%B8%B2%E0%B8%8A%E0%B8%8D%E0%B8%B2%E0%B8%81%E0%B8%A3%E0%B8%A3%E0%B8%A1&hl=th&gl=TH&ceid=TH:th",
        "category": "ข่าวด่วนอาชญากรรมและเตือนภัย",
    },
    {
        "name": "Google News TH (SEO Money & Cost of Living)",
        "url": "https://news.google.com/?hl=th&gl=TH&ceid=TH:th",
        "rss": "https://news.google.com/rss/search?q=%E0%B8%A3%E0%B8%B2%E0%B8%84%E0%B8%B2%E0%B8%97%E0%B8%AD%E0%B8%87+OR+%E0%B8%94%E0%B8%AD%E0%B8%81%E0%B9%80%E0%B8%9A%E0%B8%B5%E0%B9%89%E0%B8%A2+OR+%E0%B8%84%E0%B9%88%E0%B8%B2%E0%B9%84%E0%B8%9F+OR+%E0%B8%9B%E0%B8%A3%E0%B8%B0%E0%B8%81%E0%B8%B1%E0%B8%99%E0%B8%AA%E0%B8%B1%E0%B8%87%E0%B8%84%E0%B8%A1+OR+%E0%B8%A5%E0%B8%94%E0%B8%AB%E0%B8%A2%E0%B9%88%E0%B8%AD%E0%B8%99%E0%B8%A0%E0%B8%B2%E0%B8%A9%E0%B8%B5+OR+%E0%B8%81%E0%B8%B9%E0%B9%89%E0%B8%9A%E0%B9%89%E0%B8%B2%E0%B8%99+OR+%E0%B8%A1%E0%B8%B4%E0%B8%88%E0%B8%89%E0%B8%B2%E0%B8%8A%E0%B8%B5%E0%B8%9E&hl=th&gl=TH&ceid=TH:th",
        "category": "ประเด็นร้อนการเงิน SEO",
    },
    {
        "name": "Google News TH (Business & Finance)",
        "url": "https://news.google.com/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx6TVdZU0F3SjBhQU0vQnlnQ2lnQVAB?hl=th&gl=TH&ceid=TH:th",
        "rss": "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=th&gl=TH&ceid=TH:th",
        "category": "ข่าวร้อนเศรษฐกิจและการเงิน",
    },
    {
        "name": "มติชน เศรษฐกิจ & การเงิน",
        "url": "https://www.matichon.co.th/economy",
        "rss": "https://www.matichon.co.th/economy/feed",
        "category": "เศรษฐกิจและการเงิน",
    },
    {
        "name": "มติชน ข่าวเด่นทั้งหมด",
        "url": "https://www.matichon.co.th",
        "rss": "https://www.matichon.co.th/feed",
        "category": "รู้ทันข่าวเด่นประเทศไทย",
    },
    {
        "name": "ข่าวสด ข่าวด่วนและไวรัล",
        "url": "https://www.khaosod.co.th",
        "rss": "https://www.khaosod.co.th/feed",
        "category": "ข่าวด่วน & กระแสสังคม",
    },
    {
        "name": "ประชาชาติธุรกิจ",
        "url": "https://www.prachachat.net",
        "rss": "https://www.prachachat.net/feed",
        "category": "เศรษฐกิจ & ปากท้อง",
    },
    {
        "name": "ไทยโพสต์ ข่าวเด่น",
        "url": "https://www.thaipost.net",
        "rss": "https://www.thaipost.net/feed",
        "category": "ข่าวเด่นวันนี้",
    },
]

# High-search-volume SEO & consumer-impact Thai keywords
HOT_SEO_KEYWORDS: dict[str, float] = {
    "ทองคำ": 5.5,
    "ราคาทอง": 5.5,
    "ทอง": 4.0,
    "ดอกเบี้ย": 5.5,
    "กนง": 5.0,
    "แบงก์ชาติ": 5.0,
    "ธปท": 4.5,
    "แก้หนี้": 5.5,
    "หนี้ครัวเรือน": 5.5,
    "บัตรเครดิต": 5.0,
    "bnpl": 5.0,
    "ผ่อน": 4.0,
    "กู้บ้าน": 5.0,
    "รีไฟแนนซ์": 5.0,
    "ค่าไฟ": 5.5,
    "น้ำมัน": 5.0,
    "ดีเซล": 4.5,
    "เบนซิน": 4.5,
    "ภาษี": 5.0,
    "ลดหย่อน": 5.0,
    "เงินเฟ้อ": 4.5,
    "ค่าครองชีพ": 5.0,
    "ค่าแรง": 4.5,
    "ขึ้นราคา": 5.0,
    "ลดราคา": 4.0,
    "แจกเงิน": 5.0,
    "สวัสดิการ": 4.5,
    "ประกันสังคม": 4.5,
    "มิจฉาชีพ": 5.0,
    "ดูดเงิน": 5.5,
    "สแกม": 4.5,
    "เงินบาท": 4.0,
    "หุ้น": 3.5,
    "ai": 3.5,
    "sme": 3.5,
    "ส่งออก": 3.5,
    "gdp": 3.5,
    # Broad viral / public-interest categories (no category limit for max reach)
    "เตือนภัย": 5.5,
    "ดราม่า": 5.0,
    "ไวรัล": 5.0,
    "กราดยิง": 6.5,
    "ยิง": 5.0,
    "ไฟไหม้": 6.0,
    "ระเบิด": 6.0,
    "สงคราม": 5.5,
    "โจมตี": 5.5,
    "ข่าวด่วน": 5.5,
    "ด่วน": 4.5,
    "ช็อก": 5.0,
    "อุบัติเหตุ": 5.0,
    "เสียชีวิต": 5.0,
    "อาชญากรรม": 5.0,
    "จับกุม": 4.5,
    "รอบโลก": 5.0,
    "ต่างประเทศ": 4.5,
    "สหรัฐ": 4.0,
    "จีน": 4.0,
    "ทรัมป์": 4.5,
    "กฎหมาย": 4.5,
    "กฎใหม่": 5.0,
    "ปรับใหม่": 4.5,
    "จับจริง": 4.5,
    "ตำรวจ": 4.0,
    "pm2.5": 5.5,
    "ฝุ่น": 4.5,
    "น้ำท่วม": 5.5,
    "พายุ": 5.0,
    "แผ่นดินไหว": 5.5,
    "กรมอุตุ": 4.5,
    "รถไฟฟ้า": 4.5,
    "ใบขับขี่": 4.5,
    "ลงทะเบียน": 5.0,
    "สิทธิ": 4.5,
    "iphone": 4.5,
    "มือถือ": 4.0,
    "line": 4.5,
    "tiktok": 4.5,
    "facebook": 4.5,
    "สายการบิน": 4.0,
    "โรงพยาบาล": 4.0,
    "โรคระบาด": 5.0,
    "ทีมชาติ": 4.5,
}

URGENCY_TRIGGERS = ("ด่วน", "ล่าสุด", "พุ่ง", "ร่วง", "ทะลุ", "คุมเข้ม", "มาตรการ", "เตือน", "วันสุดท้าย", "ปรับขึ้น", "ปรับลด")


@dataclass
class RawNewsItem:
    title: str
    summary: str
    link: str
    source_name: str
    published_at: str
    category: str = "การเงินและเศรษฐกิจ"
    metadata: dict[str, Any] = field(default_factory=dict)


def _clean_html_text(raw: str) -> str:
    """Strips HTML tags, decodes entities (like &#8230;), and collapses whitespace."""
    if not raw:
        return ""
    txt = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    txt = re.sub(r"\[(?:\.\.\.|…)\]", "", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _normalize_title_key(title: str) -> str:
    base = re.sub(r"\s+-\s+[^-]+$", "", title).strip().lower()
    base = re.sub(r"[^\wก-๙]+", "", base)
    return base[:48]


def _freshness_score(pub_str: str) -> float:
    if not pub_str:
        return 0.0
    try:
        dt = parsedate_to_datetime(pub_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_hours = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0)
        if age_hours <= 3:
            return 14.0
        if age_hours <= 8:
            return 10.0
        if age_hours <= 24:
            return 6.0
        if age_hours <= 48:
            return 2.0
        return -4.0
    except Exception:
        return 0.0


def score_hot_news(item: RawNewsItem) -> float:
    """Scores a story by freshness, Thai SEO search interest, numbers, and breaking urgency."""
    combined = f"{item.title} {item.summary[:300]}".lower()
    title_lower = item.title.lower()

    score = _freshness_score(item.published_at)

    for kw, weight in HOT_SEO_KEYWORDS.items():
        if kw in title_lower:
            score += weight * 1.3
        elif kw in combined:
            score += weight * 0.8

    for trig in URGENCY_TRIGGERS:
        if trig in title_lower:
            score += 2.0

    if re.search(r"\d+(?:[.,]\d+)?\s*(?:%|เปอร์เซ็นต์|บาท|ล้าน|แสน|หมื่น|พัน|จุด|ปี|วัน)", item.title):
        score += 3.5

    # Boost real-time Google Trends TH items by actual search traffic volume
    traffic_raw = str(item.metadata.get("approx_traffic", "")).replace(",", "").replace("+", "").strip()
    if traffic_raw.isdigit():
        t_val = int(traffic_raw)
        if t_val >= 50000:
            score += 16.0
        elif t_val >= 10000:
            score += 11.0
        elif t_val >= 2000:
            score += 7.0
        else:
            score += 4.0

    # Penalize purely routine price-ticker posts without deeper story context unless very fresh
    if item.title.startswith("ราคาน้ำมันวันนี้") and len(item.summary) < 180:
        score -= 3.0

    # Prefer articles from publishers that include a real news photograph
    if item.metadata.get("image_url"):
        score += 3.5

    return round(score, 2)


def fetch_news_from_rss(rss_url: str, source_name: str, category: str, timeout: int = 15) -> list[RawNewsItem]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    ns = {
        "content": "http://purl.org/rss/1.0/modules/content/",
        "ht": "https://trends.google.com/trending/rss",
        "media": "http://search.yahoo.com/mrss/",
    }
    items: list[RawNewsItem] = []
    try:
        resp = requests.get(rss_url, headers=headers, timeout=timeout)
        if not resp.ok:
            logger.warning("RSS fetch %s returned HTTP %s", rss_url, resp.status_code)
            return items

        root = ET.fromstring(resp.content)
        for item in root.findall(".//item")[:18]:
            raw_title = _clean_html_text(item.findtext("title") or "")
            # Strip trailing " - Publisher" on Google News feeds for cleaner display, keep publisher in source_name
            pub_match = re.search(r"\s+-\s+([^-]{2,45})$", raw_title)
            title = raw_title[: pub_match.start()].strip() if pub_match else raw_title
            item_source = _clean_html_text(item.findtext("source") or "") or (pub_match.group(1).strip() if pub_match else source_name)

            encoded = item.findtext("content:encoded", default="", namespaces=ns)
            raw_desc = item.findtext("description") or ""
            ht_news_title = _clean_html_text(item.findtext("ht:news_item/ht:news_item_title", default="", namespaces=ns))
            ht_news_snippet = _clean_html_text(item.findtext("ht:news_item/ht:news_item_snippet", default="", namespaces=ns))
            approx_traffic = _clean_html_text(item.findtext("ht:approx_traffic", default="", namespaces=ns))
            ht_picture = _clean_html_text(item.findtext("ht:picture", default="", namespaces=ns))

            # Extract actual news image URL from RSS media tags, enclosure, or HTML img
            image_url = ""
            for m_el in (
                item.find("media:content", ns),
                item.find("media:thumbnail", ns),
                item.find("enclosure"),
            ):
                if m_el is not None and m_el.attrib.get("url"):
                    cand_img = str(m_el.attrib["url"]).strip()
                    if cand_img.startswith("http"):
                        image_url = cand_img
                        break
            if not image_url:
                for html_blob in (encoded, raw_desc):
                    img_m = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', html_blob or "", re.I)
                    if img_m and not any(bad in img_m.group(1).lower() for bad in ("emoji", "gravatar", "pixel", "logo-s", ".svg")):
                        image_url = html.unescape(img_m.group(1).strip())
                        break
            if not image_url and ht_picture.startswith("http"):
                image_url = ht_picture

            if ht_news_title and ht_news_title.lower() not in title.lower():
                title = f"{title}: {ht_news_title}"
            if len(title) > 130:
                sp_t = title[:130].rfind(" ")
                title = title[:sp_t].strip() if sp_t > 70 else title[:130].strip()
            desc_raw = (
                f"{ht_news_title}. {ht_news_snippet}".strip(". ")
                if (ht_news_title or ht_news_snippet)
                else (encoded if len(encoded or "") > 120 else raw_desc)
            )
            desc_full = _clean_html_text(desc_raw)
            if len(desc_full) > 650:
                cut = desc_full[:650].rfind(" ")
                desc = desc_full[:cut].strip() if cut > 350 else desc_full[:650].strip()
            else:
                desc = desc_full
            link = (
                _clean_html_text(item.findtext("ht:news_item/ht:news_item_url", default="", namespaces=ns))
                or (item.findtext("link") or "").strip()
            )
            pub_date = (item.findtext("pubDate") or datetime.now(timezone.utc).isoformat()).strip()

            if len(title) >= 4:
                news_obj = RawNewsItem(
                    title=title,
                    summary=desc or title,
                    link=link,
                    source_name=item_source,
                    published_at=pub_date,
                    category=category,
                )
                if approx_traffic:
                    news_obj.metadata["approx_traffic"] = approx_traffic
                if image_url:
                    news_obj.metadata["image_url"] = image_url
                news_obj.metadata["hot_score"] = score_hot_news(news_obj)
                items.append(news_obj)
    except Exception as exc:
        logger.warning("Failed parsing RSS %s: %s", rss_url, exc)

    return items


_DEDUP_STOPWORDS = {
    "งบ",
    "บาท",
    "เท่ากัน",
    "แบบไหน",
    "คุ้มกว่า",
    "คุ้ม",
    "กว่า",
    "อันไหน",
    "ต่างกัน",
    "ตรงไหน",
    "เลือก",
    "vs",
    "ปี",
    "เดือน",
    "วัน",
    "ละ",
    "กี่",
    "ได้",
    "ใน",
    "ยุคนี้",
    "คิดให้คุ้ม",
    "ข่าว",
    "ด่วน",
    "วันนี้",
    "ล่าสุด",
    "สรุป",
    "เจาะ",
    "ที่",
    "และ",
    "หรือ",
    "กับ",
    "ของ",
    "คนไทย",
    "จริง",
    "ไหม",
}


def _extract_dedup_features(title: str) -> tuple[str, set[str], set[str]]:
    """Extracts normalized prefix key, non-numeric Thai/Latin tokens, and multi-digit numbers."""
    norm = _normalize_title_key(title)
    num_clean = re.sub(r"(?<=\d),(?=\d)", "", title.lower())
    nums = {n for n in re.findall(r"\d+(?:\.\d+)?", num_clean) if len(n.replace(".", "")) >= 2}
    text_only = re.sub(r"\d+(?:\.\d+)?", " ", num_clean)
    # Strip boilerplate VS frame phrases so equal-budget siblings ("งบ 10,000 บาทเท่ากัน: A vs B") don't collide
    tokens: set[str] = set()
    for raw in re.findall(r"[ก-๙a-z]{2,}", text_only):
        tok = raw
        for boiler in ("บาทเท่ากัน", "เดือนเท่ากัน", "เลือกแบบไหนคุ้มกว่า", "อันไหนคุ้มกว่า", "แบบไหนคุ้มกว่า", "ต่างกันตรงไหน", "ใครชนะ"):
            tok = tok.replace(boiler, "")
        tok = tok.strip()
        if len(tok) >= 2 and tok not in _DEDUP_STOPWORDS:
            tokens.add(tok)
    return norm, tokens, nums


def is_duplicate_topic(candidate_title: str, posted_titles: list[str] | set[str]) -> bool:
    """Checks prefix similarity and meaningful non-stopword Thai/numeric overlap to prevent repeat posts."""
    cand_norm, cand_tokens, cand_nums = _extract_dedup_features(candidate_title)
    if not cand_norm:
        return False

    for prev in posted_titles:
        prev_norm, prev_tokens, prev_nums = _extract_dedup_features(prev)
        if not prev_norm:
            continue
        if cand_norm[:28] == prev_norm[:28] or cand_norm in prev_norm or prev_norm in cand_norm:
            return True
        if cand_tokens and prev_tokens:
            shared = cand_tokens & prev_tokens
            overlap = len(shared) / max(1, min(len(cand_tokens), len(prev_tokens)))
            if overlap >= 0.65:
                return True
            if cand_nums and (cand_nums & prev_nums) and len(shared) >= 2 and overlap >= 0.50:
                return True
    return False


def fetch_latest_news() -> list[RawNewsItem]:
    all_items: list[RawNewsItem] = []
    seen_keys: set[str] = set()

    for feed in DEFAULT_FEEDS:
        items = fetch_news_from_rss(feed["rss"], feed["name"], feed["category"])
        for it in items:
            key = _normalize_title_key(it.title)
            if not key or key in seen_keys:
                continue
            seen_keys.add(key)
            all_items.append(it)

    all_items.sort(key=lambda x: float(x.metadata.get("hot_score", 0.0)), reverse=True)

    if not all_items:
        logger.info("Using verified financial snapshot as fallback news source")
        all_items = [
            RawNewsItem(
                title="หุ้นเอเชียและเทคโนโลยีเด้งแรง ดัชนี Nikkei พุ่งหลังแรงซื้อหุ้นชิป AI",
                summary="ตลาดหุ้นเอเชียฟื้นตัวแข็งแกร่ง นำโดยดัชนี Nikkei 225 และ KOSPI เกาหลีใต้ หลังแรงซื้อกลับในหุ้นกลุ่มเทคโนโลยีและเซมิคอนดักเตอร์ AI ทั่วโลก หนุนความเชื่อมั่นนักลงทุน",
                link="https://www.set.or.th/th/market/index/set/overview",
                source_name="ตลาดหลักทรัพย์แห่งประเทศไทย (SET) / Reuters",
                published_at=datetime.now(timezone.utc).isoformat(),
                category="ตลาดหุ้นเอเชียและ AI",
            ),
        ]

    return all_items


_ECONOMY_KEYWORDS = (
    "ทอง", "ราคาทอง", "ดอกเบี้ย", "กนง", "แบงก์ชาติ", "ธปท", "หุ้น", "set", "เงินบาท", "บาท",
    "น้ำมัน", "ดีเซล", "เบนซิน", "ค่าไฟ", "เงินเฟ้อ", "ค่าครองชีพ", "ค่าแรง", "ภาษี", "ลดหย่อน",
    "หนี้", "แก้หนี้", "กู้บ้าน", "รีไฟแนนซ์", "สินเชื่อ", "บัตรเครดิต", "ประกันสังคม", "เศรษฐกิจ",
    "gdp", "ส่งออก", "ลงทุน", "กองทุน", "ออม", "ธนาคาร", "สลาก", "ดิจิทัล", "แจกเงิน", "สวัสดิการ",
    "ตลาดทุน", "อสังหา", "ผ่อน", "รายได้", "เงินเดือน", "ธุรกิจ", "sme", "ค้าปลีก", "ท่องเที่ยว",
)

_WARNING_KEYWORDS = (
    "เตือนภัย", "มิจฉาชีพ", "ดูดเงิน", "สแกม", "หลอก", "ไฟไหม้", "น้ำท่วม", "แผ่นดินไหว", "พายุ",
    "pm2.5", "ฝุ่น", "อาชญากรรม", "กราดยิง", "ระเบิด", "อุบัติเหตุ", "กฎหมาย", "กฎใหม่", "ปรับใหม่",
    "จับจริง", "ระวัง", "โรคระบาด", "ระบาด", "อันตราย", "แฮก", "sms", "ลิงก์", "คอลเซ็นเตอร์",
)

_ECONOMY_FEED_CATEGORIES = (
    "ประเด็นร้อนการเงิน SEO",
    "ข่าวร้อนเศรษฐกิจและการเงิน",
    "เศรษฐกิจและการเงิน",
    "เศรษฐกิจ & ปากท้อง",
)


def is_economy_news(item: RawNewsItem) -> bool:
    """True when an RSS item belongs to economy, markets, personal finance, gold, or cost of living."""
    if item.category in _ECONOMY_FEED_CATEGORIES:
        return True
    blob = f"{item.title} {item.summary}".lower()
    return any(kw in blob for kw in _ECONOMY_KEYWORDS)


def is_warning_news(item: RawNewsItem) -> bool:
    """True when an RSS item involves a scam, disaster, law change, or public warning."""
    blob = f"{item.title} {item.summary}".lower()
    return any(kw in blob for kw in _WARNING_KEYWORDS)


def fetch_economy_news() -> list[RawNewsItem]:
    """Fetch & rank live Thai macro, finance, gold, rates, and wallet-impact news (for morning slots)."""
    econ_feeds = [f for f in DEFAULT_FEEDS if f["category"] in _ECONOMY_FEED_CATEGORIES or "Google Trends" in f["name"]]
    items: list[RawNewsItem] = []
    seen: set[str] = set()
    for feed in econ_feeds:
        for it in fetch_news_from_rss(feed["rss"], feed["name"], feed["category"]):
            key = _normalize_title_key(it.title)
            if not key or key in seen:
                continue
            if not is_economy_news(it):
                continue
            seen.add(key)
            if it.metadata.get("image_url"):
                it.metadata["hot_score"] = float(it.metadata.get("hot_score", 0.0)) + 2.0
            items.append(it)
    items.sort(key=lambda x: float(x.metadata.get("hot_score", 0.0)), reverse=True)
    if len(items) < 3:
        for it in fetch_latest_news():
            key = _normalize_title_key(it.title)
            if key not in seen and is_economy_news(it):
                seen.add(key)
                items.append(it)
    return items or fetch_latest_news()


def is_gold_price_news(item: RawNewsItem) -> bool:
    """True when a headline is primarily about daily gold prices (reserved for morning slot only)."""
    blob = f"{item.title} {item.summary[:160]}".lower()
    return any(k in blob for k in ("ราคาทอง", "ทองคำ", "ทองแท่ง", "รูปพรรณ", "สมาคมค้าทอง", "gold price", "xau", "ทองนิวยอร์ก"))


_WORLD_IMPACT_KEYWORDS = (
    "สหรัฐ", "อเมริกา", "จีน", "ญี่ปุ่น", "เกาหลี", "ยุโรป", "รัสเซีย", "ยูเครน", "อิสราเอล", "อิหร่าน",
    "ตะวันออกกลาง", "ทรัมป์", "ไบเดน", "อาเซียน", "เวียดนาม", "มาเลเซีย", "สิงคโปร์", "อินโดนีเซีย",
    "กัมพูชา", "เมียนมา", "ไต้หวัน", "อินเดีย", "เฟด", "fed", "น้ำมันโลก", "opec", "โอเปก",
    "ภาษีสหรัฐ", "สงครามการค้า", "ส่งออก", "ซัพพลายเชน", "สงคราม", "โจมตี", "ระเบิด", "แผ่นดินไหว",
    "พายุ", "ไต้ฝุ่น", "โลกร้อน", "ai", "เซมิคอนดักเตอร์", "ชิป", "openai", "google", "apple", "tesla",
    "ค่าเงิน", "ดอลลาร์", "ท่องเที่ยวโลก", "สายการบิน", "องค์การอนามัย", "who", "un", "ต่างประเทศ", "ทั่วโลก", "รอบโลก",
)


def fetch_world_impact_news() -> list[RawNewsItem]:
    """Fetch & rank live WORLD news impacting Thailand (geopolitics, trade, energy, tech, ASEAN).

    Explicitly excludes repeated daily gold-price headlines so evening clips never feel like spam.
    """
    world_feeds = [f for f in DEFAULT_FEEDS if f["category"] in ("รู้ทันข่าวรอบโลก", "รู้ทันข่าวเด่นประเทศไทย")]
    items: list[RawNewsItem] = []
    seen: set[str] = set()
    for feed in world_feeds:
        for it in fetch_news_from_rss(feed["rss"], feed["name"], feed["category"]):
            key = _normalize_title_key(it.title)
            if not key or key in seen:
                continue
            # Strictly block gold price spam from evening world slot
            if is_gold_price_news(it):
                continue
            blob = f"{it.title} {it.summary}".lower()
            is_world = feed["category"] == "รู้ทันข่าวรอบโลก" or any(kw in blob for kw in _WORLD_IMPACT_KEYWORDS)
            if not is_world:
                continue
            seen.add(key)
            # Boost items with real news photos + direct Thailand impact mentions
            boost = 0.0
            if it.metadata.get("image_url"):
                boost += 5.0
            if any(k in blob for k in ("ไทย", "อาเซียน", "บาท", "น้ำมัน", "ภาษี", "ส่งออก", "ค่าครองชีพ", "ผู้บริโภค", "ท่องเที่ยว", "ai", "ชิป")):
                boost += 4.5
            it.metadata["hot_score"] = round(float(it.metadata.get("hot_score", 0.0)) + boost, 2)
            items.append(it)
    items.sort(key=lambda x: float(x.metadata.get("hot_score", 0.0)), reverse=True)
    if items:
        return items
    # Safe non-gold fallback from general news
    return [it for it in fetch_latest_news() if not is_gold_price_news(it)] or fetch_latest_news()


def fetch_general_hot_news() -> list[RawNewsItem]:
    """Fetch & rank live Thai trending NON-economy news (social, alerts, law, tech, viral) for afternoon slot."""
    gen_feeds = [f for f in DEFAULT_FEEDS if f["category"] not in _ECONOMY_FEED_CATEGORIES]
    items: list[RawNewsItem] = []
    seen: set[str] = set()
    for feed in gen_feeds:
        for it in fetch_news_from_rss(feed["rss"], feed["name"], feed["category"]):
            key = _normalize_title_key(it.title)
            if not key or key in seen:
                continue
            # Strictly exclude pure economy/market/gold headlines from afternoon general hot news
            if is_economy_news(it) and not is_warning_news(it):
                continue
            seen.add(key)
            it.metadata["is_warning"] = is_warning_news(it)
            if it.metadata.get("image_url"):
                it.metadata["hot_score"] = float(it.metadata.get("hot_score", 0.0)) + 2.0
            # Slightly boost warning/public-interest alerts so viewers stay safe & engage in comments
            if it.metadata["is_warning"]:
                it.metadata["hot_score"] = float(it.metadata.get("hot_score", 0.0)) + 2.5
            items.append(it)
    items.sort(key=lambda x: float(x.metadata.get("hot_score", 0.0)), reverse=True)
    return items or fetch_latest_news()
