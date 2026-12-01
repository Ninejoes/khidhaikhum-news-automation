"""Unit tests for caption notifier (GitHub Step Summary + Telegram copy bubble)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from engine.caption_notifier import (
    build_tiktok_copy_caption,
    send_telegram_caption_notification,
    write_github_step_summary,
)
from engine.script_generator import ProcessedStory


def _story() -> ProcessedStory:
    return ProcessedStory(
        title="มีหนี้ 1 ล้าน ผ่อนเดือนละเท่าไหร่?",
        category="Q&A การเงิน",
        summary="เทียบดอกเบี้ยบ้าน vs บัตรเครดิต",
        script="",
        caption="💡 มีหนี้ 1 ล้าน ผ่อนเท่าไหร่\n#คิดให้คุ้ม #ปลดหนี้",
        scenes=[],
        source_name="คิดให้คุ้ม",
        source_url="https://xn--42ca1cxc6bwc5a4frcc.online/",
    )


class CaptionNotifierTests(unittest.TestCase):
    def test_build_copy_caption_enriches_seo_tags(self) -> None:
        out = build_tiktok_copy_caption(_story())
        self.assertIn("#คิดให้คุ้ม", out)
        self.assertIn("#หนี้สิน", out)

    def test_writes_github_step_summary(self) -> None:
        with tempfile.NamedTemporaryFile("r+", suffix=".md") as tmp:
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": tmp.name}, clear=True):
                ok = write_github_step_summary(
                    _story(),
                    "https://fb.example/1",
                    "https://youtube.com/shorts/1",
                    "tiktok:inbox:123",
                    "caption body #คิดให้คุ้ม",
                )
            self.assertTrue(ok)
            content = Path(tmp.name).read_text(encoding="utf-8")
            self.assertIn("caption body #คิดให้คุ้ม", content)
            self.assertIn("tiktok:inbox:123", content)

    def test_sends_two_telegram_messages(self) -> None:
        ok_resp = MagicMock(ok=True, status_code=200)
        with (
            patch.dict(
                os.environ,
                {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_CHAT_ID": "999"},
                clear=True,
            ),
            patch("engine.caption_notifier.requests.post", return_value=ok_resp) as mock_post,
        ):
            sent = send_telegram_caption_notification(
                _story(),
                "https://fb.example/1",
                "https://youtube.com/shorts/1",
                "tiktok:inbox:123",
                "pure copy text",
            )
        self.assertTrue(sent)
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(mock_post.call_args_list[1].kwargs["json"]["text"], "pure copy text")


if __name__ == "__main__":
    unittest.main()
