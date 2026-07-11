# 项目总览

## 项目目标

把本机 Codex App / Codex CLI / Claude Code 的原始 session 导出为可审计、可重复生成的本地归档（canonical events、thread index、Markdown views、assets）。

目标用户：需要本地可检索 session 正文材料、并可能再交给 Lessen-Wiki 等知识系统处理的个人用户。

## 当前结构

- `tools/archive_codex_clean_transcripts.py`：Codex 归档脚本（输出 `codex/`）。
- `tools/archive_claude_clean_transcripts.py`：Claude Code 归档脚本（输出 `claude/`）。
- `tools/tests/`：归档脚本测试。
- `codex/` / `claude/`：各自 events、threads-index、`_system/`、`views/threads/`、`assets/`、`runs/`。
- `归档.command`、`归档Codex.command`、`归档Claude.command`：Finder 友好入口；脚本参数变更时必须与 `AGENTS.md` 同步。
- 现场文档：`AGENTS.md`、`PROJECT_STATE.md`、`CHANGELOG.md`、`docs/*`、`scripts/project-check`。
- 存量保留：`CURRENT_WORK.md`、`handoffs/latest.md`（已并入或非模板必备，未确认前不删）。

## 运行方式

```bash
# 交互式（推荐 Finder 双击）
# 归档.command

# 命令行
python3 tools/archive_codex_clean_transcripts.py --all-history
python3 tools/archive_claude_clean_transcripts.py --all-history
python3 tools/archive_codex_clean_transcripts.py --all-history --since 2026-06
python3 tools/archive_claude_clean_transcripts.py --all-history --since 2026-06
python3 tools/archive_codex_clean_transcripts.py --all-history --output-root /path/to/output/codex
python3 tools/archive_claude_clean_transcripts.py --all-history --output-root /path/to/output/claude
```

## 验证方式

```bash
python3 -m unittest tools.tests.test_archive_codex_clean_transcripts
python3 -m unittest tools.tests.test_archive_claude_clean_transcripts
python3 -m py_compile tools/archive_codex_clean_transcripts.py
python3 -m py_compile tools/archive_claude_clean_transcripts.py
scripts/project-check
```

## 当前边界

- 本项目是归档工具，不是正式 Wiki 知识库；不做知识提炼、主题综合或长期判断。
- 归档只保留用户消息、助手最终正文、可提取用户图片；排除 system/developer、subagent、tool、reasoning、token、运行日志、进度提示、claude-mem observer 会话。
- 时间戳统一北京时间（UTC+8）。
- 修改归档脚本或归档方式时，同步更新 `AGENTS.md` 运行命令与三个 `.command` 入口。
- 现场文档默认静默；详见 `AGENTS.md`「现场文档」。
