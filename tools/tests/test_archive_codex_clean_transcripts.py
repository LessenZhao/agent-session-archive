import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "archive_codex_clean_transcripts.py"
SPEC = importlib.util.spec_from_file_location("archive_codex_clean_transcripts", SCRIPT_PATH)
archive = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = archive
SPEC.loader.exec_module(archive)


class ArchiveCodexCleanTranscriptsTest(unittest.TestCase):
    def clean_event(self, role, text):
        return archive.CleanEvent(
            event_id=f"{role}-1",
            thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a",
            role=role,
            text=text,
            created_at="2026-06-04T00:00:00Z",
            source_file="/tmp/rollout.jsonl",
            source_line=1,
        )

    def test_view_filename_prefers_app_short_title_snapshot(self):
        meta = archive.ThreadMeta(
            thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a",
            title="为什么Obsidian这个搜索的功能反应这么慢？要搜好久。",
            created_at="2026-06-02T10:20:30Z",
        )
        meta.title_source = "app"
        meta.display_title = "排查 Obsidian 搜索缓慢"
        events = [
            self.clean_event(
                "user",
                "你这个文件名是截取的我说的话的前面一部分，这太不行了。能不能把这个 session 提炼一下。",
            )
        ]

        filename = archive.view_filename(meta, events)

        self.assertEqual(filename, "2026-06-02--排查-obsidian-搜索缓慢--019d2958-90e0.md")
        self.assertLessEqual(len(filename.encode("utf-8")), 120)

    def test_view_filename_uses_generated_short_title_when_sqlite_title_is_long_prompt(self):
        meta = archive.ThreadMeta(
            thread_id="019e9143-6888-7f71-acb5-f6d18dbb882a",
            title="为什么Obsidian这个搜索的功能反应这么慢？要搜好久。",
            created_at="2026-06-04T10:20:30Z",
        )
        events = [
            self.clean_event(
                "user",
                "为什么Obsidian这个搜索的功能反应这么慢？要搜好久。",
            )
        ]

        filename = archive.view_filename(meta, events)

        self.assertEqual(filename, "2026-06-04--排查-obsidian-搜索缓慢--019e9143-6888.md")

    def test_view_filename_extracts_project_name_as_generated_short_title(self):
        title = "为什么obsidian这个搜索的功能反应这么慢-要搜好久-我想确认是不是索引或者插件问题"
        meta = archive.ThreadMeta(
            thread_id="019e917c-6cad-7f71-acb5-f6d18dbb882a",
            title=title,
            created_at="2026-06-04T10:20:30Z",
        )
        events = [
            self.clean_event(
                "user",
                "```text\n项目名称：AI Chat Local Archiver\n\n目标：做一个本地优先的 Chrome 浏览器扩展。",
            )
        ]

        filename = archive.view_filename(meta, events)

        self.assertEqual(filename, "2026-06-04--初始化-ai-chat-local-archiver--019e917c-6cad.md")

    def test_view_filename_truncates_only_when_filename_exceeds_filesystem_limit(self):
        title = "超长会话名" * 120
        meta = archive.ThreadMeta(
            thread_id="019e917c-6cad-7f71-acb5-f6d18dbb882a",
            title=title,
            display_title=title,
            title_source="generated-cache",
            created_at="2026-06-04T10:20:30Z",
        )
        events = [self.clean_event("user", "正文内容不应该参与文件名")]

        filename = archive.view_filename(meta, events)

        self.assertLessEqual(len(filename.encode("utf-8")), archive.MAX_FILENAME_BYTES)
        self.assertTrue(filename.startswith("2026-06-04--超长会话名"))
        self.assertTrue(filename.endswith("--019e917c-6cad.md"))

    def test_view_filename_uses_enough_thread_id_to_avoid_v7_prefix_collision(self):
        first = archive.ThreadMeta(
            thread_id="019d3ffd-d12a-73f1-be34-ec19f4356f7e",
            title="我配置的 openclaw 连接了企业微信",
            created_at="2026-03-30T10:20:30Z",
        )
        second = archive.ThreadMeta(
            thread_id="019d3ffd-5f8f-7c22-b9b3-6c63f4073379",
            title="我配置的 openclaw 连接了企业微信",
            created_at="2026-03-30T10:20:30Z",
        )
        events = [self.clean_event("user", "我配置的 openclaw 连接了企业微信 bot，检查架构是否合理")]

        self.assertNotEqual(archive.view_filename(first, events), archive.view_filename(second, events))

    def test_source_signature_changes_when_file_grows(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "rollout-019d2958-90e0-7f71-acb5-f6d18dbb882a.jsonl"
            source.write_text(json.dumps({"payload": {"type": "message"}}) + "\n", encoding="utf-8")

            before = archive.source_signature(source)
            source.write_text(
                json.dumps({"payload": {"type": "message"}})
                + "\n"
                + json.dumps({"payload": {"type": "agent_message"}})
                + "\n",
                encoding="utf-8",
            )
            after = archive.source_signature(source)

            self.assertEqual(before["path"], str(source))
            self.assertEqual(before["line_count"], 1)
            self.assertEqual(after["line_count"], 2)
            self.assertNotEqual(before["sha256"], after["sha256"])

    def test_cached_unchanged_source_is_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "rollout-019d2958-90e0-7f71-acb5-f6d18dbb882a.jsonl"
            source.write_text(json.dumps({"type": "session_meta"}) + "\n", encoding="utf-8")
            signature = archive.source_signature(source)
            cached = {
                str(source): archive.SourceCacheRecord(
                    signature=signature,
                    meta=archive.ThreadMeta(thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a"),
                    events=[
                        archive.CleanEvent(
                            event_id="event-1",
                            thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a",
                            role="user",
                            text="hello",
                            created_at="2026-06-04T00:00:00Z",
                            source_file=str(source),
                            source_line=1,
                        )
                    ],
                    skipped={"message": 1},
                    image_payloads=[],
                )
            }

            unchanged, changed = archive.partition_sources_by_cache([source], cached)

            self.assertEqual(unchanged, [cached[str(source)]])
            self.assertEqual(changed, [])

    def test_remove_stale_views_only_deletes_generated_thread_views(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            current = root / "views" / "threads" / "openai" / "gpt-5-4" / "2026-06" / "current.md"
            stale = root / "views" / "threads" / "openai" / "gpt-5-4" / "2026-06" / "stale.md"
            outside = root / "views" / "other" / "manual.md"
            current.parent.mkdir(parents=True)
            current.write_text("current", encoding="utf-8")
            stale.write_text("stale", encoding="utf-8")
            outside.parent.mkdir(parents=True)
            outside.write_text("manual", encoding="utf-8")

            removed = archive.remove_stale_views(root, [current])

            self.assertEqual(removed, 1)
            self.assertTrue(current.exists())
            self.assertFalse(stale.exists())
            self.assertTrue(outside.exists())


    def test_thread_meta_has_model_fields(self):
        meta = archive.ThreadMeta(
            thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a",
            model="gpt-5.4",
            model_provider="openai",
        )
        self.assertEqual(meta.model, "gpt-5.4")
        self.assertEqual(meta.model_provider, "openai")

    def test_meta_to_dict_includes_model_fields(self):
        meta = archive.ThreadMeta(
            thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a",
            model="glm-5.1:cloud",
            model_provider="custom",
        )
        d = archive.meta_to_dict(meta)
        self.assertEqual(d["model"], "glm-5.1:cloud")
        self.assertEqual(d["model_provider"], "custom")

    def test_meta_from_dict_reads_model_fields(self):
        row = {
            "thread_id": "019d2958-90e0-7f71-acb5-f6d18dbb882a",
            "model": "glm-5.1:cloud",
            "model_provider": "custom",
        }
        meta = archive.meta_from_dict(row)
        self.assertEqual(meta.model, "glm-5.1:cloud")
        self.assertEqual(meta.model_provider, "custom")

    def test_model_slug_normalizes(self):
        self.assertEqual(archive.model_slug("glm-5.1:cloud"), "glm-5-1-cloud")
        self.assertEqual(archive.model_slug("gpt-5.4"), "gpt-5-4")
        self.assertEqual(archive.model_slug(""), "unknown")
        self.assertEqual(archive.model_slug("deepseek-v4-pro:cloud"), "deepseek-v4-pro-cloud")

    def test_provider_slug_normalizes(self):
        self.assertEqual(archive.provider_slug("openai"), "openai")
        self.assertEqual(archive.provider_slug("custom"), "custom")
        self.assertEqual(archive.provider_slug(""), "unknown")

    def test_view_directory_includes_provider_and_model(self):
        meta = archive.ThreadMeta(
            thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a",
            title="测试模型分类目录",
            model="glm-5.1:cloud",
            model_provider="custom",
            created_at="2026-06-09T10:00:00Z",
        )
        events = [self.clean_event("user", "你好")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            written = archive.write_views(root, [(meta, events)])
            self.assertEqual(len(written), 1)
            target = written[0]
            dir_name = target.parent.name
            self.assertEqual(dir_name, "2026-06")
            self.assertEqual(target.parent.parent.name, "glm-5-1-cloud")
            self.assertEqual(target.parent.parent.parent.name, "custom")

    def test_render_thread_markdown_includes_model_frontmatter(self):
        meta = archive.ThreadMeta(
            thread_id="019d2958-90e0-7f71-acb5-f6d18dbb882a",
            title="测试模型分类",
            model="glm-5.1:cloud",
            model_provider="custom",
            created_at="2026-06-09T10:00:00Z",
        )
        events = [self.clean_event("user", "你好")]
        md = archive.render_thread_markdown(meta, events)
        self.assertIn("model: glm-5.1:cloud", md)
        self.assertIn("model_provider: custom", md)


if __name__ == "__main__":
    unittest.main()
