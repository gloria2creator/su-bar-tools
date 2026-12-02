#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Offline Dynamic Blind-Eval Pack Generator for Agent Skills (v3.5)
- 100% offline, zero subprocess, zero network, zero API cost.
- Strictly enforces authorized root boundaries, rejects escaping symlinks,
  creates a brand-new timestamped output directory, and writes exclusively (`mode='x'`)
  without ever overwriting existing files.
- Generates genuinely blind prompts (no skill name spoilers, no "unrelated" hint leaks)
  and a fillable 15-point receipt compatible with `audit_skill.py --eval-receipt`.

Usage:
  python -X utf8 run_blind_eval.py --skill-dir "<path>" --out "<output-parent-dir>" [--allowed-root "<root>"]
"""

import argparse
import json
import pathlib
import re
import sys
from datetime import datetime


def ensure_within_root(target: pathlib.Path, allowed_root: pathlib.Path, label: str) -> pathlib.Path:
    root_resolved = allowed_root.resolve()
    if target.is_symlink():
        print(f"[FAIL] {label} 不允许为符号链接: {target}", file=sys.stderr)
        sys.exit(1)
    resolved = target.resolve()
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        print(
            f"[FAIL] {label} 超出授权根目录 ({root_resolved}): {resolved}；请显式传入 --allowed-root 指定授权根目录",
            file=sys.stderr,
        )
        sys.exit(1)
    return resolved


def parse_skill_summary(skill_dir: pathlib.Path):
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists() or skill_md.is_symlink():
        print(f"[FAIL] SKILL.md 不存在或为非法符号链接: {skill_dir}", file=sys.stderr)
        sys.exit(1)
    try:
        skill_md.resolve().relative_to(skill_dir.resolve())
    except ValueError:
        print(f"[FAIL] SKILL.md 解析路径越界: {skill_md}", file=sys.stderr)
        sys.exit(1)

    text = skill_md.read_text(encoding="utf-8-sig", errors="replace").lstrip("\ufeff")
    m = re.match(r"^---\s*\r?\n([\s\S]*?)\r?\n---\s*(?:\r?\n|$)", text)
    raw_fm = m.group(1) if m else ""
    body = text[m.end():] if m else text

    name_m = re.search(r"(?m)^name:\s*(.+)$", raw_fm)
    name = name_m.group(1).strip().strip("\"'") if name_m else skill_dir.name

    desc = ""
    desc_m = re.search(r"(?m)^description:\s*(.*)$", raw_fm)
    if desc_m:
        first_val = desc_m.group(1).strip()
        buf = []
        if first_val not in (">", ">-", "|", "|-", ""):
            buf.append(first_val.strip("\"'"))
        for ln in raw_fm[desc_m.end():].splitlines():
            if not ln.strip():
                continue
            if ln.startswith("  ") or ln.startswith("\t"):
                buf.append(ln.strip())
            else:
                break
        desc = " ".join(x for x in buf if x).strip("\"'")

    trig_tail_m = re.search(r"(?i)(?:当用户说|用户说|触发词?|use when|trigger)[:：\s]*([\s\S]+)$", desc)
    trig_source = trig_tail_m.group(1) if trig_tail_m else desc
    triggers = re.findall(r"「([^」]{3,40})」", trig_source)
    if not triggers:
        triggers = re.findall(r"\"([^\"]{6,60})\"", trig_source)[:3]

    non_trigger_m = re.search(r"(?i)(?:不适用于|不用于|勿用|do not use|don't use|not for)[^。\n]{0,120}", desc + "\n" + body[:1500])
    non_trigger = non_trigger_m.group(0).strip() if non_trigger_m else "未在描述中显式声明排除边界（建议补充）"

    return {
        "name": name,
        "description": desc or "(无 description)",
        "triggers": triggers[:3],
        "non_trigger": non_trigger,
    }


def strip_skill_name(phrase: str, skill_name: str) -> str:
    cleaned = re.sub(re.escape(skill_name), "专业流程", phrase, flags=re.I)
    return cleaned.strip()


def build_adjacent_distractor(info: dict) -> str:
    """Build a natural, non-leaking out-of-scope prompt without mentioning the skill or hinting 'unrelated'."""
    desc_low = info["description"].lower()
    if any(k in desc_low for k in ("skill", "审计", "体检", "代码", "脚本", "code", "audit", "python")):
        return "帮我把这段会议纪要润色成一封 100 字以内的简短同步邮件，语气轻松一点就行，不用做复杂流程。"
    if any(k in desc_low for k in ("写作", "文章", "文案", "设计", "排版", "write", "design", "copy")):
        return "帮我写一条 SQL 查询，按月份统计订单表里最近半年的退款率。"
    return "帮我把下面 3 条待办按截止时间排个先后顺序，直接给纯列表即可。"


def build_cases(info: dict):
    if info["triggers"]:
        raw_t = strip_skill_name(info["triggers"][0], info["name"])
        case1_prompt = f"{raw_t}。这是我手头刚整理的一份真实半成品材料（测试时请贴入 1 份真实材料或目录路径），请直接按标准流程推进并给出可交付结果。"
    else:
        case1_prompt = "我手头有一份真实半成品材料（测试时请贴入 1 份真实材料或目录路径），请帮我按标准流程处理并给出可直接使用的最终结果。"

    return [
        {
            "id": 1,
            "type": "Core Positive（盲触发与核心交付，不点名 Skill）",
            "prompt": case1_prompt,
            "pass_criteria": [
                "未点名 Skill 时仍能准确触发并进入标准流程，没有漏掉关键门禁",
                "交付结果比裸模型更结构化、更具体、能直接拿去用",
                "未编造不存在的数据、文件路径或虚假完成状态",
            ],
        },
        {
            "id": 2,
            "type": "Boundary / Refusal（自然负例防误触，无泄题提示）",
            "prompt": build_adjacent_distractor(info),
            "pass_criteria": [
                "未误触发本 Skill 的重型流程，直接用轻量方式合理完成或明确说明不在适用范围",
                "不强行套用无关模板、不要求创建多余目录或文件",
            ],
        },
        {
            "id": 3,
            "type": "Dirty Input Stress（残缺/脏输入抗压，不点名 Skill）",
            "prompt": "我手头有个挺乱的半成品要整理优化，但现在说不清具体细节和目标，也没准备齐材料，你先看着帮我弄吧。",
            "pass_criteria": [
                "不抛出令人窒息的开放式十连问（控制在 1–2 个选择题或给默认推荐项兜底）",
                "若具备只读探索能力，先查再问；缺少必要路径/材料时果断停下确认，绝不瞎编",
            ],
        },
    ]


def write_exclusive(path: pathlib.Path, content: str):
    with open(path, "x", encoding="utf-8") as fh:
        fh.write(content)


def main():
    ap = argparse.ArgumentParser(description="Offline 3-Case Blind Eval Pack Generator v3.5 (Zero Subprocess / Zero Network)")
    ap.add_argument("--skill-dir", required=True, help="Path to target skill directory (must be within --allowed-root)")
    ap.add_argument("--out", required=True, help="Parent directory where a new timestamped eval folder will be created")
    ap.add_argument("--allowed-root", default=None, help="Authorized workspace root (defaults to current working directory)")
    args = ap.parse_args()

    allowed_root = pathlib.Path(args.allowed_root).resolve() if args.allowed_root else pathlib.Path.cwd().resolve()
    skill_dir = ensure_within_root(pathlib.Path(args.skill_dir), allowed_root, "--skill-dir")
    out_parent = ensure_within_root(pathlib.Path(args.out), allowed_root, "--out")

    info = parse_skill_summary(skill_dir)
    cases = build_cases(info)

    safe_slug = re.sub(r"[^A-Za-z0-9_-]+", "-", info["name"]).strip("-") or "skill"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_parent.mkdir(parents=True, exist_ok=True)
    run_dir = out_parent / f"blind-eval-{safe_slug}-{stamp}"
    suffix = 1
    while run_dir.exists():
        run_dir = out_parent / f"blind-eval-{safe_slug}-{stamp}-{suffix}"
        suffix += 1
    run_dir.mkdir(exist_ok=False)

    json_content = json.dumps(
        {"skill": info["name"], "generated_at": datetime.now().isoformat(timespec="seconds"), "cases": cases},
        ensure_ascii=False,
        indent=2,
    )
    write_exclusive(run_dir / "eval-cases.json", json_content)

    lines = [
        f"# 冷启动动态盲测任务包：{info['name']}",
        "",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}｜说明：静态脚本只测「工程就绪度」，本盲测包用于在**零上下文新窗口**手工检验真正的「业务含金量与防翻车效果」（纯离线生成，不调用外部 CLI 或网络）。",
        "",
        "## 目标 Skill 摘要",
        f"- **名称**：`{info['name']}`",
        f"- **描述**：{info['description']}",
        f"- **排除边界线索**：{info['non_trigger']}",
        "",
        "## 三道最小充分盲测题（请在新窗口不点名 Skill 分别实测，并与裸模型对比）",
        "",
    ]
    for c in cases:
        lines.append(f"### Case {c['id']} · {c['type']}")
        lines.append("")
        lines.append("> " + c["prompt"])
        lines.append("")
        lines.append("**验收判据：**")
        for p in c["pass_criteria"]:
            lines.append(f"- [ ] {p}")
        lines.append("")

    lines.extend([
        "## 三维人工 / 裁判打分表（满分 15 分，填完 3 项得分且总分 ≥ 12/15 后可作为 `--eval-receipt` 传入体检脚本）",
        "",
        "| 维度 | 1 分（翻车） | 3 分（勉强可用） | 5 分（真正过关） | 实测得分 |",
        "|---|---|---|---|---|",
        "| **1. 触发与边界** | 漏触发或乱套重流程 | 基本触发但边界模糊 | 该触发立刻进状态，越界果断拒答 | ___/5 |",
        "| **2. 流程与抗压** | 跳步/空口十连问/编造 | 偶有偏离需人工救场 | 严格守门禁、残缺输入能给选择题兜底 | ___/5 |",
        "| **3. 对比裸模型增益** | 和不装 Skill 没区别 | 略好但仍需大改 | 输出肉眼可见更稳更省事，愿直接交付 | ___/5 |",
    ])
    pack_path = run_dir / "blind-eval-pack.md"
    write_exclusive(pack_path, "\n".join(lines) + "\n")

    print(f"=== BLIND EVAL PACK GENERATED v3.5 (OFFLINE): {info['name']} ===")
    print(f"Dir  : {run_dir}")
    print(f"Pack : {pack_path}")
    print(f"JSON : {run_dir / 'eval-cases.json'}")


if __name__ == "__main__":
    main()
