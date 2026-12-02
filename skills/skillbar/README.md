# SkillBar · 生产级 Skill 调优官（v3.5）

在把 Agent Skill 发到技能平台或 GitHub 之前，先用 SkillBar 过一遍工程就绪度体检与冷启动盲测，把「换新窗口就翻车」「漏红线被驳回」的草稿调优到生产级。

## 运行前置条件与权限边界
- **运行环境**：Python 3.9+（仅使用标准库，零第三方依赖、零联网、零外部模型调用）。
- **命令行接入与授权根（S2 安全边界）**：三个脚本均默认以当前工作目录作为 `--allowed-root`，拒绝符号链接及越界路径。当目标 Skill 目录位于当前工作目录之外时，请显式传入 `--allowed-root "<授权根目录>"`。
- **目录写入权限**：`audit_skill.py` 与 `check_upgrade_run.py` 为纯读取校验；`run_blind_eval.py` 会在用户指定的 `--out` 目录下新建带时间戳的子目录，并以独占模式（`mode="x"`）写入 `blind-eval-pack.md` 与 `eval-cases.json`，绝不覆盖既有文件。首次写入前请先向用户确认路径。
- **无 Python / 弱 Runtime 替代路径**：若当前对话端无法执行本地脚本，请直接对照 `references/gold-standard-rubric.md` 逐项人工核验并按 `01`–`03` 序号手工落盘，切勿跳过验收。

## 快速上手命令

```bash
# 1. 单体 100 分工程就绪度体检
python -X utf8 scripts/audit_skill.py --skill-dir "<目标目录>" --allowed-root "<授权根目录>"

# 2. 批量扫描整个 skills 目录并检测触发词冲突
python -X utf8 scripts/audit_skill.py --scan-root "<技能库目录>" --allowed-root "<授权根目录>"

# 3. 离线生成 3 题冷启动盲测包（不点名 Skill、无泄题提示）
python -X utf8 scripts/run_blind_eval.py --skill-dir "<目标目录>" --out "<运行目录>" --allowed-root "<授权根目录>"

# 4. 填完盲测包 3 项得分（总分 >= 12/15）后，带回执复测
python -X utf8 scripts/audit_skill.py --skill-dir "<目标目录>" --eval-receipt "<已填回执路径>" --allowed-root "<授权根目录>"

# 5. 终段 Gate 验收（校验 01-03 产物、末次分数达标且 4 道红线全绿）
python -X utf8 scripts/check_upgrade_run.py --run-dir "<运行目录>" --min-score 90 --allowed-root "<授权根目录>"
```

## 边界说明
- 自动化体检分仅衡量「工程封装、结构清晰度与提审合规」，不代表业务内容本身的含金量。
- `--eval-receipt` 离线校验回执包含目标 Skill 名、3 项有效得分（合计 ≥12/15）且无空白占位符，但脚本不联网、不自动重跑模型，报告中会明确标注「附已填回执·未自动重跑模型」。
