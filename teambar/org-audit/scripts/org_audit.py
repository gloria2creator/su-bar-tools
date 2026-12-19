#!/usr/bin/env python3
"""org-audit: scan an Orca bots directory, report AI org health. Read-only.

Skips backup/archive dirs (name starts with "_") and group dirs
(no bot.json and no SOUL.md); both are counted as excluded, not as
empty posts. If bot.json carries no model field at all, model is
reported as unverified instead of deducting per bot.
"""
import argparse, json, os, re, sys
from collections import Counter
from datetime import datetime
from pathlib import Path

REDLINE_WORDS = ["发布", "付款", "删除", "拍板", "确认"]
AUDIT_WORDS = ["验收", "审计", "质检", "审核", "复核"]


def load_bots(bots_dir):
    bots, excluded = [], {"backup": 0, "group": 0}
    for name in sorted(os.listdir(bots_dir)):
        d = os.path.join(bots_dir, name)
        if not os.path.isdir(d):
            continue
        if name.startswith("_"):
            excluded["backup"] += 1
            continue
        files = os.listdir(d)
        if "bot.json" not in files and "SOUL.md" not in files:
            excluded["group"] += 1
            continue
        bot = {"dir": name, "name": name, "model": "", "agent": "",
               "soul": "", "soul_chars": 0, "has_memory": False,
               "has_soul": False}
        bj = os.path.join(d, "bot.json")
        if os.path.isfile(bj):
            try:
                data = json.load(open(bj, encoding="utf-8"))
                bot["name"] = data.get("name") or data.get("displayName") or name
                bot["model"] = str(data.get("model") or data.get("modelId") or "")
                bot["agent"] = str(data.get("agent") or "")
            except Exception as e:
                bot["json_error"] = str(e)
        soul = os.path.join(d, "SOUL.md")
        if os.path.isfile(soul):
            bot["has_soul"] = True
            bot["soul"] = open(soul, encoding="utf-8", errors="ignore").read()
            bot["soul_chars"] = len(bot["soul"])
        for f in files:
            if "memory" in f.lower():
                bot["has_memory"] = True
        bots.append(bot)
    return bots, excluded


def keywords(text):
    return set(re.findall(r"[一-鿿]{2,4}", text))


def cleaned_souls(bots):
    """Drop boilerplate lines shared by >=3 bots (department templates
    prepended to SOUL.md) so overlap measures the post itself."""
    freq = Counter()
    per_bot = []
    for b in bots:
        lines = [ln.strip() for ln in b["soul"].splitlines() if len(ln.strip()) > 10]
        per_bot.append(lines)
        freq.update(set(lines))
    common = {ln for ln, c in freq.items() if c >= 3}
    return ["\n".join(ln for ln in lines if ln not in common) for lines in per_bot]


def audit(bots):
    issues = []  # (severity, kind, detail)
    names = Counter(b["name"] for b in bots)
    for n, c in names.items():
        if c > 1:
            dirs = ", ".join(b["dir"] for b in bots if b["name"] == n)
            issues.append((3, "同岗重复", f"岗位名「{n}」出现 {c} 次（{dirs}）"))
    cleaned = cleaned_souls(bots)
    for i in range(len(bots)):
        for j in range(i + 1, len(bots)):
            a, b = bots[i], bots[j]
            if not cleaned[i] or not cleaned[j] or a["name"] == b["name"]:
                continue
            ka, kb = keywords(cleaned[i]), keywords(cleaned[j])
            if ka and kb:
                sim = len(ka & kb) / len(ka | kb)
                if sim > 0.55:
                    issues.append((3, "职责重叠",
                                   f"「{a['name']}」与「{b['name']}」说明书关键词重叠 {sim:.0%}"))
    model_known = any(b["model"] for b in bots)
    for b in bots:
        if not b["has_soul"] or b["soul_chars"] < 50:
            issues.append((3, "残壳岗", f"「{b['name']}」({b['dir']}) 无说明书或几乎为空"))
        elif b["soul_chars"] > 3000:
            issues.append((2, "说明书过重", f"「{b['name']}」SOUL {b['soul_chars']} 字，超一页"))
        elif b["soul_chars"] < 200:
            issues.append((1, "说明书过轻", f"「{b['name']}」SOUL 仅 {b['soul_chars']} 字"))
        if b["has_soul"] and not any(w in b["soul"] for w in REDLINE_WORDS):
            issues.append((1, "缺红线", f"「{b['name']}」说明书未提发布/付款/删除拍板"))
        if not b["has_memory"]:
            issues.append((1, "缺记忆文件", f"「{b['name']}」({b['dir']}) 无 memory 文件"))
        if model_known and not b["model"]:
            issues.append((2, "模型未配置", f"「{b['name']}」({b['dir']}) bot.json 无模型字段"))
    if not any(any(w in b["name"] for w in AUDIT_WORDS) for b in bots):
        issues.append((3, "做审分离缺失", "全队无验收/审计/质检类岗位"))
    score = 100
    deduct = {"残壳岗": 3, "同岗重复": 4, "职责重叠": 4, "说明书过重": 1.5,
              "说明书过轻": 1, "缺记忆文件": 1, "缺红线": 1, "模型未配置": 2,
              "做审分离缺失": 8}
    for _, kind, _ in issues:
        score -= deduct.get(kind, 1)
    return max(0, round(score, 1)), sorted(issues, reverse=True)


def check_path(path, allowed_root, must_exist):
    """Reject symlinks and paths outside the allowed root (S2 boundary)."""
    p = Path(path)
    if p.is_symlink():
        sys.exit(f"拒绝符号链接路径：{path}")
    resolved = p.resolve()
    if allowed_root:
        root = Path(allowed_root).resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            sys.exit(f"路径越界，不在授权根 {allowed_root} 内：{path}")
    if must_exist and not resolved.is_dir():
        sys.exit(f"花名册目录不存在或不是目录：{path}")
    return resolved


def main():
    ap = argparse.ArgumentParser(description="AI 组织健康检查（只读）")
    ap.add_argument("--bots-dir", required=True, help="花名册目录（Orca bots 目录）")
    ap.add_argument("--out", default="", help="报告输出路径（Markdown），缺省只打印")
    ap.add_argument("--allowed-root", default="",
                    help="授权根目录：花名册与报告都必须在此目录内")
    args = ap.parse_args()
    check_path(args.bots_dir, args.allowed_root, must_exist=True)
    if args.out:
        check_path(Path(args.out).parent, args.allowed_root, must_exist=True)
    bots, excluded = load_bots(args.bots_dir)
    score, issues = audit(bots)
    agents = Counter(b["agent"] or "(空)" for b in bots)
    models = Counter(b["model"] for b in bots if b["model"])
    lines = ["# 组织健康报告（org-audit）", "",
             f"扫描目录：{args.bots_dir}",
             f"员工总数：{len(bots)}（另排除备份/归档目录 {excluded['backup']} 个、"
             f"群目录 {excluded['group']} 个，不计入员工）",
             f"健康分：{score} / 100", "",
             "## 执行器分布（bot.json 的 agent 字段）", ""]
    for m, c in agents.most_common():
        lines.append(f"- {m}：{c} 个")
    lines += ["", "## 模型分布", ""]
    if models:
        for m, c in models.most_common():
            lines.append(f"- {m}：{c} 个")
    else:
        lines.append("- 未核：bot.json 无模型字段，模型在 Orca 运行时配置里，"
                     "本脚本扫不到，不编数字、不逐岗扣分")
    lines += ["", f"## 问题清单（{len(issues)} 条，按严重度）", ""]
    sev = {3: "高", 2: "中", 1: "低"}
    if issues:
        for s, kind, detail in issues:
            lines.append(f"- [{sev[s]}] {kind}：{detail}")
    else:
        lines.append("- 无")
    lines += ["", "## 逐岗明细", "",
              "| 岗位 | 目录 | 执行器 | 说明书字数 | 记忆文件 |",
              "|---|---|---|---|---|"]
    for b in bots:
        lines.append(f"| {b['name']} | {b['dir']} | {b['agent'] or '未核'} | "
                     f"{b['soul_chars']} | {'有' if b['has_memory'] else '无'} |")
    report = "\n".join(lines) + "\n"
    if args.out:
        out = Path(args.out)
        if out.exists():  # never overwrite: timestamp suffix, exclusive write
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            out = out.with_name(f"{out.stem}-{stamp}{out.suffix}")
        with open(out, "x", encoding="utf-8") as fh:
            fh.write(report)
        print(f"报告已写入：{out}")
    print(report)


if __name__ == "__main__":
    main()
