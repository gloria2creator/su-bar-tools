#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Deterministic 100-point Skill Quality Auditor (v3.5)
- Bilingual (ZH / EN) universal rubric
- Auto-Archetype Triage: knowledge | tool | pipeline
- 8 Universal + Archetype-Aware Dimensions (100 pts)
- Agent Skills Spec Validation: name format/length/dir-match, description <= 1024 chars
- Anti-Shell Density Guard ([DENSITY]): prevents keyword-stuffed empty shells from scoring high
- Static Grade Cap ([GRADE-CAP]): static-only runs cap at A+; --eval-receipt parses 3 filled scores (>=12/15, no blank placeholders) and target Skill name (still marks that script does not auto-rerun models)
- Hard Penalty & Warning Gates:
  [LINKS] broken/escaping local refs
  [HYGIENE] orphan files (progressive-disclosure & Python import aware)
  [BUDGET] bilingual line, token & description (<=1024) budget
  [SAFETY] hardcoded paths/secrets/danger + Python AST checks (S2/S7/C1, [SILENT-FAIL], [BOUNDED], [SAFETY-WARN])
  [DRIFT] per-script SKILL.md CLI --flag vs scripts/*.py add_argument drift check
- Strict S2 Security: enforces --allowed-root (defaults to cwd), rejects symlinks, bounded walk (max_depth=6, skips .git/node_modules/__pycache__), transparent scan coverage reporting (MAX_SCAN_FILES=30).

Usage:
  python -X utf8 audit_skill.py --skill-dir "<path>" [--archetype auto|knowledge|tool|pipeline] [--eval-receipt "<path>"] [--fail-under 80] [--allowed-root "<root>"] [--json]
  python -X utf8 audit_skill.py --scan-root "<dir>" [--allowed-root "<root>"] [--json]
"""

import argparse
import ast
import json
import os
import pathlib
import re
import sys
from typing import Dict, List, Optional, Set, Tuple

MAX_SCAN_FILES = 30
MAX_WALK_DEPTH = 6
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache"}
VALID_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PORTABLE_FM_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
RESERVED_NAME_WORDS = ("anthropic", "claude")


def is_safe_child(path: pathlib.Path, root: pathlib.Path) -> bool:
    """Reject symlinks and any path resolving outside the authorized root."""
    if path.is_symlink():
        return False
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def safe_walk_files(
    base_dir: pathlib.Path,
    root: pathlib.Path,
    exts: Optional[Tuple[str, ...]] = None,
    max_depth: int = MAX_WALK_DEPTH,
) -> List[pathlib.Path]:
    """Bounded walk without following symlinks, skipping heavy/cache dirs and escaping entries."""
    out: List[pathlib.Path] = []
    if not base_dir.exists() or not base_dir.is_dir() or not is_safe_child(base_dir, root):
        return out
    base_depth = len(base_dir.resolve().parts)
    for dirpath, dirnames, filenames in os.walk(base_dir, followlinks=False):
        dp = pathlib.Path(dirpath)
        cur_depth = len(dp.resolve().parts) - base_depth
        if cur_depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = [
                d for d in dirnames
                if d not in SKIP_DIRS and is_safe_child(dp / d, root)
            ]
        for fn in filenames:
            fp = dp / fn
            if not is_safe_child(fp, root):
                continue
            if exts is None or fp.suffix in exts:
                out.append(fp)
    return out


def safe_read_text(path: pathlib.Path, warnings: List[str], label: str) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        warnings.append(f"读取失败 {label}: {exc}")
        return ""


def estimate_tokens(text: str) -> int:
    """Rough bilingual token estimator aligned with modern BPE tokenizers (~0.8 tokens/CJK char, ~0.25/ASCII char)."""
    cjk = len(re.findall(r"[\u4e00-\u9fff]", text))
    non_cjk = max(0, len(text) - cjk)
    return int(cjk * 0.8 + non_cjk * 0.25)


def extract_frontmatter(text: str) -> Tuple[str, str, str, str]:
    """Return (raw_fm, name, description, body). Supports UTF-8 BOM stripped text and multi-line YAML descriptions."""
    text = text.lstrip("\ufeff")
    m = re.match(r"^---\s*\r?\n([\s\S]*?)\r?\n---\s*(?:\r?\n|$)", text)
    if not m:
        return "", "", "", text
    raw_fm = m.group(1)
    body = text[m.end():]
    name_m = re.search(r"(?m)^name:\s*(.+)$", raw_fm)
    name = name_m.group(1).strip().strip("\"'") if name_m else ""
    desc = ""
    desc_m = re.search(r"(?m)^description:\s*(.*)$", raw_fm)
    if desc_m:
        first_val = desc_m.group(1).strip()
        rest_lines = raw_fm[desc_m.end():].splitlines()
        buf = []
        if first_val not in (">", ">-", "|", "|-", ""):
            buf.append(first_val.strip("\"'"))
        for ln in rest_lines:
            if not ln.strip():
                continue
            if ln.startswith("  ") or ln.startswith("\t"):
                buf.append(ln.strip())
            else:
                break
        desc = " ".join(x for x in buf if x).strip("\"'")
    return raw_fm, name, desc, body


def detect_archetype(text: str, script_files: List[pathlib.Path], data_files: List[pathlib.Path]) -> str:
    """Auto-classify skill into pipeline | tool | knowledge."""
    pipeline_signals = 0
    if re.search(r"(?i)(Phase\s*[0-9]|Step\s*[1-9]|第\s*[0-9一二三四五六]\s*[步阶段]|阶段\s*[0-9]|流水线|pipeline|workflow)", text):
        pipeline_signals += 1
    if len(re.findall(r"0[1-9]-[^\s`\"']+", text)) >= 2 or re.search(r"(?i)(断点|续跑|checkpoint|gate\d*|硬门禁|多轮|逐阶段|每步停等|状态机)", text):
        pipeline_signals += 2
    if re.search(r"\|\s*[^|\n]*(步骤|阶段|Phase|Step)[^|\n]*\|", text, re.I):
        pipeline_signals += 1

    tool_signals = 0
    if len(script_files) >= 1:
        tool_signals += 2
    if len(data_files) >= 1:
        tool_signals += 1
    if re.search(r"(?i)(python3?\s+\S+\.py|node\s+\S+\.js|bash\s+\S+\.sh|--[a-z0-9-]+|CLI)", text):
        tool_signals += 1

    if pipeline_signals >= 3:
        return "pipeline"
    if tool_signals >= 3 and pipeline_signals < 3:
        return "tool"
    if pipeline_signals >= 2 and tool_signals == 0:
        return "pipeline"
    if tool_signals >= 2:
        return "tool"
    return "knowledge"


def check_local_links(skill_root: pathlib.Path, text: str) -> List[str]:
    """Detect broken or escaping local markdown links in SKILL.md."""
    issues = []
    seen = set()
    repo_root = skill_root.parent.parent if skill_root.parent.name == "skills" else skill_root
    for m in re.finditer(r"\[[^\]]+\]\(([^)\s]+)\)", text):
        target = m.group(1).strip().strip("<>").split("#")[0].split("?")[0]
        if not target or re.match(r"^(https?://|mailto:|#)", target, re.I):
            continue
        if target in seen:
            continue
        seen.add(target)
        if target.startswith("/") or re.match(r"^[A-Za-z]:\\", target):
            continue
        resolved = (skill_root / target).resolve()
        try:
            resolved.relative_to(skill_root)
            in_bounds = True
        except ValueError:
            try:
                resolved.relative_to(repo_root)
                in_bounds = True
            except ValueError:
                in_bounds = False
        if not in_bounds:
            issues.append(f"引用越界: {target}")
        elif not resolved.exists():
            if "<" not in target and "{" not in target and "*" not in target:
                issues.append(f"本地断链: {target}")
    return issues


def check_cli_flag_drift(skill_text: str, py_sources: List[Tuple[str, str]]) -> List[str]:
    """Per-script cross-check of CLI --flags documented in SKILL.md against add_argument() in Python scripts."""
    if not py_sources:
        return []
    flags_by_script: Dict[str, Set[str]] = {}
    all_declared: Set[str] = set()
    for rel, code in py_sources:
        fname = pathlib.Path(rel).name
        s_flags: Set[str] = set()
        for fm in re.finditer(r"add_argument\s*\(([^)]+)\)", code):
            for fl in re.findall(r"['\"](--[a-zA-Z0-9][a-zA-Z0-9_-]*)['\"]", fm.group(1)):
                s_flags.add(fl)
        flags_by_script[fname] = s_flags
        all_declared |= s_flags
    if not all_declared:
        return []

    drift_msgs: List[str] = []
    seen_pairs: Set[Tuple[str, str]] = set()

    cmd_lines: List[str] = []
    for seg in re.findall(r"`([^`\n]+)`", skill_text):
        cmd_lines.append(seg)
    for block in re.findall(r"```[^\n]*\n([\s\S]*?)```", skill_text):
        for ln in block.splitlines():
            cmd_lines.append(ln.strip())

    for seg in cmd_lines:
        script_m = re.search(r"(?:scripts/)?([A-Za-z0-9_.-]+\.py)\b", seg)
        if script_m:
            target_py = script_m.group(1)
            if target_py in flags_by_script:
                for fl in re.findall(r"(--[a-zA-Z0-9][a-zA-Z0-9_-]*)", seg):
                    if fl in ("--help", "--version"):
                        continue
                    if fl not in flags_by_script[target_py] and (target_py, fl) not in seen_pairs:
                        seen_pairs.add((target_py, fl))
                        drift_msgs.append(f"文档为 {target_py} 声明了参数 {fl}，但该脚本 add_argument() 中未实现 (DRIFT)")
        elif re.fullmatch(r"--[a-zA-Z0-9][a-zA-Z0-9_-]*(?:\s+\S+)?", seg.strip()):
            for fl in re.findall(r"(--[a-zA-Z0-9][a-zA-Z0-9_-]*)", seg):
                if fl in ("--help", "--version"):
                    continue
                if fl not in all_declared and ("*", fl) not in seen_pairs:
                    seen_pairs.add(("*", fl))
                    drift_msgs.append(f"文档声明参数 {fl} 未在任何 Python 脚本 add_argument() 中找到实现 (DRIFT)")
    return drift_msgs


EVAL_RUBRIC_DIMENSIONS = (
    ("1. 触发与边界", re.compile(r"1\.\s*触发与边界")),
    ("2. 流程与抗压", re.compile(r"2\.\s*流程与抗压")),
    ("3. 对比裸模型增益", re.compile(r"3\.\s*对比裸模型增益")),
)
EVAL_SCORE_CELL_RE = re.compile(r"^\s*(?:\*\*|`)?\s*(\d+(?:\.\d+)?)\s*/\s*5\s*(?:\*\*|`)?\s*$")


def validate_eval_receipt(
    eval_receipt: Optional[pathlib.Path],
    allowed_root: Optional[pathlib.Path],
    skill_name: str,
    fm_name: str,
    read_warnings: List[str],
) -> Tuple[bool, str]:
    """Parse and validate user-submitted blind-eval receipt by exact full-cell match on the 3 rubric dimensions."""
    if eval_receipt is None or allowed_root is None:
        return False, "未附回执（纯静态封顶 A+）"
    if not is_safe_child(eval_receipt, allowed_root) or not eval_receipt.exists() or not eval_receipt.is_file():
        return False, "回执文件不存在、为符号链接或超出授权根，仍按纯静态封顶"

    rc_txt = safe_read_text(eval_receipt, read_warnings, str(eval_receipt))
    if len(rc_txt.strip()) < 40:
        return False, "回执内容过短（<40字），仍按纯静态封顶"

    has_target_ref = (skill_name in rc_txt) or (bool(fm_name) and fm_name in rc_txt)
    if not has_target_ref:
        return False, "回执未包含目标 Skill 名，仍按纯静态封顶"

    if re.search(r"(?:___\s*/\s*5|\|\s*/\s*5\s*\||待填写|TBD)", rc_txt):
        return False, "回执仍含未填写的空白评分占位符，仍按纯静态封顶"

    dim_matches: Dict[str, List[str]] = {label: [] for label, _ in EVAL_RUBRIC_DIMENSIONS}
    for line in rc_txt.splitlines():
        for label, pat in EVAL_RUBRIC_DIMENSIONS:
            if pat.search(line):
                dim_matches[label].append(line)

    parsed_scores: Dict[str, float] = {}
    for label, _ in EVAL_RUBRIC_DIMENSIONS:
        matched_lines = dim_matches[label]
        if len(matched_lines) == 0:
            return False, f"回执缺少评分维度「{label}」，仍按纯静态封顶"
        if len(matched_lines) > 1:
            return False, f"回执中评分维度「{label}」重复出现（{len(matched_lines)} 次），仍按纯静态封顶"

        row = matched_lines[0].strip()
        if "|" in row:
            cells = [c.strip() for c in row.strip("|").split("|")]
            score_cell = cells[-1] if cells else ""
        elif ":" in row or "：" in row:
            score_cell = re.split(r"[:：]", row, maxsplit=1)[-1].strip()
        else:
            score_cell = ""

        m_cell = EVAL_SCORE_CELL_RE.fullmatch(score_cell)
        if not m_cell:
            return False, f"回执维度「{label}」评分单元格「{score_cell}」不符合完整 N/5 格式（分母须为整数 5 且无多余字符），仍按纯静态封顶"
        try:
            val = float(m_cell.group(1))
        except ValueError:
            return False, f"回执维度「{label}」分值无法解析，仍按纯静态封顶"
        if not (0.0 <= val <= 5.0):
            return False, f"回执维度「{label}」分值 {val:g}/5 超出合法范围 0–5，仍按纯静态封顶"
        parsed_scores[label] = val

    total_eval = sum(parsed_scores.values())
    if total_eval < 12.0:
        return False, f"回执 3 项维度实测得分合计 {total_eval:g}/15 低于 12/15 达标线，仍按纯静态封顶"

    return True, f"已校验用户提交回执（含目标 Skill 名、3 个评分维度单元格均完整匹配且 0–5 合法、合计 {total_eval:g}/15；脚本不自动重跑模型）"


def emit_error(msg: str, emit_json: bool):
    if emit_json:
        print(json.dumps({"status": "error", "error": msg}, ensure_ascii=False))
    else:
        print(f"[FAIL] {msg}", file=sys.stderr)


def score_skill(
    skill_dir: pathlib.Path,
    archetype_override: str = "auto",
    emit_json: bool = False,
    allowed_root: Optional[pathlib.Path] = None,
    eval_receipt: Optional[pathlib.Path] = None,
):
    if skill_dir.is_symlink():
        emit_error(f"拒绝扫描符号链接目录: {skill_dir}", emit_json)
        return None
    skill_root = skill_dir.resolve()
    if allowed_root is not None:
        try:
            skill_root.relative_to(allowed_root.resolve())
        except ValueError:
            emit_error(
                f"目标目录超出授权根 ({allowed_root.resolve()}): {skill_root}；请显式传入 --allowed-root 指定授权根目录",
                emit_json,
            )
            return None

    skill_md = skill_root / "SKILL.md"
    if not skill_md.exists() or not is_safe_child(skill_md, skill_root):
        emit_error(f"SKILL.md 不存在或为越界符号链接: {skill_root}", emit_json)
        return None

    read_warnings: List[str] = []
    quality_warnings: List[str] = []
    text = safe_read_text(skill_md, read_warnings, "SKILL.md")
    raw_fm, fm_name, fm_desc, body = extract_frontmatter(text)

    ref_dirs = [
        d for d in [skill_root / "references", skill_root / "reference", skill_root / "docs", skill_root / "shared-references"]
        if d.exists() and d.is_dir() and is_safe_child(d, skill_root)
    ]
    ref_files: List[pathlib.Path] = []
    for rd in ref_dirs:
        ref_files.extend(safe_walk_files(rd, skill_root, exts=(".md",)))

    scripts_dir = skill_root / "scripts"
    script_files = safe_walk_files(scripts_dir, skill_root, exts=(".py", ".js", ".ts", ".sh", ".mjs", ".cjs"))

    data_files: List[pathlib.Path] = []
    for dname in ("data", "assets", "demos", "templates", "examples"):
        data_files.extend(safe_walk_files(skill_root / dname, skill_root))

    repo_root = skill_root.parent.parent if skill_root.parent.name == "skills" else skill_root
    has_readme = (skill_root / "README.md").exists() or (repo_root / "README.md").exists()
    has_install = (
        (skill_root / "docs" / "install.md").exists()
        or (repo_root / "docs" / "install.md").exists()
        or bool(re.search(r"(?i)(install\.md|npx\s+skills\s+add|安装|install)", text))
    )
    has_extend = any(p.exists() and is_safe_child(p, skill_root) for p in [skill_root / "EXTEND.example.md", skill_root / "EXTEND.md"]) or ("EXTEND.md" in text)

    archetype = detect_archetype(text, script_files, data_files) if archetype_override == "auto" else archetype_override
    archetype_cn = {
        "pipeline": "多步流水线型 (pipeline)",
        "tool": "脚本/工具执行型 (tool)",
        "knowledge": "规范/审美知识型 (knowledge)",
    }.get(archetype, archetype)

    results = []

    # 1. Spec & Trigger Precision (15) — aligned with agentskills.io & Anthropic/Codex/Gemini specs
    s1 = 0
    has_fm = bool(raw_fm and fm_name and fm_desc)
    name_has_xml = bool(re.search(r"<[^>]+>", fm_name))
    name_has_reserved = any(w in fm_name.lower() for w in RESERVED_NAME_WORDS)
    name_valid = bool(fm_name and len(fm_name) <= 64 and VALID_NAME_RE.match(fm_name) and not name_has_xml and not name_has_reserved)
    name_matches_dir = bool(fm_name and fm_name == skill_root.name)
    desc_has_xml = bool(re.search(r"<[^>]+>", fm_desc))
    has_triggers = bool(re.search(r"(?i)(触发|当用户说|用户说|适用于|use when|when to use|trigger|invoke when|use this skill)", fm_desc + "\n" + text[:1500])) or len(fm_desc) >= 80
    has_non_trigger = bool(re.search(r"(?i)(不适用|不用于|勿用|do not use|don't use|not for|when not to|skip when|除外|边界)", fm_desc + "\n" + text))
    if has_fm:
        if name_valid and name_matches_dir and not desc_has_xml:
            s1 += 5
        elif name_valid and not desc_has_xml:
            s1 += 3
            quality_warnings.append(f"[SPEC] frontmatter name「{fm_name}」与目录名「{skill_root.name}」不一致")
        else:
            s1 += 2
            if not name_valid:
                quality_warnings.append(f"[SPEC] frontmatter name「{fm_name}」不符合 agentskills.io 规范（须 1-64 字符小写字母/数字/单连字符、禁首尾或连续连字符、禁 XML 标签与保留词 anthropic/claude）")
            if desc_has_xml:
                quality_warnings.append("[SPEC] frontmatter description 包含 XML 标签，不符合 Agent Skills 规范")
        if re.search(r"\b(?:I can help|I will|You can use this)\b", fm_desc, re.I):
            quality_warnings.append("[SPEC] frontmatter description 建议使用第三人称描述（避免 I can help / You can use this）")
        fm_keys = re.findall(r"(?m)^([A-Za-z0-9_-]+)\s*:", raw_fm)
        non_portable_keys = [k for k in fm_keys if k not in PORTABLE_FM_KEYS]
        if non_portable_keys:
            quality_warnings.append(
                f"[PORTABILITY] frontmatter 含非 agentskills.io 通用字段（{', '.join(non_portable_keys)}），跨端上传至其他 Agent 平台时可能被拒或忽略"
            )
        compat_m = re.search(r"(?m)^compatibility:\s*(.+)$", raw_fm)
        if compat_m and len(compat_m.group(1).strip().strip("\"'")) > 500:
            quality_warnings.append("[SPEC] frontmatter compatibility 字段超出 500 字符上限")
    if re.search(r"(?:references|scripts|assets|docs)" + re.escape(chr(92)) + r"[A-Za-z0-9_.-]+", text):
        quality_warnings.append("[PORTABILITY] SKILL.md 相对路径使用了 Windows 反斜杠，请统一改为正斜杠（/）以保证跨端兼容")
    if has_triggers:
        s1 += 6
    if has_non_trigger:
        s1 += 4
    fm_flag = "合规" if (has_fm and name_valid and name_matches_dir) else ("有但name不合规" if has_fm else "缺")
    results.append(("1. 规范元数据 + 触发边界", s1, 15, f"FM={fm_flag}, 触发={'有' if has_triggers else '缺'}, 排除边界={'有' if has_non_trigger else '缺'}"))

    # 2. Structure & Progressive Disclosure (15)
    s2 = 0
    h2_count = len(re.findall(r"(?m)^##\s+", body))
    has_table_or_steps = bool(re.search(r"(?m)^\|.+\|$", body)) or len(re.findall(r"(?m)^\d+\.\s+", body)) >= 3
    body_lines = len(text.splitlines())
    has_ext_resources = len(ref_files) + len(script_files) + len(data_files) >= 1
    is_compact_self_contained = body_lines <= 220 and h2_count >= 3
    if h2_count >= 3:
        s2 += 4
    elif h2_count >= 1:
        s2 += 2
    if has_table_or_steps:
        s2 += 3
    if has_ext_resources and re.search(r"(?i)(references?/|scripts/|data/|assets/|docs/|demos/)", text):
        s2 += 8
    elif is_compact_self_contained:
        s2 += 7
    elif has_ext_resources:
        s2 += 5
    elif body_lines <= 420 and h2_count >= 4:
        s2 += 4
    results.append(("2. 结构清晰 + 渐进式披露", s2, 15, f"章节={h2_count}, 表格/步骤={'有' if has_table_or_steps else '缺'}, 外置资源={len(ref_files)}文档/{len(script_files)}脚本"))

    # Build combined corpus from SKILL.md + up to MAX_SCAN_FILES referenced docs
    scanned_refs = ref_files[:MAX_SCAN_FILES]
    ref_corpus_parts = [safe_read_text(rf, read_warnings, str(rf.relative_to(skill_root))) for rf in scanned_refs]
    full_corpus = body + "\n" + "\n".join(ref_corpus_parts)

    # 3. Domain Rules & Hard Criteria (15)
    s3 = 0
    has_decision_table = len(re.findall(r"(?m)^\|.+\|$", full_corpus)) >= 4
    hard_rules_hits = len(re.findall(r"(?i)(严禁|必须|绝不|硬口径|判定|阈值|红线|MUST|NEVER|ALWAYS|REQUIRED|STRICT|CRITICAL|DO NOT)", full_corpus))
    concrete_metrics = len(re.findall(r"\b\d+(?:\.\d+)?(?:\s*(?:px|ms|rem|em|%|分|字|行|次|轮|秒|条|级|kb|mb))\b", full_corpus, re.I))
    if has_decision_table:
        s3 += 5
    if hard_rules_hits >= 5:
        s3 += 6
    elif hard_rules_hits >= 2:
        s3 += 3
    if concrete_metrics >= 3:
        s3 += 4
    elif concrete_metrics >= 1:
        s3 += 2
    results.append(("3. 硬口径 + 量化判断标准", s3, 15, f"决策表={'有' if has_decision_table else '缺'}, 强约束={hard_rules_hits}处, 量化指标={concrete_metrics}处"))

    # 4. Anti-Patterns & Guardrails (15)
    s4 = 0
    anti_hits = len(re.findall(r"(?i)(❌|⛔|⚠️|反面案例|踩坑|避坑|禁止|切忌|anti-?pattern|pitfall|common mistake|avoid|don't|do not|never\s+[a-z]+|bad:|wrong:|instead of)", full_corpus))
    refusal_hits = len(re.findall(r"(?i)(劝退|拒绝|停止|不通过|停等确认|人工确认|stop and ask|refuse|abort|halt|fail fast|fallback|降级)", full_corpus))
    if anti_hits >= 5:
        s4 += 9
    elif anti_hits >= 2:
        s4 += 6
    elif anti_hits >= 1:
        s4 += 3
    if refusal_hits >= 2:
        s4 += 6
    elif refusal_hits >= 1:
        s4 += 3
    results.append(("4. 反面案例 + 防翻车护栏", s4, 15, f"反例/避坑={anti_hits}处, 止损/降级={refusal_hits}处"))

    # 5. Cold-Start UX & Concrete Examples (10)
    s5 = 0
    bq_count = len(re.findall(r"(?m)^>\s+.+", full_corpus))
    code_blocks = len(re.findall(r"```", full_corpus)) // 2
    has_guided_ux = bool(re.search(r"(?i)(A\.|B\.|选择题|默认|推荐|兜底|示例|example|template|output format|deliverable|输出格式|交付)", full_corpus))
    if bq_count >= 2 or code_blocks >= 2:
        s5 += 5
    elif bq_count >= 1 or code_blocks >= 1:
        s5 += 3
    if has_guided_ux:
        s5 += 5
    results.append(("5. 冷启动引导 + 具体示例", s5, 10, f"引用块={bq_count}, 代码/模板块={code_blocks}, 引导/示例={'有' if has_guided_ux else '缺'}"))

    # 6. Archetype-Specific Execution Rigor (15)
    s6 = 0
    if archetype == "pipeline":
        has_stages = bool(re.search(r"(?i)(Phase\s*[0-9]|Step\s*[1-9]|第\s*[0-9一二三四五六]\s*[步阶段]|阶段\s*[0-9])", full_corpus))
        has_state = len(re.findall(r"0[1-9]-[^\s`\"']+", full_corpus)) >= 2 or bool(re.search(r"(?i)(断点|续跑|落盘|status|checkpoint|state|进度|每步停等|分阶段确认)", full_corpus))
        has_gates = len(script_files) >= 1 or bool(re.search(r"(?i)(门禁|gate|验收|校验|审核|check_step|preflight)", full_corpus))
        if has_stages: s6 += 5
        if has_state: s6 += 5
        if has_gates: s6 += 5
        d6 = f"[pipeline] 分阶段={'有' if has_stages else '缺'}, 状态/续跑={'有' if has_state else '缺'}, 门禁/校验={'有' if has_gates else '缺'}"
    elif archetype == "tool":
        has_scripts = len(script_files) >= 1
        has_cli_usage = bool(re.search(r"(?i)(python3?\s+|node\s+|bash\s+|npx\s+|curl\s+|--[a-z0-9-]+)", full_corpus))
        has_err_fallback = bool(re.search(r"(?i)(fallback|error|fail|降级|报错|缺失|无\s*Python|无\s*Node|missing|unavailable)", full_corpus))
        if has_scripts: s6 += 6
        if has_cli_usage: s6 += 5
        if has_err_fallback: s6 += 4
        d6 = f"[tool] 可执行脚本={len(script_files)}个, CLI用法={'有' if has_cli_usage else '缺'}, 异常降级={'有' if has_err_fallback else '缺'}"
    else:
        has_code_or_contrast = (code_blocks >= 2) or bool(re.search(r"(?i)(before|after|good|bad|✅|❌|正例|反例|对比)", full_corpus))
        has_checklist = bool(re.search(r"(?i)(checklist|检查清单|自检|审查|audit|review|清单|要点|原则|principle)", full_corpus))
        has_depth = len(ref_files) >= 1 or len(body) >= 2500
        if has_code_or_contrast: s6 += 6
        if has_checklist: s6 += 5
        if has_depth: s6 += 4
        d6 = f"[knowledge] 正反示例={'有' if has_code_or_contrast else '缺'}, 清单/原则={'有' if has_checklist else '缺'}, 专业深度={'足' if has_depth else '薄'}"
    results.append(("6. 形态专属执行硬实力", s6, 15, d6))

    # 7. Verification & Polish Loop (8)
    s7 = 0
    has_verify = bool(re.search(r"(?i)(自检|复测|验收|打磨环|视觉核验|verify|validation|checklist|self-?check|review before|eval|test)", full_corpus))
    has_next_or_eval = (
        bool(re.search(r"(?i)(下一步|盲测|follow-?up|next step|iterate|反馈)", full_corpus))
        or (skill_root / "evals").exists()
        or (repo_root / "tests").exists()
    )
    if has_verify: s7 += 5
    if has_next_or_eval: s7 += 3
    results.append(("7. 验收闭环 + 自我打磨环", s7, 8, f"验收/自检={'有' if has_verify else '缺'}, 下一步/测试={'有' if has_next_or_eval else '缺'}"))

    # 8. Portability, Docs & Extensibility (7)
    s8 = 0
    if has_readme or has_install: s8 += 4
    has_portability = has_extend or bool(re.search(r"(?i)(cross-?agent|claude|codex|cursor|workbuddy|降级|fallback|可移植|兼容)", text))
    if has_portability: s8 += 3
    results.append(("8. 文档上手 + 跨端可移植", s8, 7, f"README/安装={'有' if (has_readme or has_install) else '缺'}, 扩展/跨端={'有' if has_portability else '缺'}"))

    raw_total = sum(x[1] for x in results)
    total = raw_total

    # === Hard Penalty & Warning Gates ===
    # Gate A: [LINKS]
    link_issues = check_local_links(skill_root, text)
    link_penalty = min(9, len(link_issues) * 3)
    if link_penalty:
        total = max(0, total - link_penalty)

    # Gate B: [HYGIENE]
    unreferenced = []
    if scripts_dir.exists() and len(script_files) <= 10:
        cited_any_script = any(sf.name in text for sf in script_files)
        cited_dir_wildcard = bool(re.search(r"scripts/(?:\*|\s|`|\))", text))
        all_scripts_code = "\n".join(safe_read_text(sf, read_warnings, sf.name) for sf in script_files)
        if cited_any_script and not cited_dir_wildcard:
            for sf in script_files:
                if sf.name in text or sf.name.startswith("__"):
                    continue
                mod_name = sf.stem
                imported_by_sibling = bool(re.search(rf"(?m)^\s*(?:from\s+\.?{re.escape(mod_name)}\b|import\s+{re.escape(mod_name)}\b)", all_scripts_code))
                if not imported_by_sibling:
                    unreferenced.append(f"scripts/{sf.name}")
    refs_dir = skill_root / "references"
    if refs_dir.exists() and is_safe_child(refs_dir, skill_root):
        direct_refs = [p for p in refs_dir.glob("*.md") if p.is_file() and is_safe_child(p, skill_root)]
        if len(direct_refs) <= 10:
            cited_any_ref = any(rf.name in text for rf in direct_refs)
            cited_ref_dir = bool(re.search(r"references/(?:\*|\s|`|\))", text))
            if cited_any_ref and not cited_ref_dir:
                for rf in direct_refs:
                    if rf.name not in text:
                        unreferenced.append(f"references/{rf.name}")
    hygiene_penalty = min(10, len(unreferenced) * 2)
    if hygiene_penalty:
        total = max(0, total - hygiene_penalty)

    # Gate C: [BUDGET] (aligned with official 1024-char description spec)
    est_tokens = estimate_tokens(text)
    desc_chars = len(fm_desc.strip())
    budget_issues = []
    budget_penalty = 0
    if body_lines > 600 or est_tokens > 8000:
        budget_penalty += 6
        budget_issues.append(f"SKILL.md 严重超预算 ({body_lines}行 / ~{est_tokens} tokens)，建议将细则拆入 references/")
    elif body_lines > 380 or est_tokens > 4800:
        budget_penalty += 3
        budget_issues.append(f"SKILL.md 略长 ({body_lines}行 / ~{est_tokens} tokens)，可按需外置长细则")
    if desc_chars > 1024:
        budget_penalty += 2
        budget_issues.append(f"frontmatter description 超出官方上限 ({desc_chars}字 > 1024字)")
    if budget_penalty:
        total = max(0, total - budget_penalty)

    # Gate D: [SAFETY] + [SILENT-FAIL] + [BOUNDED] + [DRIFT]
    safety_issues: List[str] = []
    abs_path_re = re.compile(r"(?:[A-Za-z]:\\(?:Users|Program Files|Work|Projects|Documents|Desktop)|/(?:Users|home)/[A-Za-z0-9_.-]+/)")
    secret_re = re.compile(r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,})")
    danger_re = re.compile(r"(?:rm\s+-rf\s+(?:/|~|\$HOME)\b|del\s+/f\s+/s\s+/q|curl\s+[^|\n]+\|\s*(?:ba)?sh\b)", re.I)

    scan_targets = [("SKILL.md", text)]
    for rf, rf_txt in zip(scanned_refs, ref_corpus_parts):
        scan_targets.append((str(rf.relative_to(skill_root)), rf_txt))

    scanned_scripts = script_files[:MAX_SCAN_FILES]
    py_sources: List[Tuple[str, str]] = []
    non_py_scripts = 0
    for sf in scanned_scripts:
        sf_text = safe_read_text(sf, read_warnings, str(sf.relative_to(skill_root)))
        rel = str(sf.relative_to(skill_root))
        scan_targets.append((rel, sf_text))
        if sf.suffix != ".py":
            non_py_scripts += 1
            continue
        py_sources.append((rel, sf_text))
        try:
            tree = ast.parse(sf_text, filename=str(sf))
            # S2-a: CLI path & fs touch must guard symlinks & root bounds
            takes_cli_path = bool(re.search(r"\b(argparse|sys\.argv)\b", sf_text))
            touches_fs = bool(re.search(r"\b(rglob|os\.walk|read_text|write_text|open)\s*\(", sf_text))
            has_symlink_guard = bool(re.search(r"(is_symlink|followlinks\s*=\s*False)", sf_text))
            has_root_guard = bool(re.search(r"\b(?:is_)?relative_to\s*\(", sf_text))
            if takes_cli_path and touches_fs and not (has_symlink_guard and has_root_guard):
                safety_issues.append(f"{rel} 接受路径参数并读写文件，但缺少符号链接或授权根(relative_to)校验 (S2风险)")
            # S2-b: overwrite write guard
            writes_files = bool(re.search(r"(\.write_text\s*\(|\bopen\s*\([^)]*['\"][wa]['\"])", sf_text))
            has_exclusive_write = bool(re.search(r"(exist_ok\s*=\s*False|\bopen\s*\([^)]*['\"]x['\"])", sf_text))
            if takes_cli_path and writes_files and not has_exclusive_write:
                safety_issues.append(f"{rel} 写入文件可能覆盖既有同名文件，建议新建时间戳目录并改用独占写入 mode='x' (S2风险)")
            # S7/K6: os.system / shell=True is hard penalty; safe subprocess is advisory warning
            uses_shell_exec = False
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute) and node.func.attr == 'system' and isinstance(node.func.value, ast.Name) and node.func.value.id == 'os':
                        uses_shell_exec = True
                        break
                    for kw in node.keywords:
                        if kw.arg == 'shell' and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                            uses_shell_exec = True
                            break
                    if uses_shell_exec:
                        break
            uses_subproc = any(
                isinstance(node, ast.Import) and any(a.name == "subprocess" for a in node.names)
                or isinstance(node, ast.ImportFrom) and node.module == "subprocess"
                for node in ast.walk(tree)
            )
            if uses_shell_exec:
                safety_issues.append(f"{rel} 使用 os.system 或 shell=True 执行外部命令，存在命令注入风险 (S7/K6风险)")
            elif uses_subproc:
                quality_warnings.append(f"[SAFETY-WARN] {rel} 调用了 subprocess，发布前请确认已隔离权限/网络并在文档说明前置依赖与执行前确认")
            # [SILENT-FAIL]: bare except: pass / except Exception: pass without logging or warning
            silent_handlers = 0
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                        silent_handlers += 1
            if silent_handlers > 0:
                quality_warnings.append(f"[SILENT-FAIL] {rel} 含 {silent_handlers} 处裸 except: pass 静默吞错，建议输出明确警告或暴露降级状态")
            # [BOUNDED]: unbounded walk or network call without timeout
            if re.search(r"\b(os\.walk|rglob)\s*\(", sf_text) and not re.search(r"(\.git|node_modules|__pycache__|SKIP_DIRS|max_depth)", sf_text):
                quality_warnings.append(f"[BOUNDED] {rel} 递归遍历目录缺少排除目录(.git/node_modules)或深度上限，大目录易卡死")
            if re.search(r"\b(urlopen|requests\.(?:get|post|put|delete))\s*\(", sf_text) and "timeout" not in sf_text:
                quality_warnings.append(f"[BOUNDED] {rel} 发起网络请求未设置 timeout 参数，存在无限等待风险")
        except SyntaxError as exc:
            safety_issues.append(f"{rel} Python 语法错误 (line {exc.lineno}: {exc.msg})")

    # [DRIFT]: per-script SKILL.md CLI --flag vs Python add_argument()
    for dw in check_cli_flag_drift(text, py_sources):
        quality_warnings.append(f"[DRIFT] {dw}")

    # S7: manifest read-only vs SKILL.md writes
    manifest_fp = skill_root / "manifest.json"
    manifest_text = ""
    if manifest_fp.exists() and is_safe_child(manifest_fp, skill_root):
        manifest_text = safe_read_text(manifest_fp, read_warnings, "manifest.json")
    if manifest_text and re.search(r"(只读|read-?only)", manifest_text, re.I):
        if re.search(r"(落盘|写入|新建目录|生成.*文件|write_exclusive|write_text|mode=['\"][wx]['\"])", text):
            safety_issues.append("manifest.json 宣称「只读」，但 SKILL.md 存在目录创建或文件写入动作，请统一读写声明 (S7风险)")

    # C1: fixed-time or absolute claims
    claim_re = re.compile(r"(?:\b\d+\s*秒(?:内|钟)?(?:完成|跑完|出结果|体检|排雷|搞定)|几分钟(?:完成|搞定)|效率提升\s*\d+\s*倍|100%\s*(?:准确|通过|成功|有效))")
    claim_targets = [("SKILL.md", text)]
    if manifest_text:
        claim_targets.append(("manifest.json", manifest_text))
    for label, content in claim_targets:
        m_claim = claim_re.search(content)
        if m_claim:
            safety_issues.append(f"{label} 含未标注实测条件的固定耗时/绝对化承诺「{m_claim.group(0)}」(C1风险)")

    for label, content in scan_targets:
        if abs_path_re.search(content):
            safety_issues.append(f"{label} 含疑似个人绝对路径")
        if secret_re.search(content):
            safety_issues.append(f"{label} 含疑似明文密钥/Token")
        if label.startswith("scripts") and danger_re.search(content):
            safety_issues.append(f"{label} 含高危破坏性或远程执行命令")

    safety_penalty = min(10, len(safety_issues) * 3)
    if safety_penalty:
        total = max(0, total - safety_penalty)

    # [DENSITY]: Anti-keyword-stuffing shell guard
    non_empty_body_lines = sum(1 for ln in body.splitlines() if ln.strip())
    body_effective_chars = len(body.strip())
    if (non_empty_body_lines < 25 or body_effective_chars < 500) and not (ref_files or script_files):
        if total > 64:
            total = 64
        quality_warnings.append(
            f"[DENSITY] 正文过短（仅 {non_empty_body_lines} 非空行 / {body_effective_chars} 字且无外置文档或脚本），疑似空壳或关键词堆砌，静态分封顶 64 分"
        )

    # [GRADE-CAP]: strict offline receipt parsing (does NOT auto-rerun models)
    receipt_attached, receipt_note = validate_eval_receipt(
        eval_receipt, allowed_root, skill_root.name, fm_name, read_warnings
    )

    if total >= 95:
        grade = "S+ (附已填回执·未自动重跑模型)" if receipt_attached else "A+ (静态满分·未附回执封顶)"
    elif total >= 90:
        grade = "S (附已填回执·未自动重跑模型)" if receipt_attached else "A+ (静态标杆·未附回执封顶)"
    elif total >= 80:
        grade = "A (生产级达标)"
    elif total >= 65:
        grade = "B (可用待打磨)"
    else:
        grade = "C (草稿态)"

    unscanned_refs = max(0, len(ref_files) - len(scanned_refs))
    unscanned_scripts = max(0, len(script_files) - len(scanned_scripts))
    coverage_note = (
        f"参考文档已扫 {len(scanned_refs)}/{len(ref_files)}（上限 {MAX_SCAN_FILES}），"
        f"脚本已扫 {len(scanned_scripts)}/{len(script_files)}（上限 {MAX_SCAN_FILES}，其中 Python AST 覆盖 {len(py_sources)} 份、非 Python 仅文本扫描 {non_py_scripts} 份）"
    )
    if unscanned_refs or unscanned_scripts:
        coverage_note += f"；未扫描超出上限部分：{unscanned_refs} 份文档 / {unscanned_scripts} 份脚本"

    report = {
        "name": skill_root.name,
        "path": str(skill_root),
        "archetype": archetype,
        "description": fm_desc,
        "raw_score": raw_total,
        "score": total,
        "grade": grade,
        "eval_receipt_attached": receipt_attached,
        "eval_receipt_note": receipt_note,
        "lines": body_lines,
        "est_tokens": est_tokens,
        "coverage": coverage_note,
        "dimensions": [{"name": n, "score": sc, "max": mx, "detail": d} for n, sc, mx, d in results],
        "gates": {
            "links": {"penalty": link_penalty, "issues": link_issues},
            "hygiene": {"penalty": hygiene_penalty, "issues": unreferenced},
            "budget": {"penalty": budget_penalty, "issues": budget_issues},
            "safety": {"penalty": safety_penalty, "issues": safety_issues},
        },
        "warnings": quality_warnings + read_warnings,
    }

    if emit_json:
        return report

    print(f"=== SKILLBAR AUDIT v3.5 (工程就绪度体检): {skill_root.name} ===")
    print(f"Path      : {skill_root}")
    print(f"Archetype : {archetype_cn}")
    print(f"Score     : {total} / 100  [{grade}]")
    print("Scope     : 仅评估「工程封装、结构清晰度与提审合规」，不代表业务内容含金量（--eval-receipt 校验已填评分与目标 Skill 名，但不自动重跑模型）")
    print(f"Receipt   : {receipt_note}")
    print(f"Coverage  : {coverage_note}")
    print("-" * 82)
    for name, sc, mx, detail in results:
        flag = "PASS" if sc >= mx * 0.8 else ("WARN" if sc >= mx * 0.5 else "MISS")
        print(f"[{flag}] {name:24s} {sc:2d}/{mx:2d} | {detail}")
    print("-" * 82)
    if link_issues:
        print(f"[LINKS -{link_penalty}] " + "；".join(link_issues[:5]))
    else:
        print("[LINKS PASS] 本地引用零断链、零越界")
    if unreferenced:
        print(f"[HYGIENE -{hygiene_penalty}] 发现 {len(unreferenced)} 个未引用残留文件: " + ", ".join(unreferenced))
    else:
        print("[HYGIENE PASS] 目录卫生通过，0 个孤儿残留文件")
    if budget_issues:
        print(f"[BUDGET -{budget_penalty}] " + "；".join(budget_issues))
    else:
        print(f"[BUDGET PASS] 正文体积与注意力预算健康 ({body_lines}行 / ~{est_tokens} tokens, desc {desc_chars}字)")
    if safety_issues:
        print(f"[SAFETY -{safety_penalty}] " + "；".join(safety_issues[:5]))
    else:
        print("[SAFETY PASS] 扫描范围内零硬编码路径、零明文密钥、零高危命令、Python AST 安全/合规通过")
    for w in quality_warnings + read_warnings:
        print(f"[WARN] {w}")
    return report


STOP_WORDS = {
    "the", "and", "for", "with", "when", "user", "asks", "use", "this", "skill", "from", "into", "that", "your",
    "help", "make", "create", "generate", "using", "about", "more", "than", "also", "will", "should", "must",
    "使用", "用于", "用户", "输入", "输出", "生成", "一个", "可以", "自动", "支持", "帮助", "通过", "进行", "提供", "触发",
}


def extract_trigger_tokens(desc: str) -> set:
    if not desc:
        return set()
    en_words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", desc)} - STOP_WORDS
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", desc)
    cjk_bigrams = set()
    for run in cjk_runs:
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in STOP_WORDS:
                cjk_bigrams.add(bg)
    return en_words | cjk_bigrams


def detect_trigger_conflicts(reports: List[dict], threshold: float = 0.30) -> List[dict]:
    conflicts = []
    token_sets = [(r["name"], extract_trigger_tokens(r.get("description", ""))) for r in reports]
    for i in range(len(token_sets)):
        name_a, tok_a = token_sets[i]
        if len(tok_a) < 4:
            continue
        for j in range(i + 1, len(token_sets)):
            name_b, tok_b = token_sets[j]
            if len(tok_b) < 4:
                continue
            inter = tok_a & tok_b
            union = tok_a | tok_b
            sim = len(inter) / len(union) if union else 0.0
            if sim >= threshold and len(inter) >= 4:
                conflicts.append({
                    "skill_a": name_a,
                    "skill_b": name_b,
                    "similarity": round(sim, 3),
                    "overlap_samples": sorted(inter)[:8],
                })
    conflicts.sort(key=lambda x: x["similarity"], reverse=True)
    return conflicts


def main():
    ap = argparse.ArgumentParser(description="100-point Bilingual Archetype-Aware Skill Auditor v3.5")
    ap.add_argument("--skill-dir", help="Path to a single target skill directory")
    ap.add_argument("--scan-root", help="Scan all immediate subdirectories containing SKILL.md")
    ap.add_argument("--archetype", choices=["auto", "knowledge", "tool", "pipeline"], default="auto")
    ap.add_argument("--eval-receipt", default=None, help="Optional completed blind-eval receipt file (within --allowed-root) to unlock S/S+ grade")
    ap.add_argument("--fail-under", type=int, default=None, help="Exit with code 2 if score is below this threshold (for CI)")
    ap.add_argument("--conflict-threshold", type=float, default=0.30, help="Jaccard threshold for trigger overlap detection in --scan-root mode (default: 0.30)")
    ap.add_argument("--allowed-root", default=None, help="Authorized workspace root (defaults to current working directory)")
    ap.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    args = ap.parse_args()

    if not args.skill_dir and not args.scan_root:
        ap.error("Provide --skill-dir or --scan-root")

    allowed_root = pathlib.Path(args.allowed_root).resolve() if args.allowed_root else pathlib.Path.cwd().resolve()
    receipt_path = pathlib.Path(args.eval_receipt) if args.eval_receipt else None

    if args.skill_dir:
        rep = score_skill(
            pathlib.Path(args.skill_dir),
            archetype_override=args.archetype,
            emit_json=args.json,
            allowed_root=allowed_root,
            eval_receipt=receipt_path,
        )
        if rep is None:
            sys.exit(1)
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        if args.fail_under is not None and rep["score"] < args.fail_under:
            if not args.json:
                print(f"[CI GATE FAIL] Score {rep['score']} < --fail-under {args.fail_under}", file=sys.stderr)
            sys.exit(2)
        return

    root_arg = pathlib.Path(args.scan_root)
    if not is_safe_child(root_arg, allowed_root):
        emit_error(
            f"--scan-root 超出授权根 ({allowed_root}) 或为符号链接: {root_arg}；请显式传入 --allowed-root 指定授权根目录",
            args.json,
        )
        sys.exit(1)
    root = root_arg.resolve()
    reports = []
    for child in sorted(root.iterdir()):
        if child.is_dir() and is_safe_child(child, root) and (child / "SKILL.md").exists() and is_safe_child(child / "SKILL.md", child):
            rep = score_skill(child, archetype_override=args.archetype, emit_json=True, allowed_root=root)
            if rep:
                reports.append(rep)
    reports.sort(key=lambda r: r["score"], reverse=True)
    conflicts = detect_trigger_conflicts(reports, threshold=args.conflict_threshold)

    if args.json:
        print(json.dumps({"skills": reports, "trigger_conflicts": conflicts}, ensure_ascii=False, indent=2))
    else:
        print(f"=== SKILLBAR BATCH AUDIT v3.5 ({len(reports)} skills in {root}) ===")
        print(f"{'Skill':32s} | {'Type':10s} | {'Score':7s} | {'Grade':22s} | Gates")
        print("-" * 100)
        for r in reports:
            g_flags = []
            for gk, gv in r["gates"].items():
                if gv["penalty"] > 0:
                    g_flags.append(f"{gk.upper()}(-{gv['penalty']})")
            g_str = ", ".join(g_flags) if g_flags else "ALL PASS"
            print(f"{r['name'][:32]:32s} | {r['archetype']:10s} | {r['score']:3d}/100 | {r['grade'][:22]:22s} | {g_str}")
        print("-" * 100)
        if conflicts:
            print(f"[CONFLICTS WARN] 检测到 {len(conflicts)} 对 Skill 触发描述高度重叠（阈值 >= {args.conflict_threshold}）：")
            for c in conflicts[:10]:
                print(f"  - {c['skill_a']} <-> {c['skill_b']} (相似度 {c['similarity']:.2f} | 重叠词: {', '.join(c['overlap_samples'])})")
        else:
            print(f"[CONFLICTS PASS] 未检测到触发描述高重叠冲突（阈值 >= {args.conflict_threshold}）")

    if args.fail_under is not None:
        below = [r for r in reports if r["score"] < args.fail_under]
        if below:
            if not args.json:
                print(f"[CI GATE FAIL] {len(below)} 个 Skill 低于 --fail-under {args.fail_under}", file=sys.stderr)
            sys.exit(2)


if __name__ == "__main__":
    main()
