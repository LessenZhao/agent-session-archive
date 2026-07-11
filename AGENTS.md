# Agent Session Archive

把本机 Codex App / Codex CLI / Claude Code 的原始 session 导出为可审计、可重复生成的本地归档。

本项目是归档工具，不是正式 Wiki 知识库。可以维护归档脚本、测试、标题缓存、索引和归档视图；不在本项目内做知识提炼、主题综合或长期判断。需要知识化处理时，把归档结果交给 Lessen-Wiki 或其他知识系统。

## 项目地图

- 主要代码：`tools/archive_codex_clean_transcripts.py`、`tools/archive_claude_clean_transcripts.py`、`tools/tests/`
- Finder 入口：`归档.command`、`归档Codex.command`、`归档Claude.command`
- 归档输出：`codex/`、`claude/`
- 优先查看：`AGENTS.md`、`PROJECT.md`、`README.md`、当前任务相关脚本与测试
- 不要默认读取：`codex/` / `claude/` 下的归档产物 bulk 内容、`node_modules/`、`dist/`、`build/`、`logs/`、`*.lock`、构建产物与生成文件

## 目录与规则源

- 项目文件放在本项目目录内；新目录先说明用途与清理边界。
- `AGENTS.md` 是唯一规则源；`CLAUDE.md` → `AGENTS.md` 符号链接，不双写。
- 修改规则时：先改 `AGENTS.md`，再按新规则执行。
- `.agentdesk/` 仅用于按需跨 Agent 交接；无 handoff 任务时不创建。
- `CURRENT_WORK.md` 为存量旧入口，已并入 `PROJECT_STATE.md`；默认不读、不驱动任务；未获用户确认前不删除。

### 目录职责

- `tools/archive_codex_clean_transcripts.py`：Codex 归档脚本。输出到 `codex/` 目录。
- `tools/archive_claude_clean_transcripts.py`：Claude Code 归档脚本。输出到 `claude/` 目录。
- `tools/tests/`：归档脚本测试。
- `codex/events.jsonl`：Codex 清理后的 canonical 消息事件流。
- `codex/threads-index.jsonl`：Codex 线程索引和元数据。
- `claude/events.jsonl`：Claude Code 清理后的 canonical 消息事件流。
- `claude/threads-index.jsonl`：Claude Code 线程索引和元数据。
- `codex/_system/` / `claude/_system/`：各自的标题缓存和增量索引缓存。
- `codex/views/threads/` / `claude/views/threads/`：各自的 Obsidian 友好 Markdown 会话视图。
- `codex/assets/` / `claude/assets/`：各自的用户上传图片附件。
- `codex/runs/` / `claude/runs/`：各自的归档运行报告。

### 同步约束

修改归档脚本或归档方式（包括命令行参数、脚本路径、输出目录等）时，必须同步更新：

- 本文件的运行命令（见「验证」）
- `归档.command`（统一入口）
- `归档Codex.command`
- `归档Claude.command`

### 输出规则

归档只保留：

- 用户消息。
- 助手最终正文回复。
- 可提取的用户图片附件。

归档排除：

- system prompt。
- developer 指令。
- 子代理会话（`thread_source: "subagent"`，即 guardian/reviewer 审批会话，无用户对话价值）。
- tool call / tool output。
- reasoning。
- token 统计。
- 运行日志。
- 进度提示。
- claude-mem observer 自动生成的观察会话。

### 时间戳

所有输出时间戳统一为北京时间（UTC+8）。

## 验证

双击 `归档.command` 启动交互式归档，可依次选择：

1. 来源（Codex / Claude / 两者都）
2. 月份（留空归档全部历史，或填 YYYY-MM 只归档该月）
3. 输出目录（macOS 文件夹选择弹窗）

也可直接命令行调用：

```bash
# 归档 Codex 全部本地历史
python3 tools/archive_codex_clean_transcripts.py --all-history

# 归档 Codex 指定月份
python3 tools/archive_codex_clean_transcripts.py --all-history --since 2026-06

# 归档 Claude Code 全部本地历史
python3 tools/archive_claude_clean_transcripts.py --all-history

# 归档 Claude Code 指定月份
python3 tools/archive_claude_clean_transcripts.py --all-history --since 2026-06

# 归档到指定输出目录（两个脚本都支持 --output-root）
python3 tools/archive_codex_clean_transcripts.py --all-history --output-root /path/to/output/codex
python3 tools/archive_claude_clean_transcripts.py --all-history --output-root /path/to/output/claude

# 业务测试
python3 -m unittest tools.tests.test_archive_codex_clean_transcripts
python3 -m unittest tools.tests.test_archive_claude_clean_transcripts
python3 -m py_compile tools/archive_codex_clean_transcripts.py
python3 -m py_compile tools/archive_claude_clean_transcripts.py
```

现场骨架检查（仅在用户要求维护现场 / 新建验收时）：`scripts/project-check`

## 现场文档

模板默认静默：未明确要求更新现场、交接、恢复、收尾时，不自动更新 `PROJECT_STATE.md`、`CHANGELOG.md`，不跑 `project-check`。  
只有用户明确要求上述动作时，才维护这些现场文档。  
事实来源表与细则：工作区 `.agents/guides/template-boundaries.md`（相对 `test/`）。

## 跨 Agent 交接

需要时创建 `.agentdesk/HANDOFF.md`。  
入口：工作区 `.agents/templates/execution-handoff.md`；权威模板在个人 `execution-handoff` Skill。  
存量 `handoffs/latest.md` 不是模板必备文件，也不是长期状态源；未获用户确认前不删除。

## 红线

以下操作必须先获得用户明确确认：

- 删除文件、目录或 git 历史（删除用 `trash`，不用 `rm`）
- 修改 `.env`、密钥、token、CI/CD 配置
- 数据库 schema 变更或数据迁移
- `git push`、`git rebase`、`git reset --hard`、强制推送
- 安装新的全局依赖或修改系统配置
- 公开发布
