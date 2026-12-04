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
    today_th = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y")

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
  background: #0b1220;
  color: #f8fafc;
  display: flex;
  flex-direction: column;
}}
.hero {{
  position: relative;
  width: 1080px;
  height: 620px;
  overflow: hidden;
  background: linear-gradient(135deg, #1e293b, #0f172a);
}}
.hero-img {{
  width: 100%;
  height: 100%;
  object-fit: cover;
  filter: contrast(1.06) brightness(0.92);
}}
.hero-fallback {{
  width: 100%;
  height: 100%;
  background: radial-gradient(circle at 30% 30%, #dc2626 0%, #1e293b 55%, #0b1220 100%);
}}
.hero-overlay {{
  position: absolute;
  inset: 0;
  background: linear-gradient(180deg, rgba(11,18,32,0.35) 0%, rgba(11,18,32,0.12) 45%, rgba(11,18,32,0.98) 100%);
}}
.top-bar {{
  position: absolute;
  top: 38px;
  left: 48px;
  right: 48px;
  display: flex;
  justify-content: space-between;
  align-items: center;
}}
.badge {{
  background: #dc2626;
  color: #ffffff;
  font-size: 28px;
  font-weight: 700;
  padding: 12px 26px;
  border-radius: 12px;
  box-shadow: 0 10px 24px rgba(220, 38, 38, 0.45);
}}
.date-pill {{
  background: rgba(15, 23, 42, 0.84);
  border: 2px solid rgba(248, 250, 252, 0.25);
  color: #e2e8f0;
  font-size: 24px;
  font-weight: 600;
  padding: 10px 22px;
  border-radius: 999px;
}}
.content {{
  flex: 1;
  padding: 20px 52px 44px 52px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  background: #0b1220;
}}
.headline {{
  font-size: 52px;
  line-height: 1.24;
  font-weight: 800;
  color: #fde047;
  margin-bottom: 18px;
  text-shadow: 0 3px 14px rgba(0, 0, 0, 0.5);
}}
.summary {{
  font-size: 30px;
  line-height: 1.45;
  color: #e2e8f0;
  margin-bottom: 24px;
}}
.bullets {{
  display: flex;
  flex-direction: column;
  gap: 14px;
  background: rgba(30, 41, 59, 0.72);
  border-left: 8px solid #facc15;
  border-radius: 16px;
  padding: 22px 26px;
}}
.bullet-row {{
  display: flex;
  align-items: flex-start;
  gap: 14px;
  font-size: 27px;
  line-height: 1.38;
  color: #f8fafc;
}}
.dot {{
  color: #facc15;
  font-size: 22px;
  margin-top: 4px;
}}
.footer {{
  margin-top: 22px;
  padding-top: 18px;
  border-top: 2px solid rgba(148, 163, 184, 0.25);
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 24px;
  color: #94a3b8;
}}
.brand {{
  color: #38bdf8;
  font-weight: 700;
  font-size: 26px;
}}
</style>
</head>
<body>
  <div class="hero">
    {hero_bg}
    <div class="hero-overlay"></div>
    <div class="top-bar">
      <div class="badge">🚨 {safe_cat}</div>
      <div class="date-pill">{today_th}</div>
    </div>
  </div>
  <div class="content">
    <div>
      <h1 class="headline">{safe_title}</h1>
      <p class="summary">{safe_summary}</p>
      <div class="bullets">
        {bullets_html}
      </div>
    </div>
    <div class="footer">
      <span class="brand">คิดให้คุ้ม • รู้ทันข่าว &amp; ข่าวรอบโลก</span>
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
