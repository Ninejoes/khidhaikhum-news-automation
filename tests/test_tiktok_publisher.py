"""Unit tests for TikTok Content Posting API v2 publisher (offline/mocked HTTP)."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from engine.script_generator import ProcessedStory
from engine.tiktok_publisher import (
    build_tiktok_init_payload,
    compute_chunk_plan,
    is_tiktok_configured,
    publish_tiktok_video,
    publish_tiktok_video_if_configured,
)


def _sample_story(**overrides) -> ProcessedStory:
    defaults = dict(
        title="มีหนี้ 1 ล้าน ผ่อนเดือนละเท่าไหร่?",
        category="Q&A การเงิน",
        summary="สรุปค่างวดหนี้ 1 ล้านบาท",
        script="บทพากย์ทดสอบ",
        caption="💡 มีหนี้ 1 ล้านบาท ผ่อนเท่าไหร่ #คิดให้คุ้ม #การเงิน",
        scenes=[],
        source_name="คิดให้คุ้ม",
        source_url="https://xn--42ca1cxc6bwc5a4frcc.online/",
    )
    defaults.update(overrides)
    return ProcessedStory(**defaults)


class TikTokPublisherTests(unittest.TestCase):
    def test_chunk_plan_single_and_multi(self) -> None:
        self.assertEqual(compute_chunk_plan(5_300_000), (5_300_000, 1))
        chunk_size, count = compute_chunk_plan(75_000_000)
        self.assertEqual(chunk_size, 10 * 1024 * 1024)
        self.assertEqual(count, 7)

    def test_payload_modes(self) -> None:
        story = _sample_story()
        inbox_payload = build_tiktok_init_payload(story, 4_000_000, mode="inbox")
        self.assertNotIn("post_info", inbox_payload)
        self.assertEqual(inbox_payload["source_info"]["total_chunk_count"], 1)

        direct_payload = build_tiktok_init_payload(
            story, 4_000_000, mode="direct", privacy_level="PUBLIC_TO_EVERYONE"
        )
        self.assertEqual(direct_payload["post_info"]["privacy_level"], "PUBLIC_TO_EVERYONE")
        self.assertIn("#คิดให้คุ้ม", direct_payload["post_info"]["title"])

    def test_skip_when_credentials_missing(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(is_tiktok_configured())
            self.assertEqual(
                publish_tiktok_video_if_configured(Path("/tmp/none.mp4"), _sample_story()),
                "skipped",
            )

    def test_upload_flow_inbox_and_rotation(self) -> None:
        story = _sample_story()
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp:
            tmp.write(b"\x00\x00\x00\x18ftypmp42" + b"0" * 2048)
            tmp.flush()

            token_resp = MagicMock(status_code=200)
            token_resp.json.return_value = {
                "access_token": "act.fake",
                "refresh_token": "rft.rotated",
            }
            init_resp = MagicMock(status_code=200)
            init_resp.json.return_value = {
                "data": {"publish_id": "v_inbox_123", "upload_url": "https://upload.tiktok.example/1"},
                "error": {"code": "ok"},
            }
            put_resp = MagicMock(status_code=201)

            with (
                patch.dict(
                    os.environ,
                    {
                        "TIKTOK_CLIENT_KEY": "ck",
                        "TIKTOK_CLIENT_SECRET": "cs",
                        "TIKTOK_REFRESH_TOKEN": "rft.old",
                    },
                    clear=True,
                ),
                patch("engine.tiktok_publisher.requests.post", side_effect=[token_resp, init_resp]) as mock_post,
                patch("engine.tiktok_publisher.requests.put", return_value=put_resp) as mock_put,
                patch("engine.tiktok_publisher._persist_rotated_refresh_token") as mock_persist,
            ):
                result = publish_tiktok_video(Path(tmp.name), story, mode="inbox")

            self.assertEqual(result, "tiktok:inbox:v_inbox_123")
            self.assertEqual(mock_post.call_count, 2)
            self.assertEqual(mock_put.call_count, 1)
            mock_persist.assert_called_once_with("rft.rotated")


if __name__ == "__main__":
    unittest.main()
