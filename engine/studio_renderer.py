"""Studio Documentary Explainer Renderer (MikeDev115 TH-inspired Navy & Whiteboard style).

Automatically adapts aspect ratio strictly by video duration:
- Duration < 180s (< 3 min)  -> 9:16 portrait  (1080x1920, Reels / YouTube Shorts)
- Duration >= 180s (>= 3 min) -> 16:9 landscape (1920x1080, YouTube / FB Video)

Visual language:
- Deep navy-blue studio backdrop with softly blurred bookshelves & warm desk lamp glow
- Consistent 2D illustrated host avatar ("คิดให้คุ้ม") with gentle breathing & pose swaps
- Crisp white dotted-grid whiteboard panel with navy marker headings & soft highlight sweeps
- Clean 2-column side-by-side comparison cards for VS / contrast beats
- Framed real evidence photos with unobtrusive bottom-left source attribution pills
- Calm, non-bouncing bottom-center dark translucent subtitle pill (Thai word-safe)
"""
from __future__ import annotations

import base64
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

LONGFORM_THRESHOLD_SEC = 180.0  # >= 3 minutes -> 16:9 landscape; < 3 minutes -> 9:16 vertical
PORTRAIT_DIMS = (1080, 1920)
LANDSCAPE_DIMS = (1920, 1080)

RENDER_FPS = 24
FPS = 30
COVER_HOLD_SEC = 0.50
AUDIO_SAMPLE_RATE = 48000

_BEAT_CHAPTER_LABELS: dict[str, str] = {
    "hook": "เปิดเรื่อง",
    "mechanism": "แยกข้อเท็จจริง",
    "warning": "จุดที่ต้องระวัง",
    "math": "เทียบตัวเลขจริง",
    "checklist": "สรุป & เช็กลิสต์",
}

_BEAT_POSES: dict[str, tuple[str, str]] = {
    "hook": ("thinking", "shocked"),
    "mechanism": ("explain", "pointing"),
    "warning": ("warning", "thinking"),
    "math": ("pointing", "explain"),
    "checklist": ("excited", "explain"),
}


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
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def _is_vs_beat(beat: Any, topic_title: str) -> bool:
    combined = f"{beat.title} {beat.subtitle} {' '.join(beat.callouts or [])}".lower()
    has_vs = bool(re.search(r"\bvs\b|เทียบ|ฝั่ง\s*a|ฝั่งแรก|ฝั่งที่สอง", combined))
    if has_vs and len(beat.callouts or []) >= 2:
        return True
    if beat.beat_id == "math" and ("vs" in topic_title.lower() or "เท่ากัน" in topic_title) and len(beat.callouts or []) >= 2:
        return True
    return False


def _choose_scene_mode(beat: Any, topic_title: str, step_idx: int) -> str:
    """Chooses calm visual mode per beat step: photo evidence, 2-col split comparison, or dotted whiteboard."""
    has_photo = bool(beat.photo_path and Path(beat.photo_path).is_file())
    if _is_vs_beat(beat, topic_title) and (step_idx == 1 or not has_photo):
        return "split"
    if has_photo and step_idx == 0 and beat.beat_id in ("hook", "mechanism", "warning"):
        return "evidence"
    if has_photo and beat.beat_id == "hook":
        return "evidence"
    return "whiteboard"


def _split_col_pair(callout_text: str, fallback_label: str) -> tuple[str, str]:
    txt = str(callout_text or "").strip()
    # Strip leading emoji/bullet markers for clean header text
    txt_clean = re.sub(r"^(?:[•●▪]\s*|[-–—]\s+|\d{1,2}[.)]\s+)", "", txt).strip() or txt
    if ":" in txt_clean:
        head, body = txt_clean.split(":", 1)
        if 2 <= len(head.strip()) <= 26 and body.strip():
            return _clean_text(head.strip(), 26), _clean_text(body.strip(), 92)
    return fallback_label, _clean_text(txt_clean, 92)


def _render_panel_inner_html(
    beat: Any,
    topic_title: str,
    mode: str,
    step_idx: int,
    chapter_num: int,
    total_chapters: int,
    source_name: str,
) -> str:
    chapter_name = _BEAT_CHAPTER_LABELS.get(beat.beat_id, f"ช่วงที่ {chapter_num}")
    b_title = html.escape(_clean_text(beat.title, 48))
    b_sub = html.escape(_clean_text(beat.subtitle, 68))
    callouts = [str(c).strip() for c in (beat.callouts or []) if str(c).strip()]

    if mode == "evidence" and beat.photo_path and Path(beat.photo_path).is_file():
        img_uri = _b64_image_data_uri(Path(beat.photo_path))
        credit = html.escape(_clean_text(beat.photo_caption or source_name or "คิดให้คุ้ม", 48))
        note_html = "".join(
            f'<div class="ev-point"><span class="ev-dot"></span><span>{html.escape(_clean_text(c, 74))}</span></div>'
            for c in callouts[: (1 if step_idx == 0 else 2)]
        )
        return f"""
        <div class="panel-card evidence-card">
          <div class="ev-header">
            <span class="ev-chip">{chapter_num:02d}/{total_chapters:02d} · {html.escape(chapter_name)}</span>
            <h2 class="ev-title">{b_title}</h2>
          </div>
          <div class="ev-media">
            <img src="{img_uri}" alt="{b_title}" />
            <div class="source-pill">ภาพ/ข้อมูล: {credit}</div>
          </div>
          <div class="ev-footer">
            <div class="ev-sub">{b_sub}</div>
            <div class="ev-points">{note_html}</div>
          </div>
        </div>
        """

    if mode == "split" and len(callouts) >= 2:
        left_head, left_body = _split_col_pair(callouts[0], "ฝั่ง A / แบบเดิม")
        right_head, right_body = _split_col_pair(callouts[1], "ฝั่ง B / ทางเลือก")
        extra_html = ""
        if len(callouts) >= 3:
            extra_html = f'<div class="split-takeaway">สรุปจุดต่าง: {html.escape(_clean_text(callouts[2], 95))}</div>'
        return f"""
        <div class="panel-card split-card">
          <div class="split-topbar">
            <span class="wb-chip dark-chip">{chapter_num:02d}/{total_chapters:02d} · เปรียบเทียบชัดๆ</span>
            <span class="split-maintitle">{b_title}</span>
          </div>
          <div class="split-subtitle">{b_sub}</div>
          <div class="split-cols">
            <div class="split-col col-a reveal-item" data-reveal="0">
              <div class="col-head head-a">{html.escape(left_head)}</div>
              <div class="col-body">{html.escape(left_body)}</div>
            </div>
            <div class="split-divider">VS</div>
            <div class="split-col col-b reveal-item" data-reveal="1">
              <div class="col-head head-b">{html.escape(right_head)}</div>
              <div class="col-body">{html.escape(right_body)}</div>
            </div>
          </div>
          {extra_html}
          <div class="source-pill light-pill">วิเคราะห์โดย: {html.escape(_clean_text(source_name or 'คิดให้คุ้ม', 36))}</div>
        </div>
        """

    # Default: Clean dotted-grid whiteboard (MikeDev115 TH signature board)
    visible_callouts = callouts[:3]
    if step_idx == 0 and len(visible_callouts) > 2:
        visible_callouts = visible_callouts[:2]
    items_html = []
    for idx, c in enumerate(visible_callouts):
        marker_cls = "hl-blue" if idx % 2 == 0 else "hl-amber"
        items_html.append(
            f'<div class="wb-row reveal-item" data-reveal="{idx}">'
            f'<div class="wb-bullet"></div>'
            f'<div class="wb-text"><span class="wb-marker {marker_cls}"></span>{html.escape(_clean_text(c, 84))}</div>'
            f'</div>'
        )
    if not items_html and b_sub:
        items_html.append(
            f'<div class="wb-row reveal-item" data-reveal="0">'
            f'<div class="wb-bullet"></div>'
            f'<div class="wb-text"><span class="wb-marker hl-blue"></span>{b_sub}</div>'
            f'</div>'
        )
    key_pill_match = re.search(r"([+−-]?\d[\d,]*(?:\.\d+)?\s*(?:(?:ล้าน|แสน|หมื่น|พัน)\s*บาท|บาท|%|ล้าน|แสน|หมื่น|พัน|ปี|เดือน|เท่า|กม\.))", f"{beat.title} {beat.subtitle} {' '.join(callouts)}")
    board, label = {
        "warning": ("risk", "ข้อควรระวัง"),
        "checklist": ("check", "ก่อนตัดสินใจ"),
        "math": ("numbers", "วิธีคิด"),
        "mechanism": ("context", "ผลกระทบ"),
    }.get(beat.beat_id, ("intro", "ประเด็นหลัก"))
    key_stat_html = (
        f'<div class="wb-stat-badge">ตัวเลขสำคัญ: <strong>{html.escape(key_pill_match.group(1))}</strong></div>'
        if key_pill_match
        else ""
    )
    return f"""
    <div class="panel-card whiteboard-card board-{board}">
      <div class="wb-head">
        <span class="wb-chip">{chapter_num:02d}/{total_chapters:02d} · {html.escape(chapter_name)}</span>
        <span class="wb-brand-tag">{label}</span>
      </div>
      <h2 class="wb-title">{b_title}</h2>
      <div class="wb-rule"></div>
      <div class="wb-subtitle">{b_sub}</div>
      {key_stat_html}
      <div class="wb-items">{''.join(items_html)}</div>
      <div class="source-pill wb-source-pill">ที่มา: {html.escape(_clean_text(source_name or 'คิดให้คุ้ม (วิเคราะห์เชิงตัวเลข)', 40))}</div>
    </div>
    """


def _build_studio_cover_html(
    topic: Any,
    mascots: dict[str, str],
    width: int,
    height: int,
    aspect: str,
) -> str:
    is_land = aspect == "16:9"
    mascot_uri = mascots.get("explain") or mascots.get("pointing") or next(iter(mascots.values()), "")
    mascot_tag = f'<img class="cover-host" src="{mascot_uri}" alt="host" />' if mascot_uri else ""
    cat = html.escape(_clean_text(topic.category or "วิเคราะห์เจาะลึก", 30))
    title = html.escape(_clean_text(topic.title, 62))
    summary = html.escape(_clean_text(topic.summary, 92))
    badge_txt = "16:9 · เจาะลึกเต็มรูปแบบ" if is_land else "9:16 · สรุปกระชับเข้าใจง่าย"
    return f"""
    <div id="coverOverlay" class="cover-overlay {'cover-land' if is_land else 'cover-port'}">
      <div class="studio-bg"></div>
      <div class="studio-shelves"></div>
      <div class="studio-lamp"></div>
      <div class="cover-inner">
        <div class="cover-left">
          <div class="cover-kicker">{cat} · {badge_txt}</div>
          <h1 class="cover-title">{title}</h1>
          <div class="cover-rule"></div>
          <p class="cover-sub">{summary}</p>
          <div class="cover-cta">คิดให้คุ้ม · เล่าด้วยข้อเท็จจริงและตัวเลขจริง</div>
        </div>
        <div class="cover-right">{mascot_tag}</div>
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
    mascots: dict[str, str],
    source_name: str = "คิดให้คุ้ม",
) -> str:
    """Builds self-contained HTML document for the MikeDev115 TH-style Navy/White studio explainer."""
    is_land = aspect == "16:9"
    cover_html = _build_studio_cover_html(topic, mascots, width, height, aspect)

    scenes_html_parts: list[str] = []
    for idx, st in enumerate(steps_data):
        inner = _render_panel_inner_html(
            beat=st["beat"],
            topic_title=topic.title,
            mode=st["mode"],
            step_idx=st["stepIdx"],
            chapter_num=st["pageIdx"] + 1,
            total_chapters=st["totalPages"],
            source_name=source_name,
        )
        scenes_html_parts.append(f'<div id="scene_{idx}" class="scene-layer">{inner}</div>')

    mascot_imgs_html = "".join(
        f'<img id="host_{k}" class="host-img" src="{uri}" />'
        for k, uri in mascots.items()
    )

    timeline_json = json.dumps(
        [
            {
                "idx": i,
                "startFrame": s["startFrame"],
                "endFrame": s["endFrame"],
                "pose": s["pose"],
                "chapterText": f"{s['pageIdx']+1:02d}/{s['totalPages']:02d} · {_BEAT_CHAPTER_LABELS.get(s['beat'].beat_id, 'สรุป')}",
                "subtitles": s["subtitles"],
                "mode": s["mode"],
            }
            for i, s in enumerate(steps_data)
        ],
        ensure_ascii=False,
    )

    # Adaptive layout CSS (16:9 landscape mirrors MikeDev115 TH; 9:16 portrait respects Reels/Shorts safe zones)
    if is_land:
        layout_css = """
.topbar { top: 28px; left: 56px; right: 56px; }
.panel-slot { left: 56px; top: 108px; width: 1180px; height: 730px; }
.host-wrap { right: 16px; bottom: 18px; width: 650px; height: 700px; }
.host-img { width: 100%; height: 100%; object-position: bottom center; }
.subtitle-wrap { bottom: 44px; left: 60px; right: 60px; }
.subtitle-pill { font-size: 36px; max-width: 1480px; padding: 14px 36px; }
.wb-title { font-size: 48px; }
.wb-subtitle { font-size: 28px; }
.wb-text { font-size: 31px; }
.ev-title { font-size: 38px; }
.ev-media { height: 430px; }
.split-maintitle { font-size: 34px; }
.col-head { font-size: 28px; }
.col-body { font-size: 30px; }
.split-takeaway { font-size: 26px; }
.progress-track { bottom: 0; height: 6px; }
"""
    else:
        layout_css = """
.topbar { top: 82px; left: 52px; right: 52px; }
.panel-slot { left: 52px; top: 158px; width: 976px; height: 760px; }
.host-wrap { left: 50%; margin-left: -260px; bottom: 290px; width: 520px; height: 530px; }
.host-img { width: 100%; height: 100%; object-position: bottom center; }
.subtitle-wrap { top: 952px; left: 52px; right: 52px; }
.subtitle-pill { font-size: 35px; max-width: 960px; padding: 14px 30px; }
.wb-title { font-size: 48px; }
.wb-subtitle { font-size: 29px; }
.wb-text { font-size: 33px; }
.ev-title { font-size: 36px; }
.ev-media { height: 420px; }
.split-maintitle { font-size: 30px; }
.split-cols { flex-direction: column; gap: 16px; }
.split-divider { width: 72px; height: 40px; align-self: center; font-size: 20px; }
.col-head { font-size: 26px; }
.col-body { font-size: 27px; }
.split-takeaway { font-size: 24px; }
.progress-track { bottom: 0; height: 8px; }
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
  background: #08182C; font-family: 'SubMedium', 'Kanit', sans-serif; color: #F8FAFC;
}}
.stage {{ position: relative; width: {width}px; height: {height}px; overflow: hidden; background: #08182C; }}

/* Deep Navy Bookshelf Studio Backdrop (MikeDev115 TH aesthetic) */
.studio-bg {{
  position: absolute; inset: 0;
  background:
    radial-gradient(circle at 14% 22%, rgba(254, 240, 199, 0.20) 0%, rgba(254, 240, 199, 0.0) 36%),
    radial-gradient(circle at 82% 70%, rgba(37, 99, 235, 0.18) 0%, rgba(8, 24, 44, 0.0) 48%),
    linear-gradient(145deg, #091B33 0%, #0E294B 52%, #071527 100%);
}}
.studio-shelves {{
  position: absolute; inset: 0; pointer-events: none; opacity: 0.26;
  background:
    repeating-linear-gradient(to bottom, transparent 0px, transparent 142px, rgba(148,163,184,0.34) 143px, rgba(15,23,42,0.70) 154px),
    repeating-linear-gradient(to right,
      rgba(59,130,246,0.16) 0px, rgba(59,130,246,0.16) 24px,
      transparent 24px, transparent 34px,
      rgba(226,232,240,0.14) 34px, rgba(226,232,240,0.14) 56px,
      transparent 56px, transparent 68px,
      rgba(30,58,138,0.22) 68px, rgba(30,58,138,0.22) 102px,
      transparent 102px, transparent 118px);
  filter: blur(2px);
}}
.studio-lamp {{
  position: absolute; left: 4%; top: 14%; width: 220px; height: 220px; border-radius: 50%;
  background: radial-gradient(circle, rgba(255,247,220,0.36) 0%, rgba(255,235,175,0.10) 48%, rgba(255,235,175,0) 72%);
  pointer-events: none;
}}

/* Top bar */
.topbar {{
  position: absolute; display: flex; align-items: center; justify-content: space-between;
  z-index: 20;
}}
.brand-pill {{
  display: inline-flex; align-items: center; gap: 10px;
  padding: 10px 22px; border-radius: 999px;
  background: rgba(9, 23, 42, 0.78); border: 1.5px solid rgba(148, 163, 184, 0.34);
  font-family: 'SubBold', sans-serif; font-size: 24px; color: #F8FAFC;
  backdrop-filter: blur(6px);
}}
.brand-dot {{ width: 12px; height: 12px; border-radius: 50%; background: #38BDF8; }}
.chapter-pill {{
  padding: 9px 20px; border-radius: 999px;
  background: rgba(30, 58, 138, 0.72); border: 1.5px solid rgba(147, 197, 253, 0.36);
  font-size: 22px; font-weight: 500; color: #E0F2FE;
}}

/* Main panel slot */
.panel-slot {{ position: absolute; z-index: 15; }}
.scene-layer {{ position: absolute; inset: 0; opacity: 0; transition: none; }}
.panel-card {{
  position: relative; width: 100%; height: 100%; border-radius: 28px;
  box-shadow: 0 28px 70px rgba(2, 6, 23, 0.55); overflow: hidden;
  display: flex; flex-direction: column;
}}

/* Dotted-Grid Whiteboard */
.whiteboard-card {{
  background-color: #FFFFFF;
  background-image: radial-gradient(rgba(30, 58, 138, 0.17) 1.8px, transparent 1.8px);
  background-size: 30px 30px;
  border: 3px solid #CBD5E1;
  padding: 36px 42px 68px 42px;
  color: #0F172A;
}}
.wb-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 28px; }}
.wb-chip {{
  display: inline-block; padding: 7px 18px; border-radius: 999px;
  background: #EFF6FF; border: 1.5px solid #BFDBFE;
  color: #1E3A8A; font-family: 'SubBold', sans-serif; font-size: 21px;
}}
.wb-brand-tag {{ font-family: 'HandBold', sans-serif; font-size: 22px; color: #64748B; }}
.wb-title {{
  font-family: 'HandBold', 'SubBold', sans-serif; line-height: 1.38; color: #0B2545;
  margin-bottom: 14px; padding-top: 4px;
}}
.wb-rule {{ width: 110px; height: 6px; border-radius: 4px; background: #1D4ED8; margin-bottom: 16px; }}
.wb-subtitle {{ color: #334155; font-family: 'SubMedium', sans-serif; line-height: 1.42; margin-bottom: 20px; }}
.wb-stat-badge {{
  align-self: flex-start; margin-bottom: 22px; padding: 10px 22px; border-radius: 14px;
  background: #FEF9C3; border: 2px solid #EAB308; color: #713F12; font-size: 24px;
}}
.wb-stat-badge strong {{ font-family: 'SubBold', sans-serif; color: #0F172A; }}
.wb-items {{ display: flex; flex-direction: column; gap: 22px; margin-top: 6px; }}
.wb-row {{
  display: flex; align-items: flex-start; gap: 16px;
  opacity: 0; transform: translateY(14px);
}}
.wb-bullet {{
  width: 14px; height: 14px; border-radius: 50%; background: #1E3A8A;
  margin-top: 16px; flex-shrink: 0;
}}
.wb-text {{
  position: relative; z-index: 1; font-family: 'HandSemi', 'SubMedium', sans-serif;
  line-height: 1.44; color: #0F172A; padding: 6px 14px; border-radius: 10px;
}}
.wb-marker {{
  position: absolute; left: 0; top: 4px; bottom: 4px; width: 0%; z-index: -1; border-radius: 8px;
}}
.hl-blue {{ background: rgba(191, 219, 254, 0.72); }}
.hl-amber {{ background: rgba(254, 240, 138, 0.75); }}

/* Evidence Photo Card */
.evidence-card {{ background: #F8FAFC; border: 3px solid #E2E8F0; color: #0F172A; }}
.ev-header {{ padding: 24px 32px 14px 32px; background: #FFFFFF; border-bottom: 2px solid #E2E8F0; }}
.ev-chip {{
  display: inline-block; padding: 5px 16px; border-radius: 999px;
  background: #0F172A; color: #E2E8F0; font-size: 19px; margin-bottom: 8px;
}}
.ev-title {{ font-family: 'SubBold', sans-serif; color: #0B2545; line-height: 1.25; }}
.ev-media {{ position: relative; width: 100%; overflow: hidden; background: #0F172A; flex-shrink: 0; }}
.ev-media img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.ev-footer {{ padding: 20px 32px 26px 32px; display: flex; flex-direction: column; gap: 12px; flex: 1; }}
.ev-sub {{ font-size: 24px; color: #1E293B; line-height: 1.38; font-family: 'SubBold', sans-serif; }}
.ev-points {{ display: flex; flex-direction: column; gap: 8px; }}
.ev-point {{ display: flex; align-items: flex-start; gap: 12px; font-size: 22px; color: #334155; line-height: 1.38; }}
.ev-dot {{ width: 10px; height: 10px; border-radius: 50%; background: #2563EB; margin-top: 11px; flex-shrink: 0; }}

/* 2-Column Split Comparison Card */
.split-card {{ background: #FFFFFF; border: 3px solid #CBD5E1; color: #0F172A; padding-bottom: 62px; }}
.split-topbar {{
  background: #0B2545; color: #FFFFFF; padding: 22px 32px;
  display: flex; align-items: center; gap: 18px; flex-wrap: wrap;
}}
.dark-chip {{ background: rgba(56,189,248,0.18); border: 1.5px solid #38BDF8; color: #E0F2FE; }}
.split-maintitle {{ font-family: 'SubBold', sans-serif; color: #FFFFFF; line-height: 1.25; }}
.split-subtitle {{ padding: 18px 32px 8px 32px; font-size: 24px; color: #334155; }}
.split-cols {{
  display: flex; align-items: center; gap: 22px; padding: 20px 32px; flex: 1;
}}
.split-col {{
  flex: 1; min-height: 330px; border-radius: 22px; border: 2px solid #CBD5E1; overflow: hidden;
  display: flex; flex-direction: column; background: #F8FAFC;
  opacity: 0; transform: translateY(14px);
}}
.col-head {{ padding: 18px 24px; font-family: 'SubBold', sans-serif; color: #FFFFFF; }}
.head-a {{ background: #1E3A8A; }}
.head-b {{ background: #0F766E; }}
.col-body {{
  padding: 28px 26px; line-height: 1.50; color: #0F172A; font-family: 'SubMedium', sans-serif;
  flex: 1; display: flex; align-items: center;
}}
.split-divider {{
  width: 60px; align-self: center; text-align: center;
  padding: 10px 0; border-radius: 999px; background: #0F172A; color: #FDE047;
  font-family: 'SubBold', sans-serif; font-size: 22px; flex-shrink: 0;
}}
.split-takeaway {{
  margin: 6px 32px 0 32px; padding: 16px 22px; border-radius: 14px;
  background: #FEF9C3; border: 2px solid #EAB308; color: #713F12;
  font-family: 'SubBold', sans-serif; line-height: 1.38;
}}

/* Unobtrusive bottom-left source attribution pill (MikeDev115 TH signature) */
.source-pill {{
  position: absolute; left: 20px; bottom: 18px; z-index: 10;
  padding: 6px 16px; border-radius: 999px;
  background: rgba(15, 23, 42, 0.78); color: #E2E8F0;
  font-size: 18px; font-family: 'SubMedium', sans-serif; letter-spacing: 0.2px;
}}
.wb-source-pill, .light-pill {{ background: rgba(15, 23, 42, 0.86); color: #F1F5F9; }}

/* 2D Host Avatar */
.host-wrap {{ position: absolute; z-index: 16; pointer-events: none; display: flex; align-items: flex-end; justify-content: center; }}
.host-img {{
  position: absolute; bottom: 0; max-width: 100%; max-height: 100%; object-fit: contain;
  opacity: 0; filter: drop-shadow(0 18px 36px rgba(2, 6, 23, 0.65));
}}

/* Clean non-bouncing Subtitle Pill */
.subtitle-wrap {{ position: absolute; display: flex; justify-content: center; z-index: 30; pointer-events: none; }}
.subtitle-pill {{
  background: rgba(8, 20, 38, 0.86); color: #FFFFFF;
  border: 1.5px solid rgba(148, 163, 184, 0.28);
  border-radius: 16px; line-height: 1.38; text-align: center;
  font-family: 'SubMedium', sans-serif;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.40);
}}

/* Subtle progress track */
.progress-track {{ position: absolute; left: 0; right: 0; background: rgba(255,255,255,0.12); z-index: 35; }}
.progress-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, #38BDF8, #FDE047); }}

/* Frame-0 Cover Overlay */
.cover-overlay {{ position: absolute; inset: 0; z-index: 50; display: flex; align-items: center; justify-content: center; }}
.cover-inner {{
  position: relative; z-index: 2; width: 100%; height: 100%;
  display: flex; align-items: center; justify-content: space-between; gap: 36px;
}}
.cover-land .cover-inner {{ padding: 80px 100px; flex-direction: row; }}
.cover-port .cover-inner {{ padding: 140px 72px 120px 72px; flex-direction: column; justify-content: center; text-align: center; }}
.cover-left {{ flex: 1; display: flex; flex-direction: column; gap: 24px; }}
.cover-port .cover-left {{ align-items: center; flex: none; }}
.cover-kicker {{
  display: inline-block; padding: 10px 24px; border-radius: 999px;
  background: rgba(56,189,248,0.18); border: 2px solid #38BDF8;
  color: #E0F2FE; font-family: 'SubBold', sans-serif; font-size: 26px; width: fit-content;
}}
.cover-title {{ font-family: 'SubBold', sans-serif; color: #FFFFFF; line-height: 1.22; }}
.cover-land .cover-title {{ font-size: 72px; }}
.cover-port .cover-title {{ font-size: 64px; }}
.cover-rule {{ width: 140px; height: 8px; border-radius: 5px; background: #FDE047; }}
.cover-sub {{ font-size: 30px; color: #CBD5E1; line-height: 1.44; max-width: 820px; }}
.cover-cta {{
  margin-top: 8px; padding: 12px 26px; border-radius: 999px;
  background: #FFFFFF; color: #0B2545; font-family: 'SubBold', sans-serif; font-size: 24px; width: fit-content;
}}
.cover-right {{ display: flex; align-items: flex-end; justify-content: center; }}
.cover-land .cover-right {{ width: 640px; height: 680px; }}
.cover-port .cover-right {{ width: 520px; height: 540px; margin-top: 12px; }}
.cover-host {{ width: 100%; height: 100%; object-fit: contain; object-position: bottom center; filter: drop-shadow(0 24px 48px rgba(0,0,0,0.65)); }}

{layout_css}
.board-risk .wb-chip, .board-risk .wb-rule, .board-risk .wb-bullet {{ background: #9f341b; color: white; }}
.board-risk .wb-row {{ border-left: 5px solid #c3532b; padding-left: 12px; }}
.board-check .wb-chip, .board-check .wb-rule {{ background: #05634f; color: white; }}
.board-check .wb-bullet {{ border-radius: 3px; background: white; border: 3px solid #05634f; }}
.board-numbers .wb-stat-badge, .board-numbers .wb-stat-badge strong {{ background: #102d50; color: #fff3bc; font-variant-numeric: tabular-nums; }}
</style>
</head>
<body>
<div class="stage">
  <div class="studio-bg"></div>
  <div class="studio-shelves"></div>
  <div class="studio-lamp"></div>

  <div class="topbar">
    <div class="brand-pill"><span class="brand-dot"></span>คิดให้คุ้ม</div>
    <div id="chapterPill" class="chapter-pill">01/05 · เปิดเรื่อง</div>
  </div>

  <div class="panel-slot">
    {''.join(scenes_html_parts)}
  </div>

  <div id="hostWrap" class="host-wrap">
    {mascot_imgs_html}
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
const chapterPill = document.getElementById('chapterPill');
const subPill = document.getElementById('subtitlePill');
const hostWrap = document.getElementById('hostWrap');
const progressFill = document.getElementById('progressFill');
const scenes = TIMELINE.map((_, i) => document.getElementById('scene_' + i));
const hostImgs = Array.from(document.querySelectorAll('.host-img'));

window.__renderFrame = function(frameIdx) {{
  const pct = Math.max(0, Math.min(100, (frameIdx / Math.max(1, TOTAL_FRAMES - 1)) * 100));
  progressFill.style.width = pct.toFixed(2) + '%';

  if (frameIdx < COVER_FRAMES) {{
    coverEl.style.display = 'flex';
    subPill.style.display = 'none';
    return;
  }}
  coverEl.style.display = 'none';

  let active = TIMELINE[0];
  for (let i = 0; i < TIMELINE.length; i++) {{
    if (frameIdx >= TIMELINE[i].startFrame) active = TIMELINE[i];
  }}
  chapterPill.textContent = active.chapterText;

  scenes.forEach((sc, i) => {{
    if (!sc) return;
    const isAct = (i === active.idx);
    sc.style.opacity = isAct ? '1' : '0';
    if (isAct) {{
      const elapsed = Math.max(0, frameIdx - active.startFrame);
      const dur = Math.max(1, active.endFrame - active.startFrame);
      const reveals = sc.querySelectorAll('.reveal-item');
      reveals.forEach((el, rIdx) => {{
        const startAt = rIdx * Math.min(16, Math.floor(dur * 0.20));
        const t = Math.max(0, Math.min(1, (elapsed - startAt) / 14));
        el.style.opacity = t.toFixed(2);
        el.style.transform = `translateY(${{((1 - t) * 14).toFixed(1)}}px)`;
        const marker = el.querySelector('.wb-marker');
        if (marker) {{
          const mT = Math.max(0, Math.min(1, (elapsed - startAt - 6) / 18));
          marker.style.width = (mT * 100).toFixed(1) + '%';
        }}
      }});
    }}
  }});

  // Host avatar pose + subtle natural breathing motion
  hostImgs.forEach((img) => {{
    img.style.opacity = (img.id === 'host_' + active.pose) ? '1' : '0';
  }});
  const breatheY = Math.sin(frameIdx * 0.09) * 3.5;
  hostWrap.style.transform = `translateY(${{breatheY.toFixed(2)}}px)`;

  // Clean non-bouncing subtitles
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
        poses = _BEAT_POSES.get(beat.beat_id, ("explain", "pointing"))
        # Two calm visual steps per beat (clean cut halfway)
        fracs = (0.48, 0.52)
        for s_idx, frac in enumerate(fracs):
            step_dur = dur * frac
            step_start = cursor_sec
            step_end = cursor_sec + step_dur
            mode = _choose_scene_mode(beat, topic.title, s_idx)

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
                "pose": poses[s_idx % len(poses)],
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
    """Renders MikeDev115 TH-style Navy & Whiteboard Explainer MP4.

    Returns ``(output_mp4, width, height, aspect_ratio, total_duration_sec)``.
    """
    from engine.whiteboard_renderer import (
        _generate_pencil_sfx,
        _load_font_css,
        _load_mascot_data_uris,
        _probe_duration,
        _split_subtitles,
        find_chrome_executable,
    )

    work_dir.mkdir(parents=True, exist_ok=True)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    # 1. Concat beat audios & measure exact total duration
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

    # 2. Auto-select 9:16 (< 3 min) or 16:9 (>= 3 min)
    width, height, aspect = resolve_video_dimensions(total_dur, force_aspect=force_aspect)
    is_land = aspect == "16:9"
    logger.info(
        "Studio aspect ratio selected: %s (%dx%d) for total duration %.1fs (threshold=%.0fs)",
        aspect, width, height, total_dur, LONGFORM_THRESHOLD_SEC,
    )

    # 3. Build timeline & calm mixed audio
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
            filter_parts.append(f"[s{i}]adelay={delay_ms}|{delay_ms},volume=0.18[sd{i}]")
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

    # 4. Render frames via Playwright -> FFmpeg H.264 30fps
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
        mascots=_load_mascot_data_uris(),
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
                    logger.info("Studio render progress (%s): %d/%d frames", aspect, f + 1, total_frames)
            browser.close()
    finally:
        proc.stdin.close()

    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg encode failed ({ret}): {stderr_bytes.decode('utf-8', errors='replace')[-600:]}")
    if not output_mp4.is_file() or output_mp4.stat().st_size < 100_000:
        raise RuntimeError(f"Studio explainer render failed for {output_mp4}")

    logger.info(
        "Verified Studio Explainer (%s %dx%d) created: %s (%d bytes, %.1fs)",
        aspect, width, height, output_mp4, output_mp4.stat().st_size, total_dur,
    )
    return output_mp4, width, height, aspect, total_dur
