#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_gold_v5_1030.py — 金标 v5 冲突修订版 (2026-11-30)。

方案 A: 12 条 B 跨会话冲突条目 (batch6 会话=model / aggmax 会话=gold) 按后期逐条细裁 (11-29) 为准
→ 不修订 (改回"符合")。其余 v5 修订 (28 训练 + 14 test4) 不变。
结果: 训练集修订 40→28, 不符合 310→298。
"""
import csv
from pathlib import Path

V5 = Path("audit2_rubric/gold_audit/gold_labels_v5_20261129.csv")
OUT = Path("audit2_rubric/gold_audit/gold_labels_v5_20261130.csv")

def load(fn):
    return {(r["task"], int(r["rule_id"])): r["verdict"] for r in
            csv.DictReader((Path("audit2_rubric/gold_audit")/fn).open(encoding="utf-8-sig"))
            if r.get("verdict") in ("model","gold")}
b6, am = load("batch6_裁决工作单.csv"), load("aggmax_精简裁决单.csv")
conflicts = {k for k in (set(b6) & set(am)) if b6[k] != am[k]}
assert len(conflicts) == 12, len(conflicts)
print("12 条冲突 (task,rule):", sorted(conflicts))

# 冲突条目 → sample_id
src = list(csv.DictReader(V5.open(encoding="gbk"), delimiter="\t"))
gold = {(r["sample_id"].strip(), int(r["rule_id"])): r for r in src}
PKG = Path("audit2_rubric/grant_pkg/grant_audit")
conf_sids = set()
for t, rid in conflicts:
    pdf = sorted((PKG/t/"task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（","_").replace("）","_")
    conf_sids.add((next(s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)), rid))

n_rev = 0
out_rows = []
for r in src:
    sid = r["sample_id"].strip(); rid = int(r["rule_id"])
    new = dict(r)
    if (sid, rid) in conf_sids and new["gold_label"].strip() == "不符合" and "v5修订" in r.get("notes",""):
        new["gold_label"] = "符合"
        old_notes = r.get("notes","")
        # 去掉 v5 修订标记, 换成冲突仲裁标记
        new_notes = "; ".join(n for n in old_notes.split(" | ") if "v5修订" not in n)
        note = "v5.1修订:2026-11-30 B跨会话冲突12条按后期逐条裁决(11-29)不修订,恢复符合"
        new["notes"] = (new_notes + " | " + note).strip(" |") if new_notes else note
        n_rev += 1
    out_rows.append(new)
assert n_rev == 12, n_rev
with OUT.open("w", encoding="gbk", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(src[0].keys()), extrasaction="ignore", delimiter="\t")
    w.writeheader(); w.writerows(out_rows)
old_nf = sum(1 for r in src if r["gold_label"].strip()=="不符合")
new_nf = sum(1 for r in out_rows if r["gold_label"].strip()=="不符合")
print("写出", OUT.name)
print("不符合: %d → %d (训练集修订 40→28)" % (old_nf, new_nf))
