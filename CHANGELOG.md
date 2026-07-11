# CHANGELOG

本文件记录项目已经完成的实际历史变更、版本记录和验证摘要。

它只记录已经发生并完成的变化，不记录当前正在处理的任务。当前任务和项目当前状态写入 `PROJECT_STATE.md`。

## Unreleased

尚未形成正式版本发布、但已经完成并验证的变更。

### Changed

- 2026-07-10：全模板对齐。`AGENTS.md` 改为模板节结构（项目地图 / 目录与规则源 / 验证 / 现场文档 / 跨 Agent 交接 / 红线），保留归档工具全部业务规则与 `.command` 同步约束。
- 2026-07-10：`PROJECT_STATE.md` 改为模板字段结构；`CURRENT_WORK.md` 内容已合并（无活跃任务），文件本身保留不删。
- 2026-07-10：新增 `CHANGELOG.md`；`docs/*` 刷新到当前状态；`scripts/project-check` 与根级模板一致。

### Verified

- 2026-07-10：`scripts/project-check` 通过（见当次迁移验收）。

## 0.1.0 — 2026-06-25

### Added

- Codex / Claude Code 双来源归档脚本：`tools/archive_codex_clean_transcripts.py`、`tools/archive_claude_clean_transcripts.py`。
- 单元测试：`tools/tests/test_archive_*_clean_transcripts.py`。
- Finder 入口：`归档.command`、`归档Codex.command`、`归档Claude.command`。
- 归档输出布局：`codex/`、`claude/`（events、threads-index、_system、views、assets、runs）。
- 项目现场骨架初版（`PROJECT_STATE.md`、`CURRENT_WORK.md`、`docs/*`、`handoffs/latest.md`）。

### Changed

- 2026-06-25：对齐根级项目现场模板静默边界；`scripts/project-check` 通过。

### Verified

- 2026-06-25：`scripts/project-check` 输出 `project-check passed`。
- 历史验证命令：`python3 -m unittest tools.tests.test_archive_codex_clean_transcripts`、`python3 -m unittest tools.tests.test_archive_claude_clean_transcripts`、`python3 -m py_compile tools/archive_*.py`。

## 0.0.1 — 2026-06-11

### Added

- 初始提交：归档脚本和现有数据（git `61797d4`）。
