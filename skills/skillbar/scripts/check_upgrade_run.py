#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Final Gate Validator for a skillbar upgrade run directory (v3.5).
- Enforces authorized root (--allowed-root, defaults to cwd) on --run-dir.
- Rejects symlinks on the run directory and every required Gate file.
- Verifies each read file resolves strictly inside the validated run directory.

Checks that the run directory contains all required numbered artifacts and that
the post-upgrade audit meets the target score with ALL 4 hard gates green:
  - 01-基线体检.txt (valid baseline Score in 0..100, standalone line or strict JSON)
  - 02-重构方案.md  (non-empty refactoring plan)
  - 03-复测对比.txt (valid post-upgrade Score in 0..100 >= --min-score, no regression,
    and standalone gate result lines or strict JSON gates object—rejecting duplicate JSON keys,
    missing/invalid penalty or issues fields, and missing/duplicate/contradictory gate lines)

Usage:
  python -X utf8 scripts/check_upgrade_run.py --run-dir "<skill-upgrade-dir>" [--min-score 90] [--allowed-root "<root>"]
"""

import argparse
import json
import pathlib
import re
import sys
from typing import Dict, List, Optional, Tuple

REQUIRED_FILES = [
    "01-基线体检.txt",
    "02-重构方案.md",
    "03-复测对比.txt",
]

GATE_NAMES = ("LINKS", "HYGIENE", "BUDGET", "SAFETY")
SCORE_LINE_RE = re.compile(r"(?m)^\s*Score\s*:\s*(-?\d+)\s*/\s*100\b")
GATE_PASS_LINE_RE = re.compile(r"(?m)^\s*\[(LINKS|HYGIENE|BUDGET|SAFETY)\s+PASS\](?:\s|$)")
GATE_FAIL_LINE_RE = re.compile(r"(?m)^\s*\[(LINKS|HYGIENE|BUDGET|SAFETY)\s+-\d+\]")


def is_safe_child(path: pathlib.Path, root: pathlib.Path) -> bool:
    """Reject symlinks and any path resolving outside the authorized root."""
    if path.is_symlink():
        return False
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def reject_duplicate_keys_hook(pairs: List[Tuple[str, object]]) -> dict:
    obj: dict = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"JSON 存在重复键: {k}")
        obj[k] = v
    return obj


def try_parse_strict_json(text: str, label: str, errors: List[str]) -> Tuple[bool, Optional[dict]]:
    """Return (is_json_input, parsed_dict_or_none). Rejects duplicate JSON keys and malformed JSON."""
    stripped = text.strip()
    if not stripped.startswith("{"):
        return False, None
    try:
        obj = json.loads(stripped, object_pairs_hook=reject_duplicate_keys_hook)
    except (json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{label} JSON 解析失败或存在重复键: {exc}")
        return True, None
    if not isinstance(obj, dict):
        errors.append(f"{label} JSON 根节点必须为对象")
        return True, None
    return True, obj


def parse_last_score(text: str, label: str, errors: List[str]) -> Tuple[Optional[int], bool, Optional[dict]]:
    is_json, obj = try_parse_strict_json(text, label, errors)
    if is_json:
        if obj is None:
            return None, True, None
        raw = obj.get("score")
        if isinstance(raw, bool) or not isinstance(raw, int):
            errors.append(f"{label} JSON 缺少整数 score 字段")
            return None, True, obj
        if not (0 <= raw <= 100):
            errors.append(f"{label} JSON score={raw} 超出合法范围 0–100")
            return None, True, obj
        return raw, True, obj

    matches = list(SCORE_LINE_RE.finditer(text))
    if not matches:
        errors.append(f"{label} 未解析到独立行 `Score : N / 100`")
        return None, False, None
    val = int(matches[-1].group(1))
    if not (0 <= val <= 100):
        errors.append(f"{label} 分数 {val} 超出合法范围 0–100")
        return None, False, None
    return val, False, None


def validate_retest_gates(text: str, is_json: bool, obj: Optional[dict], errors: List[str]) -> None:
    if is_json:
        if obj is None:
            return
        gates = obj.get("gates")
        if not isinstance(gates, dict):
            errors.append("03-复测对比.txt JSON 缺少 gates 对象")
            return
        for g in GATE_NAMES:
            g_obj = gates.get(g.lower())
            if not isinstance(g_obj, dict):
                errors.append(f"03-复测对比.txt JSON 缺少门禁对象 gates.{g.lower()}")
                continue
            if "penalty" not in g_obj:
                errors.append(f"03-复测对比.txt JSON gates.{g.lower()} 缺少 penalty 字段")
                continue
            if "issues" not in g_obj:
                errors.append(f"03-复测对比.txt JSON gates.{g.lower()} 缺少 issues 字段")
                continue
            penalty = g_obj["penalty"]
            issues = g_obj["issues"]
            if isinstance(penalty, bool) or not isinstance(penalty, int) or penalty < 0:
                errors.append(f"03-复测对比.txt JSON gates.{g.lower()}.penalty 必须为非负整数")
                continue
            if not isinstance(issues, list):
                errors.append(f"03-复测对比.txt JSON gates.{g.lower()}.issues 必须为列表")
                continue
            if penalty != 0 or len(issues) > 0:
                errors.append(f"03-复测对比.txt JSON 门禁 {g} 未通过 (penalty={penalty}, issues={len(issues)})")
        return

    score_matches = list(SCORE_LINE_RE.finditer(text))
    if not score_matches:
        return
    tail_txt = text[score_matches[-1].start():]

    pass_counts: Dict[str, int] = {g: 0 for g in GATE_NAMES}
    fail_counts: Dict[str, int] = {g: 0 for g in GATE_NAMES}
    for m in GATE_PASS_LINE_RE.finditer(tail_txt):
        pass_counts[m.group(1)] += 1
    for m in GATE_FAIL_LINE_RE.finditer(tail_txt):
        fail_counts[m.group(1)] += 1

    for g in GATE_NAMES:
        p_cnt = pass_counts[g]
        f_cnt = fail_counts[g]
        if f_cnt > 0 and p_cnt > 0:
            errors.append(f"03-复测对比.txt 末次报告门禁 {g} 存在矛盾结果（同时出现 PASS 与扣分行）")
        elif f_cnt > 0:
            errors.append(f"03-复测对比.txt 末次报告门禁 {g} 未通过（出现扣分行）")
        elif p_cnt == 0:
            errors.append(f"03-复测对比.txt 末次报告缺少独立门禁通过行 `[{g} PASS]`")
        elif p_cnt > 1:
            errors.append(f"03-复测对比.txt 末次报告门禁 {g} 出现重复结果行（{p_cnt} 次），拒绝模糊记录")


def main():
    ap = argparse.ArgumentParser(description="Validate skill-upgrade run directory Gate artifacts (v3.5)")
    ap.add_argument("--run-dir", required=True, help="Path to skill-upgrade-<name>-<YYYY-MM-DD> directory")
    ap.add_argument("--min-score", type=int, default=90, help="Minimum passing post-upgrade score (default: 90)")
    ap.add_argument("--allowed-root", default=None, help="Authorized workspace root (defaults to current working directory)")
    args = ap.parse_args()

    if not (0 <= args.min_score <= 100):
        print(f"[FAIL] --min-score 必须在 0–100 之间: {args.min_score}", file=sys.stderr)
        sys.exit(1)

    allowed_root = pathlib.Path(args.allowed_root).resolve() if args.allowed_root else pathlib.Path.cwd().resolve()
    raw_run_dir = pathlib.Path(args.run_dir)

    if not is_safe_child(raw_run_dir, allowed_root):
        print(
            f"[FAIL] --run-dir 超出授权根目录 ({allowed_root}) 或为符号链接: {raw_run_dir}；请显式传入 --allowed-root 指定授权根目录",
            file=sys.stderr,
        )
        sys.exit(1)

    run_dir = raw_run_dir.resolve()
    if not run_dir.exists() or not run_dir.is_dir():
        print(f"[FAIL] Run directory not found: {run_dir}", file=sys.stderr)
        sys.exit(1)

    errors: List[str] = []
    contents: Dict[str, str] = {}
    for fname in REQUIRED_FILES:
        fpath = run_dir / fname
        if not fpath.exists():
            errors.append(f"缺少必备 Gate 文件: {fname}")
        elif not is_safe_child(fpath, run_dir):
            errors.append(f"拒绝读取越界或符号链接文件: {fname}")
        else:
            txt = fpath.resolve().read_text(encoding="utf-8-sig", errors="replace").strip()
            if not txt:
                errors.append(f"Gate 文件为空: {fname}")
            contents[fname] = txt

    before_score = None
    if "01-基线体检.txt" in contents:
        before_score, _, _ = parse_last_score(contents["01-基线体检.txt"], "01-基线体检.txt", errors)

    after_score = None
    after_is_json = False
    after_obj = None
    if "03-复测对比.txt" in contents:
        after_score, after_is_json, after_obj = parse_last_score(contents["03-复测对比.txt"], "03-复测对比.txt", errors)

    if before_score is not None and after_score is not None:
        if after_score < before_score:
            errors.append(f"复测分数倒退: {before_score} -> {after_score}")
        if after_score < args.min_score:
            errors.append(f"复测分数 {after_score} 低于目标线 {args.min_score}")

    if "03-复测对比.txt" in contents:
        validate_retest_gates(contents["03-复测对比.txt"], after_is_json, after_obj, errors)

    print(f"=== UPGRADE RUN GATE CHECK v3.5: {run_dir.name} ===")
    if before_score is not None and after_score is not None:
        delta = after_score - before_score
        sign = "+" if delta >= 0 else ""
        print(f"Score Delta : {before_score} -> {after_score} ({sign}{delta}) | Target >= {args.min_score}")

    if errors:
        print("Status      : FAIL")
        for e in errors:
            print(f"  [ERROR] {e}")
        sys.exit(1)

    print("Status      : PASS (3/3 Gate 文件齐全，授权根与符号链接校验通过，分数合法达标且末次 4 道独立门禁全绿无矛盾)")


if __name__ == "__main__":
    main()
