# 项目状态

updated_at: 2026-07-10
current_version: 0.1.0

## 当前阶段

归档工具可用：Codex / Claude Code 双来源归档、Finder `.command` 入口、测试与现场模板骨架均已就位。本轮完成全模板对齐与内容刷新。

## 当前任务

当前问题：暂无活跃任务。
方案来源：内联
当前方案：日常按 `AGENTS.md` 维护归档脚本、测试与入口同步；现场文档默认静默。
已完成：全模板对齐（AGENTS 七节结构、PROJECT_STATE 字段、CHANGELOG、docs、project-check）；CURRENT_WORK 已并入本文件。
正在进行：暂无。
下一步：暂无。
涉及文件：

- `AGENTS.md`
- `PROJECT_STATE.md`
- `CHANGELOG.md`
- `CURRENT_WORK.md`
- `docs/README.md`
- `docs/project-overview.md`
- `docs/plans/000-roadmap.md`
- `scripts/project-check`

验收清单：

| 项 | 状态 | 证据 |
| --- | --- | --- |
| AGENTS 对齐模板节结构且保留业务规则 | done | AGENTS.md 含 项目地图/目录与规则源/验证/现场文档/跨 Agent 交接/红线 |
| 现场静默三句齐全 | done | 含「模板默认静默」「不自动更新 `PROJECT_STATE.md`」「只有用户明确要求」 |
| project-check 与模板一致并通过 | done | `scripts/project-check` |
| CURRENT_WORK 保留且状态已合并 | done | 文件仍在；本文件当前任务为暂无活跃任务 |

状态：暂无活跃任务。

## 未完成项

- 工作区可能存在大量归档输出变更和未跟踪文件；接手时先核对 `git status --short`，勿把归档产物 diff 归因于文档迁移。
- 后续归档逻辑维护以 `AGENTS.md`、脚本和测试为准。

## 接手恢复

1. 读取 `AGENTS.md`。
2. 读取本文件。
3. 运行 `git status --short`。
4. 对照本文件的涉及文件和实际 diff。
5. 如果“方案来源”指向文件，先读取该文件；如果复杂任务的方案来源为 `unknown` 或 `BLOCKED`，先报告 `BLOCKED`。
6. 从“下一步”继续；如果现场不一致，先报告 `BLOCKED`。
