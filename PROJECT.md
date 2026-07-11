# Agent Session Archive 项目说明

## 项目定位

Agent Session Archive 是一个独立的本地归档项目，用于保存 Codex 和 Claude Code 原始 session 的干净正文记录。

它解决的问题是：把 Codex App / Codex CLI / Claude Code 本地 session 中的用户消息和助手正文回复，稳定导出为可检索、可审计、可供后续知识系统处理的原始材料。

## 当前实现

### Codex 归档

主脚本：

```text
tools/archive_codex_clean_transcripts.py
```

数据来源：

```text
/Users/lessen/.codex/sessions/**/*.jsonl
/Users/lessen/.codex/archived_sessions/*.jsonl
/Users/lessen/.codex/state_5.sqlite
```

输出（到 `codex/` 目录）：

```text
codex/
├─ events.jsonl
├─ threads-index.jsonl
├─ _system/
├─ views/threads/
├─ assets/
└─ runs/
```

### Claude Code 归档

主脚本：

```text
tools/archive_claude_clean_transcripts.py
```

数据来源：

```text
/Users/lessen/.claude/projects/*/*.jsonl
```

排除 `claude-mem-observer-sessions` 目录。

输出（到 `claude/` 目录）：

```text
claude/
├─ events.jsonl
├─ threads-index.jsonl
├─ _system/
├─ views/threads/
├─ assets/
└─ runs/
```

## 归档策略

保留：

- user 消息
- assistant final answer
- 用户图片附件

排除：

- system prompt
- developer 指令
- commentary 进度
- tool call 和 tool output
- reasoning
- token 日志
- runtime 日志
- claude-mem observer 自动生成的观察会话
- Codex 子代理会话（guardian/reviewer 审批会话，`thread_source: "subagent"`）

## 标题策略

### Codex

Markdown 视图文件名使用稳定短标题，优先级：

1. `_system/app-thread-titles.json`：Codex App 左侧栏短标题快照。
2. `_system/generated-thread-titles.json`：历史线程生成短标题缓存。
3. SQLite `threads.title`：兜底标题。
4. thread id：最终兜底。

### Claude Code

1. `_system/generated-thread-titles.json`：生成短标题缓存。
2. JSONL 中的 `ai-title` 事件。
3. 首条 user 消息前 80 字符截断。
4. thread id：最终兜底。

## 时间戳

所有输出时间戳统一为北京时间（UTC+8）。

Codex 来源的时间戳原来就是 UTC ISO 格式，归档时转为 `2026-05-12T21:07:16.369000+08:00` 格式。

Claude Code 来源的时间戳同理。

## 增量索引

两个归档器各有独立的 source cache：

- Codex: `codex/_system/source-cache.jsonl`
- Claude Code: `claude/_system/source-cache.jsonl`

重新归档时，未变化的源文件直接复用缓存，只重读变化过的 session。

缓存版本（`CACHE_VERSION`）用于标记缓存结构。当脚本内部数据结构变化时（如新增字段），版本号递增，旧缓存自动失效并重新解析所有源文件。

## 运行

### 归档 Codex 全部本地历史

```bash
python3 tools/archive_codex_clean_transcripts.py --all-history
```

### 归档 Claude Code 全部本地历史

```bash
python3 tools/archive_claude_clean_transcripts.py --all-history
```

### 验证

```bash
python3 -m unittest tools.tests.test_archive_codex_clean_transcripts
python3 -m unittest tools.tests.test_archive_claude_clean_transcripts
python3 -m py_compile tools/archive_codex_clean_transcripts.py
python3 -m py_compile tools/archive_claude_clean_transcripts.py
```

## 与知识系统的边界

本项目不做正式知识沉淀。

- 本项目负责"原始归档"。
- Lessen-Wiki 或其他知识系统负责"摄入、判断、综合、提炼"。
