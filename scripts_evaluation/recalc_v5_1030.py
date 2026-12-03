#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recalc_v5_1030.py — 金标 v5_20261130 (冲突修订版) 下重算全部四个训练实验 + v5_1129 对照。"""
import csv, json
from pathlib import Path

G5A = "audit2_rubric/gold_audit/gold_labels_v5_20261129.csv"   # 旧 v5 (union)
G5B = "audit2_rubric/gold_audit/gold_labels_v5_20261130.csv"   # 新 v5 (冲突按后期会话)
PKG = Path("audit2_rubric/grant_pkg/grant_audit")
TASKS = ["task2","task3","task5","task7","task15","task18"]

EXPS = {
  "b6":   {"base":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-agg3","base"),
           "inv":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-seq3","inv"),
           "dom":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-seq3","dom"),
           "c":  ("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-seq3","c")},
  "aggmax": {"base":("results/grant_agg_max/runs_agg_max/jb/dataset/grant_audit","jb-oc-agg3","base"),
             "inv":("results/grant_agg_max/runs_agg_max/jb/dataset/grant_audit","jb-oc-agg3","inv"),
             "dom":("results/grant_agg_max/runs_agg_max/jb/dataset/grant_audit","jb-oc-agg3","dom"),
             "agg":("results/grant_agg_max/runs_agg_max/jb/dataset/grant_audit","jb-oc-agg3","agg")},
  "s2a_glm":  {"base":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-agg3","base"),
               "inv":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-seq3","inv"),
               "dom":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-seq3","dom"),
               "c":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-seq3","c")},
  "s2a_opus": {"base":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-agg3-opus48j","base"),
               "inv":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-seq3-opus48j","inv"),
               "dom":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-seq3-opus48j","dom"),
               "c":("<RESULTS_ROOT>/s2a_train_reports","jb-oc-seq3-opus48j","c")},
}

def load_gold(p):
    g = {}
    for r in csv.DictReader(open(p, encoding="gbk"), delimiter="\t"):
        g[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
    return g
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
    g5b = load_gold(G5B)
    sids[t] = [s for s in {k[0] for k in g5b} if stem.startswith(s) or s.startswith(stem)][0]

def calc(gold, exp):
    out = {}
    for fam, (root, ns, _) in exp.items():
        m = fp = fn = 0
        for t in TASKS:
            for rid in range(1,50):
                gg = gold.get((sids[t], rid))
                if gg is None: continue
                n = 0
                for i in (1,2,3):
                    f = Path(root)/t/"model_output"/f"{ns}__grant_audit__{t}__{fam}{i}"/"audit_report.csv"
                    if f.is_file():
                        row = rd(f).get(rid)
                        if row and row["judgment"].strip()=="不符合": n += 1
                m += n if gg=="不符合" else 3-n
                if gg=="不符合": fn += 3-n
                else: fp += n
        out[fam] = {"m": m, "acc": m/882, "FP": fp, "FN": fn}
    return out

g5a, g5b = load_gold(G5A), load_gold(G5B)
res = {}
NAMES = {"b6":"EXP-SEQ-B6", "aggmax":"EXP-AGGMAX", "s2a_glm":"EXP-SEQ-S2A (glm库)", "s2a_opus":"EXP-SEQ-S2A-OPUSJ (opus库)"}
for ekey, name in NAMES.items():
    a = calc(g5a, EXPS[ekey]); b = calc(g5b, EXPS[ekey])
    res[ekey] = {"v5_1129": a, "v5_1130": b}
    print("="*76)
    print("【%s】训练集 882 判定 (金标 v5_1129 → v5_1130)" % name)
    for fam in EXPS[ekey]:
        print("  %-4s %5.1f%% → %5.1f%% (%+.2fpp)   FP %d→%d FN %d→%d" % (
            fam, a[fam]["acc"]*100, b[fam]["acc"]*100, (b[fam]["acc"]-a[fam]["acc"])*100,
            a[fam]["FP"], b[fam]["FP"], a[fam]["FN"], b[fam]["FN"]))
    ba = sum(a[f]["m"] for f in EXPS[ekey] if f!="base")/(len(EXPS[ekey])-1)
    bb = sum(b[f]["m"] for f in EXPS[ekey] if f!="base")/(len(EXPS[ekey])-1)
    print("  改进轮均分: %.1f%% → %.1f%% | 改进−base: %+.2fpp → %+.2fpp" % (
        ba/882*100, bb/882*100, (ba/882-a["base"]["acc"])*100, (bb/882-b["base"]["acc"])*100))
    best5 = max(EXPS[ekey], key=lambda f: b[f]["acc"])
    print("  最优谱系 (v5_1130): %s" % best5)

out = Path("audit2_rubric/gold_audit/accuracy_v5_20261130.json")
out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print()
print("写出", out)
