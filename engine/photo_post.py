"""Daily Facebook News Photo Post renderer (1080x1350 4:5 editorial card)."""
from __future__ import annotations

import base64
import html
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

from engine.whiteboard_renderer import _load_font_css, find_chrome_executable


def _image_to_data_uri(path: Path | None) -> str:
    if not path or not path.is_file():
        return ""
    suffix = path.suffix.lower().lstrip(".") or "jpeg"
    if suffix == "jpg":
        suffix = "jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{suffix};base64,{b64}"


def render_news_photo_card(
    *,
    title: str,
    category: str,
    summary: str,
    bullets: list[str],
    source_name: str,
    photo_path: Path | None,
    output_path: Path,
) -> Path:
    """Render a high-contrast 1080x1350 Thai Breaking News Photo Post card."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    font_css = _load_font_css()
    photo_uri = _image_to_data_uri(photo_path)
    now_bkk = datetime.now(ZoneInfo("Asia/Bangkok"))
    today_th = now_bkk.strftime("%d/%m/%Y")
    safe_cat = html.escape((category or "รู้ทันข่าวร้อน").strip()[:36])
    safe_title = html.escape(title.strip()[:120])
    safe_summary = html.escape(summary.strip()[:180])
    safe_source = html.escape((source_name or "คิดให้คุ้ม").strip()[:48])
    bullet_items = [html.escape(b.strip()[:100]) for b in bullets if b and b.strip()][:3]

    if photo_uri:
        hero_bg = f'<img class="hero-img" src="{photo_uri}" alt="news" />'
    else:
        hero_bg = '<div class="hero-fallback"></div>'

    bullets_html = "".join(
        f'<div class="bullet-row"><span class="dot">●</span><span>{item}</span></div>'
        for item in bullet_items
    )

    # Distinct STRUCTURAL layout + daily rotating palette per Photo Post slot:
    # 10:00 (Morning Economy) -> Full-bleed TOP Hero Photo + rotating Navy-Gold / Charcoal-Amber Macro Desk
    # 15:30 (Afternoon Hot News) -> Editorial Text Deck TOP + Rounded Inset Photo BOTTOM (Emerald / Coral Alert!)
    is_afternoon = now_bkk.hour >= 13
    day_variant = now_bkk.toordinal() % 2
    if not is_afternoon:
        if day_variant == 0:
            pal = {
                "bg": "#0b1220",
                "bg_overlay_rgb": "11,18,32",
                "badge": "#0284c7",
                "badge_shadow": "rgba(2, 132, 199, 0.45)",
                "accent": "#38bdf8",
                "headline": "#fde047",
                "card_bg": "rgba(30, 41, 59, 0.78)",
                "brand": "#38bdf8",
                "fallback": "radial-gradient(circle at 30% 30%, #0284c7 0%, #1e293b 55%, #0b1220 100%)",
                "tag_icon": "📈",
                "footer_label": "คิดให้คุ้ม • วิเคราะห์เศรษฐกิจ & คาดการณ์เช้า",
            }
        else:
            pal = {
                "bg": "#18120e",
                "bg_overlay_rgb": "24,18,14",
                "badge": "#d97706",
                "badge_shadow": "rgba(217, 119, 6, 0.45)",
                "accent": "#fbbf24",
                "headline": "#fef08a",
                "card_bg": "rgba(44, 34, 26, 0.80)",
                "brand": "#fbbf24",
                "fallback": "radial-gradient(circle at 30% 30%, #d97706 0%, #292018 55%, #18120e 100%)",
                "tag_icon": "💰",
                "footer_label": "คิดให้คุ้ม • มัดรวมเศรษฐกิจเช้า & คาดการณ์",
            }
        doc_html = f"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8" />
<style>
{font_css}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  width: 1080px;
  height: 1350px;
  overflow: hidden;
  font-family: 'Kanit', 'Noto Sans Thai', 'Garuda', sans-serif;
  background: {pal['bg']};
  color: #f8fafc;
  display: flex;
  flex-direction: column;
}}
.hero {{
  position: relative;
  width: 1080px;
  height: 620px;
  overflow: hidden;
  background: linear-gradient(135deg, #1e293b, {pal['bg']});
}}
.hero-img {{ width: 100%; height: 100%; object-fit: cover; filter: contrast(1.06) brightness(0.92); }}
.hero-fallback {{ width: 100%; height: 100%; background: {pal['fallback']}; }}
.hero-overlay {{
  position: absolute; inset: 0;
  background: linear-gradient(180deg, rgba({pal['bg_overlay_rgb']},0.35) 0%, rgba({pal['bg_overlay_rgb']},0.12) 45%, rgba({pal['bg_overlay_rgb']},0.98) 100%);
}}
.top-bar {{ position: absolute; top: 38px; left: 48px; right: 48px; display: flex; justify-content: space-between; align-items: center; }}
.badge {{ background: {pal['badge']}; color: #ffffff; font-size: 28px; font-weight: 700; padding: 12px 26px; border-radius: 12px; box-shadow: 0 10px 24px {pal['badge_shadow']}; }}
.date-pill {{ background: rgba(15, 23, 42, 0.84); border: 2px solid rgba(248, 250, 252, 0.25); color: #e2e8f0; font-size: 24px; font-weight: 600; padding: 10px 22px; border-radius: 999px; }}
.content {{ flex: 1; padding: 20px 52px 44px 52px; display: flex; flex-direction: column; justify-content: space-between; background: {pal['bg']}; }}
.headline {{ font-size: 52px; line-height: 1.24; font-weight: 800; color: {pal['headline']}; margin-bottom: 18px; text-shadow: 0 3px 14px rgba(0, 0, 0, 0.5); }}
.summary {{ font-size: 30px; line-height: 1.45; color: #e2e8f0; margin-bottom: 24px; }}
.bullets {{ display: flex; flex-direction: column; gap: 14px; background: {pal['card_bg']}; border-left: 8px solid {pal['accent']}; border-radius: 16px; padding: 22px 26px; }}
.bullet-row {{ display: flex; align-items: flex-start; gap: 14px; font-size: 27px; line-height: 1.38; color: #f8fafc; }}
.dot {{ color: {pal['accent']}; font-size: 22px; margin-top: 4px; }}
.footer {{ margin-top: 22px; padding-top: 18px; border-top: 2px solid rgba(148, 163, 184, 0.25); display: flex; justify-content: space-between; align-items: center; font-size: 24px; color: #94a3b8; }}
.brand {{ color: {pal['brand']}; font-weight: 700; font-size: 26px; }}
</style>
</head>
<body>
  <div class="hero">
    {hero_bg}
    <div class="hero-overlay"></div>
    <div class="top-bar">
      <div class="badge">{pal['tag_icon']} {safe_cat}</div>
      <div class="date-pill">{today_th}</div>
    </div>
  </div>
  <div class="content">
    <div>
      <h1 class="headline">{safe_title}</h1>
      <p class="summary">{safe_summary}</p>
      <div class="bullets">{bullets_html}</div>
    </div>
    <div class="footer">
      <span class="brand">{pal['footer_label']}</span>
      <span>ที่มา: {safe_source}</span>
    </div>
  </div>
</body>
</html>
"""
    else:
        is_warn_card = any(k in f"{category} {title}".lower() for k in ("เตือนภัย", "ระวัง", "มิจฉาชีพ", "ดูดเงิน", "ไฟไหม้", "น้ำท่วม", "ฝุ่น", "กฎหมาย", "กฎใหม่", "ด่วน"))
        if is_warn_card or day_variant == 1:
            af_bg = "linear-gradient(170deg, #fff1f2 0%, #ffe4e6 100%)"
            af_ink, af_sub, af_badge, af_border, af_num_bg, af_icon = "#881337", "#9f1239", "#e11d48", "#fda4af", "#be123c", "⚠️"
            af_footer = "คิดให้คุ้ม • ข่าวเด่น & เตือนภัยรอบบ่าย"
        else:
            af_bg = "linear-gradient(170deg, #ecfdf5 0%, #d1fae5 100%)"
            af_ink, af_sub, af_badge, af_border, af_num_bg, af_icon = "#022c22", "#065f46", "#059669", "#a7f3d0", "#059669", "🔥"
            af_footer = "คิดให้คุ้ม • ข่าวเด่นวันนี้รอบบ่าย"
        numbered_html = "".join(
            f'<div class="num-card"><span class="num-badge">{i + 1}</span><span>{item}</span></div>'
            for i, item in enumerate(bullet_items)
        )
        doc_html = f"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8" />
<style>
{font_css}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  width: 1080px;
  height: 1350px;
  overflow: hidden;
  font-family: 'Kanit', 'Noto Sans Thai', 'Garuda', sans-serif;
  background: {af_bg};
  color: {af_ink};
  padding: 46px 52px 38px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}}
.top-meta {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }}
.badge {{ background: {af_badge}; color: #ffffff; font-size: 27px; font-weight: 700; padding: 10px 26px; border-radius: 999px; box-shadow: 0 8px 18px rgba(15, 23, 42, 0.18); }}
.date-pill {{ background: #ffffff; border: 2px solid {af_badge}; color: {af_sub}; font-size: 24px; font-weight: 600; padding: 8px 22px; border-radius: 999px; }}
.headline {{ font-size: 48px; line-height: 1.24; font-weight: 800; color: {af_ink}; margin-bottom: 14px; }}
.summary {{ font-size: 27px; line-height: 1.42; color: {af_sub}; margin-bottom: 20px; }}
.num-list {{ display: flex; flex-direction: column; gap: 12px; margin-bottom: 24px; }}
.num-card {{
  display: flex; align-items: center; gap: 16px;
  background: #ffffff; border: 2.5px solid {af_border}; border-radius: 18px;
  padding: 15px 22px; font-size: 26px; line-height: 1.32; color: #0f172a;
  box-shadow: 0 6px 14px rgba(15, 23, 42, 0.08);
}}
.num-badge {{
  flex-shrink: 0; width: 40px; height: 40px; border-radius: 12px;
  background: {af_num_bg}; color: #ffffff; font-weight: 700; font-size: 24px;
  display: flex; align-items: center; justify-content: center;
}}
.bottom-photo-card {{
  position: relative; width: 100%; height: 390px; border-radius: 28px;
  overflow: hidden; border: 6px solid #ffffff;
  box-shadow: 0 18px 34px rgba(15, 23, 42, 0.18);
}}
.hero-img {{ width: 100%; height: 100%; object-fit: cover; }}
.hero-fallback {{ width: 100%; height: 100%; background: radial-gradient(circle at 30% 30%, {af_badge} 0%, {af_sub} 70%, {af_ink} 100%); }}
.footer {{ margin-top: 18px; display: flex; justify-content: space-between; align-items: center; font-size: 23px; color: {af_sub}; }}
.brand {{ font-weight: 700; font-size: 25px; color: {af_num_bg}; }}
</style>
</head>
<body>
  <div>
    <div class="top-meta">
      <div class="badge">{af_icon} {safe_cat}</div>
      <div class="date-pill">{today_th}</div>
    </div>
    <h1 class="headline">{safe_title}</h1>
    <p class="summary">{safe_summary}</p>
    <div class="num-list">{numbered_html}</div>
  </div>
  <div>
    <div class="bottom-photo-card">{hero_bg}</div>
    <div class="footer">
      <span class="brand">{af_footer}</span>
      <span>ที่มา: {safe_source}</span>
    </div>
  </div>
</body>
</html>
"""
    chrome_bin = find_chrome_executable()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=chrome_bin,
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            page = browser.new_page(viewport={"width": 1080, "height": 1350}, device_scale_factor=1)
            page.set_content(doc_html, wait_until="load")
            page.screenshot(path=str(output_path), type="png")
        finally:
            browser.close()
    return output_path
