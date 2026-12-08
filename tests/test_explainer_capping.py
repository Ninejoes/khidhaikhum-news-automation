"""Regression tests for Khidhaikhum script duration caps and Thai-safe subtitle splitting."""
from __future__ import annotations

import unittest

from engine.explainer_script_generator import (
    build_evening_digest_explainer,
    deterministic_news_to_explainer,
)
from engine.whiteboard_renderer import _THAI_ATTACHED, _split_subtitles


class ExplainerCappingTests(unittest.TestCase):
    def test_long_rss_article_caps_all_beats_under_reels_limit(self) -> None:
        giant_body = "เปิดเบื้องหลังข่าวเศรษฐกิจสำคัญประจำวัน ส่งผลกระทบต่อค่าครองชีพและอัตราดอกเบี้ยของคนทำงานในไทยอย่างต่อเนื่อง " * 25
        topic = deterministic_news_to_explainer(
            {
                "title": "ด่วน 21:00 — " + giant_body,
                "summary": giant_body,
                "impact": "ประเด็นร้อนที่คนไทยต้องรู้ทันและเตรียมรับมือ",
                "script": giant_body,
                "category": "ข่าวเศรษฐกิจ",
            }
        )
        self.assertLessEqual(len(topic.title), 120)
        self.assertEqual(len(topic.beats), 5)
        for b in topic.beats:
            self.assertTrue(b.spoken_script.strip())
            self.assertLessEqual(len(b.spoken_script), 215, f"Beat {b.beat_id} too long: {len(b.spoken_script)}")

    def test_evening_digest_concise_pacing(self) -> None:
        long_summary = "รายละเอียดข่าวสำคัญที่ส่งผลต่อราคาทองคำ น้ำมัน และดอกเบี้ยเงินกู้ของประชาชนทั่วประเทศ " * 8
        topic = build_evening_digest_explainer(
            [
                {"title": "ข่าว 1: ราคาทองคำผันผวนแรงในตลาดโลกวันนี้", "summary": long_summary},
                {"title": "ข่าว 2: กนง. จับตาดอกเบี้ยนโยบายและหนี้ครัวเรือน", "summary": long_summary},
                {"title": "ข่าว 3: ราคาน้ำมันโลกขยับกระทบต้นทุนขนส่ง", "summary": long_summary},
            ],
            api_key="",
        )
        self.assertEqual(len(topic.beats), 5)
        for b in topic.beats:
            self.assertLessEqual(len(b.spoken_script), 210)

    def test_thai_subtitles_never_start_with_combining_mark(self) -> None:
        sample = "ประเด็นร้อนที่คนไทยต้องรู้ทันและเตรียมรับมือกับต้นทุนค่าครองชีพที่ปรับตัวขึ้นอย่างต่อเนื่อง"
        chunks = _split_subtitles(sample, max_chars=24)
        self.assertGreater(len(chunks), 1)
        for ch in chunks:
            self.assertNotIn(ch[0], _THAI_ATTACHED)

    def test_six_slot_plan_five_hashtags_and_first_comment_link(self) -> None:
        from datetime import datetime
        from unittest.mock import MagicMock, patch
        from zoneinfo import ZoneInfo
        from engine.explainer_script_generator import _infer_seo_hashtags, build_seo_caption
        from engine.meta_publisher import post_facebook_first_comment
        from engine.slot_topics import get_curated_slot_episode, get_scheduled_slot_kind

        tz = ZoneInfo("Asia/Bangkok")
        self.assertEqual(get_scheduled_slot_kind(datetime(2026, 12, 8, 7, 30, tzinfo=tz)), "morning_news")
        self.assertEqual(get_scheduled_slot_kind(datetime(2026, 12, 8, 10, 0, tzinfo=tz)), "morning_vs")
        self.assertEqual(get_scheduled_slot_kind(datetime(2026, 12, 8, 12, 15, tzinfo=tz)), "midday_tool")
        self.assertEqual(get_scheduled_slot_kind(datetime(2026, 12, 8, 15, 30, tzinfo=tz)), "afternoon_alert")
        self.assertEqual(get_scheduled_slot_kind(datetime(2026, 12, 8, 19, 30, tzinfo=tz)), "evening_news")
        self.assertEqual(get_scheduled_slot_kind(datetime(2026, 12, 8, 21, 0, tzinfo=tz)), "night_qa")
        self.assertIsNotNone(get_curated_slot_episode("morning_vs"))
        self.assertIsNotNone(get_curated_slot_episode("afternoon_alert"))

        tags = _infer_seo_hashtags("ราคาทองคำ ดอกเบี้ย กนง รีไฟแนนซ์บ้าน ภาษี", "ค่าครองชีพ น้ำมัน")
        self.assertLessEqual(len(tags), 5)
        cap = build_seo_caption("หัวข้อ", "สรุป", ["• ข้อ 1"], tags)
        self.assertNotIn("http", cap.lower())
        self.assertIn("คอมเมนต์แรก", cap)

        ok = MagicMock(ok=True, status_code=200)
        ok.json.return_value = {"id": "c_123"}
        with patch("engine.meta_publisher.requests.post", return_value=ok) as mp:
            res = post_facebook_first_comment("https://www.facebook.com/122127376899370789", "tok")
        self.assertEqual(res, "c_123")
        self.assertIn("/122127376899370789/comments", mp.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
