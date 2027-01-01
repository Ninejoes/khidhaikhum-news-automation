"""Full-Bleed Editorial Newsroom Explainer Renderer ("คิดให้คุ้ม." Yellow-Highlighter Style).

Matches the full-bleed 9:16 editorial news visual system:
- Duration < 180s (< 3 min)  -> 9:16 portrait  (1080x1920, Reels / YouTube Shorts)
- Duration >= 180s (>= 3 min) -> 16:9 landscape (1920x1080, YouTube / FB Video)

Visual language (NO white outer card, NO bookshelf backdrop, NO cartoon mascot):
- 100% edge-to-edge full-bleed real photography per beat (matched from assets/illustrations/ or beat.photo_path)
- Subtle slow Ken Burns zoom drift for cinematic motion
- Dark navy-slate editorial gradient scrim keeping typography razor-sharp over any photo
- Top-left "คิดให้คุ้ม." brand mark with yellow dot (#FFE600) and cyan underline bar (#38BDF8)
- Bold white Thai headlines paired with tilted bright yellow highlighter strips (#FFE600, ink #0B1220)
- 4 distinct beat layouts:
  1. hook       -> Yellow tilted kicker + giant headline + yellow key-number strip + full-bleed hero photo
  2. context    -> Giant question/impact headline + yellow pill highlight + full-bleed contextual photo
  3. receipt    -> Equation lines + cyan divider rules + tilted white printed receipt card w/ yellow total row
  4. summary    -> Yellow "มุมคิดให้คุ้ม" badge + white headline + tilted summary sheet w/ yellow highlight row
- Clean bottom subtitle pill inside safe Reels/Shorts margins + yellow progress track
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

logger = logging.getLogger(__name__)

LONGFORM_THRESHOLD_SEC = 180.0
PORTRAIT_DIMS = (1080, 1920)
LANDSCAPE_DIMS = (1920, 1080)

RENDER_FPS = 24
FPS = 30
COVER_HOLD_SEC = 0.50
AUDIO_SAMPLE_RATE = 48000

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets" / "illustrations"

_PHOTO_KEYWORD_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("ทอง", "ทองคำ", "gold", "เงินสด", "ฝากเงิน", "ดอกเบี้ย", "ออม", "ธนาคาร", "สลาก", "ลงทุน", "เงินเฟ้อ"), "gold-vault.jpg"),
    (("หุ้น", "กองทุน", "พันธบัตร", "bond", "ภาษี", "ลดหย่อน", "กู้", "บ้าน", "คอนโด", "ผ่อน", "หนี้", "dsr", "เครดิต", "เงินเดือน"), "bonds-civic.jpg"),
    (("น้ำมัน", "เบนซิน", "ดีเซล", "รถ", "ทางด่วน", "เดินทาง", "ไรเดอร์", "ถนน", "ฝน", "อากาศ", "พายุ", "น้ำท่วม", "ฝุ่น", "pm2.5", "ร้อน", "ภัย"), "weather-bangkok.jpg"),
    (("ค่าครองชีพ", "ตลาด", "ข้าวของ", "ราคา", "สินค้า", "เงินดิจิทัล", "บัตร", "ค่าไฟ", "เศรษฐกิจ"), "market-bangkok.jpg"),
    (("ai", "เทคโนโลยี", "แอป", "มือถือ", "ข้อมูล", "ออนไลน์", "ดิจิทัล", "ไซเบอร์", "สแกม", "โอน", "อินเทอร์เน็ต", "เซิร์ฟเวอร์"), "technology-data-center.jpg"),
    (("กฎหมาย", "ศาล", "คดี", "ฟ้อง", "สัญญา", "สิทธิ", "ประกัน", "ชดเชย", "ปรับ", "โทษ"), "thai-court.jpg"),
    (("รัฐบาล", "นโยบาย", "ครม", "งบ", "ประกันสังคม", "บำนาญ", "สวัสดิการ", "คลัง", "กทม", "รัฐ"), "civic-policy.jpg"),
    (("อุบัติเหตุ", "ตำรวจ", "ปลอดภัย", "เตือน", "ระวัง", "หลอก", "มิจฉาชีพ", "ฉุกเฉิน", "สุขภาพ", "โรงพยาบาล"), "public-safety.jpg"),
    (("กีฬา", "บอล", "มวย", "สนาม", "แข่งขัน"), "sports-stadium.jpg"),
    (("ท่องเที่ยว", "คอนเสิร์ต", "เทศกาล", "วัฒนธรรม", "ปีใหม่", "หยุดยาว", "ตั๋ว"), "culture-stage.jpg"),
)

_FALLBACK_PHOTO_ORDER: tuple[str, ...] = (
    "market-bangkok.jpg",
    "bonds-civic.jpg",
    "gold-vault.jpg",
    "civic-policy.jpg",
    "weather-bangkok.jpg",
    "technology-data-center.jpg",
    "thai-court.jpg",
    "public-safety.jpg",
)

_BEAT_KICKER_LABELS: dict[str, str] = {
    "hook": "ประเด็นสำคัญ",
    "mechanism": "ใครกระทบก่อน?",
    "warning": "จุดต้องระวัง",
    "math": "คิดเลขให้เห็นจริง",
    "checklist": "มุมคิดให้คุ้ม",
}

_NUMBER_RE = re.compile(
    r"([+−-]?\d[\d,]*(?:\.\d+)?\s*(?:(?:ล้าน|แสน|หมื่น|พัน)\s*บาท|บาทต่อลิตร|บาทต่อเดือน|บาทต่อปี|บาท/เดือน|บาท/ลิตร|บาท/ปี|บาท|%|ล้าน|แสน|หมื่น|พัน|ปี|เดือน|ลิตร|เท่า|วัน|กม\.|คน))"
)


def resolve_video_dimensions(
    total_duration_sec: float,
    force_aspect: str | None = None,
) -> tuple[int, int, str]:
    """Selects output canvas strictly by duration (< 3 min = 9:16, >= 3 min = 16:9)."""
    forced = (force_aspect or os.environ.get("KHIDHAIKHUM_FORCE_ASPECT", "")).strip()
    if forced == "16:9":
        return LANDSCAPE_DIMS[0], LANDSCAPE_DIMS[1], "16:9"
    if forced == "9:16":
        return PORTRAIT_DIMS[0], PORTRAIT_DIMS[1], "9:16"
    if float(total_duration_sec) >= LONGFORM_THRESHOLD_SEC:
        return LANDSCAPE_DIMS[0], LANDSCAPE_DIMS[1], "16:9"
    return PORTRAIT_DIMS[0], PORTRAIT_DIMS[1], "9:16"


def _b64_image_data_uri(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext or 'png'}"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def _clean_text(text: str, limit: int = 120) -> str:
    clean = " ".join(str(text or "").split()).strip()
    # Strip decorative emoji symbols anywhere so editorial typography stays razor-clean
    clean = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+", "", clean)
    clean = re.sub(r"^[•●▪▸►\-–—]\s*", "", clean).strip()
    clean = " ".join(clean.split())
    if len(clean) <= limit:
        return clean
    trimmed = clean[: limit - 1]
    sp = trimmed.rfind(" ")
    if sp >= int(limit * 0.65):
        trimmed = trimmed[:sp]
    return trimmed.rstrip(" ,.-–—") + "…"


def _strip_lead_bullet(text: str) -> str:
    s = " ".join(str(text or "").split()).strip()
    s = re.sub(r"^(?:[•●▪▸►✓✔✅❌⚠📌💡🔥💰🏠🚗📊📈📉🧾⏳\-–—]\s*|\d{1,2}[.)]\s+)", "", s).strip()
    return s


def _is_usable_real_photo(path: Path) -> bool:
    """Quickly rejects tiny icons, flat blank boxes, or low-contrast white diagram dumps while keeping real photos."""
    try:
        from PIL import Image
        import numpy as np

        with Image.open(path) as im:
            w, h = im.size
            if w < 420 or h < 240:
                return False
            # Reject extreme banner strips that crop badly in 9:16/16:9
            ratio = w / float(max(1, h))
            if ratio > 3.2 or ratio < 0.35:
                return False
            sample = np.asarray(im.convert("RGB").resize((64, 64)), dtype=np.float32)
            # Reject mostly pure-white slide/table screenshots (>82% near-white pixels)
            white_frac = float(np.mean((sample[:, :, 0] > 240) & (sample[:, :, 1] > 240) & (sample[:, :, 2] > 240)))
            if white_frac > 0.82:
                return False
            # Reject flat solid placeholders
            if float(np.std(sample)) < 14.0:
                return False
            return True
    except Exception:
        return False


def _pick_photo_for_beat(
    beat: Any,
    topic: Any,
    beat_idx: int,
    used_names: set[str],
    cache: dict[str, str],
) -> tuple[str, str]:
    """Returns ``(data_uri, source_label)`` preferring REAL fetched news article photos on EVERY beat."""
    # 1. Explicit real article / curated news photo fetched by pipeline for THIS beat!
    if beat and getattr(beat, "photo_path", None):
        bp = Path(beat.photo_path)
        if bp.is_file() and _is_usable_real_photo(bp):
            key = str(bp.resolve())
            if key not in cache:
                cache[key] = _b64_image_data_uri(bp)
            return cache[key], _clean_text(getattr(beat, "photo_caption", "") or "ภาพข่าวจริง", 38)

    # 2. Match curated 9:16 editorial photos from assets/illustrations/ only when no real article photo exists
    blob = " ".join([
        str(getattr(beat, "title", "") if beat else ""),
        str(getattr(beat, "subtitle", "") if beat else ""),
        " ".join(getattr(beat, "callouts", []) or [] if beat else []),
        str(getattr(topic, "title", "")),
        str(getattr(topic, "category", "")),
    ]).lower()

    candidates: list[str] = []
    for kws, filename in _PHOTO_KEYWORD_MAP:
        if any(k in blob for k in kws) and filename not in candidates:
            candidates.append(filename)

    seed = int(hashlib.sha256(f"{getattr(topic, 'title', '')}|{beat_idx}".encode("utf-8")).hexdigest()[:8], 16)
    rotated = list(_FALLBACK_PHOTO_ORDER[seed % len(_FALLBACK_PHOTO_ORDER) :]) + list(
        _FALLBACK_PHOTO_ORDER[: seed % len(_FALLBACK_PHOTO_ORDER)]
    )
    for fn in rotated:
        if fn not in candidates:
            candidates.append(fn)

    chosen = next((fn for fn in candidates if fn not in used_names and (_ASSETS_DIR / fn).is_file()), None)
    if not chosen:
        chosen = next((fn for fn in candidates if (_ASSETS_DIR / fn).is_file()), None)
    if not chosen:
        return "", "คิดให้คุ้ม"

    used_names.add(chosen)
    fp = _ASSETS_DIR / chosen
    key = str(fp.resolve())
    if key not in cache:
        cache[key] = _b64_image_data_uri(fp)
    return cache[key], "ภาพประกอบ: คิดให้คุ้ม"


def _extract_highlight_phrase(beat: Any, fallback: str = "") -> str:
    """Extracts the punchiest short number/fact phrase to put in the yellow #FFE600 strip."""
    pool = " ".join([
        str(getattr(beat, "title", "")),
        str(getattr(beat, "subtitle", "")),
        " ".join(getattr(beat, "callouts", []) or []),
    ])
    m = _NUMBER_RE.search(pool)
    if m:
        return _clean_text(m.group(1), 28)
    callouts = [_strip_lead_bullet(c) for c in (getattr(beat, "callouts", []) or []) if str(c).strip()]
    if callouts:
        first = callouts[0]
        if ":" in first:
            first = first.split(":", 1)[0].strip()
        if 4 <= len(first) <= 28:
            return first
        return _clean_text(first, 26)
    if fallback:
        return _clean_text(fallback, 26)
    return _clean_text(getattr(beat, "subtitle", ""), 26)


def _parse_receipt_rows(beat: Any) -> list[tuple[str, str]]:
    """Splits callouts/numbers into clean (label, value) receipt rows without aggressive truncation."""
    rows: list[tuple[str, str]] = []
    for raw in (getattr(beat, "callouts", []) or [])[:4]:
        txt = _strip_lead_bullet(raw)
        if not txt:
            continue
        if ":" in txt:
            left, right = txt.split(":", 1)
            rows.append((_clean_text(left, 38), _clean_text(right, 34)))
        elif "→" in txt:
            left, right = txt.split("→", 1)
            rows.append((_clean_text(left, 38), _clean_text(right, 34)))
        elif "=" in txt:
            left, right = txt.split("=", 1)
            rows.append((_clean_text(left, 38), _clean_text(right, 34)))
        else:
            m = _NUMBER_RE.search(txt)
            if m:
                val = m.group(1).strip()
                lbl = txt.replace(val, "").strip(" ·-–—(),") or "รายการ"
                rows.append((_clean_text(lbl, 36), _clean_text(val, 28)))
            else:
                rows.append((_clean_text(txt, 46), "✓"))
    if not rows:
        sub = _strip_lead_bullet(getattr(beat, "subtitle", ""))
        m = _NUMBER_RE.search(sub)
        if m:
            rows.append(("ตัวเลขสำคัญ", m.group(1).strip()))
        elif sub:
            rows.append((_clean_text(sub, 34), ""))
    return rows[:4]


def _choose_scene_mode(beat: Any, beat_idx: int, total_beats: int, step_idx: int) -> str:
    """Chooses one of the 4 reference newsroom layouts per beat step."""
    bid = str(getattr(beat, "beat_id", "")).lower()
    if bid == "hook" or beat_idx == 0:
        return "hook" if step_idx == 0 else "context"
    if bid == "math":
        return "receipt"
    if bid == "checklist" or beat_idx == total_beats - 1:
        return "summary"
    if bid == "warning":
        return "context" if step_idx == 0 else "summary"
    # mechanism / middle beats
    return "context" if step_idx == 0 else "receipt"


def _render_scene_html(
    beat: Any,
    topic: Any,
    mode: str,
    photo_uri: str,
    photo_credit: str,
    chapter_num: int,
    total_chapters: int,
    step_idx: int,
    source_name: str,
) -> str:
    kicker_txt = html.escape(_BEAT_KICKER_LABELS.get(str(getattr(beat, "beat_id", "")), _clean_text(getattr(topic, "category", "คิดให้คุ้ม"), 22)))
    title_txt = html.escape(_clean_text(getattr(beat, "title", ""), 46))
    sub_txt = html.escape(_clean_text(_strip_lead_bullet(getattr(beat, "subtitle", "")), 58))
    callouts = [_strip_lead_bullet(c) for c in (getattr(beat, "callouts", []) or []) if str(c).strip()]
    hl_phrase = html.escape(_extract_highlight_phrase(beat))

    bg_img = f'<img class="bg-photo" src="{photo_uri}" alt="" />' if photo_uri else ""
    scrim_cls = f"scrim-{mode}"
    credit_label = html.escape(_clean_text(photo_credit or source_name or "คิดให้คุ้ม", 32))

    if mode == "hook":
        # Panel 1: Yellow tilted kicker + giant white headline + giant tilted yellow punch strip + full-bleed photo
        return f"""
        <div class="scene-bg">{bg_img}<div class="scrim {scrim_cls}"></div></div>
        <div class="scene-content layout-hook">
          <div class="yellow-kicker tilt-neg">{kicker_txt}</div>
          <h2 class="hero-headline">{title_txt}</h2>
          <div class="yellow-banner tilt-neg reveal-item" data-reveal="0">{hl_phrase}</div>
          {f'<p class="hero-sub reveal-item" data-reveal="1">{sub_txt}</p>' if sub_txt else ''}
        </div>
        <div class="credit-tag">{credit_label}</div>
        """

    if mode == "context":
        # Panel 2: Giant bold white question/headline + yellow highlight bar + unobstructed lower full-bleed photo
        hl_line = html.escape(_clean_text(callouts[0] if callouts else getattr(beat, "subtitle", ""), 34))
        second_line = html.escape(_clean_text(callouts[1], 48)) if len(callouts) >= 2 and step_idx == 1 else ""
        return f"""
        <div class="scene-bg">{bg_img}<div class="scrim {scrim_cls}"></div></div>
        <div class="scene-content layout-context">
          <div class="tiny-chapter">{chapter_num:02d}/{total_chapters:02d} · {kicker_txt}</div>
          <h2 class="hero-headline context-hl">{title_txt}</h2>
          <div class="yellow-banner context-banner tilt-neg reveal-item" data-reveal="0">{hl_line}</div>
          {f'<div class="glass-note reveal-item" data-reveal="1">{second_line}</div>' if second_line else ''}
        </div>
        <div class="credit-tag">{credit_label}</div>
        """

    if mode == "receipt":
        # Panel 3: Big equation lines + cyan dividers + tilted white printed receipt card w/ yellow total row
        rows = _parse_receipt_rows(beat)
        eq_top = html.escape(_clean_text(getattr(beat, "subtitle", "") or (callouts[0] if callouts else ""), 32))
        receipt_title = html.escape(_clean_text(getattr(beat, "title", "สรุปตัวเลขจริง"), 28))
        rows_html = []
        for r_idx, (lbl, val) in enumerate(rows):
            is_total = r_idx == len(rows) - 1
            cls = "rc-row rc-total" if is_total else "rc-row"
            val_span = f'<span class="rc-val">{html.escape(val)}</span>' if val else ""
            rows_html.append(f'<div class="{cls}"><span class="rc-lbl">{html.escape(lbl)}</span>{val_span}</div>')
        return f"""
        <div class="scene-bg">{bg_img}<div class="scrim {scrim_cls}"></div></div>
        <div class="scene-content layout-receipt">
          <h2 class="hero-headline receipt-hl">{title_txt}</h2>
          <div class="cyan-rule"></div>
          <div class="eq-line">{eq_top}</div>
          <div class="cyan-rule"></div>
          <div class="yellow-banner receipt-banner tilt-neg reveal-item" data-reveal="0">{hl_phrase}</div>
          <div class="receipt-card reveal-item" data-reveal="1">
            <div class="rc-edge"></div>
            <div class="rc-title">{receipt_title}</div>
            <div class="rc-dash"></div>
            {''.join(rows_html)}
          </div>
        </div>
        <div class="credit-tag">{credit_label}</div>
        """

    # Panel 4 ("summary"): Yellow "มุมคิดให้คุ้ม" tilted pill + bold white headline + tilted summary table sheet
    rows = _parse_receipt_rows(beat)
    sheet_heading = html.escape(_clean_text(getattr(topic, "title", "สรุปภาพรวม"), 34))
    rows_html = []
    for r_idx, (lbl, val) in enumerate(rows):
        is_last = r_idx == len(rows) - 1
        cls = "sh-row sh-highlight" if is_last else "sh-row"
        val_span = f'<span class="sh-val">{html.escape(val)}</span>' if val else ""
        rows_html.append(f'<div class="{cls}"><span class="sh-lbl">{html.escape(lbl)}</span>{val_span}</div>')
    return f"""
    <div class="scene-bg">{bg_img}<div class="scrim {scrim_cls}"></div></div>
    <div class="scene-content layout-summary">
      <div class="yellow-banner summary-kicker tilt-neg">{kicker_txt}</div>
      <h2 class="hero-headline summary-hl">{title_txt}</h2>
      <div class="summary-sheet reveal-item" data-reveal="0">
        <div class="sh-title">{sheet_heading}</div>
        <div class="sh-line"></div>
        {''.join(rows_html)}
      </div>
    </div>
    <div class="credit-tag">{credit_label}</div>
    """


def _build_cover_html(topic: Any, photo_uri: str, aspect: str) -> str:
    cat = html.escape(_clean_text(getattr(topic, "category", "ข่าวเศรษฐกิจใกล้ตัว"), 26))
    title = html.escape(_clean_text(getattr(topic, "title", ""), 52))
    summary = html.escape(_clean_text(getattr(topic, "summary", ""), 70))
    m = _NUMBER_RE.search(f"{getattr(topic, 'title', '')} {getattr(topic, 'summary', '')}")
    stat_txt = html.escape(m.group(1).strip()) if m else "สรุปเข้าใจใน 1 นาที"
    bg_img = f'<img class="bg-photo" src="{photo_uri}" alt="" />' if photo_uri else ""
    return f"""
    <div id="coverOverlay" class="cover-overlay {'cover-land' if aspect == '16:9' else 'cover-port'}">
      <div class="scene-bg">{bg_img}<div class="scrim scrim-hook"></div></div>
      <div class="cover-brand">
        <div class="brand-wordmark">คิดให้คุ้ม<span class="brand-dot-y">.</span><span class="brand-tld">online</span></div>
        <div class="brand-cyan-bar"></div>
      </div>
      <div class="cover-body">
        <div class="yellow-kicker tilt-neg">{cat}</div>
        <h1 class="cover-title">{title}</h1>
        <div class="yellow-banner cover-banner tilt-neg">{stat_txt}</div>
        {f'<p class="cover-sub">{summary}</p>' if summary else ''}
      </div>
    </div>
    """


def build_studio_html_document(
    topic: Any,
    steps_data: list[dict[str, Any]],
    total_frames: int,
    cover_frames: int,
    width: int,
    height: int,
    aspect: str,
    font_css: str,
    mascots: dict[str, str] | None = None,
    source_name: str = "คิดให้คุ้ม",
) -> str:
    """Builds self-contained HTML for the full-bleed 'คิดให้คุ้ม.' yellow-highlighter newsroom renderer."""
    _ = mascots  # Intentionally unused: full-bleed editorial photo design has NO cartoon mascot!
    is_land = aspect == "16:9"

    used_photos: set[str] = set()
    photo_cache: dict[str, str] = {}
    first_beat = topic.beats[0] if getattr(topic, "beats", None) else None
    cover_photo_uri, _ = _pick_photo_for_beat(first_beat, topic, -1, set(), photo_cache)

    scenes_html_parts: list[str] = []
    # Reuse the same photo within a single beat's two steps, rotate across distinct beats!
    beat_photo_map: dict[int, tuple[str, str]] = {}
    for idx, st in enumerate(steps_data):
        p_idx = st["pageIdx"]
        if p_idx not in beat_photo_map:
            beat_photo_map[p_idx] = _pick_photo_for_beat(st["beat"], topic, p_idx, used_photos, photo_cache)
        photo_uri, credit = beat_photo_map[p_idx]
        inner = _render_scene_html(
            beat=st["beat"],
            topic=topic,
            mode=st["mode"],
            photo_uri=photo_uri,
            photo_credit=credit,
            chapter_num=p_idx + 1,
            total_chapters=st["totalPages"],
            step_idx=st["stepIdx"],
            source_name=source_name,
        )
        scenes_html_parts.append(f'<div id="scene_{idx}" class="scene-layer">{inner}</div>')

    cover_html = _build_cover_html(topic, cover_photo_uri, aspect)
    timeline_json = json.dumps(
        [
            {
                "idx": i,
                "startFrame": s["startFrame"],
                "endFrame": s["endFrame"],
                "subtitles": s["subtitles"],
                "mode": s["mode"],
            }
            for i, s in enumerate(steps_data)
        ],
        ensure_ascii=False,
    )

    if is_land:
        layout_css = """
.brand-corner { top: 44px; left: 68px; }
.brand-wordmark { font-size: 48px; }
.brand-cyan-bar { width: 120px; height: 7px; }
.scene-content { left: 68px; right: 68px; top: 152px; bottom: 160px; max-width: 1120px; }
.hero-headline { font-size: 80px; }
.yellow-kicker { font-size: 32px; }
.yellow-banner { font-size: 54px; }
.receipt-card { position: fixed; right: 86px; bottom: 148px; width: 620px; margin-top: 0; }
.summary-sheet { position: fixed; right: 86px; bottom: 148px; width: 650px; margin-top: 0; }
.cover-brand { top: 52px; left: 72px; }
.cover-body { left: 72px; top: 200px; max-width: 1160px; }
.cover-title { font-size: 86px; }
.cover-banner { font-size: 56px; }
.subtitle-wrap { bottom: 42px; left: 72px; right: 72px; }
.subtitle-pill { font-size: 34px; max-width: 1420px; }
.credit-tag { right: 68px; bottom: 42px; }
"""
    else:
        layout_css = """
.brand-corner { top: 72px; left: 62px; }
.brand-wordmark { font-size: 54px; }
.brand-cyan-bar { width: 138px; height: 8px; }
.scene-content { left: 62px; right: 62px; top: 210px; bottom: 320px; }
.hero-headline { font-size: 86px; }
.context-hl { font-size: 84px; }
.receipt-hl { font-size: 74px; }
.summary-hl { font-size: 76px; }
.yellow-kicker { font-size: 36px; }
.yellow-banner { font-size: 58px; }
.context-banner { font-size: 48px; }
.receipt-banner { font-size: 54px; }
.summary-kicker { font-size: 46px; }
.cover-brand { top: 78px; left: 62px; }
.cover-body { left: 62px; right: 62px; top: 260px; }
.cover-title { font-size: 88px; }
.cover-banner { font-size: 58px; }
.subtitle-wrap { bottom: 132px; left: 52px; right: 52px; }
.subtitle-pill { font-size: 35px; max-width: 960px; padding: 14px 28px; }
.credit-tag { left: 62px; bottom: 72px; }
"""

    return f"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8" />
<style>
{font_css}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{
  width: {width}px; height: {height}px; overflow: hidden;
  background: #060D1A; font-family: 'SubBold', 'Kanit', sans-serif; color: #FFFFFF;
}}
.stage {{ position: relative; width: {width}px; height: {height}px; overflow: hidden; background: #060D1A; }}

/* Full-bleed edge-to-edge background layer */
.scene-layer {{ position: absolute; inset: 0; opacity: 0; overflow: hidden; }}
.scene-bg {{ position: absolute; inset: 0; z-index: 1; overflow: hidden; background: #060D1A; }}
.bg-photo {{
  position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; object-position: center 22%;
  transform-origin: center center; filter: contrast(1.06) saturate(1.08);
}}

/* Editorial dark navy scrims: crisp dark top for headlines, open middle/bottom so REAL news photo shines! */
.scrim {{ position: absolute; inset: 0; z-index: 2; }}
.scrim-hook {{
  background: linear-gradient(180deg,
    rgba(6, 13, 26, 0.90) 0%,
    rgba(8, 18, 36, 0.62) 32%,
    rgba(8, 18, 36, 0.04) 56%,
    rgba(8, 18, 36, 0.08) 78%,
    rgba(6, 13, 26, 0.78) 100%);
}}
.scrim-context {{
  background: linear-gradient(180deg,
    rgba(6, 13, 26, 0.88) 0%,
    rgba(8, 18, 36, 0.56) 30%,
    rgba(8, 18, 36, 0.04) 55%,
    rgba(6, 13, 26, 0.76) 100%);
}}
.scrim-receipt {{
  background: linear-gradient(180deg,
    rgba(4, 15, 36, 0.92) 0%,
    rgba(6, 22, 50, 0.68) 38%,
    rgba(8, 18, 36, 0.14) 68%,
    rgba(6, 13, 26, 0.82) 100%);
}}
.scrim-summary {{
  background: linear-gradient(180deg,
    rgba(6, 13, 26, 0.90) 0%,
    rgba(8, 18, 36, 0.58) 36%,
    rgba(8, 18, 36, 0.18) 66%,
    rgba(6, 13, 26, 0.82) 100%);
}}

/* Top-left brand mark: คิดให้คุ้ม. + cyan underline */
.brand-corner, .cover-brand {{ position: absolute; z-index: 25; display: flex; flex-direction: column; gap: 6px; }}
.brand-wordmark {{
  font-family: 'SubBold', 'Kanit', sans-serif; font-weight: 800; color: #FFFFFF;
  letter-spacing: -0.5px; line-height: 1.05;
  text-shadow: 0 6px 20px rgba(0, 0, 0, 0.65);
}}
.brand-dot-y {{ color: #FFE600; }}
.brand-tld {{ font-size: 0.72em; color: #E2E8F0; font-weight: 700; letter-spacing: 0.2px; }}
.brand-cyan-bar {{ border-radius: 99px; background: #38BDF8; box-shadow: 0 4px 12px rgba(56, 189, 248, 0.45); }}

/* Editorial foreground content */
.scene-content {{
  position: absolute; z-index: 12; display: flex; flex-direction: column; align-items: flex-start; gap: 22px;
}}
.tiny-chapter {{
  font-family: 'SubMedium', sans-serif; font-size: 26px; color: #93C5FD; letter-spacing: 0.4px;
  text-shadow: 0 3px 10px rgba(0, 0, 0, 0.8);
}}
.hero-headline {{
  font-family: 'SubBold', 'Kanit', sans-serif; font-weight: 800; color: #FFFFFF;
  line-height: 1.18; letter-spacing: -0.6px;
  text-shadow: 0 8px 28px rgba(0, 0, 0, 0.75);
  word-break: break-word;
}}
.hero-sub {{
  font-family: 'SubMedium', sans-serif; font-size: 36px; line-height: 1.38; color: #E2E8F0;
  max-width: 920px; text-shadow: 0 4px 16px rgba(0, 0, 0, 0.88);
  margin-top: 8px;
}}

/* Iconic tilted #FFE600 yellow highlighter strips */
.yellow-kicker {{
  display: inline-block; padding: 10px 24px; border-radius: 6px;
  background: #FFE600; color: #0B1220;
  font-family: 'SubBold', sans-serif; font-weight: 800; line-height: 1.12;
  box-shadow: 0 12px 28px rgba(0, 0, 0, 0.45);
}}
.yellow-banner {{
  display: inline-block; padding: 16px 30px; border-radius: 8px;
  background: #FFE600; color: #0B1220;
  font-family: 'SubBold', sans-serif; font-weight: 800; line-height: 1.18;
  box-shadow: 0 16px 36px rgba(0, 0, 0, 0.52);
  max-width: 100%;
}}
.tilt-neg {{ transform: rotate(-1.8deg); transform-origin: left center; }}
.glass-note {{
  display: inline-block; padding: 14px 24px; border-radius: 12px;
  background: rgba(6, 13, 26, 0.74); border-left: 7px solid #38BDF8;
  color: #F1F5F9; font-family: 'SubMedium', sans-serif; font-size: 32px; line-height: 1.35;
  backdrop-filter: blur(6px);
}}

/* Receipt beat equation lines + cyan dividers + tilted printed receipt card */
.cyan-rule {{ width: 100%; height: 4px; border-radius: 4px; background: linear-gradient(90deg, #38BDF8 0%, rgba(56,189,248,0.18) 100%); }}
.eq-line {{
  font-family: 'SubBold', sans-serif; font-size: 56px; color: #FFFFFF; line-height: 1.22;
  font-variant-numeric: tabular-nums;
  text-shadow: 0 6px 20px rgba(0, 0, 0, 0.65);
}}
.receipt-card {{
  margin-top: auto; width: 90%; max-width: 820px; align-self: center;
  background: #F8FAFC; color: #0F172A;
  padding: 40px 38px 34px 38px; border-radius: 8px 8px 14px 14px;
  transform: rotate(-1.9deg);
  box-shadow: 0 32px 64px rgba(0, 0, 0, 0.68);
  position: relative;
}}
.rc-edge {{
  position: absolute; top: -12px; left: 0; right: 0; height: 14px;
  background:
    linear-gradient(135deg, #F8FAFC 50%, transparent 50%),
    linear-gradient(225deg, #F8FAFC 50%, transparent 50%);
  background-size: 24px 24px;
}}
.rc-title {{ font-family: 'SubBold', sans-serif; font-size: 36px; text-align: center; color: #0B1220; margin-bottom: 16px; }}
.rc-dash {{ border-top: 3px dashed #94A3B8; margin-bottom: 20px; }}
.rc-row {{
  display: flex; justify-content: space-between; align-items: baseline; gap: 16px;
  padding: 14px 14px; font-family: 'SubMedium', sans-serif; font-size: 27px; color: #1E293B;
  font-variant-numeric: tabular-nums; border-bottom: 1.5px solid #E2E8F0;
}}
.rc-row:last-child {{ border-bottom: none; }}
.rc-lbl {{ flex: 1; line-height: 1.3; }}
.rc-val {{ font-family: 'SubBold', sans-serif; color: #0B1220; text-align: right; max-width: 52%; line-height: 1.28; }}
.rc-total {{
  margin-top: 12px; background: #FFE600; border-radius: 6px; padding: 15px 18px;
  font-family: 'SubBold', sans-serif; font-size: 30px; color: #0B1220;
}}

/* Summary comparison sheet (Panel 4) */
.summary-sheet {{
  margin-top: auto; width: 92%; max-width: 850px; align-self: center;
  background: #F8FAFC; color: #0F172A;
  padding: 36px 34px 32px 34px; border-radius: 12px;
  transform: rotate(-1.7deg);
  box-shadow: 0 32px 68px rgba(0, 0, 0, 0.72);
}}
.sh-title {{ font-family: 'SubBold', sans-serif; font-size: 34px; color: #0B1220; margin-bottom: 14px; line-height: 1.26; }}
.sh-line {{ height: 4px; background: #0B1220; margin-bottom: 16px; border-radius: 2px; }}
.sh-row {{
  display: flex; justify-content: space-between; align-items: baseline; gap: 16px;
  padding: 15px 14px; font-family: 'SubMedium', sans-serif; font-size: 27px; color: #1E293B;
  border-bottom: 1.5px solid #CBD5E1; font-variant-numeric: tabular-nums;
}}
.sh-row:last-child {{ border-bottom: none; }}
.sh-lbl {{ flex: 1; line-height: 1.3; }}
.sh-val {{ font-family: 'SubBold', sans-serif; color: #0B1220; text-align: right; max-width: 48%; line-height: 1.28; }}
.sh-highlight {{
  margin-top: 12px; background: #FFE600; border-radius: 6px; padding: 16px 18px;
  font-family: 'SubBold', sans-serif; font-size: 30px; color: #0B1220;
}}

.reveal-item {{ opacity: 0; transform: translateY(18px); }}

/* Clean unobtrusive bottom subtitle pill & attribution */
.subtitle-wrap {{ position: absolute; display: flex; justify-content: center; z-index: 30; pointer-events: none; }}
.subtitle-pill {{
  background: rgba(6, 13, 26, 0.88); color: #FFFFFF;
  border: 1.5px solid rgba(56, 189, 248, 0.35);
  border-radius: 14px; line-height: 1.38; text-align: center;
  font-family: 'SubMedium', sans-serif;
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.50);
}}
.credit-tag {{
  position: absolute; z-index: 20;
  font-family: 'SubMedium', sans-serif; font-size: 20px; color: rgba(226, 232, 240, 0.72);
  text-shadow: 0 2px 8px rgba(0, 0, 0, 0.85);
}}

/* Yellow progress bar */
.progress-track {{ position: absolute; left: 0; right: 0; bottom: 0; height: 8px; background: rgba(255,255,255,0.16); z-index: 35; }}
.progress-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, #38BDF8, #FFE600); }}

/* Cover frame (Frame 0) */
.cover-overlay {{ position: absolute; inset: 0; z-index: 50; overflow: hidden; }}
.cover-body {{ position: absolute; z-index: 12; display: flex; flex-direction: column; align-items: flex-start; gap: 28px; }}
.cover-title {{
  font-family: 'SubBold', 'Kanit', sans-serif; font-weight: 800; color: #FFFFFF; line-height: 1.16;
  text-shadow: 0 10px 30px rgba(0, 0, 0, 0.75);
}}
.cover-sub {{
  font-family: 'SubMedium', sans-serif; font-size: 36px; line-height: 1.38; color: #E2E8F0;
  text-shadow: 0 4px 16px rgba(0, 0, 0, 0.88);
}}

{layout_css}
</style>
</head>
<body>
<div class="stage">
  {''.join(scenes_html_parts)}

  <div class="brand-corner">
    <div class="brand-wordmark">คิดให้คุ้ม<span class="brand-dot-y">.</span><span class="brand-tld">online</span></div>
    <div class="brand-cyan-bar"></div>
  </div>

  <div class="subtitle-wrap">
    <div id="subtitlePill" class="subtitle-pill"></div>
  </div>

  <div class="progress-track"><div id="progressFill" class="progress-fill"></div></div>

  {cover_html}
</div>

<script>
const TIMELINE = {timeline_json};
const TOTAL_FRAMES = {total_frames};
const COVER_FRAMES = {cover_frames};
const coverEl = document.getElementById('coverOverlay');
const subPill = document.getElementById('subtitlePill');
const progressFill = document.getElementById('progressFill');
const scenes = TIMELINE.map((_, i) => document.getElementById('scene_' + i));

window.__renderFrame = function(frameIdx) {{
  const pct = Math.max(0, Math.min(100, (frameIdx / Math.max(1, TOTAL_FRAMES - 1)) * 100));
  progressFill.style.width = pct.toFixed(2) + '%';

  if (frameIdx < COVER_FRAMES) {{
    coverEl.style.display = 'block';
    subPill.style.display = 'none';
    return;
  }}
  coverEl.style.display = 'none';

  let active = TIMELINE[0];
  for (let i = 0; i < TIMELINE.length; i++) {{
    if (frameIdx >= TIMELINE[i].startFrame) active = TIMELINE[i];
  }}

  scenes.forEach((sc, i) => {{
    if (!sc) return;
    const isAct = (i === active.idx);
    sc.style.opacity = isAct ? '1' : '0';
    if (isAct) {{
      const elapsed = Math.max(0, frameIdx - active.startFrame);
      const dur = Math.max(1, active.endFrame - active.startFrame);
      const prog = Math.max(0, Math.min(1, elapsed / dur));
      const bgImg = sc.querySelector('.bg-photo');
      if (bgImg) {{
        const zoom = 1.0 + prog * 0.06;
        const driftY = (i % 2 === 0 ? -1 : 1) * prog * 14;
        bgImg.style.transform = `scale(${{zoom.toFixed(4)}}) translateY(${{driftY.toFixed(1)}}px)`;
      }}
      const reveals = sc.querySelectorAll('.reveal-item');
      reveals.forEach((el, rIdx) => {{
        const startAt = rIdx * Math.min(12, Math.floor(dur * 0.14));
        const t = Math.max(0, Math.min(1, (elapsed - startAt) / 10));
        const isRot = el.classList.contains('tilt-neg');
        const rot = el.classList.contains('receipt-card') ? ' rotate(-1.9deg)' :
                    el.classList.contains('summary-sheet') ? ' rotate(-1.7deg)' :
                    isRot ? ' rotate(-1.8deg)' : '';
        el.style.opacity = t.toFixed(2);
        el.style.transform = `translateY(${{((1 - t) * 18).toFixed(1)}}px)${{rot}}`;
      }});
    }}
  }});

  let subText = '';
  for (let k = 0; k < active.subtitles.length; k++) {{
    const s = active.subtitles[k];
    if (frameIdx >= s.startFrame && frameIdx < s.endFrame) {{
      subText = s.text;
      break;
    }}
  }}
  if (!subText && active.subtitles.length > 0 && frameIdx >= active.subtitles[active.subtitles.length - 1].startFrame) {{
    subText = active.subtitles[active.subtitles.length - 1].text;
  }}
  subPill.textContent = subText;
  subPill.style.display = subText ? 'block' : 'none';
}};

window.__renderFrame(0);
</script>
</body>
</html>
"""


def _build_steps_data(
    topic: Any,
    beat_durs: list[float],
    cover_sec: float,
    split_subtitles_fn: Any,
    is_landscape: bool,
) -> tuple[list[dict[str, Any]], list[float]]:
    steps_data: list[dict[str, Any]] = []
    sfx_times: list[float] = []
    total_pages = len(topic.beats)
    sub_max_chars = 48 if is_landscape else 34
    cursor_sec = cover_sec

    for p_idx, (beat, dur) in enumerate(zip(topic.beats, beat_durs)):
        beat.duration = dur
        all_subs = split_subtitles_fn(beat.spoken_script, max_chars=sub_max_chars)
        mid_sub = max(1, len(all_subs) // 2) if len(all_subs) >= 2 else len(all_subs)
        sub_groups = [all_subs[:mid_sub], all_subs[mid_sub:]]
        # Keep each beat crisp with 1-2 clean visual phases
        fracs = (0.48, 0.52)
        for s_idx, frac in enumerate(fracs):
            step_dur = dur * frac
            step_start = cursor_sec
            step_end = cursor_sec + step_dur
            mode = _choose_scene_mode(beat, p_idx, total_pages, s_idx)

            subs = sub_groups[s_idx] or all_subs
            sub_spans: list[dict[str, Any]] = []
            if subs:
                weights = [max(4, len(x)) for x in subs]
                w_sum = sum(weights)
                sc = step_start
                for k, stxt in enumerate(subs):
                    se = step_end if k == len(subs) - 1 else sc + step_dur * (weights[k] / w_sum)
                    sub_spans.append({
                        "startFrame": int(round(sc * RENDER_FPS)),
                        "endFrame": int(round(se * RENDER_FPS)),
                        "text": stxt,
                    })
                    sc = se

            steps_data.append({
                "beat": beat,
                "pageIdx": p_idx,
                "totalPages": total_pages,
                "stepIdx": s_idx,
                "startFrame": int(round(step_start * RENDER_FPS)),
                "endFrame": int(round(step_end * RENDER_FPS)),
                "mode": mode,
                "subtitles": sub_spans,
            })
            if s_idx == 0:
                sfx_times.append(step_start)
            cursor_sec = step_end

    return steps_data, sfx_times


def render_studio_explainer(
    topic: Any,
    beat_audios: list[Path],
    bgm_path: Path,
    output_mp4: Path,
    work_dir: Path,
    *,
    force_aspect: str | None = None,
    source_name: str = "คิดให้คุ้ม",
) -> tuple[Path, int, int, str, float]:
    """Renders Full-Bleed Newsroom Yellow-Highlighter Explainer MP4.

    Returns ``(output_mp4, width, height, aspect_ratio, total_duration_sec)``.
    """
    from engine.whiteboard_renderer import (
        _generate_pencil_sfx,
        _load_font_css,
        _probe_duration,
        _split_subtitles,
        find_chrome_executable,
    )

    work_dir.mkdir(parents=True, exist_ok=True)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    concat_list = work_dir / "voice_concat.txt"
    beat_durs: list[float] = []
    with open(concat_list, "w", encoding="utf-8") as cf:
        for ba in beat_audios:
            beat_durs.append(_probe_duration(ba))
            cf.write(f"file '{ba.resolve()}'\n")

    voice_wav = work_dir / "voice_full.wav"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-ar", str(AUDIO_SAMPLE_RATE), "-ac", "2",
            str(voice_wav),
        ],
        check=True,
    )
    total_dur = _probe_duration(voice_wav) + COVER_HOLD_SEC

    width, height, aspect = resolve_video_dimensions(total_dur, force_aspect=force_aspect)
    is_land = aspect == "16:9"
    logger.info(
        "Newsroom full-bleed aspect ratio: %s (%dx%d) for duration %.1fs",
        aspect, width, height, total_dur,
    )

    steps_data, sfx_times = _build_steps_data(topic, beat_durs, COVER_HOLD_SEC, _split_subtitles, is_land)

    sfx_wav = work_dir / "studio_tick.wav"
    _generate_pencil_sfx(sfx_wav)
    mix_wav = work_dir / "mixed_audio.wav"

    delay_voice_ms = int(round(COVER_HOLD_SEC * 1000))
    filter_parts = [
        f"[0:a]adelay={delay_voice_ms}|{delay_voice_ms},aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume=1.0[speech]",
        f"[1:a]atrim=0:{total_dur:.3f},aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume=0.06[bgm]",
    ]
    mix_inputs = ["[speech]", "[bgm]"]
    sfx_triggers = sfx_times[:10]
    if sfx_triggers:
        splits = "".join(f"[s{i}]" for i in range(len(sfx_triggers)))
        filter_parts.append(f"[2:a]asplit={len(sfx_triggers)}{splits}")
        for i, ts in enumerate(sfx_triggers):
            delay_ms = max(0, int(ts * 1000))
            filter_parts.append(f"[s{i}]adelay={delay_ms}|{delay_ms},volume=0.16[sd{i}]")
            mix_inputs.append(f"[sd{i}]")
    filter_parts.append(
        f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:normalize=0,alimiter=limit=0.95[aout]"
    )
    mix_cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(voice_wav),
        "-stream_loop", "-1", "-i", str(bgm_path),
    ]
    if sfx_triggers:
        mix_cmd.extend(["-i", str(sfx_wav)])
    mix_cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[aout]",
        "-ar", str(AUDIO_SAMPLE_RATE), "-ac", "2",
        str(mix_wav),
    ])
    subprocess.run(mix_cmd, check=True)

    total_frames = max(1, int(round(total_dur * RENDER_FPS)))
    cover_frames = int(round(COVER_HOLD_SEC * RENDER_FPS))
    html_doc = build_studio_html_document(
        topic=topic,
        steps_data=steps_data,
        total_frames=total_frames,
        cover_frames=cover_frames,
        width=width,
        height=height,
        aspect=aspect,
        font_css=_load_font_css(),
        source_name=source_name,
    )
    html_path = work_dir / "studio_scene.html"
    html_path.write_text(html_doc, encoding="utf-8")

    chrome_bin = find_chrome_executable()
    ffmpeg_cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(RENDER_FPS), "-i", "-",
        "-i", str(mix_wav),
        "-r", str(FPS),
        "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.0",
        "-vf", "format=yuv420p", "-pix_fmt", "yuv420p",
        "-preset", "veryfast", "-crf", "20",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", "-movflags", "+faststart",
        str(output_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=chrome_bin,
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            page.evaluate("() => document.fonts.ready")
            for f in range(total_frames):
                page.evaluate("idx => window.__renderFrame(idx)", f)
                proc.stdin.write(page.screenshot(type="jpeg", quality=90))
                if f % 120 == 0 or f == total_frames - 1:
                    logger.info("Newsroom render progress (%s): %d/%d frames", aspect, f + 1, total_frames)
            browser.close()
    finally:
        proc.stdin.close()

    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg encode failed ({ret}): {stderr_bytes.decode('utf-8', errors='replace')[-600:]}")
    if not output_mp4.is_file() or output_mp4.stat().st_size < 100_000:
        raise RuntimeError(f"Newsroom render failed for {output_mp4}")

    logger.info(
        "Verified Full-Bleed Newsroom MP4 (%s %dx%d): %s (%d bytes, %.1fs)",
        aspect, width, height, output_mp4, output_mp4.stat().st_size, total_dur,
    )
    return output_mp4, width, height, aspect, total_dur
