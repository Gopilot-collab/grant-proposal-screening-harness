#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recalc_v6.py — 金标 v6 下重算 test4 三组 (base/seq/agg) 全指标。"""
import csv, json
from pathlib import Path

G6 = "audit2_rubric/gold_audit/gold_labels_v6_20261201.csv"
PKG = Path("audit2_rubric/grant_pkg/grant_audit")
TASKS = ["task9","task13","task16","task20"]
G = {"base":("results/grant_test4/without_harness/jb/dataset/grant_audit","jb-oc-basetest__grant_audit__{task}__{label}",["base1","base2","base3"]),
     "seq": ("results/grant_test4/with_harness/jb/dataset/grant_audit","jb-oc-libtest__grant_audit__{task}__{label}",["lib1","lib2","lib3"]),
     "agg": ("results/grant_test4_agg/jb/dataset/grant_audit","jb-oc-aggtest__grant_audit__{task}__{label}",["lib1","lib2","lib3"])}

gold = {}
for r in csv.DictReader(open(G6, encoding="gbk"), delimiter="\t"):
    gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
def rd(p):
    for enc in ("utf-8-sig","utf-8","gbk"):
        try:
            with open(p, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r for r in csv.DictReader(f) if r.get("rule_id")}
        except UnicodeDecodeError: continue
    return {}
sids = {}
for t in TASKS:
    pdf = sorted((PKG/t/"task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（","_").replace("）","_")
    sids[t] = [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)][0]

res = {}
for g, (root, tmpl, labs) in G.items():
    m = fp = fn = tp = 0
    pertask = {}
    for t in TASKS:
        tm = tt = 0
        for rid in range(1,50):
            gg = gold.get((sids[t], rid))
            if gg is None: continue
            n = sum(1 for lb in labs if rd(Path(root)/t/"model_output"/tmpl.format(task=t,label=lb)/"audit_report.csv").get(rid,{}).get("judgment","").strip()=="不符合")
            hit = n if gg=="不符合" else 3-n
            m += hit; tm += hit; tt += 3
            if gg=="不符合": tp += n; fn += 3-n
            else: fp += n
        pertask[t] = (tm, tt)
    res[g] = {"m": m, "acc": m/588, "FP": fp, "FN": fn, "TP": tp, "pertask": pertask}
    print("%-5s %d/588 = %.1f%%  FP=%d FN=%d  召回=%.1f%%" % (g, m, m/588*100, fp, fn, tp/(tp+fn)*100))
print()
print("seq − base = %+.2fpp | seq − agg = %+.2fpp" % ((res["seq"]["acc"]-res["base"]["acc"])*100, (res["seq"]["acc"]-res["agg"]["acc"])*100))
print("逐任务 (v6):")
for t in TASKS:
    row = {g: res[g]["pertask"][t][0]/res[g]["pertask"][t][1]*100 for g in G}
    print("  %s  base %.1f%%  seq %.1f%%  agg %.1f%%  (seq−base %+.1fpp)" % (t, row["base"], row["seq"], row["agg"], row["seq"]-row["base"]))
# 多数票口径 (196 规则)
print()
print("多数票口径 (196 规则, v6):")
for g, (root, tmpl, labs) in G.items():
    tp_m = fn_m = fp_m = 0
    for t in TASKS:
        for rid in range(1,50):
            gg = gold.get((sids[t], rid))
            if gg is None: continue
            votes = [rd(Path(root)/t/"model_output"/tmpl.format(task=t,label=lb)/"audit_report.csv").get(rid,{}).get("judgment","").strip() for lb in labs]
            maj = "不符合" if votes.count("不符合") >= 2 else "符合"
            if gg=="不符合":
                if maj=="不符合": tp_m += 1
                else: fn_m += 1
            else:
                if maj=="不符合": fp_m += 1
    print("  %-5s 召回 %.1f%%  FN %d  FP %d" % (g, tp_m/(tp_m+fn_m)*100 if tp_m+fn_m else 0, fn_m, fp_m))
json.dump({g: {k: (v if not isinstance(v, dict) else v) for k, v in res[g].items()} for g in res},
          open("audit2_rubric/gold_audit/accuracy_v6.json","w",encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
print("\n写出 accuracy_v6.json")
