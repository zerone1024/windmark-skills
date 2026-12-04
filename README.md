# windmark-skills

一套面向 AI Agent（Antigravity / Codex / Claude Code / Cursor 等）的可复用个人技能库（by `windisfree`），严格遵循 **「Skill 开源可全局调用 × 个人数据纯本地 Markdown 存储」** 的物理隔离原则。

> **安全边界**：本仓库**不包含任何个人笔记、原文素材或私钥**。所有数据均读写自你本机环境变量 `$KB_VAULT_PATH`（默认 `~/KnowledgeVault`）指向的私有目录。

## 包含的 Skills

| Skill | 定位 | 核心能力 |
|---|---|---|
| [`deep-learn`](./skills/deep-learn/SKILL.md) | 深度学习工作流 | 文章 / X 帖 / YouTube / B站视频无损抓取 → 三种学习模式（精学 / 速学 / 苏格拉底陪练）→ 沉淀结构化笔记、1 页自检卡与写作可用素材卡 |
| [`kb-vault`](./skills/kb-vault/SKILL.md) | 本地第二大脑（LLM Wiki）管理与写作调用 | 初始化 Obsidian 兼容知识库、跨篇检索（支持中英文）、`source_ref` 溯源与断链体检（Lint）、一键生成带出处的写作事实底座（Brief） |
| [`skill-ship`](./skills/skill-ship/SKILL.md) | 跨工作区 Skill 沉淀与发布元技能 | 在任意工作区把成熟流程抽离成标准 Skill、自动扫描个人路径与密钥泄漏（Audit）、一键全局软链并推送到本技能仓库 |

## 架构理念（Skill 与 Data 分离）

```text
公开技能仓库（本仓库，可 GitHub 开源 & 全局安装）
└── skills/
    ├── deep-learn/      # 怎么抓、怎么学、怎么沉淀卡片
    ├── kb-vault/        # 怎么建库、怎么检索、怎么体检、怎么供稿给写作工作流
    └── skill-ship/      # 在任意工作区把新流程脱敏封装并发布到本仓库

本地私有知识库（$KB_VAULT_PATH，默认 ~/KnowledgeVault，纯本地 + Obsidian 可视化）
├── AGENTS.md            # 本库专属规则与标签规范
├── index.md             # 总索引与概念地图
├── raw/                 # 原始无损素材（只读不改，唯一溯源真值）
├── wiki/
│   ├── studies/         # 深度学习笔记
│   ├── cards/           # 1 页自检卡 / 方法论速查卡
│   ├── concepts/        # 跨篇演进的常青概念页
│   ├── cases/           # 可直接用于写作的案例/数据卡（必带 source_ref）
│   └── quotes/          # 金句与反常识洞见卡（必带 source_ref）
├── voice/               # 个人写作声音规范与禁用 AI 腔词表
└── drafts/              # 长文 / 推文 / 脚本草稿
```

## 安装与全局使用

### 方式一：通过 `npx skills` 全局安装（推荐，开源后可用）

```bash
npx skills add zerone1024/windmark-skills -g
```

### 方式二：本地开发 / 软链接全局生效

```bash
git clone https://github.com/zerone1024/windmark-skills.git ~/Projects/windmark-skills
bash ~/Projects/windmark-skills/scripts/install-local.sh
```

可选：在 `~/.zshrc` 中自定义你的本地知识库目录（默认 `~/KnowledgeVault`）：

```bash
export KB_VAULT_PATH="$HOME/KnowledgeVault"
```

## 开源协议

[MIT](./LICENSE)
