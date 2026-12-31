"""Sketch-Note Explainer Video Renderer using Playwright + Chrome Headless.

Renders 1080x1920 vertical Reels (30fps H.264 High) in the hand-drawn
digital sketch-note aesthetic:
- Textured cream paper (#F5EFE2) with Thai handwritten brush/marker fonts
- Animated white Apple Pencil stylus tracing active lines & highlights
- 2D human mascot character ("คิดให้คุ้ม" host) switching expressions per beat
- Progressive layering per page + optional taped real editorial photos (photo_card)
- Facebook Reels safe-zone burned-in cream subtitle pill
- Consistent speech track + procedural pencil SFX + warm lo-fi BGM
"""
from __future__ import annotations

import base64
import html
import json
import logging
import os
import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from playwright.sync_api import sync_playwright

from engine.sketch_icons import get_icon_svg

logger = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 1920
RENDER_FPS = 24
FPS = 30
COVER_HOLD_SEC = 0.50
AUDIO_SAMPLE_RATE = 48000

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
DOODLES_DIR = ASSETS_DIR / "doodles"
FONTS_DIR = ASSETS_DIR / "fonts"
MASCOT_DIR = ASSETS_DIR / "mascot"

PAPER_BG = "#F5EFE2"
HIGHLIGHT_YELLOW = "#F6C85F"
HIGHLIGHT_BLUE = "#A7D8E8"
HIGHLIGHT_GREEN = "#B8E0B4"
HIGHLIGHT_ORANGE = "#F28B50"
ACCENT_RED = "#D94F3D"

KHIDHAIKHUM_SLOT_THEMES: dict[str, dict[str, str]] = {
    "07:53": {  # Newsroom Yellow-Highlighter Morning Brief (matching Image 2!)
        "paper": "#0F172A",
        "paper_edge": "rgba(15,23,42,0.88)",
        "dot": "rgba(56,189,248,0.16)",
        "ribbon": "#FFE600",
        "accent": "#38BDF8",
        "hl": "#FFE600",
        "cover_bg": "linear-gradient(165deg, #0B1220 0%, #1E293B 60%, #0F172A 100%)",
        "border": "#FFE600",
        "label": "ข่าวเช้าการเงิน",
        "layout": "newsroom_yellow",
        "texture": "radial-gradient(rgba(56,189,248,0.14) 1.4px, transparent 1.4px); background-size: 28px 28px;",
        "mascot_css": "left: 65px; right: auto; bottom: 430px; width: 370px; height: 370px; transform: scaleX(-1);",
        "cover_row_css": "flex-direction: row-reverse;",
        "watermark_css": "text-align: left; padding-left: 72px; color: #38BDF8;",
    },
    "11:46": {  # เครื่องมือเว็บ คิดให้คุ้ม.online — Graph/Ledger Grid, Mascot RIGHT
        "paper": "#EEF7F4",
        "paper_edge": "rgba(176,226,214,0.56)",
        "dot": "rgba(15,118,110,0.16)",
        "ribbon": "#0F766E",
        "accent": "#0D9488",
        "hl": "#FFE600",
        "cover_bg": "linear-gradient(165deg, #ECFEFF 0%, #A7F3D0 100%)",
        "border": "#115E59",
        "label": "ตัวเลขจริง & เครื่องมือฟรี",
        "layout": "ledger_grid",
        "texture": "linear-gradient(to right, rgba(15,118,110,0.14) 1px, transparent 1px), linear-gradient(to bottom, rgba(15,118,110,0.14) 1px, transparent 1px); background-size: 42px 42px;",
        "mascot_css": "right: 78px; left: auto; bottom: 430px; width: 385px; height: 385px;",
        "cover_row_css": "flex-direction: row;",
        "watermark_css": "text-align: center;",
    },
    "15:18": {  # Afternoon Receipt Breakdown — Crisp Slate + Yellow Highlight
        "paper": "#F1F5F9",
        "paper_edge": "rgba(191,210,235,0.58)",
        "dot": "rgba(30,58,138,0.16)",
        "ribbon": "#1E3A8A",
        "accent": "#2563EB",
        "hl": "#FFE600",
        "cover_bg": "linear-gradient(165deg, #1E293B 0%, #0F172A 100%)",
        "border": "#FFE600",
        "label": "เทียบตัวเลขชัดๆ",
        "layout": "receipt_editorial",
        "texture": "repeating-linear-gradient(to bottom, transparent 0px, transparent 46px, rgba(30,58,138,0.13) 47px);",
        "mascot_css": "right: 52px; left: auto; top: 108px; bottom: auto; width: 255px; height: 255px;",
        "cover_row_css": "flex-direction: row-reverse;",
        "watermark_css": "text-align: right; padding-right: 72px;",
    },
    "17:48": {  # Evening Commute Financial Takeaway — Clean Slate Dusk
        "paper": "#F5F1FA",
        "paper_edge": "rgba(212,196,242,0.58)",
        "dot": "rgba(109,40,217,0.14)",
        "ribbon": "#6D28D9",
        "accent": "#7C3AED",
        "hl": "#FFE600",
        "cover_bg": "linear-gradient(165deg, #0F172A 0%, #312E81 100%)",
        "border": "#FFE600",
        "label": "มุมคิดให้คุ้มหลังเลิกงาน",
        "layout": "qa_center",
        "texture": "linear-gradient(to right, rgba(109,40,217,0.22) 8px, transparent 8px); background-size: 100% 100%; background-position: 36px 0;",
        "mascot_css": "left: 50%; right: auto; bottom: 455px; width: 325px; height: 325px; transform: translateX(-50%);",
        "cover_row_css": "flex-direction: column; align-items: center;",
        "watermark_css": "text-align: center;",
    },
}


def resolve_khidhaikhum_slot_theme(slot_time: str | None = None) -> dict[str, str]:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    st = (slot_time or os.environ.get("KHIDHAIKHUM_SLOT_TIME", "")).strip()
    if st in KHIDHAIKHUM_SLOT_THEMES:
        return KHIDHAIKHUM_SLOT_THEMES[st]
    now = datetime.now(ZoneInfo("Asia/Bangkok"))
    mins = now.hour * 60 + now.minute
    if mins < 10 * 60:
        return KHIDHAIKHUM_SLOT_THEMES["07:53"]
    if mins < 13 * 60 + 30:
        return KHIDHAIKHUM_SLOT_THEMES["11:46"]
    if mins < 16 * 60 + 30:
        return KHIDHAIKHUM_SLOT_THEMES["15:18"]
    return KHIDHAIKHUM_SLOT_THEMES["17:48"]


@dataclass
class ExplainerBeat:
    beat_id: str
    doodle_name: str
    title: str
    subtitle: str
    callouts: list[str]
    spoken_script: str
    marker_coords: tuple[int, int] = (820, 1150)
    audio_path: Path | None = None
    duration: float = 0.0
    photo_path: Path | None = None
    photo_caption: str = ""


@dataclass
class ExplainerTopic:
    title: str
    category: str
    summary: str
    caption: str
    beats: list[ExplainerBeat]


def find_chrome_executable() -> str:
    """Finds Google Chrome or Chromium executable on macOS or Linux."""
    env_path = os.environ.get("CHROME_PATH", "").strip()
    if env_path and (Path(env_path).is_file() or shutil.which(env_path)):
        return env_path

    mac_candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        str(Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    ]
    for c in mac_candidates:
        if Path(c).is_file():
            return c

    linux_candidates = [
        "google-chrome",
        "google-chrome-stable",
        "chromium-browser",
        "chromium",
    ]
    for c in linux_candidates:
        found = shutil.which(c)
        if found:
            return found

    raise RuntimeError(
        "Google Chrome or Chromium is required for Thai font rendering. "
        "Please install Google Chrome or set CHROME_PATH."
    )


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def _b64_file(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _load_mascot_data_uris() -> dict[str, str]:
    out: dict[str, str] = {}
    for name in ("explain", "shocked", "pointing", "thinking", "excited", "warning"):
        p = MASCOT_DIR / f"{name}.png"
        if p.is_file():
            out[name] = f"data:image/png;base64,{_b64_file(p)}"
    return out


def _load_font_css() -> str:
    font_map = [
        ("HandFont", FONTS_DIR / "Sriracha-Regular.ttf", "400"),
        ("HandBold", FONTS_DIR / "Mali-Bold.ttf", "700"),
        ("HandSemi", FONTS_DIR / "Mali-SemiBold.ttf", "600"),
        ("SubBold", FONTS_DIR / "Kanit-Bold.ttf", "700"),
        ("SubMedium", FONTS_DIR / "Kanit-Medium.ttf", "500"),
    ]
    rules = []
    for family, path, weight in font_map:
        if path.is_file():
            b64 = _b64_file(path)
            rules.append(
                f"@font-face {{ font-family: '{family}'; src: url('data:font/ttf;base64,{b64}') format('truetype'); font-weight: {weight}; }}"
            )
    return "\n".join(rules)


_THAI_ATTACHED = frozenset("\u0e30\u0e31\u0e32\u0e33\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a\u0e45\u0e46\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e")


def _split_subtitles(text: str, max_chars: int = 34) -> list[str]:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []
    parts = re.split(r"(?<=[!?.,])\s+|\s+", clean)
    chunks: list[str] = []
    cur = ""
    for part in parts:
        if not part:
            continue
        candidate = f"{cur} {part}".strip() if cur else part
        if len(candidate) <= max_chars:
            cur = candidate
        else:
            if cur:
                chunks.append(cur)
            if len(part) > max_chars:
                idx = 0
                while idx < len(part):
                    end = min(len(part), idx + max_chars)
                    if end < len(part):
                        while end > idx + 12 and part[end] in _THAI_ATTACHED:
                            end -= 1
                        if len(part) - end <= 3 and end > idx + 14:
                            end = max(idx + 14, len(part) - 5)
                            while end > idx + 10 and part[end] in _THAI_ATTACHED:
                                end -= 1
                    chunks.append(part[idx:end])
                    idx = end
                cur = ""
            else:
                cur = part
    if cur:
        chunks.append(cur)
    return chunks


def _trim_text(text: str, limit: int = 64) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if len(clean) <= limit:
        return clean
    cut = clean[:limit]
    if " " in cut and cut.rfind(" ") > limit // 2:
        return cut[: cut.rfind(" ")] + "..."
    return cut + "..."


def _pick_sketch_icon(beat: ExplainerBeat) -> str:
    text = f"{beat.title} {beat.subtitle} {' '.join(beat.callouts)}".lower()
    if any(k in text for k in ("ทอง", "gold")):
        return "gold_bar"
    if any(k in text for k in ("น้ำมัน", "เบนซิน", "ดีเซล")):
        return "fuel_pump"
    if any(k in text for k in ("ค่าไฟ", "ไฟฟ้า", "โซลาร์")):
        return "lightning"
    if any(k in text for k in ("ai", "ชิป", "คอม", "ดิจิทัล", "เทคโนโลยี")):
        return "cpu_chip"
    if any(k in text for k in ("มิจฉาชีพ", "ดูดเงิน", "สแกม", "โกง")):
        return "shield"

    mapping = {
        "house": "house",
        "refinance": "house",
        "bank": "money_stack",
        "money_bag": "money_stack",
        "calculator": "chart_up",
        "chart": "chart_up",
        "warning": "warning_sign",
        "checklist": "tax_doc",
        "globe": "megaphone",
    }
    return mapping.get(beat.doodle_name, "chart_up")


def _extract_highlight_number(text: str) -> str:
    matches = re.findall(
        r"\d[\d,.\-]*(?:\s*(?:%|เปอร์เซ็นต์|ล้านบาท|บาท|ล้าน|แสน|หมื่น|พัน|เท่า|ปี|เดือน|วัน))",
        text,
    )
    if not matches:
        return ""

    def _priority(val: str) -> tuple[int, int]:
        if any(u in val for u in ("ล้านบาท", "บาท", "ล้าน", "แสน", "%", "เปอร์เซ็นต์")):
            return (3, len(val))
        if any(u in val for u in ("หมื่น", "พัน", "เท่า")):
            return (2, len(val))
        return (1, len(val))

    return max(matches, key=_priority).strip()


def _build_sketch_pages_from_topic(topic: ExplainerTopic) -> list[dict[str, Any]]:
    """Map 5 ExplainerBeats into progressive Sketch-Note pages (2 steps per beat)."""
    pages: list[dict[str, Any]] = []
    mascot_map = {
        "hook": ("shocked", "right"),
        "mechanism": ("explain", "left"),
        "warning": ("warning", "right"),
        "math": ("pointing", "left"),
        "checklist": ("excited", "right"),
    }
    hl_map = {
        "hook": HIGHLIGHT_YELLOW,
        "mechanism": HIGHLIGHT_BLUE,
        "warning": HIGHLIGHT_ORANGE,
        "math": HIGHLIGHT_YELLOW,
        "checklist": HIGHLIGHT_GREEN,
    }
    num_prefix = {
        "mechanism": "① ",
        "warning": "② ",
        "math": "③ ",
        "checklist": "④ ",
    }

    for idx, beat in enumerate(topic.beats):
        pose, side = mascot_map.get(beat.beat_id, ("explain", "right" if idx % 2 == 0 else "left"))
        hl_color = hl_map.get(beat.beat_id, HIGHLIGHT_YELLOW)
        icon_name = _pick_sketch_icon(beat)
        title_str = _trim_text(num_prefix.get(beat.beat_id, "") + beat.title, 34)
        sub_str = _trim_text(beat.subtitle, 56)
        callouts = [_trim_text(c, 68) for c in (beat.callouts or []) if c.strip()]

        step1_elems: list[dict[str, Any]] = []
        step2_elems: list[dict[str, Any]] = []

        if beat.beat_id == "hook":
            step1_elems.append({
                "kind": "stamp",
                "text": _trim_text(topic.category or "คิดให้คุ้ม", 20),
                "color": ACCENT_RED,
                "rotate": -5,
                "x": 92,
                "y": 140,
            })
            step1_elems.append({
                "kind": "hand_title",
                "text": title_str,
                "highlight_text": _trim_text(beat.title, 20),
                "highlight_color": hl_color,
                "y": 235,
                "size": 68,
            })
            if beat.photo_path and beat.photo_path.is_file():
                step1_elems.append({
                    "kind": "photo_card",
                    "src": str(beat.photo_path),
                    "badge": "ข่าวจริงวันนี้",
                    "caption": _trim_text(beat.photo_caption or topic.category or "ประเด็นสำคัญ", 36),
                    "x": 74,
                    "y": 405,
                    "w": 932,
                    "h": 420,
                    "rotate": 0.0,
                })
                if not callouts:
                    step2_elems.append({
                        "kind": "bullet_card",
                        "badge": "สรุปข่าวด่วน",
                        "title": sub_str,
                        "color": HIGHLIGHT_YELLOW,
                        "y": 900,
                    })
            else:
                step1_elems.append({
                    "kind": "sketch_icon",
                    "icon": icon_name,
                    "x": 96,
                    "y": 475,
                    "scale": 1.35,
                })
                step2_elems.append({
                    "kind": "phone_mockup",
                    "tag": "BREAKING",
                    "stat": _extract_highlight_number(sub_str + " " + " ".join(callouts)) or "คิดให้คุ้ม",
                    "headline": sub_str,
                    "x": 455,
                    "y": 455,
                    "w": 525,
                })
            if callouts:
                step2_elems.append({
                    "kind": "bullet_card",
                    "badge": "จับตาประเด็น",
                    "title": callouts[0],
                    "color": HIGHLIGHT_YELLOW,
                    "y": 900 if (beat.photo_path and beat.photo_path.is_file()) else 845,
                })

        elif beat.beat_id == "checklist":
            step1_elems.append({
                "kind": "hand_title",
                "text": title_str,
                "highlight_text": _trim_text(beat.title, 20),
                "highlight_color": hl_color,
                "y": 195,
                "size": 64,
            })
            step1_elems.append({
                "kind": "sketch_icon",
                "icon": "megaphone",
                "x": 385,
                "y": 310,
                "scale": 1.05,
            })
            chk_colors = [HIGHLIGHT_YELLOW, HIGHLIGHT_BLUE, HIGHLIGHT_GREEN]
            chk_items = []
            for c_idx, c_txt in enumerate((callouts or [sub_str])[:3]):
                chk_items.append({
                    "tag": f"ข้อ {c_idx + 1}",
                    "text": _trim_text(c_txt, 40),
                    "color": chk_colors[c_idx % len(chk_colors)],
                })
            step2_elems.append({
                "kind": "checklist",
                "items": chk_items,
                "y": 530,
            })
            step2_elems.append({
                "kind": "follow_banner",
                "button_text": "+ กดติดตาม (Follow)",
                "title": "คิดให้คุ้ม",
                "subtitle": "อยากคำนวณเลขของคุณเอง กดลิงก์ที่หน้าโปรไฟล์ได้เลย! 🔗",
                "y": 905,
            })

        elif beat.beat_id == "math":
            step1_elems.append({
                "kind": "hand_title",
                "text": title_str,
                "highlight_text": _trim_text(beat.title, 20),
                "highlight_color": hl_color,
                "y": 205,
                "size": 66,
            })
            big_num = _extract_highlight_number(" ".join(callouts) + " " + sub_str) or _trim_text(sub_str, 24)
            step1_elems.append({
                "kind": "stat_box",
                "value": big_num,
                "label": sub_str,
                "accent": HIGHLIGHT_ORANGE,
                "stamp": "ตัวเลขจริง!",
                "y": 385,
            })
            if beat.photo_path and beat.photo_path.is_file():
                step1_elems.append({
                    "kind": "photo_card",
                    "src": str(beat.photo_path),
                    "badge": "เทียบชัดๆ",
                    "caption": _trim_text(beat.photo_caption or "ภาพข่าวประกอบ", 36),
                    "x": 74,
                    "y": 585,
                    "w": 932,
                    "h": 310,
                    "rotate": 0.0,
                })
                if callouts:
                    step2_elems.append({
                        "kind": "bullet_card",
                        "badge": "สรุปตัวเลข",
                        "title": callouts[0],
                        "color": HIGHLIGHT_GREEN,
                        "y": 955,
                    })
            else:
                if callouts:
                    step2_elems.append({
                        "kind": "bullet_card",
                        "badge": "แบบเดิม vs ใหม่",
                        "title": callouts[0],
                        "color": HIGHLIGHT_BLUE,
                        "y": 655,
                    })
                if len(callouts) >= 2:
                    step2_elems.append({
                        "kind": "bullet_card",
                        "badge": "สรุปผลต่าง",
                        "title": callouts[1],
                        "color": HIGHLIGHT_GREEN,
                        "y": 875,
                    })
                else:
                    step2_elems.append({
                        "kind": "sketch_icon",
                        "icon": icon_name,
                        "x": 620,
                        "y": 920,
                        "scale": 1.15,
                    })

        else:
            # mechanism / warning
            step1_elems.append({
                "kind": "hand_title",
                "text": title_str,
                "highlight_text": _trim_text(beat.title, 20),
                "highlight_color": hl_color,
                "y": 205,
                "size": 66,
            })
            first_c = callouts[0] if callouts else sub_str
            second_c = callouts[1] if len(callouts) >= 2 else sub_str
            if beat.photo_path and beat.photo_path.is_file():
                step1_elems.append({
                    "kind": "photo_card",
                    "src": str(beat.photo_path),
                    "badge": "ประเด็นสำคัญ" if beat.beat_id == "mechanism" else "จุดต้องระวัง",
                    "caption": _trim_text(beat.photo_caption or sub_str, 36),
                    "x": 74,
                    "y": 355,
                    "w": 932,
                    "h": 410,
                    "rotate": 0.0,
                })
                step2_elems.append({
                    "kind": "bullet_card",
                    "badge": "ต้องระวัง!" if beat.beat_id == "warning" else "ประเด็นหลัก",
                    "title": first_c,
                    "color": HIGHLIGHT_ORANGE if beat.beat_id == "warning" else HIGHLIGHT_BLUE,
                    "y": 845,
                })
            else:
                step1_elems.append({
                    "kind": "sketch_icon",
                    "icon": icon_name,
                    "x": 380,
                    "y": 335,
                    "scale": 1.15,
                })
                step1_elems.append({
                    "kind": "bullet_card",
                    "badge": "ต้องระวัง!" if beat.beat_id == "warning" else "ประเด็นหลัก",
                    "title": first_c,
                    "color": HIGHLIGHT_ORANGE if beat.beat_id == "warning" else HIGHLIGHT_BLUE,
                    "y": 565,
                })
                step2_elems.append({
                    "kind": "bullet_card",
                    "badge": "ผลกระทบ" if beat.beat_id == "warning" else "รายละเอียด",
                    "title": second_c,
                    "color": HIGHLIGHT_YELLOW,
                    "y": 825,
                })

        step1_frac = 0.25 if beat.beat_id == "checklist" else 0.44
        pages.append({
            "id": f"page_{idx}_{beat.beat_id}",
            "beat": beat,
            "steps": [
                {
                    "pose": pose,
                    "side": side,
                    "elements": step1_elems,
                    "frac": step1_frac,
                },
                {
                    "pose": "pointing" if beat.beat_id != "checklist" else "thinking",
                    "side": side,
                    "elements": step2_elems,
                    "frac": round(1.0 - step1_frac, 2),
                },
            ],
        })
    return pages


def _render_element_html(el: dict[str, Any], el_id: str) -> tuple[str, dict[str, Any]]:
    kind = el.get("kind", "bullet_card")

    if kind == "hand_title":
        raw = el.get("text", "")
        text = html.escape(raw)
        hl_text = el.get("highlight_text", "")
        hl_color = el.get("highlight_color", HIGHLIGHT_YELLOW)
        y = int(el.get("y", 210))
        size = int(el.get("size", 66))
        if hl_text and hl_text in raw:
            esc_hl = html.escape(hl_text)
            rendered = text.replace(
                esc_hl,
                f'<span class="hl-wrap"><span class="hl-bar" style="background:{hl_color}"></span><span class="hl-fg">{esc_hl}</span></span>',
                1,
            )
        else:
            rendered = f'<span class="hl-wrap"><span class="hl-bar" style="background:{hl_color}"></span><span class="hl-fg">{text}</span></span>'
        return (
            f'<div id="{el_id}" class="el-node el-hand-title" style="top:{y}px; font-size:{size}px;">{rendered}</div>',
            {"x1": 160, "y1": y + size * 0.65, "x2": 900, "y2": y + size * 0.65},
        )

    if kind == "sketch_icon":
        icon = el.get("icon", "chart_up")
        x = int(el.get("x", 120))
        y = int(el.get("y", 480))
        scale = float(el.get("scale", 1.2))
        w = int(240 * scale)
        h = int(200 * scale)
        return (
            f'<div id="{el_id}" class="el-node el-sketch-icon" style="left:{x}px; top:{y}px; width:{w}px; height:{h}px;">'
            f'<svg viewBox="0 0 240 200" width="{w}" height="{h}" xmlns="http://www.w3.org/2000/svg">{get_icon_svg(icon)}</svg>'
            f"</div>",
            {"x1": x + w * 0.25, "y1": y + h * 0.35, "x2": x + w * 0.80, "y2": y + h * 0.72},
        )

    if kind == "stat_box":
        value = html.escape(str(el.get("value", "")))
        label = html.escape(str(el.get("label", "")))
        accent = el.get("accent", HIGHLIGHT_ORANGE)
        stamp = html.escape(str(el.get("stamp", "")))
        y = int(el.get("y", 460))
        stamp_html = f'<div class="mini-stamp">{stamp}</div>' if stamp else ""
        return (
            f'<div id="{el_id}" class="el-node el-stat-box" style="top:{y}px;">'
            f'  <div class="sketch-card" style="border-top: 10px solid {accent};">'
            f"    {stamp_html}"
            f'    <div class="stat-value"><span class="stat-pill" style="background:{accent};">{value}</span></div>'
            f'    <div class="stat-label">{label}</div>'
            f"  </div>"
            f"</div>",
            {"x1": 220, "y1": y + 90, "x2": 840, "y2": y + 140},
        )

    if kind == "phone_mockup":
        tag = html.escape(str(el.get("tag", "LIVE")))
        headline = html.escape(str(el.get("headline", "")))
        stat = html.escape(str(el.get("stat", "")))
        x = int(el.get("x", 455))
        y = int(el.get("y", 455))
        w = int(el.get("w", 525))
        return (
            f'<div id="{el_id}" class="el-node el-phone-mockup" style="left:{x}px; top:{y}px; width:{w}px;">'
            f'  <div class="phone-frame">'
            f'    <div class="phone-notch"></div>'
            f'    <div class="phone-live-row"><span class="live-dot"></span><span class="live-tag">{tag}</span></div>'
            f'    <div class="phone-stat">{stat}</div>'
            f'    <div class="phone-headline">{headline}</div>'
            f"  </div>"
            f"</div>",
            {"x1": x + 60, "y1": y + 120, "x2": x + w - 70, "y2": y + 260},
        )

    if kind == "photo_card":
        src = el.get("src", "")
        p = Path(src)
        if p.is_file():
            ext = p.suffix.lower().lstrip(".") or "jpeg"
            mime = "png" if ext == "png" else "jpeg"
            data_uri = f"data:image/{mime};base64,{_b64_file(p)}"
        else:
            data_uri = html.escape(src)
        caption = html.escape(str(el.get("caption", "")))
        badge = html.escape(str(el.get("badge", "")))
        x = int(el.get("x", 74))
        y = int(el.get("y", 445))
        w = int(el.get("w", 450))
        h = int(el.get("h", 285))
        rotate = float(el.get("rotate", -2.0))
        badge_html = f'<div class="photo-badge">{badge}</div>' if badge else ""
        cap_html = f'<div class="photo-cap">{caption}</div>' if caption else ""
        return (
            f'<div id="{el_id}" class="el-node el-photo-card" style="left:{x}px; top:{y}px; width:{w}px; transform: rotate({rotate}deg);">'
            f'  <div class="tape-strip"></div>'
            f'  <div class="photo-polaroid">{badge_html}<img class="photo-img" src="{data_uri}" style="height:{h}px;" />{cap_html}</div>'
            f"</div>",
            {"x1": x + 30, "y1": y + h + 30, "x2": x + w - 30, "y2": y + h + 45},
        )

    if kind == "checklist":
        y = int(el.get("y", 595))
        rows = []
        for idx, item in enumerate(el.get("items", [])):
            tag = html.escape(str(item.get("tag", f"{idx+1}")))
            text = html.escape(str(item.get("text", "")))
            color = item.get("color", HIGHLIGHT_GREEN)
            rows.append(
                f'<div class="chk-row"><span class="chk-pill" style="background:{color};">{tag}</span>'
                f'<span class="chk-text">{text}</span></div>'
            )
        return (
            f'<div id="{el_id}" class="el-node el-checklist" style="top:{y}px;">{"".join(rows)}</div>',
            {"x1": 170, "y1": y + 40, "x2": 820, "y2": y + 290},
        )

    if kind == "stamp":
        text = html.escape(str(el.get("text", "HOT!")))
        color = el.get("color", ACCENT_RED)
        rotate = int(el.get("rotate", -5))
        x = int(el.get("x", 92))
        y = int(el.get("y", 140))
        return (
            f'<div id="{el_id}" class="el-node el-stamp" style="left:{x}px; top:{y}px; transform: rotate({rotate}deg); border-color:{color}; color:{color};">{text}</div>',
            {"x1": x + 20, "y1": y + 25, "x2": x + 200, "y2": y + 55},
        )

    if kind == "follow_banner":
        btn = html.escape(str(el.get("button_text", "+ กดติดตาม (Follow)")))
        title = html.escape(str(el.get("title", "คิดให้คุ้ม")))
        sub = html.escape(str(el.get("subtitle", "ไม่พลาดตัวเลขจริงทุกวัน!")))
        y = int(el.get("y", 905))
        return (
            f'<div id="{el_id}" class="el-node el-follow-banner" style="top:{y}px;">'
            f'  <div class="follow-card">'
            f'    <div class="follow-top">'
            f'      <span class="follow-btn">{btn}</span>'
            f'      <span class="follow-brand">เพจ {title}</span>'
            f'    </div>'
            f'    <div class="follow-sub">{sub}</div>'
            f'  </div>'
            f'</div>',
            {"x1": 160, "y1": y + 40, "x2": 860, "y2": y + 115},
        )

    # bullet_card default
    badge = html.escape(str(el.get("badge", "ประเด็นสำคัญ")))
    title = html.escape(str(el.get("title", "")))
    color = el.get("color", HIGHLIGHT_BLUE)
    y = int(el.get("y", 400))
    custom_w = el.get("w")
    style_pos = f"top:{y}px; left:72px; width:{int(custom_w)}px; right:auto;" if custom_w else f"top:{y}px;"
    return (
        f'<div id="{el_id}" class="el-node el-bullet-card" style="{style_pos}">'
        f'  <div class="sketch-card row-card">'
        f'    <div class="card-badge" style="background:{color};">{badge}</div>'
        f'    <div class="card-text">{title}</div>'
        f"  </div>"
        f"</div>",
        {"x1": 150, "y1": y + 70, "x2": 820, "y2": y + 95},
    )


def _generate_pencil_sfx(out_wav: Path) -> None:
    sr = AUDIO_SAMPLE_RATE
    dur = 0.32
    n = int(sr * dur)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.0, n).astype(np.float32)
    diff = np.diff(noise, prepend=0.0)
    t = np.linspace(0.0, 1.0, n, dtype=np.float32)
    env = np.maximum(0.0, np.sin(np.pi * t)) ** 1.4
    sig = diff * env * 0.16
    stereo = np.stack([sig, sig * 0.92], axis=1)
    pcm = np.clip(stereo * 16000.0, -32767, 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def _pick_cover_theme(title: str, category: str) -> dict[str, str]:
    """Selects a distinct color palette, mascot emotion, and icon per topic for grid readability."""
    t = f"{title} {category}".lower()
    if any(k in t for k in ("q&a", "ถามตอบ")):
        return {
            "bg": "linear-gradient(165deg, #F5F3FF 0%, #DDD6FE 100%)",
            "ribbon_bg": "#6D28D9",
            "hl_bg": "#FBBF24",
            "hl_fg": "#1F1406",
            "card_border": "#4C1D95",
            "mascot": "thinking",
            "icon": "megaphone",
            "tag": category or "Q&A ตอบคำถามการเงิน",
        }
    if any(k in t for k in ("ทอง", "gold")):
        return {
            "bg": "linear-gradient(165deg, #FFF7DF 0%, #FDE49E 100%)",
            "ribbon_bg": "#B45309",
            "hl_bg": "#F59E0B",
            "hl_fg": "#1F1406",
            "card_border": "#78350F",
            "mascot": "shocked",
            "icon": "gold_bar",
            "tag": category or "ราคาทองคำ",
        }
    if any(k in t for k in ("บ้าน", "คอนโด", "รีไฟแนนซ์", "เช่า", "กู้บ้าน")):
        return {
            "bg": "linear-gradient(165deg, #E8F8F5 0%, #B8EAE2 100%)",
            "ribbon_bg": "#0F766E",
            "hl_bg": "#2DD4BF",
            "hl_fg": "#0F2926",
            "card_border": "#115E59",
            "mascot": "pointing",
            "icon": "house",
            "tag": category or "บ้าน & ดอกเบี้ย",
        }
    if any(k in t for k in ("ev", "รถ", "น้ำมัน", "ดีเซล", "เบนซิน", "ค่าไฟ", "solar", "พลังงาน")):
        return {
            "bg": "linear-gradient(165deg, #ECFDF5 0%, #BCEFD8 100%)",
            "ribbon_bg": "#047857",
            "hl_bg": "#F59E0B",
            "hl_fg": "#1F1406",
            "card_border": "#065F46",
            "mascot": "excited",
            "icon": "fuel_pump" if any(x in t for x in ("น้ำมัน", "ดีเซล", "ev", "รถ")) else "lightning",
            "tag": category or "รถยนต์ & พลังงาน",
        }
    if any(k in t for k in ("ภาษี", "ลดหย่อน", "เกษียณ", "rmf", "thaiesg")):
        return {
            "bg": "linear-gradient(165deg, #EFF6FF 0%, #BFDBFE 100%)",
            "ribbon_bg": "#1D4ED8",
            "hl_bg": "#60A5FA",
            "hl_fg": "#0F172A",
            "card_border": "#1E3A8A",
            "mascot": "explain",
            "icon": "tax_doc",
            "tag": category or "ภาษี & วางแผน",
        }
    if any(k in t for k in ("หนี้", "บัตร", "bnpl", "คุม", "เตือน", "ด่วน", "แบงก์ชาติ")):
        return {
            "bg": "linear-gradient(165deg, #FFF1EE 0%, #FED4CD 100%)",
            "ribbon_bg": "#B91C1C",
            "hl_bg": "#FDE047",
            "hl_fg": "#1F1406",
            "card_border": "#7F1D1D",
            "mascot": "warning",
            "icon": "warning_sign",
            "tag": category or "ข่าวด่วนการเงิน",
        }
    return {
        "bg": "linear-gradient(165deg, #FAF6EE 0%, #E7DCC7 100%)",
        "ribbon_bg": "#1F2937",
        "hl_bg": "#F28B50",
        "hl_fg": "#1F1406",
        "card_border": "#2A211B",
        "mascot": "pointing",
        "icon": "chart_up",
        "tag": category or "สรุปเศรษฐกิจ",
    }


def _build_cover_overlay_html(topic: ExplainerTopic, mascots: dict[str, str]) -> str:
    """Builds a high-contrast, distinct Frame-0 Thumbnail Cover readable in 9:16 grids."""
    theme = _pick_cover_theme(topic.title, topic.category)
    hook_beat = topic.beats[0] if topic.beats else None

    main_headline = _trim_text(hook_beat.title if hook_beat else topic.title, 42)
    title_font_px = 64 if len(main_headline) > 26 else 74
    all_text = f"{topic.title} {hook_beat.subtitle if hook_beat else ''} {' '.join(hook_beat.callouts) if hook_beat else ''}"
    key_num = _extract_highlight_number(all_text)
    sub_banner = (
        f"ตัวเลขจริง: {key_num}"
        if key_num and key_num not in main_headline
        else _trim_text(hook_beat.subtitle if hook_beat else "เช็กตัวเลขจริงก่อนตัดสินใจ!", 38)
    )

    mascot_uri = mascots.get(theme["mascot"]) or mascots.get("pointing", "")
    mascot_tag = f'<img class="cover-mascot" src="{mascot_uri}" />' if mascot_uri else ""

    if hook_beat and hook_beat.photo_path and hook_beat.photo_path.is_file():
        ext = hook_beat.photo_path.suffix.lower().lstrip(".") or "jpeg"
        mime = "png" if ext == "png" else "jpeg"
        p_uri = f"data:image/{mime};base64,{_b64_file(hook_beat.photo_path)}"
        visual_left = (
            f'<div class="cover-photo-wrap">'
            f'  <div class="tape-strip"></div>'
            f'  <div class="photo-polaroid"><img class="cover-photo-img" src="{p_uri}" /></div>'
            f"</div>"
        )
    else:
        visual_left = (
            f'<div class="cover-icon-wrap">'
            f'  <svg viewBox="0 0 240 200" width="380" height="316" xmlns="http://www.w3.org/2000/svg">{get_icon_svg(theme["icon"])}</svg>'
            f"</div>"
        )

    return f"""
    <div id="coverOverlay" class="cover-overlay" style="background:{theme['bg']};">
      <div class="cover-ribbon" style="background:{theme['ribbon_bg']};">{html.escape(_trim_text(theme['tag'], 32))}</div>
      <div class="cover-box" style="border-color:{theme['card_border']};">
        <div class="cover-main-title" style="font-size:{title_font_px}px;">{html.escape(main_headline)}</div>
        <div class="cover-hook-pill" style="background:{theme['hl_bg']}; color:{theme['hl_fg']};">{html.escape(sub_banner)}</div>
      </div>
      <div class="cover-visual-row">
        {visual_left}
        {mascot_tag}
      </div>
      <div class="cover-footer-pill">คิดให้คุ้ม • ดูตัวเลขจริงใน 1 นาที ▶</div>
    </div>
    """


def _build_html_document(
    topic: ExplainerTopic,
    pages: list[dict[str, Any]],
    timeline_js: list[dict[str, Any]],
    total_frames: int,
    cover_frames: int,
) -> str:
    font_css = _load_font_css()
    mascots = _load_mascot_data_uris()
    slot_theme = resolve_khidhaikhum_slot_theme()
    cover_html = _build_cover_overlay_html(topic, mascots)

    pages_html: list[str] = []
    for p_idx, page in enumerate(pages):
        page_elems_html: list[str] = []
        for s_idx, step in enumerate(page["steps"]):
            for e_idx, el in enumerate(step["elements"]):
                el_id = f"el_{p_idx}_{s_idx}_{e_idx}"
                markup, _ = _render_element_html(el, el_id)
                page_elems_html.append(markup)
        pages_html.append(f'<div id="page_{p_idx}" class="canvas-page">{"".join(page_elems_html)}</div>')

    mascot_imgs_html = "".join(
        f'<img id="mascot_{k}" class="mascot-img" src="{uri}" />'
        for k, uri in mascots.items()
    )

    return f"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8" />
<style>
{font_css}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{
  width: {WIDTH}px; height: {HEIGHT}px; overflow: hidden;
  background: {slot_theme['paper']}; font-family: 'SubMedium', 'Kanit', sans-serif; color: #2A211B;
}}
.stage {{
  position: relative; width: {WIDTH}px; height: {HEIGHT}px;
  background: radial-gradient(circle at 50% 42%, rgba(255,252,245,0.58) 0%, {slot_theme['paper_edge']} 100%), {slot_theme['paper']};
}}
.paper-texture {{
  position: absolute; top:0; left:0; right:0; bottom:0; pointer-events: none; opacity: 0.42;
  background-image: {slot_theme['texture']}
}}
.brand-watermark {{
  position: absolute; top: 68px; left: 0; right: 0; {slot_theme['watermark_css']}
  font-family: 'HandBold', 'Mali', sans-serif; font-size: 26px; color: {slot_theme['ribbon']}; opacity: 0.78;
}}
.canvas-page {{ position: absolute; top:0; left:0; right:0; bottom:0; display: none; }}
.el-node {{ position: absolute; opacity: 0; }}
.el-hand-title {{
  left: 74px; right: 88px; font-family: 'HandFont', 'HandBold', sans-serif;
  line-height: 1.25; color: #2A211B; text-align: center;
}}
.hl-wrap {{ position: relative; display: inline-block; padding: 0 12px; }}
.hl-bar {{
  position: absolute; left: 0; right: 0; bottom: 10%; height: 44%;
  border-radius: 10px 14px 8px 12px; opacity: 0.72; transform: rotate(-1deg); z-index: 0;
}}
.hl-fg {{ position: relative; z-index: 1; }}
.el-stamp {{
  padding: 8px 20px; border: 5px solid {slot_theme['accent']}; border-radius: 14px;
  font-family: 'HandBold', sans-serif; font-size: 30px; letter-spacing: 0.5px;
  background: rgba(255,250,240,0.88); box-shadow: 3px 4px 0 rgba(42,33,27,0.12);
}}
.el-stat-box, .el-bullet-card, .el-checklist, .el-follow-banner {{ left: 72px; right: 92px; }}
.follow-card {{
  background: #FFFDF8; border: 3.5px solid {slot_theme['border']}; border-radius: 22px;
  padding: 18px 26px; box-shadow: 6px 8px 0 rgba(42,33,27,0.15);
  display: flex; flex-direction: column; gap: 10px; align-items: center;
}}
.follow-top {{ display: flex; align-items: center; gap: 16px; flex-wrap: wrap; justify-content: center; }}
.follow-btn {{
  background: {slot_theme['ribbon']}; color: #FFFFFF; font-family: 'SubBold', sans-serif;
  font-size: 30px; padding: 8px 22px; border-radius: 999px; border: 3px solid #2A211B;
  box-shadow: 3px 4px 0 rgba(42,33,27,0.18);
}}
.follow-brand {{ font-family: 'HandBold', sans-serif; font-size: 36px; color: #2A211B; }}
.follow-sub {{ font-family: 'SubMedium', sans-serif; font-size: 27px; color: #4A3D33; text-align: center; }}
.sketch-card {{
  position: relative; background: #FAF6EE; border: 3.5px solid #2A211B;
  border-radius: 22px 18px 24px 16px; padding: 26px 32px;
  box-shadow: 6px 8px 0 rgba(42,33,27,0.13);
}}
.stat-value {{ font-family: 'HandBold', sans-serif; font-size: 50px; text-align: center; margin-bottom: 10px; }}
.stat-pill {{ display: inline-block; padding: 6px 24px; border-radius: 18px; border: 3px solid #2A211B; }}
.stat-label {{ font-family: 'SubMedium', sans-serif; font-size: 32px; text-align: center; color: #4A3D33; line-height: 1.35; }}
.mini-stamp {{
  position: absolute; top: -22px; right: 26px; padding: 4px 16px;
  border: 4px solid #D94F3D; border-radius: 10px; background: #FAF6EE;
  font-family: 'HandBold', sans-serif; font-size: 26px; transform: rotate(6deg); color: #D94F3D;
}}
.row-card {{ display: flex; flex-direction: column; gap: 12px; }}
.card-badge {{
  align-self: flex-start; padding: 6px 20px; border-radius: 14px;
  border: 2.5px solid #2A211B; font-family: 'HandBold', sans-serif; font-size: 28px;
}}
.card-text {{ font-family: 'HandBold', sans-serif; font-size: 36px; line-height: 1.35; color: #2A211B; }}
.phone-frame {{
  background: #FAF6EE; border: 4px solid #2A211B; border-radius: 34px;
  padding: 22px 26px 28px; box-shadow: 7px 9px 0 rgba(42,33,27,0.15);
}}
.phone-notch {{ width: 110px; height: 10px; background: #2A211B; border-radius: 99px; margin: 0 auto 16px; opacity: 0.7; }}
.phone-live-row {{ display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }}
.live-dot {{ width: 16px; height: 16px; border-radius: 50%; background: #D94F3D; display: inline-block; }}
.live-tag {{ font-family: 'SubBold', sans-serif; font-size: 24px; color: #D94F3D; letter-spacing: 1px; }}
.phone-stat {{ font-family: 'HandBold', sans-serif; font-size: 40px; color: #2A7B88; margin-bottom: 8px; }}
.phone-headline {{ font-family: 'SubMedium', sans-serif; font-size: 30px; line-height: 1.35; color: #2A211B; }}
.el-checklist {{ display: flex; flex-direction: column; gap: 20px; }}
.chk-row {{
  display: flex; align-items: center; gap: 16px; background: #FAF6EE;
  border: 3px solid #2A211B; border-radius: 18px; padding: 16px 22px;
  box-shadow: 4px 5px 0 rgba(42,33,27,0.11);
}}
.chk-pill {{
  flex-shrink: 0; padding: 8px 18px; border-radius: 14px; border: 2.5px solid #2A211B;
  font-family: 'HandBold', sans-serif; font-size: 26px;
}}
.chk-text {{ font-family: 'SubMedium', sans-serif; font-size: 30px; line-height: 1.3; color: #2A211B; }}
.el-photo-card {{ transform-origin: center center; }}
.tape-strip {{
  width: 120px; height: 28px; background: rgba(246,200,95,0.74);
  border: 1.5px solid rgba(42,33,27,0.22); margin: 0 auto -13px; position: relative; z-index: 3;
  transform: rotate(-3deg); box-shadow: 0 2px 4px rgba(0,0,0,0.08);
}}
.photo-polaroid {{
  position: relative; background: #FFFDF8; border: 3.5px solid #2A211B;
  border-radius: 14px; padding: 12px 12px 16px; box-shadow: 7px 10px 0 rgba(42,33,27,0.16);
}}
.photo-img {{ width: 100%; object-fit: cover; border-radius: 8px; border: 2px solid rgba(42,33,27,0.18); display: block; }}
.photo-badge {{
  position: absolute; top: 22px; left: 22px; background: #D94F3D; color: #FFFDF8;
  font-family: 'SubBold', sans-serif; font-size: 21px; padding: 4px 12px;
  border-radius: 8px; border: 2px solid #2A211B;
}}
.photo-cap {{ font-family: 'HandBold', sans-serif; font-size: 26px; color: #2A211B; text-align: center; margin-top: 8px; }}
.mascot-stage {{
  position: absolute; bottom: 430px; width: 385px; height: 385px;
  display: flex; align-items: flex-end; justify-content: center; pointer-events: none; z-index: 20;
}}
.mascot-img {{ display: none; max-width: 100%; max-height: 100%; object-fit: contain; filter: drop-shadow(0 8px 12px rgba(42,33,27,0.15)); }}
.subtitle-wrap {{
  position: absolute; bottom: 325px; left: 60px; right: 84px;
  display: flex; justify-content: center; z-index: 30; pointer-events: none;
}}
.subtitle-pill {{
  background: #FAF6EE; color: #2A211B; border: 2.5px solid rgba(42,33,27,0.16);
  border-radius: 22px; padding: 14px 30px; font-family: 'SubBold', 'Kanit', sans-serif;
  font-size: 38px; line-height: 1.32; text-align: center;
  box-shadow: 0 10px 24px rgba(42,33,27,0.16); max-width: 900px;
}}
#stylus {{
  position: absolute; width: 320px; height: 320px; pointer-events: none; z-index: 40;
  transform-origin: 12px 308px; opacity: 0; filter: drop-shadow(12px 18px 14px rgba(42,33,27,0.22));
}}
.cover-overlay {{
  position: absolute; top:0; left:0; right:0; bottom:0; z-index: 60; display: flex; flex-direction: column;
  align-items: center; padding: 155px 68px 340px; justify-content: space-between;
}}
.cover-ribbon {{
  color: #FFFFFF; font-family: 'SubBold', sans-serif; font-size: 34px;
  padding: 12px 34px; border-radius: 999px; border: 4px solid #2A211B;
  box-shadow: 5px 6px 0 rgba(42,33,27,0.20); letter-spacing: 0.4px;
}}
.cover-box {{
  width: 100%; background: #FFFDF8; border: 5px solid #2A211B; border-radius: 30px;
  padding: 36px 34px 40px; box-shadow: 10px 12px 0 rgba(42,33,27,0.20);
  display: flex; flex-direction: column; align-items: center; gap: 22px; text-align: center;
}}
.cover-main-title {{
  font-family: 'HandBold', 'SubBold', sans-serif; font-size: 74px; line-height: 1.2; color: #1F1814;
}}
.cover-hook-pill {{
  font-family: 'SubBold', sans-serif; font-size: 48px; line-height: 1.25;
  padding: 14px 32px; border-radius: 20px; border: 4px solid #2A211B;
  box-shadow: 4px 5px 0 rgba(42,33,27,0.16);
}}
.cover-visual-row {{
  width: 100%; display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 0 12px;
  {slot_theme['cover_row_css']}
}}
.cover-photo-wrap {{ width: 545px; transform: rotate(0deg); flex-shrink: 0; }}
.cover-photo-img {{ width: 100%; height: 375px; object-fit: cover; border-radius: 10px; border: 2px solid rgba(42,33,27,0.2); display: block; }}
.cover-icon-wrap {{
  width: 420px; height: 350px; background: rgba(255,253,248,0.88); border: 4px solid #2A211B;
  border-radius: 28px; display: flex; align-items: center; justify-content: center;
  box-shadow: 7px 9px 0 rgba(42,33,27,0.16); transform: rotate(-2deg); flex-shrink: 0;
}}
.cover-icon-wrap .ink-stroke * {{
  stroke-dasharray: none !important;
  stroke-dashoffset: 0 !important;
}}
.cover-icon-wrap .wash-fill {{ opacity: 1 !important; }}
.cover-mascot {{
  width: 345px; height: 360px; object-fit: contain;
  filter: drop-shadow(0 12px 16px rgba(42,33,27,0.20));
}}
.cover-footer-pill {{
  background: #2A211B; color: #FFFDF8; font-family: 'SubBold', sans-serif; font-size: 32px;
  padding: 14px 34px; border-radius: 999px; box-shadow: 0 8px 20px rgba(42,33,27,0.20);
}}

.stage {{background:linear-gradient(165deg,#0B1220 0%,#132033 58%,#0A1322 100%);border-top:10px solid #FFE600;color:#F8FAFC}}
.stage .paper-texture,#stylus,.cover-footer-pill {{display:none!important}}
.stage .mascot-stage {{top:auto!important;bottom:570px!important;width:270px!important;height:270px!important}}
.stage .canvas-page {{transform:scale(.90);transform-origin:38% 12%}}
.stage .brand-watermark {{left:82px;top:62px;color:#FFFFFF;font:40px 'SubBold';text-align:left;opacity:1;border-bottom:4px solid #38BDF8;padding-bottom:6px;display:inline-block;width:auto;right:auto}}
.stage .brand-watermark::after {{content:'.';color:#FFE600;margin-left:1px}}
.stage .el-hand-title {{font-family:'SubBold';color:#FFFFFF;text-shadow:0 4px 18px rgba(0,0,0,0.45)}}
.stage .hl-bar {{background:#FFE600!important;opacity:0.96!important;height:78%!important;bottom:6%!important;border-radius:8px!important;transform:rotate(-1.2deg)!important}}
.stage .hl-fg {{color:#0B1220!important}}
.stage .sketch-card {{background:#FFFFFF!important;color:#0F172A!important;border:0!important;border-radius:16px!important;box-shadow:0 18px 42px rgba(0,0,0,0.38)!important;padding:28px 34px!important}}
.stage .stat-pill {{background:#FFE600!important;color:#0B1220!important;border:0!important;border-radius:10px!important;transform:rotate(-1deg)}}
.stage .stat-label {{color:#334155!important}}
.stage .card-badge {{background:#FFE600!important;color:#0B1220!important;border:0!important;border-radius:8px!important}}
.stage .card-text {{color:#0F172A!important;font-family:'SubBold'!important}}
.stage .follow-card {{background:#0F172A!important;border:2px solid #FFE600!important;color:#FFFFFF!important}}
.stage .follow-brand,.stage .follow-sub {{color:#F8FAFC!important}}
.stage .subtitle-wrap {{bottom:391px;left:84px;right:180px}}
.stage .subtitle-pill {{background:rgba(9,18,34,0.94);color:#FFFFFF;border:0;border-left:8px solid #FFE600;border-radius:8px;box-shadow:0 10px 26px rgba(0,0,0,0.35)}}
#coverOverlay {{background:linear-gradient(170deg,rgba(8,15,29,0.92) 0%,rgba(14,26,48,0.86) 52%,rgba(7,12,24,0.97) 100%)!important;padding:172px 136px 395px 86px;align-items:flex-start;overflow:hidden}}
#coverOverlay::before {{content:'คิดให้คุ้ม.';position:absolute;top:62px;left:86px;font:42px 'SubBold';color:#FFFFFF;border-bottom:4px solid #38BDF8;padding-bottom:6px}}
#coverOverlay .cover-ribbon {{background:#FFE600!important;color:#0B1220!important;border:0;border-radius:8px;box-shadow:0 6px 18px rgba(0,0,0,0.28);transform:rotate(-1.8deg);font-size:32px;padding:10px 24px}}
#coverOverlay .cover-box {{background:none;border:0;box-shadow:none;text-align:left;align-items:flex-start;padding:16px 0}}
#coverOverlay .cover-main-title {{font-family:'SubBold';color:#FFFFFF;line-height:1.18;overflow-wrap:anywhere;text-shadow:0 6px 24px rgba(0,0,0,0.5)}}
#coverOverlay .cover-hook-pill {{font-size:48px;color:#0B1220!important;background:#FFE600!important;border:0;border-radius:10px;box-shadow:0 10px 26px rgba(0,0,0,0.35);padding:12px 26px;transform:rotate(-1.4deg)}}
#coverOverlay .cover-photo-img {{border:0;border-radius:14px;box-shadow:0 18px 40px rgba(0,0,0,0.52);border-bottom:6px solid #FFE600}}
#coverOverlay .cover-visual-row {{max-height:420px;justify-content:space-between}}
#coverOverlay .cover-icon-wrap {{background:#1E293B;border:2px solid #FFE600;border-radius:22px;box-shadow:0 14px 32px rgba(0,0,0,0.4)}}
#coverOverlay .cover-mascot {{max-width:255px;max-height:330px;object-fit:contain;filter:drop-shadow(0 12px 24px rgba(0,0,0,0.45))}}
</style>
</head>
<body>
<div class="stage">
  <div class="paper-texture"></div>
  <div class="brand-watermark">คิดให้คุ้ม</div>
  {cover_html}
  {"".join(pages_html)}
  <div id="mascotStage" class="mascot-stage" style="{slot_theme['mascot_css']}">{mascot_imgs_html}</div>
  <div class="subtitle-wrap"><div id="subtitlePill" class="subtitle-pill"></div></div>
  <svg id="stylus" viewBox="0 0 320 320" xmlns="http://www.w3.org/2000/svg">
    <g transform="translate(12, 308) rotate(-42)">
      <polygon points="0,0 26,-11 26,11" fill="#ECE8DF" stroke="#B7B0A4" stroke-width="1.8"/>
      <polygon points="0,0 8,-3.5 8,3.5" fill="#4A453E"/>
      <rect x="26" y="-11" width="290" height="22" rx="4" fill="url(#pencilGrad)" stroke="#C2BCB0" stroke-width="1.6"/>
      <rect x="275" y="-11" width="12" height="22" fill="#D5D2CA"/>
      <rect x="287" y="-11" width="24" height="22" rx="8" fill="#F4F1EA" stroke="#C2BCB0" stroke-width="1.4"/>
    </g>
    <defs>
      <linearGradient id="pencilGrad" x1="0%" y1="0%" x2="0%" y2="100%">
        <stop offset="0%" stop-color="#FFFFFF"/>
        <stop offset="55%" stop-color="#F2EFE8"/>
        <stop offset="100%" stop-color="#D8D2C6"/>
      </linearGradient>
    </defs>
  </svg>
</div>
<script>
const TIMELINE = {json.dumps(timeline_js, ensure_ascii=False)};
const TOTAL_FRAMES = {total_frames};
const COVER_FRAMES = {cover_frames};

document.querySelectorAll('.ink-stroke path, .ink-stroke rect, .ink-stroke circle, .ink-stroke line, .ink-stroke polygon, .ink-stroke polyline').forEach(node => {{
  let len = 400;
  try {{ if (typeof node.getTotalLength === 'function') len = Math.max(1, node.getTotalLength()); }} catch (e) {{}}
  node.dataset.len = String(len);
  node.style.strokeDasharray = String(len);
  node.style.strokeDashoffset = String(len);
}});

function easeOutCubic(x) {{
  const c = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - c, 3);
}}

function applyElementProgress(elId, p) {{
  const el = document.getElementById(elId);
  if (!el) return;
  const ep = easeOutCubic(p);

  if (el.classList.contains('el-hand-title')) {{
    el.style.opacity = ep > 0.01 ? '1' : '0';
    el.style.clipPath = `inset(-12px ${{(1 - ep) * 100}}% -12px 0px)`;
    return;
  }}

  if (el.classList.contains('el-sketch-icon')) {{
    el.style.opacity = ep > 0.01 ? '1' : '0';
    const strokeP = Math.min(1, p / 0.72);
    const fillP = Math.max(0, (p - 0.55) / 0.45);
    el.querySelectorAll('.ink-stroke path, .ink-stroke rect, .ink-stroke circle, .ink-stroke line, .ink-stroke polygon, .ink-stroke polyline').forEach(node => {{
      const len = parseFloat(node.dataset.len || '400');
      node.style.strokeDashoffset = String(len * (1 - easeOutCubic(strokeP)));
    }});
    el.querySelectorAll('.wash-fill').forEach(g => {{ g.style.opacity = String(easeOutCubic(fillP)); }});
    return;
  }}

  if (el.classList.contains('el-checklist')) {{
    el.style.opacity = ep > 0.01 ? '1' : '0';
    const rows = el.querySelectorAll('.chk-row');
    const n = Math.max(1, rows.length);
    rows.forEach((row, idx) => {{
      const rp = easeOutCubic(Math.max(0, Math.min(1, (p * n) - idx)));
      row.style.opacity = String(rp);
      row.style.transform = `translateY(${{(1 - rp) * 18}}px) scale(${{0.96 + 0.04 * rp}})`;
    }});
    return;
  }}

  el.style.opacity = String(ep);
  const scale = el.classList.contains('el-stamp') ? (1.28 - 0.28 * ep) : (0.94 + 0.06 * ep);
  const ty = el.classList.contains('el-stamp') ? 0 : (1 - ep) * 20;
  const keepRot = el.classList.contains('el-stamp') || el.classList.contains('el-photo-card');
  const baseRot = keepRot ? (el.style.transform.match(/rotate\\([^)]+\\)/)?.[0] || '') : '';
  if (el.classList.contains('el-stamp')) {{
    el.style.transform = `${{baseRot}} scale(${{scale.toFixed(3)}})`;
  }} else if (el.classList.contains('el-photo-card')) {{
    el.style.transform = `${{baseRot}} translateY(${{ty.toFixed(1)}}px) scale(${{scale.toFixed(3)}})`;
  }} else {{
    el.style.transform = `translateY(${{ty.toFixed(1)}}px) scale(${{scale.toFixed(3)}})`;
  }}
}}

let lastMascotKey = '';
let lastMascotFrame = 0;

window.__renderFrame = function(frameIdx) {{
  const coverEl = document.getElementById('coverOverlay');
  const mascotStage = document.getElementById('mascotStage');
  const subPill = document.getElementById('subtitlePill');
  const stylus = document.getElementById('stylus');

  if (frameIdx < COVER_FRAMES) {{
    if (coverEl) coverEl.style.display = 'flex';
    document.querySelectorAll('.canvas-page').forEach(p => {{ p.style.display = 'none'; }});
    if (mascotStage) mascotStage.style.display = 'none';
    if (subPill) subPill.style.display = 'none';
    if (stylus) stylus.style.opacity = '0';
    return;
  }}
  if (coverEl) coverEl.style.display = 'none';
  if (mascotStage) mascotStage.style.display = 'flex';

  let activeStep = TIMELINE[TIMELINE.length - 1];
  for (let i = 0; i < TIMELINE.length; i++) {{
    if (frameIdx >= TIMELINE[i].startFrame && frameIdx < TIMELINE[i].endFrame) {{
      activeStep = TIMELINE[i];
      break;
    }}
  }}
  const activePageIdx = activeStep.pageIdx;
  document.querySelectorAll('.canvas-page').forEach((pageEl, idx) => {{
    pageEl.style.display = (idx === activePageIdx) ? 'block' : 'none';
  }});

  for (let i = 0; i < TIMELINE.length; i++) {{
    const st = TIMELINE[i];
    if (st.pageIdx !== activePageIdx) continue;
    let stepProgress = 0;
    if (frameIdx >= st.drawEndFrame) stepProgress = 1;
    else if (frameIdx > st.startFrame) stepProgress = (frameIdx - st.startFrame) / Math.max(1, st.drawEndFrame - st.startFrame);

    const nEls = Math.max(1, st.elIds.length);
    st.elIds.forEach((elId, eIdx) => {{
      if (stepProgress >= 1) applyElementProgress(elId, 1);
      else if (stepProgress <= 0) applyElementProgress(elId, 0);
      else {{
        const seg = 1 / nEls;
        const localP = Math.max(0, Math.min(1, (stepProgress - eIdx * seg * 0.55) / (seg * 0.85)));
        applyElementProgress(elId, localP);
      }}
    }});
  }}

  if (activeStep.mascotSide === 'left') {{
    mascotStage.style.left = '65px'; mascotStage.style.right = 'auto';
  }} else {{
    mascotStage.style.right = '82px'; mascotStage.style.left = 'auto';
  }}
  const mKey = `${{activeStep.mascot}}_${{activeStep.mascotSide}}`;
  if (mKey !== lastMascotKey) {{ lastMascotKey = mKey; lastMascotFrame = frameIdx; }}
  document.querySelectorAll('.mascot-img').forEach(img => {{
    img.style.display = (img.id === `mascot_${{activeStep.mascot}}`) ? 'block' : 'none';
  }});
  const popAge = Math.max(0, frameIdx - lastMascotFrame);
  const popScale = popAge < 8 ? (0.90 + 0.10 * easeOutCubic(popAge / 8)) : 1.0;
  const breatheY = Math.sin(frameIdx * 0.10) * 3.0;
  mascotStage.style.transform = `translateY(${{breatheY.toFixed(1)}}px) scale(${{popScale.toFixed(3)}})`;

  let subText = '';
  for (const sp of activeStep.subtitles) {{
    if (frameIdx >= sp.startFrame && frameIdx <= sp.endFrame) {{ subText = sp.text; break; }}
  }}
  if (!subText && activeStep.subtitles.length > 0 && frameIdx < activeStep.endFrame) {{
    subText = activeStep.subtitles[activeStep.subtitles.length - 1].text;
  }}
  subPill.textContent = subText;
  subPill.style.display = subText ? 'block' : 'none';

  const drawTotal = Math.max(1, activeStep.drawEndFrame - activeStep.startFrame);
  const dp = (frameIdx - activeStep.startFrame) / drawTotal;
  if (dp >= 0 && dp <= 1.08 && activeStep.anchors.length > 0) {{
    const clamped = Math.max(0, Math.min(1, dp));
    const idxFloat = clamped * activeStep.anchors.length;
    const aIdx = Math.min(activeStep.anchors.length - 1, Math.floor(idxFloat));
    const localT = idxFloat - aIdx;
    const a = activeStep.anchors[aIdx];
    const tx = a.x1 + (a.x2 - a.x1) * localT + Math.sin(frameIdx * 1.0) * 6;
    const ty = a.y1 + (a.y2 - a.y1) * localT + Math.cos(frameIdx * 0.85) * 8;
    const tilt = Math.sin(frameIdx * 0.48) * 3.5;
    const fadeOut = dp > 0.94 ? Math.max(0, 1 - (dp - 0.94) / 0.14) : Math.min(1, dp / 0.08);
    stylus.style.opacity = fadeOut.toFixed(2);
    stylus.style.transform = `translate(${{(tx - 12).toFixed(1)}}px, ${{(ty - 308).toFixed(1)}}px) rotate(${{tilt.toFixed(1)}}deg)`;
  }} else {{
    stylus.style.opacity = '0';
  }}
}};

window.__renderFrame(0);
</script>
</body>
</html>
"""


def render_complete_whiteboard_explainer(
    topic: ExplainerTopic,
    beat_audios: list[Path],
    bgm_path: Path,
    output_mp4: Path,
    work_dir: Path,
    *,
    source_name: str = "คิดให้คุ้ม",
    force_aspect: str | None = None,
) -> Path:
    """Render full explainer video (default: MikeDev115 TH-style Navy & Whiteboard studio).

    Automatically selects:
    - 9:16 (1080x1920) when total duration < 180s (< 3 min)
    - 16:9 (1920x1080) when total duration >= 180s (>= 3 min)

    Set ``KHIDHAIKHUM_VISUAL_STYLE=sketch`` to fall back to the legacy cream sketch renderer.
    """
    style = os.environ.get("KHIDHAIKHUM_VISUAL_STYLE", "studio").strip().lower()
    if style != "sketch":
        from engine.studio_renderer import render_studio_explainer

        out_mp4, w, h, aspect, dur = render_studio_explainer(
            topic=topic,
            beat_audios=beat_audios,
            bgm_path=bgm_path,
            output_mp4=output_mp4,
            work_dir=work_dir,
            force_aspect=force_aspect,
            source_name=source_name,
        )
        setattr(topic, "_render_meta", {"width": w, "height": h, "aspect_ratio": aspect, "duration_sec": dur})
        return out_mp4

    work_dir.mkdir(parents=True, exist_ok=True)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    # 1. Concatenate beat audio files & record per-beat durations
    concat_list = work_dir / "voice_concat.txt"
    beat_durs: list[float] = []
    with open(concat_list, "w", encoding="utf-8") as cf:
        for ba in beat_audios:
            dur = _probe_duration(ba)
            beat_durs.append(dur)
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

    # 2. Build progressive sketch pages & frame timeline synced to audio durations
    pages = _build_sketch_pages_from_topic(topic)
    timeline_js: list[dict[str, Any]] = []
    sfx_times: list[float] = []

    cursor_sec = COVER_HOLD_SEC
    for p_idx, (page, dur) in enumerate(zip(pages, beat_durs)):
        beat: ExplainerBeat = page["beat"]
        beat.duration = dur
        all_subs = _split_subtitles(beat.spoken_script)
        mid_sub = max(1, len(all_subs) // 2) if len(all_subs) >= 2 else len(all_subs)
        sub_groups = [all_subs[:mid_sub], all_subs[mid_sub:]]

        for s_idx, step in enumerate(page["steps"]):
            step_dur = dur * step["frac"]
            step_start = cursor_sec
            step_end = cursor_sec + step_dur
            draw_dur = min(2.0, max(0.85, step_dur * 0.55))

            step_el_ids: list[str] = []
            anchors: list[dict[str, Any]] = []
            for e_idx, el in enumerate(step["elements"]):
                el_id = f"el_{p_idx}_{s_idx}_{e_idx}"
                _, anchor = _render_element_html(el, el_id)
                step_el_ids.append(el_id)
                anchors.append(anchor)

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

            timeline_js.append({
                "pageIdx": p_idx,
                "stepIdx": s_idx,
                "startFrame": int(round(step_start * RENDER_FPS)),
                "drawEndFrame": int(round((step_start + draw_dur) * RENDER_FPS)),
                "endFrame": int(round(step_end * RENDER_FPS)),
                "mascot": step["pose"],
                "mascotSide": step["side"],
                "elIds": step_el_ids,
                "anchors": anchors,
                "subtitles": sub_spans,
            })
            sfx_times.append(step_start)
            cursor_sec = step_end

    # 3. Mix voice + lo-fi BGM + pencil SFX
    sfx_wav = work_dir / "pencil_sfx.wav"
    _generate_pencil_sfx(sfx_wav)
    mix_wav = work_dir / "mixed_audio.wav"

    delay_voice_ms = int(round(COVER_HOLD_SEC * 1000))
    filter_parts = [
        f"[0:a]adelay={delay_voice_ms}|{delay_voice_ms},aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume=1.0[speech]",
        f"[1:a]atrim=0:{total_dur:.3f},aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,volume=0.08[bgm]",
    ]
    mix_inputs = ["[speech]", "[bgm]"]
    sfx_triggers = sfx_times[:10]
    if sfx_triggers:
        splits = "".join(f"[s{i}]" for i in range(len(sfx_triggers)))
        filter_parts.append(f"[2:a]asplit={len(sfx_triggers)}{splits}")
        for i, ts in enumerate(sfx_triggers):
            delay_ms = max(0, int(ts * 1000))
            filter_parts.append(f"[s{i}]adelay={delay_ms}|{delay_ms},volume=0.30[sd{i}]")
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

    # 4. Render frames via Playwright + Chrome Headless and pipe into FFmpeg -> 30fps MP4
    total_frames = max(1, int(round(total_dur * RENDER_FPS)))
    cover_frames = int(round(COVER_HOLD_SEC * RENDER_FPS))
    html_doc = _build_html_document(topic, pages, timeline_js, total_frames, cover_frames)
    html_path = work_dir / "sketch_scene.html"
    html_path.write_text(html_doc, encoding="utf-8")

    chrome_bin = find_chrome_executable()
    ffmpeg_cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe",
        "-vcodec", "mjpeg",
        "-framerate", str(RENDER_FPS),
        "-i", "-",
        "-i", str(mix_wav),
        "-r", str(FPS),
        "-c:v", "libx264",
        "-profile:v", "high",
        "-level:v", "4.0",
        "-vf", "format=yuv420p",
        "-pix_fmt", "yuv420p",
        "-preset", "veryfast",
        "-crf", "20",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-shortest",
        "-movflags", "+faststart",
        str(output_mp4),
    ]
    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=chrome_bin,
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(
                viewport={"width": WIDTH, "height": HEIGHT},
                device_scale_factor=1,
            )
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            page.evaluate("() => document.fonts.ready")

            for f in range(total_frames):
                page.evaluate("idx => window.__renderFrame(idx)", f)
                proc.stdin.write(page.screenshot(type="jpeg", quality=90))
                if f % 120 == 0 or f == total_frames - 1:
                    logger.info("Sketch render progress: %d/%d frames", f + 1, total_frames)

            browser.close()
    finally:
        proc.stdin.close()

    stderr_bytes = proc.stderr.read() if proc.stderr else b""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg encode failed ({ret}): {stderr_bytes.decode('utf-8', errors='replace')[-600:]}")

    if not output_mp4.is_file() or output_mp4.stat().st_size < 100_000:
        raise RuntimeError(f"Sketch explainer render failed for {output_mp4}")

    logger.info("Verified Sketch-Note Reel created: %s (%d bytes, %.1fs)", output_mp4, output_mp4.stat().st_size, total_dur)
    return output_mp4
