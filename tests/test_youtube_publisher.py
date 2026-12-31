"""Unit tests for YouTube Shorts publisher (offline/mocked HTTP)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from engine.script_generator import ProcessedStory
from engine.youtube_publisher import (
    build_youtube_metadata,
    is_youtube_configured,
    publish_youtube_short,
    publish_youtube_short_if_configured,
)


def _sample_story(**overrides) -> ProcessedStory:
    defaults = dict(
        title="มีหนี้ 1 ล้าน ผ่อนเดือนละเท่าไหร่? เทียบหนี้บ้าน vs หนี้บัตร! " + ("x" * 90),
        category="Q&A การเงิน",
        summary="สรุปค่างวดหนี้ 1 ล้านบาท",
        script="บทพากย์ทดสอบ",
        caption="💡 มีหนี้ 1 ล้านบาท ผ่อนเท่าไหร่\n#คิดให้คุ้ม #หนี้1ล้าน #วางแผนการเงิน",
        scenes=[],
        source_name="คิดให้คุ้ม",
        source_url="https://xn--42ca1cxc6bwc5a4frcc.online/",
    )
    defaults.update(overrides)
    return ProcessedStory(**defaults)


class YouTubePublisherTests(unittest.TestCase):
    def test_build_metadata_enforces_limits_and_shorts_tag(self) -> None:
        story = _sample_story(title="ทดสอบ <ตัวเลข> " + ("ก" * 120))
        meta = build_youtube_metadata(story, privacy_status="public")

        self.assertLessEqual(len(meta["snippet"]["title"]), 100)
        self.assertNotIn("<", meta["snippet"]["title"])
        self.assertNotIn(">", meta["snippet"]["title"])
        self.assertIn("#Shorts", meta["snippet"]["description"])
        self.assertNotIn("xn--42ca1cxc6bwc5a4frcc.online", meta["snippet"]["description"])
        self.assertEqual(meta["status"]["privacyStatus"], "public")
        self.assertFalse(meta["status"]["selfDeclaredMadeForKids"])
        self.assertIn("Shorts", meta["snippet"]["tags"])

    def test_skip_when_credentials_missing(self) -> None:
        story = _sample_story()
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(is_youtube_configured())
            result = publish_youtube_short_if_configured(Path("/tmp/nonexistent.mp4"), story)
            self.assertEqual(result, "skipped")

    def test_resumable_upload_flow(self) -> None:
        story = _sample_story(title="วิธีลดดอกเบี้ยบ้าน 2026")
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp:
            tmp.write(b"\x00\x00\x00\x18ftypmp42" + b"0" * 1024)
            tmp.flush()

            token_resp = MagicMock(status_code=200)
            token_resp.json.return_value = {"access_token": "ya29.fake-access-token"}

            init_resp = MagicMock(status_code=200, headers={"Location": "https://upload.example/session/1"})

            put_resp = MagicMock(status_code=200)
            put_resp.json.return_value = {"id": "dQw4w9WgXcQ"}

            with (
                patch.dict(
                    os.environ,
                    {
                        "YT_CLIENT_ID": "client-id",
                        "YT_CLIENT_SECRET": "client-secret",
                        "YT_REFRESH_TOKEN": "refresh-token",
                    },
                    clear=True,
                ),
                patch("engine.youtube_publisher.requests.post", side_effect=[token_resp, init_resp]) as mock_post,
                patch("engine.youtube_publisher.requests.put", return_value=put_resp) as mock_put,
            ):
                url = publish_youtube_short(Path(tmp.name), story)

            self.assertEqual(url, "https://www.youtube.com/shorts/dQw4w9WgXcQ")
            self.assertEqual(mock_post.call_count, 2)
            self.assertEqual(mock_put.call_count, 1)

    def test_manual_pause_blocks_upload_even_with_credentials(self) -> None:
        story = _sample_story()
        with (
            patch.dict(
                os.environ,
                {
                    "YT_CLIENT_ID": "client-id",
                    "YT_CLIENT_SECRET": "client-secret",
                    "YT_REFRESH_TOKEN": "refresh-token",
                },
                clear=True,
            ),
            patch("engine.youtube_publisher.publish_youtube_short") as mock_pub,
        ):
            result = publish_youtube_short_if_configured(Path("/tmp/nonexistent.mp4"), story)
        self.assertEqual(result, "paused_by_user")
        mock_pub.assert_not_called()


if __name__ == "__main__":
    unittest.main()
