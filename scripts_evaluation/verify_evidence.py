# -*- coding: utf-8 -*-
"""verify_evidence.py — 审核报告证据真实性核验（阶段 1 · C7 脚本）。

JobBench judge 只看审核报告文本、看不到原 PDF，因此「证据是否真实存在于
申报书中」只能由本脚本核验——这正是确定性下沉的分工：

  judge 判：判定方向是否与金标一致、证据是否具体可解析（rubric criterion）
  本脚本判：evidence_text 引用的文字是否真的在 PDF 里（100% 可复现）

用法：
  python verify_evidence.py <申报书.pdf> <audit_report.csv> [--fuzzy 0.75]

核验级别：
  exact   归一化后子串命中（去空白、全角→半角、去引号省略号）
  fuzzy   difflib 相似度 ≥ 阈值的最佳滑窗命中（容忍 OCR/抽取断行差异）
  miss    未找到——引用疑似虚构或严重错位
"""

from __future__ import annotations

import argparse
import csv
import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from detfacts import _load_extract_pdf  # noqa: E402

# 归一化：全角→半角、去所有空白、去引用符号
_FW = "＂＃＄％＆＇（）＊＋，－／：；＜＝＞＠［＼］＾＿｀｛｜｝～。、！？：；"
_HW = "\"#$%&'()*+,-/:;<=>@[\\]^_`{|}~........"
_TR = {ord(f): h for f, h in zip(_FW, _HW)}
_STRIP = re.compile(r"[「」『』“”‘’\s\u3000\u00a0·]+")
# 省略号变体：用于把「前文……后文」式节选拆成多段分别核验
_ELLIPSIS = re.compile(r"…+|﹉+|~~~|\.{3,}|。{3,}")


def normalize(s: str) -> str:
    s = s.translate(_TR)
    return _STRIP.sub("", s)


def segments(evidence: str) -> list[str]:
    """按省略号切分证据为多段（每段 ≥4 归一化字符才参与核验）。"""
    parts = _ELLIPSIS.split(evidence)
    segs = [normalize(p) for p in parts]
    return [s for s in segs if len(s) >= 4]


def best_window_ratio(hay: str, needle: str) -> float:
    """滑窗取 hay 中与 needle 最相似的片段,返回相似度 0-1。"""
    n = len(needle)
    if n == 0 or not hay:
        return 0.0
    best = 0.0
    step = max(1, n // 4)
    for i in range(0, max(1, len(hay) - n + 1), step):
        r = difflib.SequenceMatcher(None, needle, hay[i:i + n]).ratio()
        if r > best:
            best = r
            if best > 0.98:
                break
    return best


def main() -> None:
    ap = argparse.ArgumentParser(description="审核报告证据真实性核验")
    ap.add_argument("pdf")
    ap.add_argument("report_csv")
    ap.add_argument("--fuzzy", type=float, default=0.75, help="fuzzy 判定阈值")
    ns = ap.parse_args()

    extract_pdf = _load_extract_pdf()
    text = normalize(extract_pdf(Path(ns.pdf).read_bytes())[0])

    rows = list(csv.DictReader(open(ns.report_csv, encoding="utf-8-sig", newline="")))
    stats = {"exact": 0, "fuzzy": 0, "miss": 0, "empty": 0}
    out = []
    for r in rows:
        ev = (r.get("evidence_text") or "").strip()
        rid = r.get("rule_id", "?")
        if not ev:
            stats["empty"] += 1
            out.append((rid, "empty", ""))
            continue
        segs = segments(ev)
        if not segs:
            stats["empty"] += 1
            out.append((rid, "empty(too-short)", ev[:40]))
            continue
        hit = [s in text for s in segs]
        if all(hit):
            stats["exact"] += 1
            out.append((rid, f"exact({len(segs)}段全中)", ""))
        else:
            ratios = [1.0 if h else best_window_ratio(text, s) for s, h in zip(segs, hit)]
            worst = min(ratios)
            if worst >= ns.fuzzy:
                stats["fuzzy"] += 1
                out.append((rid, f"fuzzy({worst:.2f},{sum(hit)}/{len(segs)}段)", ""))
            else:
                stats["miss"] += 1
                miss_ev = segs[ratios.index(worst)]
                out.append((rid, f"miss(best={worst:.2f})", miss_ev[:40]))

    for rid, verdict, ev in out:
        hit = verdict == "exact" or verdict.startswith(("exact(", "fuzzy"))
        mark = "✓" if hit else "✗"
        print(f"  {mark} R{rid:<3} {verdict:<20} {ev}")
    n = len(rows)
    verified = stats["exact"] + stats["fuzzy"]
    print(f"\n=== 证据核验汇总（{n} 行） ===")
    print(f"  精确命中: {stats['exact']} ｜ 模糊命中: {stats['fuzzy']} ｜ "
          f"未找到: {stats['miss']} ｜ 空证据: {stats['empty']}")
    print(f"  证据真实率: {verified}/{n - stats['empty'] or 1} "
          f"= {verified / max(1, n - stats['empty']):.0%}（空证据行不计入分母）")


if __name__ == "__main__":
    main()
