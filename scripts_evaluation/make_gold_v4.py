#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_gold_v4.py — 生成金标 v4 = v3 + test4 人工裁决为「模型对(金标漏报)」的 14 条。

格式与 v3 完全一致: GBK 编码 + TAB 分隔 + 同字段名, 可直接替换使用。
"""
import csv
from pathlib import Path

GOLD_V3 = Path("<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv")
OUT = Path("audit2_rubric/gold_audit/gold_labels_v4_20261124.csv")
WORK = Path("audit2_rubric/gold_audit/test4_seq_vs_base_裁决工作单.csv")
PKG = Path("audit2_rubric/grant_pkg/grant_audit")
TASKS = ["task9", "task13", "task16", "task20"]

rows = list(csv.DictReader(WORK.open(encoding="utf-8-sig")))
changed = {}
for r in rows:
    if r.get("verdict") == "model":
        changed.setdefault(r["task"], set()).add(int(r["rule_id"]))
n_change = sum(len(v) for v in changed.values())
print("裁决为「模型对(金标漏报)」:", n_change, "条")

src = list(csv.DictReader(GOLD_V3.open(encoding="gbk"), delimiter="\t"))
gold = {(r["sample_id"].strip(), int(r["rule_id"])): r for r in src}

sid_by_task = {}
for t in TASKS:
    pdf = sorted((PKG / t / "task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（", "_").replace("）", "_")
    sid = [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)][0]
    sid_by_task[t] = sid
    print(f"  {t} -> {sid}")

out_rows = []
n_rev = 0
for r in src:
    sid = r["sample_id"].strip()
    rid = int(r["rule_id"])
    new = dict(r)
    for t, s in sid_by_task.items():
        if sid == s and rid in changed.get(t, set()):
            new["gold_label"] = "不符合"
            note = "v4修订:2026-11-24人工裁决为真缺陷(金标漏报)"
            old = r.get("notes", "").strip()
            new["notes"] = (old + " | " + note) if old else note
            n_rev += 1
    out_rows.append(new)
print("实际修订:", n_rev, "条")

with OUT.open("w", encoding="gbk", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(src[0].keys()), extrasaction="ignore", delimiter="\t")
    w.writeheader()
    for r in out_rows:
        w.writerow(r)
print("写出", OUT)

old_nf = sum(1 for r in src if r["gold_label"].strip() == "不符合")
new_nf = sum(1 for r in out_rows if r["gold_label"].strip() == "不符合")
print(f"金标不符合条数: v3 {old_nf} → v4 {new_nf} (+{new_nf - old_nf})")
for t, s in sid_by_task.items():
    o = sum(1 for r in src if r["sample_id"].strip() == s and r["gold_label"].strip() == "不符合")
    n = sum(1 for r in out_rows if r["sample_id"].strip() == s and r["gold_label"].strip() == "不符合")
    print(f"  {t}: {o} → {n}")
