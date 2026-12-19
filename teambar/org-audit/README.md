# org-audit（TeamBar 内核）

AI 组织健康检查 Skill：查同岗重复残壳、岗位说明书过重、做审分离缺失、记忆回写没落地、模型与额度路由。

SkillBar 查单个技能，TeamBar 查整个团队，org-audit 是 TeamBar 的检查内核。

## 安装

把本目录放进你的 skills 目录即可，纯 Python 3.9+ 标准库，零依赖、零联网。Windows、macOS、Linux 通用。

## 用法

```bash
# Windows
py -X utf8 scripts/org_audit.py --bots-dir "<Orca bots 花名册目录>" --out report.md
# macOS / Linux
python3 scripts/org_audit.py --bots-dir "<Orca bots 花名册目录>" --out report.md
```

只读扫描，不改任何员工文件；报告已存在时自动加时间戳后缀，不覆盖。锁路径范围加 `--allowed-root "<授权根目录>"`。

## 输出

Markdown 健康报告：健康分（满分 100）、执行器与模型分布、问题清单按严重度点名到岗、逐岗明细。扫不到的数据标未核，不编数字。

检查口径、扣分表、避坑案例见 [SKILL.md](SKILL.md)。
