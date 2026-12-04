# 素材抓取规范与提示词模板（Ingest）

> 所有抓回的原始素材一律保存到本地私有知识库 `VAULT="${KB_VAULT_PATH:-$HOME/KnowledgeVault}"` 下的 `$VAULT/raw/` 目录，**只增不改**，作为后续所有笔记、写作引用与事实核查的唯一真值来源。

## 1. Grok 4.7 拉取 X 帖子 / X Article / 串推 / X 视频帖

使用 Paseo `create_agent`：
- `provider`: `"grok/grok-4.7"`
- `settings`: `{ "thinkingOptionId": "medium", "features": { "auto_accept": true } }`
- `notifyOnFinish`: `true`

### 标准提示词模板

```text
请帮我完整拉取以下 X 链接的全部内容，并保存到 `<VAULT>/raw/x-<handle>-<id>.md`（若目录不存在请先创建）。

目标链接：
<URL>

要求（严格忠实原文，严禁编造或脑补）：
1. **元信息**：作者（handle、昵称、简介背景）、发布时间、帖子类型（单帖 / 串推 / X Article / 视频帖）、原帖链接、互动数据（播放/赞/转/评/藏，如有）。
2. **完整原文**：
   - 如果是 X Article 长文或 Thread 串推，完整保留全部正文、小标题、列表、代码块、加粗与外链，不要缩写或删减。
   - 如果引用了其他推文或外部链接，列出链接并说明引用上下文。
   - 如果包含图片/图表/信息图，逐张注明媒体类型，并在可读范围内客观转写图内文字与核心结构（明确标明是配图转写，不是正文原句）。
   - 如果包含视频，注明视频时长与可见字幕/帖文描述，不要脑补未看到的口播内容。
3. **作者补充与高价值评论**：
   - 摘录作者自己在评论区或后续引用帖中的补充说明。
   - 精选 5–10 条最有信息增量的评论或引用（实操案例、方法迁移、尖锐质疑或反例），跳过无营养的“收藏了/厉害”，标注 `@handle` 与核心要点。
4. **不确定项说明**：凡是未打开的外链、无法读取的图片/视频或未全量读取的评论，明确列在文末，严禁猜测。

写入文件后，在回复中简要确认：标题/主题、帖子类型、大致篇幅、是否有配图/视频、以及保存路径。
```

---

## 2. 视频抓取（YouTube / B站 / X 视频）

### 标准命令

```bash
python3 <SKILL_DIR>/scripts/fetch_video.py --url "<VIDEO_URL>"
```

*(脚本自动读取 `$KB_VAULT_PATH`，默认输出至 `~/KnowledgeVault/raw/<platform>-<video_id>.md`；也可显式传 `--vault <dir>` 或 `--output <path>`。)*

### 平台专项处理与兜底

1. **YouTube**
   - 默认优先拉取人工中/英字幕，其次自动字幕（脚本会自动清理 YouTube VTT 滚动重复行并按 `[mm:ss]` 分段）。
   - 若视频含章节（Chapters），脚本会自动生成 `## 章节时间轴`。

2. **Bilibili（B站）**
   - B站公开信息可直接抓到标题、UP主、简介、分P/章节，但 **AI 字幕大多需要登录态**。
   - 如果首次抓取返回 `has_subtitles: false`，优先重试：
     ```bash
     python3 <SKILL_DIR>/scripts/fetch_video.py --url "<B站URL>" --cookies-from-browser chrome
     ```
     （如果用户常用 Safari / Arc / Edge，可替换为 `safari` / `arc` / `edge`。）

3. **X 视频帖**
   - 总是**先用 Grok 4.7** 抓取原帖正文、作者说明和评论区（很多 X 视频的核心论点与反例在帖文和评论里）。
   - 同时运行 `fetch_video.py --url "<X_URL>"` 抓取视频时长、标题与内嵌字幕（如有）。

4. **无字幕视频兜底**
   - 若确认没有任何可用字幕，不要硬编总结：
     - 可加 `--download-media` 将音频保存到 `$VAULT/raw/media/`，供后续转写工具处理；
     - 或告知用户当前无字幕，请用户提供讲稿/重点片段，或决定是否安装本地 ASR（如 whisper）。

---

## 3. 普通网页 / 博客文章抓取

先运行：
```bash
python3 <SKILL_DIR>/scripts/fetch_web.py --url "<ARTICLE_URL>"
```

若返回 `needs_browser_fallback: true`（如 SPA 动态渲染、微信文章、防爬拦截）：
1. 优先使用 Paseo 浏览器工具（`browser_new_tab` → `browser_wait` → `browser_snapshot` 或 `browser_evaluate` 提取正文）整理写入 `$VAULT/raw/web-<slug>.md`；
2. 若遇到 CAPTCHA 或登录墙，停止绕过并如实告知用户，由用户直接粘贴正文或在可见浏览器中完成后继续。
