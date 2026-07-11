# Agent Session Archive

本地优先的原始 session 归档项目，覆盖 Codex 和 Claude Code 两种会话来源。

从本机 Codex / Claude Code session 文件中导出干净正文记录，保存为 JSONL 索引和 Obsidian 友好的 Markdown 视图。所有时间戳以北京时间（UTC+8）为准。

## 保存内容

保留：

- 用户消息
- 助手最终正文回复
- 可提取的用户图片附件

排除：

- system prompt
- developer 指令
- 子代理会话（guardian/reviewer 审批会话）
- tool call / tool output
- reasoning
- token 统计
- 运行日志
- 进度提示

## 数据来源

### Codex

```text
/Users/lessen/.codex/sessions/**/*.jsonl
/Users/lessen/.codex/archived_sessions/*.jsonl
/Users/lessen/.codex/state_5.sqlite
```

SQLite 只用于 cwd、时间、preview 和兜底标题，不作为正文来源。

### Claude Code

```text
/Users/lessen/.claude/projects/*/*.jsonl
```

排除 `claude-mem-observer-sessions` 目录（插件自动生成的观察会话，非用户对话）。

## 目录结构

```text
agent-session-archive/
├─ codex/                    # Codex 归档输出
│  ├─ events.jsonl
│  ├─ threads-index.jsonl
│  ├─ _system/
│  ├─ views/threads/
│  ├─ assets/
│  └─ runs/
├─ claude/                   # Claude Code 归档输出
│  ├─ events.jsonl
│  ├─ threads-index.jsonl
│  ├─ _system/
│  ├─ views/threads/
│  ├─ assets/
│  └─ runs/
├─ AGENTS.md
├─ README.md
├─ PROJECT.md
└─ tools/
   ├─ archive_codex_clean_transcripts.py
   ├─ archive_claude_clean_transcripts.py
   └─ tests/
```

## 使用

### 归档 Codex 会话

```bash
python3 tools/archive_codex_clean_transcripts.py --all-history
```

默认输出到 `codex/` 目录。

### 归档 Claude Code 会话

```bash
python3 tools/archive_claude_clean_transcripts.py --all-history
```

默认输出到 `claude/` 目录。

### 验证

```bash
python3 -m unittest tools.tests.test_archive_codex_clean_transcripts
python3 -m unittest tools.tests.test_archive_claude_clean_transcripts
python3 -m py_compile tools/archive_codex_clean_transcripts.py
python3 -m py_compile tools/archive_claude_clean_transcripts.py
```

## 与 Lessen-Wiki 的关系

本项目只负责原始归档。

Lessen-Wiki 以后只在需要时引用或摄入这里的归档结果，不再承载归档器本身。

## 隐私说明

公开仓库只含工具代码与项目文档。`claude/`、`codex/` 归档输出含个人会话，默认仅保留在本地，不进入公开仓库。
