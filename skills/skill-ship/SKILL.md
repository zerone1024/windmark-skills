---
name: skill-ship
description: >-
  Meta-skill for packaging, sanitizing, globally linking, and publishing reusable
  Agent Skills from any workspace into the user's open-source skills repository
  (auto-detected via symlink or $SKILLS_REPO_PATH). Use whenever the user says
  "沉淀这个 skill", "封装成全局 skill", "发布到 windmark-skills", or wants to
  migrate a workspace-local skill into the shared public skills repo.
---

# Skill Ship · 跨工作区 Skill 沉淀、脱敏与发布元技能

当你在任意工作区跑通了一套值得复用的流程，用本技能将其标准化抽离、安全脱敏、全局生效并推送到公开技能仓库（默认自动定位本 Skill 所在的技能仓库根目录，也可通过 `$SKILLS_REPO_PATH` 指定）。

---

## 执行流程（5 步闭环）

### 第一步：隐私与边界分流（先判断是否该进公开仓）

落盘前先确认目标 Skill 是否满足 **3 条开源准入条件**：
1. **通用流程**：解决跨项目重复问题，而非绑定单一业务账号或私密客户。
2. **零私人数据**：不包含个人笔记、私有语料、对标作者专属样本（如 `<author>-writer`）、关注名单或 API 密钥。
3. **路径解耦**：凡是涉及本地数据目录的读写，统一改为环境变量（如 `$KB_VAULT_PATH`）、CLI 参数或当前工作目录，**绝不写死 `/Users/<username>/...`**。

> 若不满足以上条件，明确告知用户应保留在当前工作区的 `.agents/skills/` 中，不要强行推入公开仓。

---

### 第二步：按开放规范落盘到 `<SKILLS_REPO>/skills/<skill-name>/`

确保目录符合 Agent Skills 开放标准（兼容 `npx skills add` 与 `skills.sh`）：

```text
<SKILLS_REPO>/skills/<skill-name>/
├── SKILL.md          # 必填：YAML frontmatter (name, description) + 精炼执行步骤（建议 <= 200 行）
├── scripts/          # 可选：确定性脚本（Python 优先零外部依赖，加 +x 权限）
├── references/       # 可选：详细规范/提示词模板（渐进式披露，按需加载）
└── assets/           # 可选：静态模板文件
```

- `SKILL.md` 的 `name` 字段必须与目录名 `<skill-name>` 完全一致（小写字母 + 连字符）。
- 详细长提示词或大段模板拆进 `references/`，避免主 `SKILL.md` 过长消耗上下文。

---

### 第三步：运行确定性脱敏与规范体检（硬门禁）

必须运行本 Skill 自带的校验脚本：

```bash
python3 <SKILL_DIR>/scripts/ship_skill.py audit --skill <skill-name>
```

脚本会自动检查：
1. `SKILL.md` frontmatter 合法性、`name` 与目录名一致性；
2. 是否残留本机绝对用户路径（`/Users/...`、`/home/...`、`C:\Users\...`）；
3. 是否泄漏常见密钥 / Token / Cookie / 私钥头；
4. `scripts/` 下 `.py` / `.sh` 脚本的语法正确性与可执行权限；
5. 仓库根目录 `README.md` 是否已登记该 Skill。

**硬门禁**：若 `audit` 返回 `ok: false`（存在任何路径残留、敏感模式或语法错误），必须先修复并重跑至 `ok: true`，严禁带着报错提交推送。

---

### 第四步：更新 README 并全局软链生效

1. 在 `<SKILLS_REPO>/README.md` 的「包含的 Skills」表格中补全 `<skill-name>` 的定位与核心能力。
2. 运行全局安装链接：
   ```bash
   python3 <SKILL_DIR>/scripts/ship_skill.py link
   ```
   （自动执行 `<SKILLS_REPO>/scripts/install-local.sh`，同步软链到 `~/.agents/skills/`、`~/.gemini/config/skills/`、`~/.claude/skills/`。）
3. 若本次是从某个工作区的 `.agents/skills/<skill-name>` 迁移出来的：提醒用户（或经确认后）清理原工作区的旧副本，避免本地旧版覆盖全局新版。

---

### 第五步：审查 Diff、提交并推送到 GitHub

1. 运行状态检查：
   ```bash
   python3 <SKILL_DIR>/scripts/ship_skill.py status
   ```
2. 核对 `git status` 与 `git diff --stat`，确认本次改动仅限公开技能仓库且无意外文件混入。
3. 提交并推送（若用户要求只本地沉淀不推送，则仅 commit 不 push）：
   ```bash
   cd <SKILLS_REPO>
   git add -A
   git commit -m "feat: add <skill-name> skill"
   git push
   ```
4. 完成后向用户汇报：新 Skill 路径、全局软链状态、脱敏体检结果与最新 commit / 推送结果。
