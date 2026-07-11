import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from datetime import timezone, timedelta

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "archive_claude_clean_transcripts.py"
SPEC = importlib.util.spec_from_file_location("archive_claude_clean_transcripts", SCRIPT_PATH)
archive = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = archive
SPEC.loader.exec_module(archive)

CST = timezone(timedelta(hours=8))


class ArchiveClaudeCleanTranscriptsTest(unittest.TestCase):
    def clean_event(self, role, text, created_at="2026-06-04T21:00:00+08:00"):
        return archive.CleanEvent(
            event_id=f"{role}-1",
            thread_id="test-session-001",
            role=role,
            text=text,
            created_at=created_at,
            source_file="/tmp/test-session.jsonl",
            source_line=1,
        )

    def test_utc_to_cst_converts_timestamp(self):
        result = archive.utc_to_cst("2026-05-12T13:07:16.369Z")
        self.assertIn("2026-05-12", result)
        self.assertIn("21:07", result)

    def test_utc_to_cst_handles_empty(self):
        self.assertEqual(archive.utc_to_cst(""), "")
        self.assertEqual(archive.utc_to_cst(None), "")

    def test_cst_date_from_iso(self):
        # UTC 2026-05-12T13:07 -> CST 2026-05-12T21:07
        result = archive.cst_date_from_iso("2026-05-12T13:07:16.369Z")
        self.assertEqual(result, "2026-05-12")

    def test_cst_month_from_iso(self):
        result = archive.cst_month_from_iso("2026-05-12T13:07:16.369Z")
        self.assertEqual(result, "2026-05")

    def test_cst_date_crosses_midnight(self):
        # UTC 2026-06-08T16:30 -> CST 2026-06-09T00:30
        result = archive.cst_date_from_iso("2026-06-08T16:30:00Z")
        self.assertEqual(result, "2026-06-09")

    def test_view_filename_uses_beijing_date(self):
        # Session at UTC 2026-05-12T13:07 = Beijing 2026-05-12T21:07
        meta = archive.ThreadMeta(
            thread_id="0b7151be-921f-4ba4-9483-f61ea8297af7",
            title="你可以识别图片么",
            created_at="2026-05-12T21:07:16.369000+08:00",
        )
        events = [self.clean_event("user", "你可以识别图片么")]

        filename = archive.view_filename(meta, events)

        self.assertTrue(filename.startswith("2026-05-12--"))
        self.assertTrue(filename.endswith("--0b7151be-921f.md"))

    def test_view_filename_generates_short_title(self):
        meta = archive.ThreadMeta(
            thread_id="73688f02-1384-4799-b236-613a650cd1e4",
            title="为什么我的Claude code调用方舟agent plan，使用了Doubao-Seed-2.0",
            created_at="2026-05-18T19:04:00+08:00",
        )
        events = [self.clean_event("user", "为什么我的Claude code调用方舟agent plan，使用了Doubao-Seed-2.0")]

        filename = archive.view_filename(meta, events)

        self.assertTrue(filename.startswith("2026-05-18--"))
        self.assertTrue(filename.endswith("--73688f02-1384.md"))

    def test_slugify_handles_chinese(self):
        result = archive.slugify("你可以识别图片么", "fallback")
        self.assertIn("你可以识别图片么", result)

    def test_extract_claude_message_user_text(self):
        record = {
            "type": "user",
            "message": {"role": "user", "content": "你好"},
            "timestamp": "2026-05-18T11:04:00Z",
        }
        result = archive.extract_claude_message(record, Path("/tmp/test.jsonl"), 1, "sid")
        self.assertIsNotNone(result)
        role, text, images = result
        self.assertEqual(role, "user")
        self.assertEqual(text, "你好")
        self.assertEqual(images, [])

    def test_extract_claude_message_user_content_blocks(self):
        record = {
            "type": "user",
            "message": {
                "role": "user",
                "content": [
                    {"type": "text", "text": "看这个图片"},
                    {"type": "image", "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": "iVBORw0KGgo=",
                    }},
                ],
            },
            "timestamp": "2026-05-18T11:04:00Z",
        }
        result = archive.extract_claude_message(record, Path("/tmp/test.jsonl"), 1, "sid")
        self.assertIsNotNone(result)
        role, text, images = result
        self.assertEqual(role, "user")
        self.assertEqual(text, "看这个图片")
        self.assertEqual(len(images), 1)

    def test_extract_claude_message_assistant_text(self):
        record = {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "internal thought"},
                    {"type": "text", "text": "这是助手回复"},
                ],
            },
            "timestamp": "2026-05-18T11:04:30Z",
        }
        result = archive.extract_claude_message(record, Path("/tmp/test.jsonl"), 1, "sid")
        self.assertIsNotNone(result)
        role, text, images = result
        self.assertEqual(role, "assistant")
        self.assertEqual(text, "这是助手回复")

    def test_extract_claude_message_skips_thinking_only(self):
        record = {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "thinking", "thinking": "just thinking"},
                ],
            },
            "timestamp": "2026-05-18T11:04:30Z",
        }
        result = archive.extract_claude_message(record, Path("/tmp/test.jsonl"), 1, "sid")
        self.assertIsNone(result)

    def test_extract_claude_message_skips_tool_use(self):
        record = {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "1", "name": "Read", "input": {}},
                    {"type": "tool_result", "tool_use_id": "1", "content": "file content"},
                ],
            },
            "timestamp": "2026-05-18T11:04:30Z",
        }
        result = archive.extract_claude_message(record, Path("/tmp/test.jsonl"), 1, "sid")
        self.assertIsNone(result)

    def test_is_synthetic_skips_system_reminder(self):
        self.assertTrue(archive.is_synthetic_claude_message("<system-reminder>some context"))
        self.assertTrue(archive.is_synthetic_claude_message("<EXTREMELY_IMPORTANT>note"))
        self.assertFalse(archive.is_synthetic_claude_message("你能帮我看看这个代码"))

    def test_session_files_excludes_observer(self):
        # Just verify the EXCLUDED_PROJECT_DIRS is correct
        self.assertIn("-Users-lessen--claude-mem-observer-sessions", archive.EXCLUDED_PROJECT_DIRS)

    def test_source_signature_changes_when_file_grows(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "test-session.jsonl"
            source.write_text(json.dumps({"type": "user"}) + "\n", encoding="utf-8")

            before = archive.source_signature(source)
            source.write_text(
                json.dumps({"type": "user"}) + "\n"
                + json.dumps({"type": "assistant"}) + "\n",
                encoding="utf-8",
            )
            after = archive.source_signature(source)

            self.assertEqual(before["path"], str(source))
            self.assertEqual(before["line_count"], 1)
            self.assertEqual(after["line_count"], 2)
            self.assertNotEqual(before["sha256"], after["sha256"])

    def test_cached_unchanged_source_is_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "test-session.jsonl"
            source.write_text(json.dumps({"type": "user"}) + "\n", encoding="utf-8")
            signature = archive.source_signature(source)
            cached = {
                str(source): archive.SourceCacheRecord(
                    signature=signature,
                    meta=archive.ThreadMeta(thread_id="test-session"),
                    events=[],
                    skipped={},
                    image_payloads=[],
                )
            }

            unchanged, changed = archive.partition_sources_by_cache([source], cached)

            self.assertEqual(len(unchanged), 1)
            self.assertEqual(len(changed), 0)

    def test_project_cwd_from_dirname(self):
        self.assertEqual(
            archive.project_cwd_from_dirname("-Users-lessen-coding-test"),
            "/Users/lessen/coding/test",
        )
        self.assertEqual(
            archive.project_cwd_from_dirname("-Users-lessen"),
            "/Users/lessen",
        )

    def test_dedupe_events_removes_duplicates(self):
        events = [
            archive.CleanEvent(
                event_id="e1",
                thread_id="t1",
                role="user",
                text="hello",
                created_at="2026-06-04T21:00:00+08:00",
                source_file="/tmp/test.jsonl",
                source_line=1,
            ),
            archive.CleanEvent(
                event_id="e2",
                thread_id="t1",
                role="user",
                text="hello",
                created_at="2026-06-04T21:00:00+08:00",
                source_file="/tmp/test.jsonl",
                source_line=5,
            ),
        ]
        result = archive.dedupe_events(events)
        self.assertEqual(len(result), 1)

    def test_extract_thread_full(self):
        with tempfile.TemporaryDirectory() as tmp:
            session_file = Path(tmp) / "test-session-abc.jsonl"
            lines = [
                json.dumps({"type": "permission-mode", "permissionMode": "bypassPermissions", "sessionId": "test-session-abc"}),
                json.dumps({"type": "user", "message": {"role": "user", "content": "你好"}, "timestamp": "2026-05-18T03:04:00Z", "sessionId": "test-session-abc", "cwd": "/Users/lessen"}),
                json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "你好！"}]}, "timestamp": "2026-05-18T03:04:30Z", "sessionId": "test-session-abc"}),
                json.dumps({"type": "ai-title", "aiTitle": "问候对话", "sessionId": "test-session-abc"}),
            ]
            session_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

            # Override parent dir name to simulate project directory
            session_file = session_file  # keep as-is for testing
            # Need to set parent dir name
            # Create in a temp project dir
            project_dir = Path(tmp) / "-Users-lessen"
            project_dir.mkdir()
            real_session = project_dir / "test-session-abc.jsonl"
            real_session.write_text("\n".join(lines) + "\n", encoding="utf-8")

            meta, events, skipped, image_payloads = archive.extract_thread(real_session)

            self.assertEqual(meta.thread_id, "test-session-abc")
            self.assertEqual(meta.title, "问候对话")
            self.assertEqual(meta.title_source, "ai-title")
            self.assertIn("/Users/lessen", meta.cwd)
            # Check CST timestamp
            self.assertIn("2026-05-18", meta.created_at)  # UTC 03:04 -> CST 11:04
            self.assertEqual(len(events), 2)  # 1 user + 1 assistant
            self.assertEqual(events[0].role, "user")
            self.assertEqual(events[0].text, "你好")
            self.assertEqual(events[1].role, "assistant")
            self.assertEqual(events[1].text, "你好！")

    def test_remove_stale_views_removes_old_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            month_dir = root / "views" / "threads" / "2026-05"
            month_dir.mkdir(parents=True)

            stale = month_dir / "stale.md"
            stale.write_text("---\nplatform: claude\n---\n", encoding="utf-8")

            current = month_dir / "current.md"
            current.write_text("---\nplatform: claude\n---\n", encoding="utf-8")

            removed = archive.remove_stale_views(root, [current])

            self.assertEqual(removed, 1)
            self.assertTrue(current.exists())
            self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()