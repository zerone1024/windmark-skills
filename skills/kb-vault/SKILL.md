---
name: kb-vault
description: >-
  Manage and query the user's local Markdown Second Brain / LLM Wiki
  ($KB_VAULT_PATH, default ~/KnowledgeVault). Use this skill whenever the user
  wants to search past learned articles/videos, pull grounded cases/quotes/methods
  into a content creation or long-form writing workflow (e.g., generating a
  fact-base.md or viewpoint briefing), distill raw notes into evergreen concept
  pages and writing cards, or lint the vault for broken wikilinks and missing
  source_ref citations.
---

# KB Vault · 本地第二大脑（LLM Wiki）与写作供稿技能

基于 Karpathy 的 **LLM Wiki（File-over-App）** 范式管理你的本地 Markdown 知识库，把「平时学过的文章与视频」转化为**内容创作工作流**与**长文写作工作流**可以直接按出处调用的弹药库。

> **Skill 与数据物理隔离铁律**：
> - 数据根目录固定由 `VAULT="${KB_VAULT_PATH:-$HOME/KnowledgeVault}"` 决定。
> - `raw/` 目录永远**只增不改**；所有 `wiki/` 派生笔记与写作卡片**必须**通过 `source_ref` 回指 `raw/` 中的原始文件。
> - **严禁**将任何个人知识库内容写入本 Skill 仓库。

---

## 核心操作（5 种场景）

所有确定性检索、统计、体检与供稿导出优先调用本 Skill 自带的零依赖工具脚本：
```bash
python3 <SKILL_DIR>/scripts/vault_tool.py <subcommand> [options]
```

### 1. 初始化 / 查看知识库状态（`init` / `stats`）

```bash
python3 <SKILL_DIR>/scripts/vault_tool.py init
python3 <SKILL_DIR>/scripts/vault_tool.py stats
```

### 2. 跨库检索（`query` / `search`）

当用户问「我之前学过哪些关于 XX 的内容」「库里有没有关于 XX 的案例/金句/框架」时：
1. 先运行检索脚本（支持中英文关键词、标签与 frontmatter 匹配）：
   ```bash
   python3 <SKILL_DIR>/scripts/vault_tool.py search --query "<关键词或问题>" --type all --top 10
   ```
   *(若本机后续安装了 `qmd` 或 `memsearch`，可优先叠加其语义检索结果。)*
2. 只按需打开命中度最高的 2–5 篇卡片或笔记（渐进式披露，避免塞爆上下文）。
3. 回答时**必须标注每一条论据对应的本地文件与 `source_ref`**；若知识库中没有相关依据，直接说明「库里暂无对应素材」，绝不凭空编造。
4. 若本次综合问答产出了高价值跨篇洞察，可询问用户是否沉淀回 `$VAULT/wiki/concepts/`。

### 3. 给内容创作 / 长文写作供稿（`brief`）

当用户在**长文写作工作流**（如需要组装 `fact-base.md`）或**内容创作工作流**（如需要找观点论据、反常识角度、案例与金句）中准备下笔时：

```bash
python3 <SKILL_DIR>/scripts/vault_tool.py brief --query "<选题或核心关键词>" --top 8 --output "<目标brief或fact-base路径>"
```

Agent 拿到 `brief` 初稿后，按以下规则做二次精炼：
- **只保留带真实 `source_ref` 的案例、数据和金句**，并在条目旁保留原始链接或 `raw/` 路径。
- 若 `$VAULT/voice/` 中存在风格指南或禁用词表，一并读取提醒，确保后续起草不出现 AI 腔。
- 若某个论证环节在库里缺料，显式标记 `【库里暂无一手素材，待补：<具体缺什么>】`，供外部调研补齐。

### 4. 编译蒸馏（`distill`）

当用户要求把某篇 `raw/` 或 `wiki/studies/` 拆解成可复用的常青知识与写作素材卡时，先阅读 `references/vault-schema.md`，再按标准 frontmatter 分别写入：
- `$VAULT/wiki/concepts/<概念名>.md`：跨篇概念页（整合多篇来源的共识、边界与分歧；**遇到观点冲突时并排展示各自出处，不强行抹平**）。
- `$VAULT/wiki/cases/<slug>-cases.md`：写作可直接引用的案例/实证卡。
- `$VAULT/wiki/quotes/<slug>-quotes.md`：高密度金句与反常识洞察卡。
- 同步更新 `$VAULT/index.md` 的概念地图与跨篇关联。

### 5. 知识库健康体检（`lint`）

定期或在新增一批素材后运行：

```bash
python3 <SKILL_DIR>/scripts/vault_tool.py lint
```

自动检查并报告：
1. 缺少 YAML frontmatter 或缺少 `source_ref` 的 `wiki/` 文件；
2. `source_ref` 指向的 `raw/` 文件不存在（断源）；
3. `[[wikilink]]` 找不到对应目标页（断链）；
4. 放进了 `raw/` 但尚未在 `index.md` 或任何 `wiki/` 中被引用的「沉睡原文」。

发现问题后列出清晰清单，经用户确认或按规则逐项修复。
