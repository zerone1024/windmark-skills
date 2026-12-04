# KnowledgeVault 规范（Schema）

本规范定义本地私有知识库（`$KB_VAULT_PATH`，默认 `~/KnowledgeVault`）的文件组织、YAML frontmatter 字段和防幻觉引用契约。所有文件均为纯 Markdown，兼容 Obsidian 打开与 Git 本地版本管理。

## 1. 目录职责

| 目录 | 写权限 | 用途 |
|---|---|---|
| `AGENTS.md` | 人 / Agent | 本库专属规则、个人标签体系与写作约定（随数据存本地，不入开源 Skill 仓） |
| `index.md` | Agent 维护 | 全局已学清单、核心概念地图与跨篇关联总览 |
| `raw/` | **只增不改** | 无损原始素材（文章原文、X 帖与评论、视频带时间戳字幕、本地 PDF/文档摘录） |
| `wiki/studies/` | Agent 维护 | 深度学习笔记（`<slug>-study.md`） |
| `wiki/cards/` | Agent 维护 | 1 页可复用自检卡 / 方法论速查卡（`<slug>-card.md`） |
| `wiki/concepts/` | Agent 维护 | 跨篇演进的常青概念页（如 `预测加工.md`、`信息缺口.md`） |
| `wiki/cases/` | Agent 维护 | 写作可直接引用的案例、数据与实验卡（每条必须有出处和适用边界） |
| `wiki/quotes/` | Agent 维护 | 金句与反常识洞见卡（保留原话 + 语境 + 可用场景） |
| `voice/` | 人主控 | 个人写作声音指南、代表作样本、禁用 AI 味词表 |
| `drafts/` | 人 + Agent | 选题卡、供稿 Brief、长文与推文草稿 |

## 2. 标准 YAML Frontmatter（`wiki/` 下所有文件必填）

```yaml
---
type: study        # 可选值: study | card | concept | case | quote
title: "标题"
date: 2026-12-02
source_ref: raw/example-source.md   # 必填！多来源可用 YAML 列表: [raw/a.md, raw/b.md]
source_url: "https://..."           # 可选，原始网页/视频/X链接
tags: [叙事心理学, 写作方法论]
---
```

## 3. 防幻觉与溯源铁律

1. **原文优先**：`wiki/` 中的所有论断、数字与案例都只是派生层，权威真值永远在 `raw/`。
2. **禁止「摘要的摘要」**：编译写作素材卡（`cases/`、`quotes/`）时，尽量回看 `raw/` 核对原话、数字口径与时间，而不是对旧摘要做二次转述。
3. **冲突并排呈现**：当新学到的文章与旧观点矛盾时，在 `wiki/concepts/` 中用「观点 A（出处）vs 观点 B（出处）+ 各自成立前提」并排记录，不要静默覆盖旧观点。
4. **写作引用门禁**：任何写作工作流从本库取料时，只允许引用带有有效 `source_ref` 的卡片；找不到就写 `【库里暂无一手素材】`。
