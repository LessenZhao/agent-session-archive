# 项目主线

## 当前目标

稳定维护 Codex / Claude Code 本地会话归档工具，让归档输出可审计、可重复生成；现场文档与根级 new-project 模板对齐。

## 阶段

| 阶段 | 状态 | 目标 | 验收 |
| --- | --- | --- | --- |
| Codex 归档 | done | 输出 canonical events、thread index、Markdown views 和 assets | Codex 测试与 py_compile 通过 |
| Claude Code 归档 | done | 输出 canonical events、thread index、Markdown views 和 assets | Claude 测试与 py_compile 通过 |
| Finder 入口 | done | `.command` 入口与脚本参数保持同步 | 双击入口和命令行说明一致 |
| 全模板对齐 | done | AGENTS / PROJECT_STATE / CHANGELOG / docs / project-check 对齐模板 | `scripts/project-check` 通过 |
| 日常维护 | active | 按需修脚本、测试、过滤规则与入口同步 | 对应测试 + 同步约束检查 |

## 后续方向

- 按项目自身规则维护归档过滤、索引、标题缓存和入口脚本。
- 归档产物体积与工作区噪音治理（仅在用户明确要求时）。

## 暂不做

- 知识提炼。
- 正式 Wiki 页面维护。
- 长期判断或主题综合。
- 未确认前删除 `CURRENT_WORK.md` / `handoffs/` 等存量入口。
