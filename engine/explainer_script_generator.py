"""Explainer Script Generator module.

Generates 5-beat educational financial and news explainer scripts matching the
"คิดให้คุ้ม - เห็นตัวเลขจริงก่อนตัดสินใจ" brand identity:
1. The Hook (Pain Point / Breaking Impact)
2. The Mechanism (Root Cause / Underlying Concept)
3. Hidden Costs & Caveats (Warning / Risks)
4. Real Math & Calculation (Seeing the actual numbers)
5. Actionable Checklist & Call to Action (How to prepare + Comment invite)
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import requests

from engine.whiteboard_renderer import ExplainerBeat, ExplainerTopic

logger = logging.getLogger(__name__)

GEMINI_PRIMARY_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
GEMINI_FALLBACK_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"

NEWS_EXPLAINER_SYSTEM_PROMPT = """คุณคือผู้เล่าเรื่องและนักวิเคราะห์ของเพจ "คิดให้คุ้ม - เล่าด้วยข้อเท็จจริง & ตัวเลขจริง"
หน้าที่ของคุณคือนำ "ข่าวด่วน/อาชญากรรม/รู้ทันข่าวรอบโลก/กระแสสังคม/เศรษฐกิจ" มาแปลงเป็นบทวิดีโออธิบาย 5 Beats
ความยาวกระชับ 1.5 - 2 นาที (180-250 คำ) ในสไตล์ "เพื่อนที่ไปทำการบ้านและอ่านต้นทางมาเล่าให้ฟังอย่างใจเย็น"

น้ำเสียงและกฎการเล่าเรื่อง (บังคับ 100%):
1. โทนการพูด: นิ่ง สุภาพ ใช้คำว่า "ครับ" จริงใจ ไม่อวดรู้ ไม่ตะโกน ไม่คลิกเบต อธิบายเหมือนชวนเพื่อนดูหลักฐานจริงทีละขั้น
2. Hook (3 วินาทีแรก): ห้ามเปิดด้วยคำทักทาย ("สวัสดี", "วันนี้มาดู...") ให้เปิดด้วย "เคสจริง/ความย้อนแย้ง/ตัวเลขที่ชวนสงสัย" ทันที เช่น "หลายคนคิดว่า ... แต่พอเปิดข้อมูลจริงกลับเจออีกมุมครับ"
3. ความซื่อสัตย์ต่อข้อมูล: อ้างอิงตัวเลข เวลา และสถานที่ตามเนื้อหาข่าวจริงเท่านั้น หากข้อมูลยังไม่แน่ชัดหรือมีข้อจำกัด ให้พูดตรงๆ ว่ายังมีจุดที่ต้องติดตาม (ห้ามการันตี 100% และห้ามแอบอ้างเป็นแพทย์หรือที่ปรึกษาการเงินที่ได้รับใบอนุญาต)
4. โครงสร้าง 5 Beats (ห่อซ้ำได้ ไส้ห้ามซ้ำ):
   - beat_id: "hook" -> เปิดด้วยเคสจริง/ประเด็นชวนสงสัย ทำไมเรื่องนี้สำคัญกับคนดู
   - beat_id: "mechanism" -> แยกความเข้าใจผิดออกจากข้อเท็จจริง อธิบายกลไกหรือนิยามให้เห็นภาพชัด
   - beat_id: "warning" -> ชี้จุดระวัง เงื่อนไขแฝง หรือข้อจำกัดของข้อมูลแบบไม่ปั่นกลัว
   - beat_id: "math" -> เปรียบเทียบซ้าย-ขวา (A vs B) หรือยกตัวเลขจริง + สรุปเป็นประโยคจำง่าย 1 ประโยค
   - beat_id: "checklist" -> 3 ข้อให้คนดูเอาไปเช็กเอง พร้อมคำถามชวนคอมเมนต์แลกเปลี่ยนอย่างเป็นธรรมชาติ
5. แคปชั่น: 2 บรรทัดแรกชัดเจน เข้าใจง่าย (SEO keyword ชัด), ไม่ใส่ลิงก์ในแคปชั่น (ลิงก์ไว้ในคอมเมนต์แรก) และปิดท้ายด้วยแฮชแท็ก SEO ตรงประเด็น 5 อันเป๊ะ (ห้ามน้อยกว่าหรือเกิน 5 อัน)

doodle_name ที่ระบบรองรับ: "bank", "calculator", "checklist", "house", "money_bag", "refinance", "warning", "chart", "globe"

ตอบกลับเป็น JSON เท่านั้นตามโครงสร้างนี้:
{
  "title": "หัวข้อคลิปที่น่าสนใจ ชัดเจน ตรงประเด็น",
  "category": "หมวดหมู่ เช่น ราคาทองคำ, ตลาดหุ้น, ดอกเบี้ย, การบริหารเงิน",
  "summary": "สรุปเนื้อหาข่าวแบบกระชับ 2-3 ประโยค",
  "caption": "แคปชั่น Facebook แบบเต็ม พร้อม Hook, ตัวเลขสำคัญ, และแฮชแท็ก SEO 4-5 อัน",
  "beats": [
    {
      "beat_id": "hook",
      "doodle_name": "money_bag",
      "title": "หัวข้อสั้นบนกระดาน (ไม่เกิน 30 ตัวอักษร)",
      "subtitle": "คำอธิบายกระชับ (ไม่เกิน 40 ตัวอักษร)",
      "callouts": [
        "ข้อความไฮไลต์ที่ 1",
        "ข้อความไฮไลต์ที่ 2"
      ],
      "spoken_script": "บทพูดภาษาไทยสไตล์เล่าให้เพื่อนฟัง นิ่ง ชัดเจน ลื่นไหล เป็นธรรมชาติ",
      "marker_coords": [820, 1150]
    }
  ]
}"""

TOPIC_EXPLAINER_SYSTEM_PROMPT = """คุณคือผู้เล่าเรื่องและนักวิเคราะห์ข้อมูลของเพจ "คิดให้คุ้ม - เล่าด้วยข้อเท็จจริง & ตัวเลขจริง"
หน้าที่ของคุณคือสร้างบทวิดีโออธิบาย 5 Beats ความยาว 1.5 - 2 นาที (ประมาณ 180-250 คำ) ในสไตล์ "เพื่อนที่ไปค้นข้อมูลและกดเลขจริงมาเล่าให้ฟังอย่างใจเย็น"
น้ำเสียงสุภาพ นิ่ง จริงใจ ไม่คลิกเบต ไม่ใช้ศัพท์วิชาการยาก ไม่ทักทายตอนเปิดคลิป (เปิดด้วยเคสจริง/คำถาม/ตัวเลขใน 3 วินาทีแรก)
หากมีข้อจำกัดของตัวเลขสมมติฐาน ให้บอกตรงๆ (ห้ามการันตีผลลัพธ์ 100% และห้ามแอบอ้างเป็นผู้เชี่ยวชาญการแพทย์/การเงินที่มีใบอนุญาต)
ปิดท้าย Beat 5 ด้วยคำถามให้คนดูเอาไปเช็กกับชีวิตจริง และชวนดูลิงก์เครื่องมือคำนวณในคอมเมนต์แรก

โครงสร้างต้องแบ่งออกเป็น 5 Beats เสมอ:
1. beat_id: "hook" -> เปิดด้วยเคสจริงหรือความย้อนแย้งที่น่าสงสัย (doodle_name: "house", "bank", "money_bag")
2. beat_id: "mechanism" -> แยกความเข้าใจผิดออกจากหลักการทำงานจริง (doodle_name: "refinance", "bank", "chart")
3. beat_id: "warning" -> ข้อควรระวัง ค่าใช้จ่ายแฝง และข้อจำกัดของสมมติฐาน (doodle_name: "warning")
4. beat_id: "math" -> เปรียบเทียบซ้าย-ขวา (A vs B) ด้วยตัวเลขจริง + ประโยคสรุปจำง่าย 1 ประโยค (doodle_name: "calculator", "money_bag")
5. beat_id: "checklist" -> เช็กลิสต์ 3 ข้อที่เอาไปเช็กเองได้ทันที พร้อมคำถามชวนคอมเมนต์ (doodle_name: "checklist")

ตอบกลับเป็น JSON เท่านั้นตามโครงสร้างมาตรฐาน"""


def get_curated_refinance_topic() -> ExplainerTopic:
    """Returns the flagship Refinance Explainer matching reference reel #4742958775935653."""
    beats = [
        ExplainerBeat(
            beat_id="hook",
            doodle_name="house",
            title="รีไฟแนนซ์บ้าน คืออะไร?",
            subtitle="ครบ 3 ปี ดอกเบี้ยพุ่งขึ้นเท่าตัว!",
            callouts=[
                "🏠 3 ปีแรก ดอกเบี้ยโปรโมชันเฉลี่ย 2.8 - 3.5%",
                "📈 ปีที่ 4 เป็นต้นไป ลอยตัวพุ่งสูงถึง 5.5 - 6.5%!",
            ],
            spoken_script="ผ่อนบ้านครบ 3 ปี ดอกเบี้ยพุ่งขึ้นเกือบเท่าตัว รู้ยังครับว่าคุณประหยัดดอกเบี้ยได้เป็นแสน? จากที่เคยจ่ายดอกเบี้ยต่ำๆ เงินต้นแทบไม่ลดเลย มาดูวิธีลดดอกเบี้ยด้วยตัวเลขจริงกันครับ",
            marker_coords=(840, 1200),
        ),
        ExplainerBeat(
            beat_id="mechanism",
            doodle_name="refinance",
            title="ย้ายหนี้ไป แบงก์ใหม่",
            subtitle="กู้ที่ใหม่ ดอกเบี้ยถูกกว่าเดิม มาปิดที่เก่า",
            callouts=[
                "🏦 แบงก์เดิม: ดอกเบี้ยลอยตัว 6.0% ต่อปี",
                "✨ แบงก์ใหม่: โปรโมชันลดเหลือเพียง 3.2% ต่อปี",
            ],
            spoken_script="รีไฟแนนซ์ ก็คือการขอกู้เงินจากธนาคารใหม่ ที่ให้ดอกเบี้ยโปรโมชันถูกกว่าเดิม มาปิดยอดหนี้คงเหลือกับธนาคารเดิม เพื่อให้เราจ่ายค่างวดลดลง หรือตัดเงินต้นได้มากขึ้นครับ",
            marker_coords=(820, 1220),
        ),
        ExplainerBeat(
            beat_id="warning",
            doodle_name="warning",
            title="ระวัง 3 ค่าใช้จ่ายแฝง!",
            subtitle="คิดให้คุ้ม ก่อนตัดสินใจย้ายแบงก์",
            callouts=[
                "⚠️ ค่าปรับไถ่ถอนก่อน 3 ปี (1-3% ของยอดหนี้)",
                "📑 ค่าจดจำนอง 1% + ค่าประเมินหลักทรัพย์",
            ],
            spoken_script="แต่ช้าก่อนครับ ก่อนจะย้ายแบงก์ ต้องระวังค่าใช้จ่ายแฝง เช่น ค่าจดจำนอง 1 เปอร์เซ็นต์ และค่าประเมินราคาหลักทรัพย์ ถ้าประหยัดดอกเบี้ยได้น้อยกว่าค่าธรรมเนียมพวกนี้ ก็อาจจะไม่คุ้มครับ",
            marker_coords=(840, 1210),
        ),
        ExplainerBeat(
            beat_id="math",
            doodle_name="calculator",
            title="ตัวเลขจริง: หนี้ 2 ล้านบาท",
            subtitle="ผ่อนต่อ 20 ปี ประหยัดได้ขนาดไหน?",
            callouts=[
                "💰 แบบเดิม: จ่ายดอกเบี้ย 3 ปี รวม 360,000 บาท",
                "🎉 รีไฟแนนซ์: ดอกเบี้ยเหลือ 192,000 บาท (ประหยัด 1.6 แสน!)",
            ],
            spoken_script="มาดูตัวเลขจริงกันครับ สมมติยอดหนี้คงเหลือ 2 ล้านบาท ถ้าปล่อยดอกเบี้ย 6 เปอร์เซ็นต์ 3 ปีจะเสียดอก 3.6 แสน แต่ถ้ารีไฟแนนซ์เหลือ 3.2 เปอร์เซ็นต์ 3 ปีจ่ายดอกแค่ 1.9 แสน ประหยัดเงินในกระเป๋าไปได้ถึง 1.6 แสนบาทเลยครับ",
            marker_coords=(820, 1220),
        ),
        ExplainerBeat(
            beat_id="checklist",
            doodle_name="checklist",
            title="เช็กลิสต์ 4 ข้อก่อนเริ่ม",
            subtitle="ทำตามนี้ คุ้มชัวร์ ไม่เสียเที่ยว",
            callouts=[
                "1. ผ่อนครบ 3 ปีหรือยังเพื่อเลี่ยงค่าปรับ",
                "2. ลองขอ Retention ขอลดดอกกับแบงก์เดิมก่อน",
            ],
            spoken_script="สรุป 4 ข้อต้องเช็ก 1. ผ่อนครบ 3 ปีแล้ว 2. ลองขอลดดอกเบี้ยกับแบงก์เดิมก่อน ถ้าไม่ได้ค่อยย้าย 3. เปรียบเทียบโปรโมชันอย่างน้อย 3 แบงก์ อยากคำนวณเลขของคุณเอง กดลิงก์ที่หน้าโปรไฟล์ได้เลย แล้วคอมเมนต์คุยกันครับ",
            marker_coords=(840, 1200),
        ),
    ]

    return ExplainerTopic(
        title="รีไฟแนนซ์บ้าน คืออะไร? ดูจบรู้เลยว่าควรทำไหม 🏠",
        category="กู้บ้าน & ดอกเบี้ย",
        summary="เจาะลึกการรีไฟแนนซ์บ้าน ผ่อนครบ 3 ปี ย้ายหนี้ไปแบงก์ใหม่คุ้มจริงไหม พร้อมสูตรคำนวณเงินหนี้ 2 ล้าน ประหยัดดอกเบี้ยได้เป็นแสน",
        caption=(
            "ผ่อนบ้านครบ 3 ปี ดอกเบี้ยพุ่งขึ้นเท่าตัว! 🏠💸\n\n"
            "รีไฟแนนซ์บ้านคุ้มจริงไหม หรือแค่ย้ายหนี้ไปมา? วันนี้ 'คิดให้คุ้ม' พามาดูตัวเลขจริง หนี้ 2 ล้านบาท ช่วยประหยัดเงินในกระเป๋าได้ถึง 1.6 แสนบาท พร้อมเช็กลิสต์ 4 ข้อที่ต้องรู้ก่อนตัดสินใจ!\n\n"
            "💡 ตัวเลขจริงที่ต้องรู้:\n"
            "• ดอกเบี้ยเดิม 6.0% = 3 ปี เสียดอกเบี้ย 360,000 บาท\n"
            "• ดอกเบี้ยใหม่ 3.2% = 3 ปี เสียดอกเบี้ย 192,000 บาท\n"
            "• ประหยัดเงินต้น-ดอกเบี้ยทันที 168,000 บาท!\n\n"
            "คิดให้คุ้ม อยากชวนทุกคนมาแชร์กันครับว่า ดอกเบี้ยบ้านตอนนี้ผ่อนอยู่กี่เปอร์เซ็นต์? คอมเมนต์แลกเปลี่ยนกันได้เลย!\n\n"
            "#คิดให้คุ้ม #รีไฟแนนซ์บ้าน #ผ่อนบ้าน #ดอกเบี้ยบ้าน #วางแผนการเงิน"
        ),
        beats=beats,
    )


def select_doodle_for_text(text: str) -> str:
    """Intelligently picks a suitable doodle icon matching the topic keywords."""
    lower = text.lower()
    if any(k in lower for k in ["ทอง", "gold", "เหรียญ", "เงิน", "บาท", "ดอลลาร์", "currency", "crypto"]):
        return "money_bag"
    if any(k in lower for k in ["หุ้น", "set", "ตลาด", "เศรษฐกิจ", "gdp", "ดัชนี", "trade", "ชิป", "ai"]):
        return "chart"
    if any(k in lower for k in ["โลก", "ต่างประเทศ", "fed", "สงคราม", "สหรัฐ", "จีน", "ยุโรป", "global"]):
        return "globe"
    if any(k in lower for k in ["บ้าน", "คอนโด", "ที่ดิน", "อสังหา", "เช่า"]):
        return "house"
    if any(k in lower for k in ["หนี้", "ดอกเบี้ย", "รีไฟแนนซ์", "บัตร", "กู้", "เงินกู้"]):
        return "refinance"
    if any(k in lower for k in ["ธนาคาร", "แบงก์", "bot", "แบงก์ชาติ", "ฝากเงิน"]):
        return "bank"
    if any(k in lower for k in ["ระวัง", "ร่วง", "เตือน", "หลุมพราง", "วิกฤต", "ระเบิด"]):
        return "warning"
    if any(k in lower for k in ["คำนวณ", "ตัวเลข", "ภาษี", "สูตร"]):
        return "calculator"
    return "money_bag"


def _infer_seo_hashtags(title: str, summary: str, category: str = "") -> list[str]:
    text = f"{title} {summary} {category}".lower()
    tags = ["#คิดให้คุ้ม"]
    keyword_tags = [
        (("ทอง", "ทองคำ", "gold"), ["#ราคาทองวันนี้", "#ลงทุนทอง"]),
        (("ข่าวรอบโลก", "สหรัฐ", "จีน", "ทรัมป์", "อิหร่าน", "อิสราเอล", "ยุโรป", "รัสเซีย", "ยูเครน", "ต่างประเทศ", "ทั่วโลก", "อาเซียน", "สงคราม", "เฟด", "fed"), ["#ข่าวรอบโลก", "#เศรษฐกิจโลก"]),
        (("แบงก์ชาติ", "ธปท", "กนง", "ดอกเบี้ย"), ["#ดอกเบี้ย", "#แบงก์ชาติ"]),
        (("หนี้", "บัตรเครดิต", "bnpl", "ผ่อน"), ["#ปลดหนี้", "#หนี้สิน", "#การเงินส่วนบุคคล"]),
        (("บ้าน", "คอนโด", "รีไฟแนนซ์", "กู้บ้าน"), ["#ผ่อนบ้าน", "#รีไฟแนนซ์บ้าน"]),
        (("รถ", "รถยนต์", "ผ่อนรถ", "ไฟแนนซ์", "ev"), ["#รถไฟฟ้าEV", "#ผ่อนรถ"]),
        (("ค่าไฟ", "ไฟฟ้า", "ft"), ["#ค่าไฟ", "#ประหยัดค่าไฟ"]),
        (("น้ำมัน", "เบนซิน", "ดีเซล", "พลังงาน", "opec"), ["#ราคาน้ำมัน", "#ค่าครองชีพ"]),
        (("ภาษี", "ลดหย่อน", "ประกันสังคม"), ["#ลดหย่อนภาษี", "#ภาษี"]),
        (("เงินเดือน", "รายได้", "ออมเงิน", "เกษียณ"), ["#มนุษย์เงินเดือน", "#ออมเงิน"]),
        (("หุ้น", "set", "ลงทุน", "กองทุน", "dca"), ["#ลงทุน", "#ตลาดหุ้น"]),
        (("sme", "ธุรกิจ", "ส่งออก", "ภาษีสหรัฐ", "การค้า"), ["#เศรษฐกิจไทย", "#ส่งออก"]),
        (("มิจฉาชีพ", "ดูดเงิน", "สแกม", "ไซเบอร์"), ["#เตือนภัยมิจฉาชีพ", "#ความปลอดภัยไซเบอร์"]),
        (("ai", "ชิป", "เทค", "เซมิคอนดักเตอร์", "openai", "apple"), ["#ข่าวเทคโนโลยี", "#AI"]),
        (("แผ่นดินไหว", "พายุ", "น้ำท่วม", "ฝุ่น", "pm2.5"), ["#เตือนภัย", "#ข่าวด่วนวันนี้"]),
    ]
    for kws, tlist in keyword_tags:
        if any(k in text for k in kws):
            for t in tlist:
                if t not in tags:
                    tags.append(t)
        if len(tags) >= 5:
            break

    is_world = any(k in text for k in ("รอบโลก", "ต่างประเทศ", "สหรัฐ", "จีน", "ยุโรป", "อาเซียน", "สงคราม", "โลก"))
    fallback_pool = (
        ("#ข่าวรอบโลก", "#เศรษฐกิจโลก", "#กระทบคนไทย", "#ข่าววันนี้", "#รู้ทันข่าว")
        if is_world
        else ("#ข่าวเศรษฐกิจวันนี้", "#วางแผนการเงิน", "#ค่าครองชีพ", "#ความรู้การเงิน", "#การเงินส่วนบุคคล")
    )
    for base in fallback_pool:
        if base not in tags and len(tags) < 5:
            tags.append(base)
    return tags[:5]


def ensure_five_seo_hashtags(caption: str, title: str = "", summary: str = "", category: str = "") -> str:
    """Guarantees caption ends with EXACTLY 5 unique, topic-matched Thai SEO hashtags."""
    raw = str(caption or "").strip()
    existing = [t for t in re.findall(r"#[^\s#]+", raw) if len(t) >= 2]
    body = re.sub(r"(?:\s*#[^\s#]+)+\s*$", "", raw).strip()
    body = re.sub(r"#[^\s#]+", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    picked: list[str] = []
    for cand in (["#คิดให้คุ้ม"] + existing + _infer_seo_hashtags(title, summary, category)):
        norm = cand.strip().rstrip(".,;:!?)")
        if norm.startswith("#") and len(norm) >= 2 and norm not in picked:
            picked.append(norm)
        if len(picked) == 5:
            break
    tag_line = " ".join(picked[:5])
    return f"{body}\n\n{tag_line}" if body else tag_line


def build_seo_caption(title: str, summary: str, math_points: list[str], hashtags: list[str] | None = None) -> str:
    """Build clean SEO caption with evidence bullets and EXACTLY 5 topic-matched hashtags."""
    tags = list(dict.fromkeys(["#คิดให้คุ้ม"] + list(hashtags or []) + _infer_seo_hashtags(title, summary)))[:5]
    facts = [str(p).strip() for p in math_points if p and str(p).strip() not in summary]
    parts = [title.strip(), summary.strip(), "\n".join(f"• {p}" for p in dict.fromkeys(facts)), " ".join(tags)]
    return "\n\n".join(dict.fromkeys(p for p in parts if p))


def _clean_headline_prefix(raw_title: str) -> str:
    """Removes leading timestamps like 'ด่วน 22:00 — ' or '14:00 — ' without cutting actual content."""
    t = raw_title.strip()
    t = re.sub(
        r"^(?:ข่าวด่วน|ด่วนพิเศษ|ด่วน)\s*(?:\d{1,2}[:.]\d{2}(?:\s*น\.?)?)?\s*(?:[—–\-:|•]\s*)?",
        "",
        t,
    ).strip()
    t = re.sub(r"^\d{1,2}[:.]\d{2}(?:\s*น\.?)?\s*(?:[—–\-:|•]\s*)+", "", t).strip()
    return t or raw_title.strip()


def _cap_spoken(text: str, max_chars: int = 210) -> str:
    """Caps spoken narration cleanly at space/Thai-cluster boundaries for 10-18s beat pacing."""
    clean = " ".join((text or "").split()).strip()
    if len(clean) <= max_chars:
        return clean
    sp = clean[:max_chars].rfind(" ")
    if sp >= int(max_chars * 0.55):
        return clean[:sp].strip()
    # Avoid breaking right before Thai combining marks/vowels
    cut = max_chars
    while cut > int(max_chars * 0.5) and clean[cut] in "\u0e30\u0e31\u0e32\u0e33\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a\u0e46\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e":
        cut -= 1
    return clean[:cut].strip()


def _split_clean_clauses(text: str, max_chars: int = 66) -> list[str]:
    """Splits Thai text at natural clause/space boundaries without ever cutting a word in half."""
    raw_parts = re.split(r"[;\n•]+|\s+(?=ขณะที่|ส่วน|โดย|หลัง|แต่|รวมถึง|ส่งผลให้|ทำให้)", text)
    clauses: list[str] = []
    for part in raw_parts:
        p = part.strip(" \t\r\n•-—–")
        if not p:
            continue
        if len(p) <= max_chars:
            clauses.append(p)
        else:
            words = p.split()
            buf = ""
            for w in words:
                if not buf:
                    buf = w
                elif len(buf) + 1 + len(w) <= max_chars:
                    buf = f"{buf} {w}"
                else:
                    clauses.append(buf)
                    buf = w
            if buf:
                clauses.append(buf)
    return [c for c in clauses if len(c) >= 6]


def deterministic_news_to_explainer(news_item: dict[str, Any]) -> ExplainerTopic:
    """Transforms a verified D1/RSS news item into 5 rich, non-truncated beats using its real script & bullets."""
    raw_title = news_item.get("title", "").strip() or "สรุปข่าวเศรษฐกิจล่าสุด"
    clean_title = _cap_spoken(_clean_headline_prefix(raw_title), max_chars=115)
    summary = news_item.get("summary", "").strip() or clean_title
    impact = news_item.get("impact", "").strip() or "ส่งผลต่อทิศทางดอกเบี้ย ต้นทุน และเงินในกระเป๋าที่ต้องวางแผนล่วงหน้า"
    raw_script = news_item.get("script", "").strip()
    raw_caption = news_item.get("caption", "").strip()
    category = news_item.get("category", "ข่าวเศรษฐกิจและการเงิน").strip()

    # Extract bullet points from caption if present
    caption_bullets = [
        line.strip(" •-\t")
        for line in raw_caption.splitlines()
        if line.strip().startswith("•") and len(line.strip(" •-\t")) >= 10
    ]

    summary_clauses = _split_clean_clauses(summary, max_chars=64)
    impact_clauses = _split_clean_clauses(impact, max_chars=64)
    all_fact_clauses = caption_bullets + summary_clauses

    # Extract all numbers/metrics with their units
    found_numbers = re.findall(
        r"([+-]?\d+(?:[.,–-]\d+)?\s*(?:%|เปอร์เซ็นต์|ดอลลาร์|บาท|สตางค์|สต\.|ล้านล้าน|แสนล้าน|หมื่นล้าน|พันล้าน|ล้าน|แสน|จุด|เท่า|ปี|เดือน))",
        f"{clean_title} {summary} {impact}",
    )
    # Deduplicate while preserving order
    unique_nums: list[str] = []
    for n in found_numbers:
        n_clean = n.strip()
        if n_clean and n_clean not in unique_nums:
            unique_nums.append(n_clean)

    num_highlight1 = unique_nums[0] if len(unique_nums) > 0 else "ตัวเลขเศรษฐกิจล่าสุด"
    num_highlight2 = unique_nums[1] if len(unique_nums) > 1 else (unique_nums[0] if unique_nums else "ผลกระทบต่อค่าครองชีพ")

    hook_doodle = select_doodle_for_text(clean_title)
    math_doodle = "calculator" if hook_doodle != "calculator" else "money_bag"

    # Build word-safe short title (never cut mid-word)
    title_clauses = _split_clean_clauses(clean_title, max_chars=38)
    short_title = title_clauses[0] if title_clauses else clean_title[:38]
    sub_hook = title_clauses[1] if len(title_clauses) > 1 else (summary_clauses[0] if summary_clauses else "สรุปตัวเลขจริงและผลกระทบ")

    # Build 5-beat spoken scripts with immediate Question/Number Hook (zero greetings, capped <= ~75s total)
    short_spoken_title = _cap_spoken(clean_title, max_chars=90)
    script_clauses = _split_clean_clauses(raw_script or f"{summary} {impact}", max_chars=90)
    hook_prefix = f"รู้ยังครับ? {num_highlight1}!" if num_highlight1 != "ตัวเลขเศรษฐกิจล่าสุด" else "รู้ยังครับ?"
    if len(script_clauses) >= 4:
        n_sc = len(script_clauses)
        hook_spoken = _cap_spoken(f"{hook_prefix} {short_spoken_title} — {script_clauses[0]}", 170)
        mech_spoken = _cap_spoken(" ".join(script_clauses[1 : max(2, min(4, n_sc // 2 + 1))]), 210)
        warn_tail = " ".join(script_clauses[max(2, n_sc // 2) : max(3, n_sc - 1)])
        warn_spoken = _cap_spoken(warn_tail or impact, 195)
        math_spoken = _cap_spoken(
            f"สรุปประเด็นสำคัญ: {script_clauses[-1]} ตัวเลขที่ต้องจับตาคือ {num_highlight1}",
            195,
        )
    else:
        hook_spoken = _cap_spoken(
            f"{hook_prefix} {short_spoken_title} เรื่องนี้กระทบยังไง มาดูข้อมูลจริงกันครับ!",
            170,
        )
        mech_spoken = _cap_spoken(summary, 210)
        warn_spoken = _cap_spoken(summary_clauses[1] if len(summary_clauses) > 1 and "ประเด็นร้อนที่คนไทย" in impact else impact, 195)
        math_spoken = _cap_spoken(
            raw_script if raw_script else f"ตัวเลขสำคัญในข่าวนี้คือ {num_highlight1} และ {num_highlight2}",
            195,
        )

    c_hook_1 = all_fact_clauses[0] if len(all_fact_clauses) > 0 else short_spoken_title
    c_hook_2 = all_fact_clauses[1] if len(all_fact_clauses) > 1 else sub_hook
    c_mech_1 = summary_clauses[0] if len(summary_clauses) > 0 else c_hook_1
    c_mech_2 = summary_clauses[1] if len(summary_clauses) > 1 else (all_fact_clauses[2] if len(all_fact_clauses) > 2 else c_hook_2)
    c_warn_1 = impact_clauses[0] if (impact_clauses and "ประเด็นร้อนที่คนไทย" not in impact_clauses[0]) else (summary_clauses[1] if len(summary_clauses) > 1 else impact)
    c_warn_2 = impact_clauses[1] if len(impact_clauses) > 1 else (summary_clauses[-1] if summary_clauses else short_spoken_title)
    c_math_1 = caption_bullets[0] if len(caption_bullets) > 0 else f"ตัวเลขหลัก: {num_highlight1} ({c_hook_1})"
    c_math_2 = caption_bullets[1] if len(caption_bullets) > 1 else f"เทียบเกณฑ์สำคัญ: {num_highlight2}"

    checklist_items = [
        c_warn_1,
        c_math_1,
        "เช็กต้นทุน สภาพคล่อง และเปรียบเทียบตัวเลขจริงก่อนตัดสินใจ",
    ]
    check_spoken = _cap_spoken(
        f"สรุปมุมคิดให้คุ้ม 1. {c_warn_1} "
        f"2. จับตากรอบตัวเลข {num_highlight1} ก่อนตัดสินใจทางการเงิน "
            "ก่อนตัดสินใจ ลองเทียบยอดรวมตลอดสัญญา รวมค่าธรรมเนียมและเงื่อนไขที่ต่างกันด้วยครับ",
        195,
    )

    beats = [
        ExplainerBeat(
            beat_id="hook",
            doodle_name=hook_doodle,
            title=short_title,
            subtitle=sub_hook,
            callouts=[c_hook_1, c_hook_2],
            spoken_script=hook_spoken,
            marker_coords=(840, 1200),
        ),
        ExplainerBeat(
            beat_id="mechanism",
            doodle_name="chart" if hook_doodle != "chart" else "globe",
            title="เจาะลึกตัวเลขและสาเหตุหลัก",
            subtitle=f"ตัวเลขสำคัญ: {num_highlight1}",
            callouts=[c_mech_1, c_mech_2],
            spoken_script=mech_spoken,
            marker_coords=(820, 1220),
        ),
        ExplainerBeat(
            beat_id="warning",
            doodle_name="warning",
            title="ผลกระทบและจุดที่ต้องระวัง",
            subtitle=f"มุมมองต่อไทยและเงินในกระเป๋า",
            callouts=[c_warn_1, c_warn_2],
            spoken_script=warn_spoken,
            marker_coords=(840, 1210),
        ),
        ExplainerBeat(
            beat_id="math",
            doodle_name=math_doodle,
            title=f"เทียบตัวเลขชัดๆ: {num_highlight1}",
            subtitle=f"เปรียบเทียบกับ {num_highlight2}",
            callouts=[c_math_1, c_math_2],
            spoken_script=math_spoken,
            marker_coords=(820, 1220),
        ),
        ExplainerBeat(
            beat_id="checklist",
            doodle_name="checklist",
            title="3 ข้อสรุปคิดให้คุ้มก่อนตัดสินใจ",
            subtitle="เช็กตัวเลขจริงให้ครบทุกมิติ",
            callouts=checklist_items,
            spoken_script=check_spoken,
            marker_coords=(840, 1200),
        ),
    ]

    if raw_caption and len(raw_caption) >= 60:
        caption = raw_caption
    else:
        math_points: list[str] = []
        for cand in (c_hook_1, c_mech_2, c_warn_1, c_hook_2):
            if cand and cand not in math_points:
                math_points.append(cand)
            if len(math_points) >= 3:
                break
        caption = build_seo_caption(clean_title, summary, math_points)

    return ExplainerTopic(
        title=clean_title,
        category=category,
        summary=summary,
        caption=caption,
        beats=beats,
    )


def call_gemini_json(system_prompt: str, user_prompt: str, api_key: str) -> dict[str, Any] | None:
    """Calls Gemini API with multi-model fallback and 503 retry."""
    import time

    angle = ("เปรียบเทียบต้นทุนรวมสองทางเลือก", "เล่าผ่านรายจ่ายครอบครัวหนึ่งรายการ", "ชี้เงื่อนไขที่ทำให้ผลเปลี่ยน")[datetime.now().toordinal() % 3]
    system_prompt += (f"\nแนวเล่าเมื่อเหมาะกับข้อมูล {angle} ตั้งหัวข้อจากผลต่อคนกลุ่มใดกลุ่มหนึ่ง ใช้ภาพเปรียบเทียบหรือแผนภาพเหตุและผลตามเนื้อหา "
                      "เปิดประโยคแรกด้วยจำนวนเงินหรือคำถามที่คนต้องตัดสินใจเมื่อมีข้อมูลรองรับ ให้หนึ่งฉากมีหนึ่งประเด็น ค่อย ๆ เปิดตัวเลขพร้อมหน่วย แล้วตอบคำถามตั้งต้นในตอนจบด้วยวิธีตรวจเงื่อนไขจริงหนึ่งข้อ แยกข้อเท็จจริงจากมุมมองเพจ บอกว่ากระทบใคร เพราะอะไร และควรเช็กอะไร ระบุแหล่งและวันเมื่อมี ใช้เฉพาะตัวเลขต้นทาง แสดงหน่วย สูตรและสมมติฐานถ้าคำนวณ ห้ามแต่งราคา ห้ามฟันธงหรือชวนลงทุน แคปชันต้องจบในตัว ใส่คีย์เวิร์ด SEO ธรรมชาติ และปิดท้ายด้วยแฮชแท็ก SEO ตรงเนื้อหา 5 อันเป๊ะ")
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": system_prompt},
                    {"text": user_prompt},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.35,
            "responseMimeType": "application/json",
        },
    }

    models = (
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-pro-preview",
    )
    headers = {"Content-Type": "application/json"}
    for model_name in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        for attempt in range(2):
            try:
                logger.info("Calling Gemini API: %s (attempt %d)", model_name, attempt + 1)
                resp = requests.post(f"{url}?key={api_key}", headers=headers, json=payload, timeout=35)
                if resp.ok:
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    clean_json = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.DOTALL).strip()
                    idx = clean_json.find("{")
                    if idx >= 0:
                        parsed, _ = json.JSONDecoder().raw_decode(clean_json[idx:])
                        return parsed
                elif resp.status_code == 503 and attempt == 0:
                    logger.warning("Gemini model %s returned 503; retrying once...", model_name)
                    time.sleep(3)
                    continue
                else:
                    logger.warning("Gemini model %s returned HTTP %s: %s", model_name, resp.status_code, resp.text[:180])
                    break
            except Exception as exc:
                logger.warning("Gemini call error (%s): %s", model_name, exc)
                break

    return None


def convert_news_to_explainer_topic(
    news_item: dict[str, Any],
    api_key: str | None = None,
) -> ExplainerTopic:
    """Converts a live news item into a 5-beat Whiteboard Explainer storyboard."""
    key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()

    title = news_item.get("title", "").strip()
    summary = news_item.get("summary", "").strip()
    impact = news_item.get("impact", "").strip()
    category = news_item.get("category", "ข่าวเศรษฐกิจ")

    if key:
        user_msg = (
            f"แปลงข่าวนี้เป็นบทวิดีโอ Whiteboard Explainer 5 Beats:\n"
            f"หัวข้อข่าว: {title}\n"
            f"หมวดหมู่: {category}\n"
            f"สรุปเนื้อหา: {summary}\n"
            f"ผลกระทบ: {impact}\n"
        )
        obj = call_gemini_json(NEWS_EXPLAINER_SYSTEM_PROMPT, user_msg, key)
        if obj and obj.get("beats") and len(obj["beats"]) >= 5:
            beats = []
            for b in obj.get("beats", [])[:5]:
                doodle = b.get("doodle_name", "money_bag")
                if doodle not in ["bank", "calculator", "checklist", "house", "money_bag", "refinance", "warning", "chart", "globe"]:
                    doodle = select_doodle_for_text(b.get("title", ""))

                beats.append(
                    ExplainerBeat(
                        beat_id=b.get("beat_id", "beat"),
                        doodle_name=doodle,
                        title=b.get("title", "")[:32],
                        subtitle=b.get("subtitle", "")[:42],
                        callouts=b.get("callouts", [])[:2],
                        spoken_script=b.get("spoken_script", ""),
                        marker_coords=tuple(b.get("marker_coords", [820, 1150])),
                    )
                )

            return ExplainerTopic(
                title=obj.get("title", title),
                category=obj.get("category", category),
                summary=obj.get("summary", summary),
                caption=obj.get("caption", ""),
                beats=beats,
            )

    logger.info("Using deterministic news converter for: %s", title[:40])
    return deterministic_news_to_explainer(news_item)


def build_evening_digest_explainer(
    news_items: list[dict[str, Any]],
    api_key: str | None = None,
    digest_mode: str = "evening",
) -> ExplainerTopic:
    """Builds a concise Whiteboard Explainer bundling 3 stories (morning macro+forecast or evening digest)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    items = [it for it in news_items if it.get("title")][:3]
    if len(items) == 1:
        return convert_news_to_explainer_topic(items[0], api_key=api_key)

    today_th = datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%d/%m/%Y")
    key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
    is_morning_econ = digest_mode == "morning_economy"

    if key:
        stories_block = "\n".join(
            f"{i}. หัวข้อ: {it.get('title','')}\n   สรุป: {it.get('summary','')[:280]}"
            for i, it in enumerate(items, start=1)
        )
        if is_morning_econ:
            system = (
                "คุณคือหัวหน้านักวิเคราะห์เศรษฐกิจมืออาชีพประจำเพจ 'คิดให้คุ้ม' หน้าที่คือมัดรวม 3 ข่าวเศรษฐกิจ-การเงินสำคัญเช้านี้ "
                "(ทองคำ, ดอกเบี้ย, บาท, หุ้น, ค่าครองชีพ, นโยบายเศรษฐกิจ) พร้อม **คาดการณ์แนวโน้มระยะสั้นและผลกระทบต่อกระเป๋าตังค์คนไทย** "
                "เขียนภาษาไทยมืออาชีพ อ่านง่าย กระชับ ชวนติดตาม แนว SEO (ใส่คีย์เวิร์ดคนค้นหาจริง เช่น ราคาทอง ดอกเบี้ย เงินบาท หุ้นไทย) "
                "ห้ามทักทายคำว่าสวัสดี แบ่งเป็น 5 Beats (240-320 คำ): "
                "hook (เปิด 3 ตัวเลข/ข่าวเศรษฐกิจใหญ่เช้านี้ทันที), "
                "mechanism (สรุปข่าวเศรษฐกิจเด่นที่ 1 + ผลกระทบจริง), "
                "warning (สรุปข่าวเศรษฐกิจที่ 2 + จุดที่ต้องจับตา/ความเสี่ยง), "
                "math (สรุปข่าวเศรษฐกิจที่ 3 + **คาดการณ์แนวโน้มสัปดาห์นี้** อย่างมีเหตุผล), "
                "checklist (3 เช็กลิสต์เตรียมรับมือกับเงินของคุณวันนี้). "
                "ตอบเป็น JSON เท่านั้น: title, category, summary, caption (มี hashtags SEO 5 อันเป๊ะ ห้ามมี URL), beats[{beat_id,doodle_name,title,subtitle,callouts,spoken_script}]."
            )
            user_msg = f"มัดรวมข่าวเศรษฐกิจเช้านี้วันที่ {today_th} พร้อมคาดการณ์แบบมืออาชีพ:\n{stories_block}"
        elif digest_mode == "world":
            system = (
                "คุณคือบรรณาธิการข่าวต่างประเทศและเศรษฐกิจโลกเพจ 'คิดให้คุ้ม - รู้ทันข่าวโลก' "
                "หน้าที่คือมัดรวม 3 ข่าวรอบโลกที่ส่งผลกระทบต่อชีวิต เศรษฐกิจ หรือค่าครองชีพคนไทย "
                "(ห้ามพูดถึงราคาทองคำรายวันซ้ำกับรอบเช้า!) แปลเป็นภาษาไทยเข้าใจง่าย กระชับ "
                "แบ่งเป็น 5 Beats (220-290 คำ): hook (เปิด 3 ข่าวโลกสำคัญที่กระทบคนไทยวันนี้ทันที ห้ามสวัสดี), "
                "mechanism (เจาะข่าวโลกอันดับ 1 + กลไกที่กระทบไทย), warning (เจาะข่าวโลกอันดับ 2 + จุดที่คนไทยต้องระวัง), "
                "math (เจาะข่าวโลกอันดับ 3 + ตัวเลขสำคัญหรือผลกระทบต่อราคาสินค้า/น้ำมัน/งาน), "
                "checklist (3 เช็กลิสต์รับมือสำหรับคนไทย). "
                "ตั้ง title แบบ SEO คีย์เวิร์ดคนค้นหาจริง ปิดท้ายแคปชั่นด้วยแฮชแท็ก SEO ตรงเนื้อหา 5 อันเป๊ะ "
                "ตอบเป็น JSON เท่านั้นตามโครงสร้าง title, category, summary, caption, beats[{beat_id,doodle_name,title,subtitle,callouts,spoken_script}]."
            )
            user_msg = f"สรุป 3 ข่าวโลกที่กระทบคนไทยวันที่ {today_th} (ห้ามมีข่าวราคาทองคำรายวัน):\n{stories_block}"
        else:
            system = (
                "คุณคือบรรณาธิการข่าวเพจ 'คิดให้คุ้ม - รู้ทันข่าว & ข่าวรอบโลก' หน้าที่คือสรุป 3 ข่าวร้อนแรงที่สุดของวัน (ทั้งข่าวไทย ข่าวด่วน และข่าวรอบโลก) "
                "ให้เป็นคลิปสรุปยาว 2 - 2.5 นาที (280-360 คำ) แบ่งเป็น 5 Beats: hook (เปิด 3 ประเด็นร้อนแรงวันนี้ทันที ห้ามสวัสดี), "
                "mechanism (เจาะข่าวแรงอันดับ 1 พร้อมข้อเท็จจริง/ตัวเลข), warning (เจาะข่าวแรงอันดับ 2 จุดต้องระวัง/ผลกระทบ), "
                "math (เจาะข่าวแรงอันดับ 3 หรือข่าวรอบโลกที่ต้องรู้), checklist (สรุป 3 วิธีรับมือและรู้ทัน). "
                "ตั้ง title แบบ SEO น่าคลิก ตอบเป็น JSON เท่านั้นตามโครงสร้าง title, category, summary, caption, beats[{beat_id,doodle_name,title,subtitle,callouts,spoken_script}]."
            )
            user_msg = f"สรุป 3 ข่าวร้อนวันที่ {today_th}:\n{stories_block}"
        obj = call_gemini_json(system, user_msg, key)
        if obj and obj.get("beats") and len(obj["beats"]) >= 5:
            beats = [
                ExplainerBeat(
                    beat_id=str(b.get("beat_id", bid)),
                    doodle_name=b.get("doodle_name")
                    if b.get("doodle_name") in ["bank", "calculator", "checklist", "house", "money_bag", "refinance", "warning", "chart", "globe"]
                    else select_doodle_for_text(b.get("title", "")),
                    title=str(b.get("title", ""))[:32],
                    subtitle=str(b.get("subtitle", ""))[:42],
                    callouts=[str(x) for x in b.get("callouts", [])[:3]],
                    spoken_script=str(b.get("spoken_script", "")),
                )
                for bid, b in zip(("hook", "mechanism", "warning", "math", "checklist"), obj["beats"][:5])
            ]
            if all(b.spoken_script.strip() for b in beats):
                default_title = (
                    f"สรุปข่าวเศรษฐกิจเช้านี้ & คาดการณ์แนวโน้ม ({today_th})"
                    if is_morning_econ
                    else f"รู้ทันข่าวร้อน & ข่าวรอบโลก ({today_th})"
                )
                default_cat = "เศรษฐกิจ & คาดการณ์เช้านี้" if is_morning_econ else "รู้ทันข่าวร้อน & รอบโลก"
                return ExplainerTopic(
                    title=str(obj.get("title", default_title)),
                    category=str(obj.get("category", default_cat)),
                    summary=str(obj.get("summary", items[0].get("summary", ""))),
                    caption=str(obj.get("caption", "")),
                    beats=beats,
                )

    # Deterministic 3-story digest (concise ~60-75s total, safely within Reels limit)
    n1 = items[0]
    n2 = items[1] if len(items) > 1 else items[0]
    n3 = items[2] if len(items) > 2 else n2
    t1 = _cap_spoken(n1["title"], 75)
    t2 = _cap_spoken(n2["title"], 75)
    t3 = _cap_spoken(n3["title"], 75)
    digest_title = (
        f"สรุปเศรษฐกิจเช้านี้ ({today_th}): {t1[:32]} + คาดการณ์"
        if is_morning_econ
        else f"รู้ทัน 3 ข่าวร้อนวันนี้ ({today_th}): {t1[:34]}"
    )
    beats = [
        ExplainerBeat(
            beat_id="hook",
            doodle_name=select_doodle_for_text(n1["title"]),
            title="สรุป 3 ข่าวร้อนวันนี้!",
            subtitle=t1[:42],
            callouts=[f"🔥 1) {t1[:48]}", f"⚡ 2) {t2[:48]}"],
            spoken_script=_cap_spoken(
                f"สรุป 3 ข่าวแรงที่ต้องรู้ทันวันนี้ครับ เรื่องแรก {t1} เรื่องที่สอง {t2} และเรื่องที่สาม {t3}",
                185,
            ),
        ),
        ExplainerBeat(
            beat_id="mechanism",
            doodle_name=select_doodle_for_text(n1["title"]),
            title=t1[:30],
            subtitle="ประเด็นร้อนอันดับ 1 วันนี้",
            callouts=[n1.get("summary", t1)[:62], "เช็กข้อเท็จจริงและผลกระทบสำคัญ"],
            spoken_script=_cap_spoken(
                f"ประเด็นแรกที่คนติดตามมากที่สุดคือ {t1} โดย {n1.get('summary', '')[:130]} ครับ",
                200,
            ),
        ),
        ExplainerBeat(
            beat_id="warning",
            doodle_name=select_doodle_for_text(n2["title"]),
            title=t2[:30],
            subtitle="ประเด็นร้อนอันดับ 2 ที่ต้องจับตา",
            callouts=[n2.get("summary", t2)[:62], "จับตาผลกระทบและแนวโน้มล่าสุด"],
            spoken_script=_cap_spoken(
                f"ต่อกันที่เรื่องที่สองครับ {t2} {n2.get('summary', '')[:130]} ซึ่งส่งผลต่อการตัดสินใจและค่าใช้จ่ายโดยตรงครับ",
                200,
            ),
        ),
        ExplainerBeat(
            beat_id="math",
            doodle_name=select_doodle_for_text(n3["title"]),
            title=t3[:30],
            subtitle="ประเด็นที่ 3 และสิ่งที่ต้องรู้",
            callouts=[n3.get("summary", t3)[:62], "เปรียบเทียบทางเลือกก่อนจ่ายจริง"],
            spoken_script=_cap_spoken(
                f"และเรื่องที่สามของวันนี้ {t3} {n3.get('summary', '')[:130]} แนะนำให้เช็กข้อมูลและตัวเลขจริงก่อนตัดสินใจเสมอครับ",
                200,
            ),
        ),
        ExplainerBeat(
            beat_id="checklist",
            doodle_name="checklist",
            title="3 ข้อรับมือข่าวร้อนวันนี้",
            subtitle="วางแผนการเงินให้คุ้มทุกวัน",
            callouts=[
                f"1. เช็กเรื่อง {t1[:32]}",
                f"2. ติดตามประเด็น {t2[:32]}",
                "3. เปรียบเทียบตัวเลขก่อนตัดสินใจทุกครั้ง",
            ],
            spoken_script="สรุปสั้นๆ ให้จำง่าย 3 ข้อครับ เช็กประเด็นหลัก วางแผนงบสำรอง และเทียบตัวเลขจริงก่อนจ่ายเสมอ อยากคำนวณเลขของคุณเอง กดลิงก์ที่หน้าโปรไฟล์ได้เลย แล้วคอมเมนต์คุยกันครับ",
        ),
    ]
    return ExplainerTopic(
        title=digest_title,
        category="สรุปข่าวร้อนทั้งวัน",
        summary=f"รวม 3 ข่าวร้อนเศรษฐกิจและการเงินประจำวันที่ {today_th}: {n1['title']} | {n2['title']} | {n3['title']}",
        caption=(
            f"📰【{digest_title}】\n"
            f"💡 รวม 3 ประเด็นร้อนกระทบเงินในกระเป๋าวันนี้ในคลิปเดียว 👇\n\n"
            f"1️⃣ {n1['title']}\n2️⃣ {n2['title']}\n3️⃣ {n3['title']}\n\n"
            f"🔗 อยากคำนวณเลขของคุณเอง กดลิงก์ที่หน้าโปรไฟล์ได้เลย! (คิดให้คุ้ม.online)\n"
            f"{' '.join(_infer_seo_hashtags(digest_title, n1['title'] + ' ' + n2['title']))}"
        ),
        beats=beats,
    )


def get_scheduled_slot_topic() -> str:
    """Returns scheduled topic prompt aligned with 07:30, 12:15, 19:30, 21:00 Bangkok slots."""
    from engine.slot_topics import get_scheduled_slot_kind

    slot = get_scheduled_slot_kind()
    if slot == "morning_news":
        # 07:30 ข่าวด่วนเช้า
        return "ข่าวด่วนเศรษฐกิจเช้าวันนี้ อะไรกระทบเงินในกระเป๋าเราบ้าง"
    if slot == "midday_tool":
        # 12:15 เกร็ดความรู้/ตัวเลขจากเครื่องมือในเว็บ
        return "วิธีคำนวณผ่อนบ้านแบบลดต้นลดดอกและเครื่องมือวางแผนการเงินฟรี"
    if slot == "evening_news":
        # 19:30 สรุปข่าวเด่นเย็น
        return "สรุปข่าวเศรษฐกิจเด่นเย็นวันนี้ ผลกระทบต่อค่าครองชีพและราคาสินค้า"
    # 21:00 คลิปสั้นถามตอบ
    return "Q&A ตอบคำถามการเงินยอดฮิต มีหนี้ 1 ล้าน ผ่อนเดือนละเท่าไหร่"


def generate_explainer_topic(
    topic_prompt: str | None = None,
    api_key: str | None = None,
) -> ExplainerTopic:
    """Generates an explainer topic via Gemini 2.0 Flash or returns curated topics."""
    key = api_key or os.environ.get("GEMINI_API_KEY", "").strip()

    if not topic_prompt:
        topic_prompt = get_scheduled_slot_topic()
        logger.info("Auto-selected slot topic: %s", topic_prompt)

    if not key:
        logger.info("No Gemini key provided; using flagship Refinance Explainer")
        return get_curated_refinance_topic()

    user_msg = f"สร้างบทความรู้การเงิน Whiteboard Explainer 5 Beats ในหัวข้อ: {topic_prompt}"
    obj = call_gemini_json(TOPIC_EXPLAINER_SYSTEM_PROMPT, user_msg, key)
    if obj and obj.get("beats") and len(obj["beats"]) >= 5:
        beats = []
        for b in obj.get("beats", [])[:5]:
            doodle = b.get("doodle_name", "house")
            if doodle not in ["bank", "calculator", "checklist", "house", "money_bag", "refinance", "warning", "chart", "globe"]:
                doodle = select_doodle_for_text(b.get("title", ""))
            beats.append(
                ExplainerBeat(
                    beat_id=b.get("beat_id", "beat"),
                    doodle_name=doodle,
                    title=b.get("title", "")[:32],
                    subtitle=b.get("subtitle", "")[:42],
                    callouts=b.get("callouts", [])[:2],
                    spoken_script=b.get("spoken_script", ""),
                    marker_coords=tuple(b.get("marker_coords", [820, 1150])),
                )
            )

        return ExplainerTopic(
            title=obj.get("title", topic_prompt),
            category=obj.get("category", "การเงินส่วนบุคคล"),
            summary=obj.get("summary", ""),
            caption=obj.get("caption", ""),
            beats=beats,
        )

    return get_curated_refinance_topic()
