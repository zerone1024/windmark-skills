---
name: deep-learn
description: >-
  Use this skill whenever the user wants to learn or deeply study an article,
  X post/article/thread, web page, YouTube/Bilibili/X video, or local learning
  material. It lets the user choose from 3 study modes (精学 / 速学 / 苏格拉底陪练),
  routes ingestion cleanly (Grok 4.7 for X, yt-dlp for videos, web fetcher/browser
  for articles), delegates teaching to Gemini 4 Neon via Paseo, and saves
  reusable notes, checklists, writing-ready cases/quotes, and cross-linked
  knowledge into the user's local KnowledgeVault ($KB_VAULT_PATH, default ~/KnowledgeVault).
---

# Deep Learn 工作流（文章 & 视频深度学习 → 个人第二大脑沉淀）

把「收藏/看摘要的流畅错觉」升级为 **无损抓取 → 心智模型 → 边界批判 → 费曼/实战输出 → 可复用到内容创作与长文写作的原子知识资产**。

> **Skill 与数据物理隔离铁律**：
> - 所有读取和写入均落在本地私有知识库 `VAULT="${KB_VAULT_PATH:-$HOME/KnowledgeVault}"`。
> - **严禁**将任何学习原文、笔记、卡片或索引写入本 Skill 仓库目录。

---

## 本地知识库目录约定（`$VAULT`）

- `$VAULT/raw/`：原始无损素材归档（原文、配图转写、评论、带时间戳字幕；**只增不改，作为唯一溯源真值**）
- `$VAULT/wiki/studies/`：深度学习笔记（`<slug>-study.md`，含 YAML frontmatter 与 `source_ref`）
- `$VAULT/wiki/cards/`：提炼出的 1 页可复用自检卡 / 速查框架（`<slug>-card.md`）
- `$VAULT/wiki/cases/`：可直接在写作中引用的高价值案例与数据卡（必带 `source_ref`）
- `$VAULT/wiki/quotes/`：高密度金句与反常识洞见卡（必带 `source_ref`）
- `$VAULT/wiki/concepts/`：跨篇合并生长的常青概念页（`[[wikilinks]]` 锚点）
- `$VAULT/index.md`：已学总索引、概念标签与跨篇关联表

*(若 `$VAULT` 尚未初始化，先运行 `kb-vault` 的 `vault_tool.py init` 或自动创建上述目录。)*

---

## 执行步骤

### 第一步：先让用户选择学习模式（必做）

除非用户在首条消息里已经明确指定模式（如“速学这篇”或“用苏格拉底模式聊”），否则**每次收到待学习的文章或视频时，都先让用户从以下 3 种学习模式中选一种**（推荐使用 `ask_question`）：

1. **精学模式（推荐，20–30 分钟）**：完整 6 模块笔记（全局心智模型 + 核心原理精讲 + 批判性边界审视 + 跨场景迁移 + 费曼自测与实战改写 + 1 分钟自检卡 + 写作素材卡）。
2. **速学模式（5–10 分钟）**：极简高密度提炼（1 张心智模型图 + 3 条关键边界/反例 + 1 页行动 Checklist；视频额外给「高密度必看时间段导航」）。
3. **苏格拉底陪练模式（纯互动对话）**：不先甩长文笔记；先给 1 分钟骨架预览，再由 Gemini 4 Neon 逐轮提问、反例拷打并结合用户手头项目陪练，结束后再汇总沉淀笔记与卡片。

---

### 第二步：按媒介类型路由抓取（Ingest → `$VAULT/raw/`）

抓取前先阅读本 Skill 目录下的 `references/ingest-prompts.md` 获取完整提示词和兜底规则。脚本位于本 Skill 目录下的 `scripts/`。

| 输入类型 | 抓取方式 | 输出路径 |
|---|---|---|
| **X 帖子 / X Article / 串推** | 用 Paseo `create_agent` 启动 `grok/grok-4.7`（`thinkingOptionId: "medium"`, `features: { auto_accept: true }`）完整拉取正文、配图转写、作者补充与高价值评论 | `$VAULT/raw/x-<handle>-<status_id>.md` |
| **X 视频帖** | 同时执行：① `grok/grok-4.7` 拉取原帖正文、上下文与评论；② 运行 `scripts/fetch_video.py --url "<url>"` 抓取视频元数据/字幕（若无字幕可加 `--download-media` 留存音频供转写） | `$VAULT/raw/x-<handle>-<status_id>.md` + `$VAULT/raw/x-<id>.md` |
| **YouTube / B站视频** | 运行 `python3 <SKILL_DIR>/scripts/fetch_video.py --url "<url>"`（脚本自动读取 `$KB_VAULT_PATH`，默认输出至 `~/KnowledgeVault/raw/`） | `$VAULT/raw/<platform>-<video_id>.md` |
| **普通网页 / 博客文章** | 先运行 `python3 <SKILL_DIR>/scripts/fetch_web.py --url "<url>"`；若返回 `needs_browser_fallback: true`，回退到 Paseo 浏览器工具（`browser_new_tab` + `browser_snapshot`）或 `grok/grok-4.7` | `$VAULT/raw/web-<slug>.md` |
| **本地文件** | 直接读取并核对内容；如需归档，整理元信息存入 `$VAULT/raw/` | `$VAULT/raw/<name>.md` |

**视频抓取要点（B站 / YouTube / X）：**
- 若 `fetch_video.py` 返回 `has_subtitles: false` 且平台为 `bilibili`，提示或尝试追加 `--cookies-from-browser chrome`（或 `safari`）重拉 B 站 AI 字幕。
- 若仍无可用字幕，**绝不凭标题脑补内容**：如实告知用户，并询问是否下载音频转写、或由用户贴重点/换源。
- 抓取完成后，主控快速 `read_file` 校验源文件完整度，确认没有空文件或严重缺失后再交给 Gemini 4 Neon。

---

### 第三步：交给 Gemini 4 Neon 开展教学

先阅读本 Skill 目录下的 `references/learning-modes.md`，按用户选择的模式（精学 / 速学 / 苏格拉底陪练）以及媒介类型（文章 vs 视频），组装对应的提示词。

使用 Paseo `create_agent` 启动导师：
- `provider`: `"antigravity/gemini-4-neon"`
- `settings`: `{ "modeId": "full-access", "thinkingOptionId": "high" }`
- `notifyOnFinish`: `true`
- 启动后**结束当前轮次等待通知**，不要轮询状态。

**关键协作规范：**
- **保留导师会话**：不要在首轮完成后立即归档或 kill 该 Gemini 4 Neon agent。若用户在后续轮次回答费曼题、追问概念、提交改写练习或继续苏格拉底对话，直接用 `send_agent_prompt` 发给同一个 `agentId`，保持完整教学上下文。
- **严守来源边界**：要求 Gemini 4 Neon 明确区分 `【原文】`/`【配图】`/`【字幕 [mm:ss]】`/`【评论区】`/`【导师拓展】`/`【边界审视】`，不得编造原文数据或未核实论文细节。

---

### 第四步：沉淀可复用到写作的知识资产 & 更新索引

当笔记完成（或苏格拉底陪练收尾）后，确保以下资产落盘到 `$VAULT`（所有 `wiki/` 文件必须包含标准 YAML frontmatter 与指向 `raw/` 的 `source_ref`）：

1. **笔记文件**：`$VAULT/wiki/studies/<slug>-study.md`
2. **1 页自检卡 / 方法论卡**：`$VAULT/wiki/cards/<slug>-card.md`
3. **写作素材原子卡（面向后续长文/内容创作，按需提炼 1–3 条最有价值的）**：
   - 若含高含金量案例/数据/实证 → 写入 `$VAULT/wiki/cases/<slug>-cases.md`（每条必带 `source_ref` 和边界说明）
   - 若含高密度金句/反常识洞察 → 写入 `$VAULT/wiki/quotes/<slug>-quotes.md`
   - 若涉及跨篇复用的核心概念 → 更新或新建 `$VAULT/wiki/concepts/<concept>.md` 并用 `[[wikilinks]]` 互链
4. **更新总索引**：在 `$VAULT/index.md` 新增一条记录（日期、标题、媒介、模式、原文/笔记/卡片链接、核心概念标签、以及**与过往已学条目的跨篇关联**）。
5. **给用户的最终回复**：
   - 提供可点击的 `file://` 链接（原文、笔记、卡片）；
   - 给一份 5–8 行精华导览；
   - 抛出 1 个立刻能答的**热身思考题**（或苏格拉底模式的第一轮问题），邀请用户继续互动。
