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

    def test_curated_pools_lru_and_dedup_no_false_collisions(self) -> None:
        from datetime import datetime
        from unittest.mock import MagicMock, patch
        from zoneinfo import ZoneInfo
        from engine.news_fetcher import is_duplicate_topic
        from engine.pipeline import _fetch_posted_titles_cross_platform
        from engine.slot_topics import (
            get_curated_slot_episode,
            get_evening_vs_topics,
            get_midday_tool_topics,
            get_night_qa_topics,
        )

        midday = get_midday_tool_topics()
        evening = get_evening_vs_topics()
        night = get_night_qa_topics()
        self.assertGreaterEqual(len(midday), 10)
        self.assertGreaterEqual(len(evening), 8)
        self.assertGreaterEqual(len(night), 7)

        # Every beat script across new curated pools must obey Reels length cap
        for ep in midday + evening + night:
            self.assertEqual(len(ep.beats), 5)
            for b in ep.beats:
                self.assertLessEqual(len(b.spoken_script), 215, f"{ep.title} [{b.beat_id}] too long: {len(b.spoken_script)}")

        # Equal-budget "10,000 บาทเท่ากัน" sibling VS topics MUST NOT falsely collide
        self.assertFalse(
            is_duplicate_topic(
                "งบ 10,000 บาทเท่ากัน: ซื้อทองแท่ง vs ออมทองออนไลน์ เลือกแบบไหนคุ้มกว่า?",
                ["งบ 10,000 บาทเท่ากัน: โปะหนี้บัตรเครดิต vs เก็บเงินสำรองฉุกเฉิน"],
            )
        )
        # Exact same topic MUST still be flagged duplicate
        self.assertTrue(
            is_duplicate_topic(
                midday[0].title,
                [midday[0].title],
            )
        )

        # Even when EVERY topic in midday_tool appears in posted_titles, LRU picks the OLDEST one (last in newest-first list)
        tz = ZoneInfo("Asia/Bangkok")
        now = datetime(2026, 12, 29, 12, 15, tzinfo=tz)
        all_midday_newest_first = [ep.title for ep in midday]
        oldest_expected = midday[-1].title
        picked = get_curated_slot_episode("midday_tool", now_bkk=now, posted_titles=all_midday_newest_first)
        self.assertIsNotNone(picked)
        self.assertEqual(picked.title, oldest_expected)

        # evening_news LRU stays strictly inside evening_vs pool
        all_evening_newest_first = [ep.title for ep in evening]
        picked_ev = get_curated_slot_episode("evening_news", now_bkk=now, posted_titles=all_evening_newest_first)
        self.assertIsNotNone(picked_ev)
        self.assertEqual(picked_ev.title, evening[-1].title)

        # _fetch_posted_titles_cross_platform ignores unposted Newsroom drafts
        fake_resp = MagicMock(ok=True)
        fake_resp.json.return_value = {
            "items": [
                {"title": "ข่าวดราฟต์ยังไม่โพสต์", "status": "script_ready", "postUrl": ""},
                {"title": "ข่าวโพสต์จริงแล้ว", "status": "published", "postUrl": "https://fb.com/123"},
            ]
        }
        with patch("requests.get", return_value=fake_resp):
            titles = _fetch_posted_titles_cross_platform("https://example.workers.dev", "")
        self.assertIn("ข่าวโพสต์จริงแล้ว", titles)
        self.assertNotIn("ข่าวดราฟต์ยังไม่โพสต์", titles)

    def test_studio_aspect_ratio_rule_and_youtube_shorts_gate(self) -> None:
        from engine.script_generator import ProcessedStory
        from engine.slot_topics import get_evening_vs_topics
        from engine.studio_renderer import (
            _build_steps_data,
            build_studio_html_document,
            resolve_video_dimensions,
        )
        from engine.whiteboard_renderer import _split_subtitles
        from engine.youtube_publisher import build_youtube_metadata

        # User rule: < 3 min (180s) -> 9:16; >= 3 min (180s) -> 16:9
        self.assertEqual(resolve_video_dimensions(60.0), (1080, 1920, "9:16"))
        self.assertEqual(resolve_video_dimensions(179.9), (1080, 1920, "9:16"))
        self.assertEqual(resolve_video_dimensions(180.0), (1920, 1080, "16:9"))
        self.assertEqual(resolve_video_dimensions(360.0), (1920, 1080, "16:9"))

        # YouTube metadata: Shorts tag only for short 9:16 clips, NOT >= 3 min 16:9
        short_story = ProcessedStory(
            title="สรุปสั้น",
            category="การเงิน",
            summary="สรุป",
            script="สั้น",
            caption="ข้อความสั้น #คิดให้คุ้ม",
            scenes=[],
            source_name="คิดให้คุ้ม",
            source_url="https://example.com",
            metadata={"aspect_ratio": "9:16", "duration_sec": 95.0},
        )
        long_story = ProcessedStory(
            title="เจาะลึกยาว",
            category="การเงิน",
            summary="สรุป",
            script="ยาว",
            caption="ข้อความยาว #คิดให้คุ้ม",
            scenes=[],
            source_name="คิดให้คุ้ม",
            source_url="https://example.com",
            metadata={"aspect_ratio": "16:9", "duration_sec": 240.0},
        )
        short_meta = build_youtube_metadata(short_story)
        long_meta = build_youtube_metadata(long_story)
        self.assertIn("#Shorts", short_meta["snippet"]["description"])
        self.assertIn("Shorts", short_meta["snippet"]["tags"])
        self.assertNotIn("#Shorts", long_meta["snippet"]["description"])
        self.assertNotIn("Shorts", long_meta["snippet"]["tags"])

        # Studio HTML builds cleanly in both 9:16 and 16:9 with whiteboard, split comparison, & source pill
        topic = get_evening_vs_topics()[0]
        for w, h, aspect in ((1080, 1920, "9:16"), (1920, 1080, "16:9")):
            steps, _ = _build_steps_data(topic, [12.0] * len(topic.beats), 0.5, _split_subtitles, aspect == "16:9")
            doc = build_studio_html_document(
                topic=topic,
                steps_data=steps,
                total_frames=240,
                cover_frames=12,
                width=w,
                height=h,
                aspect=aspect,
                font_css="",
                mascots={},
                source_name="คิดให้คุ้ม",
            )
            self.assertIn(f"width: {w}px; height: {h}px;", doc)
            self.assertIn("whiteboard-card", doc)
            self.assertIn("split-card", doc)
            self.assertIn("source-pill", doc)


if __name__ == "__main__":
    unittest.main()
