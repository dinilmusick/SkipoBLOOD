#!/usr/bin/env python3
"""Authoritative parser-backed architecture constraint validator for Blood repositories.

Enforces the Blood equivalents of KrnlTS architectural constraints:
  1. krnl/file-line-limit          - Hard max 200 lines per .blood file; warn >= 180 lines.
  2. krnl/one-namespace-per-file   - Exactly one namespace per .blood source file matching package.
  3. krnl/helper-function-length   - Helper function delegation threshold (warn >30, fail >50).
  4. krnl/main-function-delegation - Main/orchestrator function delegation threshold (warn >30, fail >60).
  5. krnl/top-level-purity         - Entry files (main/app/server/index.blood) must only compose/delegate.
  6. krnl/no-polling               - Prohibits busy-polling / onTick loops in non-test code.
  7. krnl/architecture-boundary    - Enforces acyclic 4-level dependency DAG (Gut->Krnl/Frnl->Kloks/Floks->Skipo).
  8. krnl/effect-audit             - Rejects undeclared/unpermitted `needs { ... }` outside allowlisted adapters.
  9. krnl/duplicate-struct         - Warns on cross-file structs with field Jaccard overlap >= 0.65 (>= 4 fields).
 10. krnl/package-integrity        - Validates package.blood and checks `blood map --json` for cycles & complexity.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

DEFAULT_POLICY: dict[str, Any] = {
    "version": 1,
    "levels": {
        "gut_blood": 0,
        "krnl_blood": 1,
        "frnl_blood": 1,
        "kloks_blood": 2,
        "floks_blood": 2,
        "skipo_blood": 3,
    },
    "ecosystem": {
        "gut_blood": {"level": 0, "allowedDirect": [], "requiredDirect": []},
        "krnl_blood": {"level": 1, "allowedDirect": ["gut_blood"], "requiredDirect": []},
        "frnl_blood": {"level": 1, "allowedDirect": ["gut_blood"], "requiredDirect": []},
        "kloks_blood": {"level": 2, "allowedDirect": ["gut_blood", "krnl_blood"], "requiredDirect": []},
        "floks_blood": {"level": 2, "allowedDirect": ["gut_blood", "frnl_blood"], "requiredDirect": []},
        "skipo_blood": {
            "level": 3,
            "allowedDirect": ["gut_blood", "krnl_blood", "frnl_blood", "kloks_blood", "floks_blood"],
            "requiredDirect": [],
        },
    },
    "limits": {
        "maxFileLines": 200,
        "warnFileLines": 180,
        "maxHelperFnLines": 50,
        "warnHelperFnLines": 30,
        "maxMainFnLines": 60,
        "warnMainFnLines": 30,
        "maxCyclomaticComplexity": 20,
        "duplicateStructJaccardThreshold": 0.65,
        "duplicateStructMinFields": 4,
    },
    "allowedEffectModules": [],
}

SKIP_DIRS = {".git", "target", "build", "dist", "node_modules", ".blood"}
NAMESPACE_RE = re.compile(r"^\s*namespace\s+([A-Za-z_][A-Za-z0-9_.]*)\s*$", re.MULTILINE)
PKG_NAME_RE = re.compile(r'name\s*:\s*"([^"]+)"')
PKG_VER_RE = re.compile(r'version\s*:\s*"([^"]+)"')
FN_DECL_RE = re.compile(r"^\s*(?:pub\s+|priv\s+)?fn\s+([A-Za-z_][A-Za-z0-9_.]*)\s*(?:<[^>]*>)?\s*\(")
STRUCT_DECL_RE = re.compile(r"^\s*(?:pub\s+|priv\s+)?(?:linear\s+)?struct\s+([A-Za-z_][A-Za-z0-9_]*)\b")
FIELD_RE = re.compile(r"^\s*(?:pub\s+|priv\s+)?([a-z_][A-Za-z0-9_]*)\s*:")
NEEDS_RE = re.compile(r"\bneeds\s*\{")
POLLING_RE = re.compile(r"\b(?:on_tick|onTick|set_interval|setInterval)\s*\(")
TOP_LEVEL_ENTRY_FILES = {"main.blood", "app.blood", "server.blood", "index.blood"}


def strip_comments_and_strings(text: str) -> str:
    """Lexical strip preserving newlines so line numbers stay exact."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    in_line_comment = False
    in_block_comment = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                out.append("\n")
            else:
                out.append(" ")
            i += 1
        elif in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                out.append("  ")
                i += 2
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
        elif in_str:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
            elif ch == '"':
                in_str = False
                out.append(" ")
                i += 1
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
        else:
            if ch == "/" and nxt == "/":
                in_line_comment = True
                out.append("  ")
                i += 2
            elif ch == "/" and nxt == "*":
                in_block_comment = True
                out.append("  ")
                i += 2
            elif ch == '"':
                in_str = True
                out.append(" ")
                i += 1
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def extract_brace_blocks(clean_lines: list[str], decl_re: re.Pattern[str]) -> list[dict[str, Any]]:
    """Extract top-level brace-delimited declarations (functions or structs) with exact line spans."""
    blocks: list[dict[str, Any]] = []
    i = 0
    total = len(clean_lines)
    while i < total:
        m = decl_re.match(clean_lines[i])
        if not m:
            i += 1
            continue
        name = m.group(1)
        start_line = i + 1
        depth = 0
        opened = False
        j = i
        body_lines: list[str] = []
        while j < total:
            line = clean_lines[j]
            for ch in line:
                if ch == "{":
                    depth += 1
                    opened = True
                elif ch == "}":
                    depth -= 1
            body_lines.append(line)
            if opened and depth <= 0:
                break
            j += 1
        substantive = sum(1 for ln in body_lines if ln.strip() and ln.strip() not in {"{", "}"})
        blocks.append(
            {
                "name": name,
                "start_line": start_line,
                "end_line": min(j + 1, total),
                "total_lines": len(body_lines),
                "substantive_lines": substantive,
                "body_lines": body_lines,
            }
        )
        i = j + 1
    return blocks


def load_policy(root: Path) -> dict[str, Any]:
    policy_path = root / "architecture-boundary.json"
    if policy_path.exists():
        loaded = json.loads(policy_path.read_text(encoding="utf-8"))
        merged = dict(DEFAULT_POLICY)
        merged.update(loaded)
        if "limits" in loaded:
            merged["limits"] = {**DEFAULT_POLICY["limits"], **loaded["limits"]}
        return merged
    return DEFAULT_POLICY


def parse_package_manifest(root: Path) -> tuple[str | None, str | None, list[str]]:
    errors: list[str] = []
    pkg_path = root / "package.blood"
    if not pkg_path.exists():
        errors.append("krnl/package-integrity: missing package.blood manifest at repository root")
        return None, None, errors
    text = pkg_path.read_text(encoding="utf-8")
    m_name = PKG_NAME_RE.search(text)
    m_ver = PKG_VER_RE.search(text)
    if not m_name:
        errors.append("krnl/package-integrity: package.blood missing valid name field")
    if not m_ver:
        errors.append("krnl/package-integrity: package.blood missing valid version field")
    return (m_name.group(1) if m_name else None), (m_ver.group(1) if m_ver else None), errors


def run_blood_map(root: Path, blood_bin: str | None) -> tuple[dict[str, Any] | None, str | None]:
    exe = blood_bin or shutil.which("blood")
    if not exe:
        return None, "blood binary not found on PATH; skipping compiler-backed blood map checks"
    try:
        proc = subprocess.run(
            [exe, "map", "--json"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode != 0:
            return None, f"blood map --json exited {proc.returncode}: {proc.stderr.strip()[:200]}"
        return json.loads(proc.stdout), None
    except Exception as exc:  # noqa: BLE001
        return None, f"blood map --json failed: {exc}"


def validate_repo(root: Path, blood_bin: str | None = None) -> dict[str, Any]:
    policy = load_policy(root)
    limits = policy["limits"]
    ecosystem = policy["ecosystem"]
    allowed_effect_modules = set(policy.get("allowedEffectModules", []))

    failures: list[str] = []
    warnings: list[str] = []
    checked = 0

    pkg_name, pkg_version, pkg_errors = parse_package_manifest(root)
    failures.extend(pkg_errors)

    own_rule = ecosystem.get(pkg_name) if pkg_name else None
    allowed_pkgs = set(own_rule.get("allowedDirect", [])) if own_rule else set()
    all_eco_pkgs = set(ecosystem.keys())

    struct_catalog: list[tuple[str, str, set[str]]] = []

    for path in sorted(root.rglob("*.blood")):
        relative = path.relative_to(root)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if path.name == "package.blood":
            continue

        rel_str = str(relative)
        is_test = path.stem.endswith("_tests") or path.stem.endswith("_test") or "tests" in relative.parts
        is_helper = "helper" in path.stem or "helpers" in relative.parts
        is_top_level_entry = path.name in TOP_LEVEL_ENTRY_FILES

        text = path.read_text(encoding="utf-8")
        raw_lines = text.splitlines()
        line_count = len(raw_lines)
        checked += 1

        # 1. File line limit
        if line_count > limits["maxFileLines"]:
            failures.append(f"krnl/file-line-limit: {rel_str}: {line_count} lines (maximum {limits['maxFileLines']})")
        elif line_count >= limits["warnFileLines"]:
            warnings.append(f"krnl/file-line-limit: {rel_str}: {line_count} lines (refactor threshold {limits['warnFileLines']})")

        clean_text = strip_comments_and_strings(text)
        clean_lines = clean_text.splitlines()

        # 2. One namespace per file + package prefix match
        namespaces = NAMESPACE_RE.findall(clean_text)
        if len(namespaces) != 1:
            failures.append(f"krnl/one-namespace-per-file: {rel_str}: expected 1 namespace, found {len(namespaces)}")
        elif pkg_name and not (namespaces[0] == pkg_name or namespaces[0].startswith(f"{pkg_name}.")):
            failures.append(
                f"krnl/one-namespace-per-file: {rel_str}: namespace '{namespaces[0]}' does not belong to package '{pkg_name}'"
            )

        # 3 & 4. Function length / delegation thresholds (skip pure test suites)
        if not is_test:
            fns = extract_brace_blocks(clean_lines, FN_DECL_RE)
            for fn in fns:
                sub_lines = fn["substantive_lines"]
                if is_helper:
                    if sub_lines > limits["maxHelperFnLines"]:
                        failures.append(
                            f"krnl/helper-function-length: {rel_str}:{fn['start_line']}: helper '{fn['name']}' has {sub_lines} substantive lines (max {limits['maxHelperFnLines']})"
                        )
                    elif sub_lines > limits["warnHelperFnLines"]:
                        warnings.append(
                            f"krnl/helper-function-length: {rel_str}:{fn['start_line']}: helper '{fn['name']}' has {sub_lines} substantive lines (warn > {limits['warnHelperFnLines']})"
                        )
                else:
                    if sub_lines > limits["maxMainFnLines"]:
                        failures.append(
                            f"krnl/main-function-delegation: {rel_str}:{fn['start_line']}: function '{fn['name']}' has {sub_lines} substantive lines (max {limits['maxMainFnLines']})"
                        )
                    elif sub_lines > limits["warnMainFnLines"]:
                        warnings.append(
                            f"krnl/main-function-delegation: {rel_str}:{fn['start_line']}: function '{fn['name']}' has {sub_lines} substantive lines (warn > {limits['warnMainFnLines']})"
                        )

        # 5. Top-level entry purity
        if is_top_level_entry:
            if NEEDS_RE.search(clean_text):
                failures.append(f"krnl/top-level-purity: {rel_str}: top-level entry file must not declare host effects `needs {{ ... }}`")
            if len(extract_brace_blocks(clean_lines, STRUCT_DECL_RE)) > 0:
                failures.append(f"krnl/top-level-purity: {rel_str}: top-level entry file must not define domain structs; compose modules instead")

        # 6. No polling / onTick loops
        if not is_test and POLLING_RE.search(clean_text):
            failures.append(f"krnl/no-polling: {rel_str}: prohibited polling/onTick call; use reactive event streams")

        # 7. Architecture boundary & dependency direction
        if pkg_name and own_rule:
            for other in sorted(all_eco_pkgs):
                if other == pkg_name or other in allowed_pkgs:
                    continue
                if re.search(rf"\b{re.escape(other)}\.[A-Za-z_]", clean_text):
                    other_level = ecosystem[other]["level"]
                    own_level = own_rule["level"]
                    kind = "layer inversion" if other_level >= own_level else "forbidden cross-package reference"
                    failures.append(
                        f"krnl/architecture-boundary: {rel_str}: {kind} '{pkg_name}'(L{own_level}) -> '{other}'(L{other_level})"
                    )

        # 8. Effect audit
        if NEEDS_RE.search(clean_text) and rel_str not in allowed_effect_modules:
            failures.append(
                f"krnl/effect-audit: {rel_str}: undeclared/unpermitted `needs {{ ... }}` host effect outside allowedEffectModules"
            )

        # 9. Collect structs for cross-file deduplication audit
        if not is_test:
            for st in extract_brace_blocks(clean_lines, STRUCT_DECL_RE):
                fields = set()
                for bl in st["body_lines"][1:]:
                    fm = FIELD_RE.match(bl)
                    if fm:
                        fields.add(fm.group(1))
                if len(fields) >= limits["duplicateStructMinFields"]:
                    struct_catalog.append((rel_str, st["name"], fields))

    # Cross-file duplicate struct check (Jaccard >= threshold)
    thresh = limits["duplicateStructJaccardThreshold"]
    for idx in range(len(struct_catalog)):
        f1, n1, s1 = struct_catalog[idx]
        for jdx in range(idx + 1, len(struct_catalog)):
            f2, n2, s2 = struct_catalog[jdx]
            if f1 == f2:
                continue
            union = len(s1 | s2)
            if union == 0:
                continue
            jaccard = len(s1 & s2) / union
            if jaccard >= thresh:
                warnings.append(
                    f"krnl/duplicate-struct: {f1}:{n1} and {f2}:{n2} share {jaccard:.0%} field overlap (>= {thresh:.0%}); consider extracting shared contract"
                )

    # 10. Compiler-backed `blood map --json` checks (cycles + max cyclomatic complexity)
    blood_map, map_note = run_blood_map(root, blood_bin)
    if map_note:
        warnings.append(f"krnl/compiler-map: {map_note}")
    elif blood_map is not None:
        cycles = blood_map.get("cycles") or []
        if cycles:
            failures.append(f"krnl/package-integrity: circular module dependencies detected by blood map: {cycles}")
        for mod in blood_map.get("modules", []):
            max_cc = mod.get("max_cc", 0)
            if max_cc > limits["maxCyclomaticComplexity"]:
                failures.append(
                    f"krnl/cyclomatic-complexity: {mod.get('max_cc_name', mod.get('name'))} has cyclomatic complexity {max_cc} (max {limits['maxCyclomaticComplexity']})"
                )

    return {
        "package": pkg_name,
        "version": pkg_version,
        "level": own_rule["level"] if own_rule else None,
        "filesChecked": checked,
        "warnings": warnings,
        "failures": failures,
        "passed": len(failures) == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Blood repository against Kernel architecture constraints.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="Repository root")
    parser.add_argument("--blood-bin", type=str, default=None, help="Path to blood compiler binary")
    parser.add_argument("--report", type=Path, default=None, help="Write JSON report to this path")
    args = parser.parse_args()

    result = validate_repo(args.root.resolve(), blood_bin=args.blood_bin)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    for w in result["warnings"]:
        print(f"WARNING: {w}")
    for f in result["failures"]:
        print(f"ERROR: {f}")

    print(
        f"Blood architecture check ({result['package'] or 'unknown'}): "
        f"{result['filesChecked']} source files checked; "
        f"{len(result['warnings'])} warning(s); {len(result['failures'])} violation(s)."
    )
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
