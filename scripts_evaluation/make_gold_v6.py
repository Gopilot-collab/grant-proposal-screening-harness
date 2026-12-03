#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_gold_v6.py — 金标 v6 = v5_20261130 + test4 残余 31 条裁决 (20 条成立回填)。"""
import csv
from pathlib import Path

V5 = Path("audit2_rubric/gold_audit/gold_labels_v5_20261130.csv")
OUT = Path("audit2_rubric/gold_audit/gold_labels_v6_20261201.csv")
W = Path("audit2_rubric/gold_audit/test4_residual_裁决工作单.csv")
PKG = Path("audit2_rubric/grant_pkg/grant_audit")

rows = list(csv.DictReader(W.open(encoding="utf-8-sig")))
changed = {(r["task"], int(r["rule_id"])) for r in rows if r["verdict"] == "model"}
print("回填条目:", len(changed))

src = list(csv.DictReader(V5.open(encoding="gbk"), delimiter="\t"))
gold = {(r["sample_id"].strip(), int(r["rule_id"])): r for r in src}
sid_by_task = {}
for t in {t for t,_ in changed}:
    pdf = sorted((PKG/t/"task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（","_").replace("）","_")
    sid_by_task[t] = [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)][0]

n_rev = 0
out_rows = []
for r in src:
    sid, rid = r["sample_id"].strip(), int(r["rule_id"])
    new = dict(r)
    hit = False
    for t, s in sid_by_task.items():
        if sid == s and (t, rid) in changed:
            hit = True
    if hit and new["gold_label"].strip() != "不符合":
        new["gold_label"] = "不符合"
        note = "v6修订:2026-12-01残余争议人工裁决为真缺陷(金标漏报)"
        old = r.get("notes","").strip()
        new["notes"] = (old + " | " + note) if old else note
        n_rev += 1
    out_rows.append(new)
assert n_rev == 20, n_rev
with OUT.open("w", encoding="gbk", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(src[0].keys()), extrasaction="ignore", delimiter="\t")
    w.writeheader(); w.writerows(out_rows)
old_nf = sum(1 for r in src if r["gold_label"].strip()=="不符合")
new_nf = sum(1 for r in out_rows if r["gold_label"].strip()=="不符合")
print("写出", OUT.name, "| 修订", n_rev, "条 | 不符合: %d → %d" % (old_nf, new_nf))
