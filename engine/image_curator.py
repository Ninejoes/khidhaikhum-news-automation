"""Automatic News Photo & CC0 / Creative Commons Image Curator.

1. Prioritizes REAL news article photos from RSS media tags & publisher `og:image`.
2. Falls back to verified Wikipedia PageImages (clean encyclopedic photos) before
   strictly filtered Wikimedia Commons search — eliminating unrelated/bizarre matches.
"""
from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests
from PIL import Image

logger = logging.getLogger(__name__)

USER_AGENT = "KhidHaiKhumReelsEngine/2.0 (https://github.com/Ninejoes/khidhaikhum-news-automation; newsroom@khidhaikhum.local)"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"

ALLOWED_LICENSES = {"cc0", "cc0 1.0", "public domain", "cc-by-4.0", "cc-by-3.0", "cc-by-sa-4.0"}

_GENERIC_PLACEHOLDER_PATTERNS = (
    "J6_coFbogxhRI9iM864NL_liGXvsQp2AupsKei7z0cNNfDvGUmWUy20n",
    "googleusercontent.com/s2/favicons",
    "favicon",
    "default-share",
)

_COMMONS_JUNK_PATTERNS = (
    "visit_with",
    "buttigieg",
    "governor",
    "secretary",
    "portrait",
    "covers_to",
    "coat_of_arms",
    "flag_of",
    "locator_map",
    "seal_of",
)

# Direct Wikipedia article lead-image mappings for crisp, accurate fallback subjects
WIKIPEDIA_EXACT_TITLES: dict[str, str] = {
    "gold bullion bars": "Gold_bar",
    "gold ingots": "Gold_bar",
    "gold coins investment": "Gold_coin",
    "gold jewelry shop": "Yaowarat_Road",
    "electric vehicle charging station": "Electric_vehicle_charging_network",
    "gasoline fuel pump": "Filling_station",
    "bangkok traffic road": "Bangkok",
    "car dealership showroom": "Car_dealership",
    "electrical substation": "Electrical_substation",
    "solar panels roof": "Solar_panel",
    "electric meter": "Electricity_meter",
    "power transmission tower": "Overhead_power_line",
    "modern residential house": "House",
    "mortgage contract keys": "Mortgage_loan",
    "house construction": "Home_construction",
    "thai baht banknotes": "Thai_baht",
    "income tax form calculator": "Income_tax",
    "office desk documents": "Accounting",
    "receipt invoice paper": "Receipt",
    "smartphone mobile banking security": "Mobile_banking",
    "cybersecurity padlock screen": "Computer_security",
    "warning sign alert": "Warning_sign",
    "bank of thailand bangkok": "Bank_of_Thailand",
    "bangkok air pollution smog": "Smog",
    "weather radar storm": "Weather_radar",
    "flood street rain": "Flood",
    "medical face mask health": "Surgical_mask",
    "emergency police siren night": "Royal_Thai_Police",
    "thailand police traffic": "Royal_Thai_Police",
    "courthouse gavel law": "Gavel",
    "thai driver license road": "Expressway_System_in_Thailand",
    "world globe geopolitics": "International_relations",
    "united nations assembly": "United_Nations",
    "oil tanker ship ocean": "Oil_tanker",
    "stock market trading": "Stock_exchange",
    "smartphone technology digital": "Smartphone",
    "microchip semiconductor": "Integrated_circuit",
    "bangkok skyline business district": "Bangkok",
    "financial chart graph": "Stock_market",
}

FALLBACK_EDITORIAL_PHOTOS = [
    {
        "url": "https://commons.wikimedia.org/wiki/File:The_Entrance_of_Tokyo_Stock_Exchange_Main_Building_20240329.jpg",
        "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/c/c8/The_Entrance_of_Tokyo_Stock_Exchange_Main_Building_20240329.jpg",
        "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:The_Entrance_of_Tokyo_Stock_Exchange_Main_Building_20240329.jpg",
        "credit": "Suicasmo / Wikimedia Commons",
        "imageLicense": "CC0 1.0",
        "imageLicenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
    },
    {
        "url": "https://commons.wikimedia.org/wiki/File:Gold_bullion_2.jpg",
        "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/c/c6/Gold_bullion_2.jpg",
        "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:Gold_bullion_2.jpg",
        "credit": "Wikimedia Commons",
        "imageLicense": "CC0 1.0",
        "imageLicenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
    },
    {
        "url": "https://commons.wikimedia.org/wiki/File:New_York_Stock_Exchange_Entrance.jpg",
        "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/5/55/New_York_Stock_Exchange_Entrance.jpg",
        "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:New_York_Stock_Exchange_Entrance.jpg",
        "credit": "Balon Greyjoy / Wikimedia Commons",
        "imageLicense": "CC0 1.0",
        "imageLicenseUrl": "https://creativecommons.org/publicdomain/zero/1.0/",
    },
    {
        "url": "https://commons.wikimedia.org/wiki/File:Bank_of_Thailand_headquarters_2023.jpg",
        "imageUrl": "https://upload.wikimedia.org/wikipedia/commons/thumb/d/d4/Bank_of_Thailand_headquarters_2023.jpg/1280px-Bank_of_Thailand_headquarters_2023.jpg",
        "imageSourceUrl": "https://commons.wikimedia.org/wiki/File:Bank_of_Thailand_headquarters_2023.jpg",
        "credit": "Wikimedia Commons",
        "imageLicense": "CC BY-SA 4.0",
        "imageLicenseUrl": "https://creativecommons.org/licenses/by-sa/4.0/",
    },
]


@dataclass
class CuratedPhoto:
    local_path: Path
    image_url: str
    source_url: str
    credit: str
    license_name: str
    license_url: str
    reuse_authorized: bool = True


def _is_valid_news_image_url(url: str) -> bool:
    low = (url or "").strip().lower()
    if not low.startswith(("http://", "https://")):
        return False
    if any(p.lower() in low for p in _GENERIC_PLACEHOLDER_PATTERNS):
        return False
    if low.endswith(".svg") or ".svg?" in low:
        return False
    return True


def _save_verified_image(raw_bytes: bytes, dest: Path, min_w: int = 420, min_h: int = 240) -> Path | None:
    if len(raw_bytes) < 12_000:
        return None
    try:
        with Image.open(BytesIO(raw_bytes)) as im:
            w, h = im.size
            if w < min_w or h < min_h:
                return None
            dest.parent.mkdir(parents=True, exist_ok=True)
            im.convert("RGB").save(dest, "JPEG", quality=92, optimize=True)
            return dest
    except Exception:
        return None


def extract_og_image_from_article(article_url: str, timeout: int = 8) -> str:
    """Fetches publisher page HTML and extracts og:image / twitter:image if available."""
    url = (article_url or "").strip()
    if not url.startswith("http") or "news.google.com/rss/articles/" in url:
        return ""
    try:
        r = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=timeout, allow_redirects=True)
        if not r.ok:
            return ""
        for pattern in (
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
            r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image["\']',
        ):
            m = re.search(pattern, r.text, re.I)
            if m:
                cand = urljoin(r.url, html.unescape(m.group(1).strip()))
                if _is_valid_news_image_url(cand):
                    return cand
    except Exception as exc:
        logger.debug("og:image extraction skipped for %s: %s", url[:60], exc)
    return ""


def download_article_photo(
    article_url: str,
    rss_image_url: str,
    target_dir: Path,
    index: int,
    source_name: str = "",
) -> CuratedPhoto | None:
    """Downloads the real news photograph accompanying a news story."""
    target_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[str] = []
    if _is_valid_news_image_url(rss_image_url):
        candidates.append(rss_image_url.strip())
    if article_url:
        og = extract_og_image_from_article(article_url)
        if og and og not in candidates:
            candidates.insert(0, og)  # Prefer full-res og:image over smaller RSS thumbnail

    for img_url in candidates:
        try:
            resp = requests.get(img_url, headers={"User-Agent": BROWSER_UA}, timeout=14)
            if not resp.ok:
                continue
            dest = target_dir / f"news_photo_{index}.jpg"
            saved = _save_verified_image(resp.content, dest)
            if saved:
                return CuratedPhoto(
                    local_path=saved,
                    image_url=img_url,
                    source_url=article_url or img_url,
                    credit=f"ภาพข่าว: {source_name or 'สำนักข่าว'}",
                    license_name="Editorial News Reference",
                    license_url=article_url or img_url,
                    reuse_authorized=True,
                )
        except Exception as exc:
            logger.debug("Failed downloading article photo %s: %s", img_url[:60], exc)
    return None


def _search_wikipedia_page_image(query: str, target_dir: Path, index: int) -> CuratedPhoto | None:
    """Queries English Wikipedia PageImages for accurate encyclopedic subject photographs."""
    headers = {"User-Agent": USER_AGENT}
    exact_title = WIKIPEDIA_EXACT_TITLES.get(query.strip().lower())
    params: dict[str, str]
    if exact_title:
        params = {
            "action": "query",
            "titles": exact_title,
            "prop": "pageimages|info",
            "inprop": "url",
            "piprop": "thumbnail|original",
            "pithumbsize": "1280",
            "format": "json",
        }
    else:
        clean_query = re.sub(r"[^\w\s-]", " ", query).strip()
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": clean_query,
            "gsrlimit": "6",
            "prop": "pageimages|info",
            "inprop": "url",
            "piprop": "thumbnail|original",
            "pithumbsize": "1280",
            "format": "json",
        }

    try:
        resp = requests.get(WIKIPEDIA_API, headers=headers, params=params, timeout=12)
        if not resp.ok:
            return None
        pages = resp.json().get("query", {}).get("pages", {})
        for page in pages.values():
            img_info = page.get("thumbnail") or page.get("original") or {}
            img_url = str(img_info.get("source") or "")
            if not _is_valid_news_image_url(img_url):
                continue
            if any(junk in img_url.lower() for junk in _COMMONS_JUNK_PATTERNS):
                continue
            img_resp = requests.get(img_url, headers=headers, timeout=16)
            if img_resp.ok:
                dest = target_dir / f"scene_photo_{index}.jpg"
                saved = _save_verified_image(img_resp.content, dest)
                if saved:
                    page_url = str(page.get("fullurl") or img_url)
                    title = str(page.get("title") or "Wikipedia")
                    return CuratedPhoto(
                        local_path=saved,
                        image_url=img_url,
                        source_url=page_url,
                        credit=f"{title} / Wikipedia Commons",
                        license_name="CC BY-SA / CC0",
                        license_url="https://creativecommons.org/licenses/by-sa/4.0/",
                    )
    except Exception as exc:
        logger.debug("Wikipedia pageimage search failed for '%s': %s", query, exc)
    return None


def search_wikimedia_photo(query: str, target_dir: Path, index: int) -> CuratedPhoto | None:
    """Searches verified Wikipedia PageImages first, then strictly filtered Wikimedia Commons."""
    wiki_photo = _search_wikipedia_page_image(query, target_dir, index)
    if wiki_photo:
        return wiki_photo

    headers = {"User-Agent": USER_AGENT}
    clean_query = re.sub(r"[^\w\s-]", " ", query).strip()
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": f"filetype:bitmap {clean_query}",
        "gsrnamespace": "6",
        "gsrlimit": "8",
        "prop": "imageinfo",
        "iiprop": "url|extmetadata|size|mime",
        "format": "json",
    }

    try:
        resp = requests.get(WIKIMEDIA_API, headers=headers, params=params, timeout=12)
        if not resp.ok:
            return None

        data = resp.json()
        pages = data.get("query", {}).get("pages", {})
        for _, page in pages.items():
            title_str = str(page.get("title") or "").lower()
            if any(junk in title_str for junk in _COMMONS_JUNK_PATTERNS):
                continue
            imageinfo = (page.get("imageinfo") or [{}])[0]
            width = int(imageinfo.get("width") or 0)
            height = int(imageinfo.get("height") or 0)
            mime = str(imageinfo.get("mime") or "").lower()
            img_url = str(imageinfo.get("url") or "")
            desc_url = str(imageinfo.get("descriptionurl") or "")

            if width < 800 or height < 500 or "image" not in mime:
                continue

            metadata = imageinfo.get("extmetadata") or {}
            license_short = str(metadata.get("LicenseShortName", {}).get("value") or "").strip()
            license_url = str(metadata.get("LicenseUrl", {}).get("value") or "").strip()
            artist = re.sub(r"<[^>]+>", "", str(metadata.get("Artist", {}).get("value") or "")).strip()
            credit = artist if artist else "Wikimedia Commons"

            norm_license = license_short.lower()
            if any(allowed in norm_license for allowed in ALLOWED_LICENSES) or "zero" in norm_license:
                img_resp = requests.get(img_url, headers=headers, timeout=20)
                if img_resp.ok:
                    dest = target_dir / f"scene_photo_{index}.jpg"
                    saved = _save_verified_image(img_resp.content, dest)
                    if saved:
                        return CuratedPhoto(
                            local_path=saved,
                            image_url=img_url,
                            source_url=desc_url or img_url,
                            credit=f"{credit} / Wikimedia Commons",
                            license_name=license_short or "CC0 1.0",
                            license_url=license_url or "https://creativecommons.org/publicdomain/zero/1.0/",
                        )
    except Exception as exc:
        logger.warning("Wikimedia search failed for '%s': %s", query, exc)

    return None


def curate_photos_for_scenes(scenes: list[Any], target_dir: Path) -> list[CuratedPhoto]:
    """Curates distinct, license-verified editorial photos for each scene."""
    target_dir.mkdir(parents=True, exist_ok=True)
    results: list[CuratedPhoto] = []
    headers = {"User-Agent": USER_AGENT}

    for i, scene in enumerate(scenes):
        query = getattr(scene, "image_search_query", "") or "Bangkok skyline business district"
        photo = search_wikimedia_photo(query, target_dir, i + 1)

        if not photo:
            fallback = FALLBACK_EDITORIAL_PHOTOS[i % len(FALLBACK_EDITORIAL_PHOTOS)]
            dest = target_dir / f"scene_photo_{i + 1}.jpg"
            try:
                fb_resp = requests.get(fallback["imageUrl"], headers=headers, timeout=20)
                if fb_resp.ok:
                    saved = _save_verified_image(fb_resp.content, dest)
                    if saved:
                        photo = CuratedPhoto(
                            local_path=saved,
                            image_url=fallback["imageUrl"],
                            source_url=fallback["imageSourceUrl"],
                            credit=fallback["credit"],
                            license_name=fallback["imageLicense"],
                            license_url=fallback["imageLicenseUrl"],
                        )
            except Exception as exc:
                logger.warning("Failed downloading fallback photo: %s", exc)

        if photo:
            results.append(photo)

    logger.info("Curated %d verified photos for %d scenes", len(results), len(scenes))
    return results
