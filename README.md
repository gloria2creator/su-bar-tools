# SU Bar Tools

Bar: checkup bench and the standard line. Pass the bar, or not.

- SkillBar: single-skill checkup, see skillbar/ and below.
- TeamBar: team/org checkup, see teambar/ (org-audit skill placeholder).

---

# SkillBar · 生产级 Skill 调优官

> **你的 Skill 过 Bar 了吗？**
> 发技能平台或 GitHub 前，用零依赖纯离线脚本完成 **100 分工程就绪度体检 + 4 道提审红线 + 触发词冲突检测 + 3 题冷启动手动盲测包**，把“换新窗口就翻车的草稿 Skill”调优成生产级标杆。

[![Version](https://img.shields.io/badge/release-1.0.7-blue)](skills/skillbar/manifest.json)
[![Zero Dependencies](https://img.shields.io/badge/Python-Stdlib%20Only-green)]()
[![Bilingual](https://img.shields.io/badge/Lang-ZH%20%2F%20EN-orange)]()

## 为什么做 SkillBar？

很多 Skill 在作者当前对话里看着挺顺手，但一换**零上下文新窗口**、或一发给别人安装，立刻翻车：
- 漏步、跳步、空口向用户抛十连问；
- `SKILL.md` 越堆越长变成万字墙，长对话注意力衰减、后面规则全被忽略；
- 夹带本机盘符路径、本地断链、残留废脚本，一上架 SkillHub / GitHub 就报错；
- 本地装了一堆 Skill 后，描述太像互相抢触发。

**SkillBar** 提供零依赖、纯离线的静态体检、五步调优指引与冷启动手动盲测包生成。当前发布版本为 **1.0.7**（见 `manifest.json`），方法与评测规范版本为 **v3.5**；两者采用不同版本号。静态检查和盲测包生成不等于已完成真实模型盲测。

> **边界声明**：`audit_skill.py` 给出的 100 分是 **工程就绪度（Engineering Readiness）**，不代表业务内容本身的含金量。纯静态评级封顶 **A+**；`run_blind_eval.py` 只生成供人在零上下文新窗口执行的 3 题盲测包。`--eval-receipt` 校验已填评分回执（≥12/15），不会联网或自动重跑模型。

## 核心能力

1. **三类形态自动分诊（不偏科、不冤杀）**
   - 自动识别 `knowledge`（规范/审美知识型）、`tool`（脚本/工具执行型）、`pipeline`（多步流水线型），扫描 `SKILL.md` 与 `references/` 全量语料，不再拿重型流水线尺子冤杀轻量高星规范 Skill。
2. **8 维度 100 分 + 4 道硬红线门禁**
   - **`[LINKS]`**：拦截 `SKILL.md` 里的本地断链与目录越界引用；
   - **`[HYGIENE]`**：智能识别目录渐进披露与 Python `import` 依赖，精准揪出未引用孤儿废文件；
   - **`[BUDGET]`**：中英文双语 Token 与行数预算校验，防万字墙失忆；
   - **`[SAFETY]`**：扫描硬编码个人绝对路径、明文密钥/Token、高危命令，并对所有 `.py` 做 `ast.parse` 语法校验。
3. **批量体检 + 触发词冲突检测 + CI 退出码**
   - `--scan-root` 一键扫完整个技能库输出排行榜，并自动揪出触发描述高度重叠、容易互相抢触发的 Skill 对；
   - `--fail-under 80` 低于分数线返回退出码 `2`，一行命令接入 GitHub Actions。
4. **纯离线冷启动盲测包（`run_blind_eval.py`）**
   - 零网络、零外部 CLI、零额外 API 费用：在授权根下新建时间戳子目录并独占写入「正例核心交付 / 越界拒答护栏 / 脏材料抗压」3 题冷启动手动盲测包与 15 分三维打分表，不覆盖已有文件。

## 快速上手（Python 3.9+，仅标准库）

仓库：[gloria2creator/skillbar](https://github.com/gloria2creator/skillbar)。
脚本默认仅允许访问当前工作目录内的路径，拒绝符号链接和目录越界；目标在其他目录时显式传入 `--allowed-root`。体检与终段 Gate 只读，盲测包生成会在指定输出目录下新建独立子目录，独占写入且不覆盖现有文件。

```bash
# 1. 单个 Skill 工程就绪度体检
python -X utf8 skills/skillbar/scripts/audit_skill.py --skill-dir "<目标Skill目录>" --allowed-root "<授权根目录>"

# 2. 批量扫描整个技能库 + 触发词冲突检测
python -X utf8 skills/skillbar/scripts/audit_skill.py --scan-root "<skills总目录>" --allowed-root "<授权根目录>"

# 3. 接入 CI（低于 80 分返回退出码 2）
python -X utf8 skills/skillbar/scripts/audit_skill.py --skill-dir "<目标Skill目录>" --fail-under 80 --allowed-root "<授权根目录>"

# 4. 在指定输出目录下生成 3 题冷启动手动盲测包
python -X utf8 skills/skillbar/scripts/run_blind_eval.py --skill-dir "<目标Skill目录>" --out "<输出目录>" --allowed-root "<授权根目录>"
```

一句话安装到你的 AI Agent 见 [docs/install.md](docs/install.md)。

## 仓库结构

```text
skillbar/
├── README.md                          # 使用说明（给人看）
├── docs/install.md                    # 一句话安装与安全卸载指引
└── skills/skillbar/                   # 标准 Agent Skill 目录（给 Agent 读）
    ├── SKILL.md                       # 五步质检与调优总规范
    ├── EXTEND.example.md              # 个人偏好扩展样例
    ├── references/
    │   └── gold-standard-rubric.md    # v3.5 双层验收与 100 分细则
    └── scripts/
        ├── audit_skill.py             # 100 分工程就绪度体检 + 批量冲突检测 + CI 门禁
        ├── run_blind_eval.py          # 离线生成手动盲测包
        └── check_upgrade_run.py       # 调优运行目录终段 Gate 验收
```
