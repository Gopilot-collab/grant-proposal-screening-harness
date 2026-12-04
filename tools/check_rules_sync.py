#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_rules_sync.py — 规则源一致性守护（audit2_0 ⇄ rules/ 耦合的校验器）。

本仓库的两套规则表示必须共享同一套规则编号空间：
    rules/RULES.txt                  49 条规则清单（harness2 侧的权威源）
    audit2_0/prompt/module{1..6}.py  部署管线 6 模块 prompt（内嵌完整判定标准）

本脚本解析两边的规则编号，校验：
    1. RULES.txt 恰好覆盖 1..49，无缺号、无重复；
    2. prompt 模块恰好覆盖 1..49，无缺号、无重复；
    3. 模块划分一致：模块1=1-12，模块2=13-17，模块3=18-26，
       模块4=27-33，模块5=34-41，模块6=42-49。

任何不一致都以非零退出码结束（可直接挂 CI / pre-commit）。

用法:
    python tools/check_rules_sync.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RULES_TXT = REPO_ROOT / "rules" / "RULES.txt"
PROMPT_DIR = REPO_ROOT / "audit2_0" / "prompt"

EXPECTED_TOTAL = 49
EXPECTED_MODULES: dict[int, tuple[int, int]] = {
    1: (1, 12),
    2: (13, 17),
    3: (18, 26),
    4: (27, 33),
    5: (34, 41),
    6: (42, 49),
}

# RULES.txt 中规则行的形态：行首数字 + 点 + 规则文本
RULES_LINE = re.compile(r"^(\d{1,2})[.、]\s*(.+)$")
# prompt 模块中规则条目的形态：**规则：N.规则文本**
PROMPT_RULE = re.compile(r"规则[:：](\d{1,2})[.]")

errors: list[str] = []


def load_rules_txt() -> dict[int, str]:
    rules: dict[int, str] = {}
    text = RULES_TXT.read_text(encoding="utf-8")
    for line in text.splitlines():
        line = line.strip()
        m = RULES_LINE.match(line)
        if not m:
            continue
        num = int(m.group(1))
        if num in rules:
            errors.append(f"RULES.txt: 规则 {num} 重复出现")
        rules[num] = m.group(2).strip()
    return rules


def load_prompt_modules() -> dict[int, dict[int, str]]:
    modules: dict[int, dict[int, str]] = {}
    for mod in sorted(EXPECTED_MODULES):
        path = PROMPT_DIR / f"module{mod}.py"
        if not path.is_file():
            errors.append(f"缺少 prompt 模块: {path.relative_to(REPO_ROOT)}")
            modules[mod] = {}
            continue
        found: dict[int, int] = {}
        for m in PROMPT_RULE.finditer(path.read_text(encoding="utf-8")):
            num = int(m.group(1))
            found[num] = found.get(num, 0) + 1
        for num, cnt in found.items():
            if cnt > 1:
                errors.append(f"module{mod}: 规则 {num} 出现 {cnt} 次")
        modules[mod] = {num: 1 for num in found}
    return modules


def main() -> int:
    rules_txt = load_rules_txt()
    modules = load_prompt_modules()

    # 1. RULES.txt 覆盖校验
    missing = sorted(set(range(1, EXPECTED_TOTAL + 1)) - set(rules_txt))
    extra = sorted(set(rules_txt) - set(range(1, EXPECTED_TOTAL + 1)))
    if missing:
        errors.append(f"RULES.txt 缺号: {missing}")
    if extra:
        errors.append(f"RULES.txt 多余编号: {extra}")

    # 2. prompt 模块覆盖 + 3. 模块划分校验
    all_prompt_ids: set[int] = set()
    for mod, (lo, hi) in EXPECTED_MODULES.items():
        ids = set(modules.get(mod, {}))
        all_prompt_ids |= ids
        expected = set(range(lo, hi + 1))
        if ids != expected:
            if ids - expected:
                errors.append(
                    f"module{mod}: 规则 {sorted(ids - expected)} 不应出现在该模块"
                )
            if expected - ids:
                errors.append(f"module{mod}: 缺少规则 {sorted(expected - ids)}")

    prompt_missing = sorted(set(range(1, EXPECTED_TOTAL + 1)) - all_prompt_ids)
    prompt_extra = sorted(all_prompt_ids - set(range(1, EXPECTED_TOTAL + 1)))
    if prompt_missing:
        errors.append(f"prompt 模块缺号: {prompt_missing}")
    if prompt_extra:
        errors.append(f"prompt 模块多余编号: {prompt_extra}")

    if errors:
        print("规则一致性校验失败：")
        for e in errors:
            print(f"  - {e}")
        return 1

    print(
        f"规则一致性校验通过：RULES.txt 与 audit2_0 六个 prompt 模块 "
        f"均恰好覆盖规则 1-{EXPECTED_TOTAL}，模块划分一致"
        f"（{'/'.join(str(hi - lo + 1) for lo, hi in EXPECTED_MODULES.values())}）。"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
