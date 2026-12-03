#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""s2a_gold_v5.py — EXP-SEQ-S2A / EXP-SEQ-S2A-OPUSJ 训练集金标 v5 对齐 (含 v3 对照)。

报告: <RESULTS_ROOT>/s2a_train_reports/{task}/model_output/{dir}/audit_report.csv
实验一(无tag): base=jb-oc-agg3__..., inv/dom/c=jb-oc-seq3__...
实验二(opus48j): base=jb-oc-agg3-opus48j__..., inv/dom/c=jb-oc-seq3-opus48j__...
"""
import csv, json
from pathlib import Path

G3 = "<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv"
G5 = "audit2_rubric/gold_audit/gold_labels_v5_20261129.csv"
PKG = Path("audit2_rubric/grant_pkg/grant_audit")
ROOT = Path("<RESULTS_ROOT>/s2a_train_reports")
OUT = Path("audit2_rubric/gold_audit/s2a_gold_v5.json")
TASKS = ["task2","task3","task5","task7","task15","task18"]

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
        except UnicodeDecodeError:
            continue
    return {}

def sid_of(gold, task):
    pdf = sorted((PKG/task/"task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（","_").replace("）","_")
    return [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)][0]

EXP = {
    "s2a_glm":   {"base":"agg3", "fam":{"inv":"seq3","dom":"seq3","c":"seq3"}, "tag":""},
    "s2a_opus":  {"base":"agg3-opus48j", "fam":{"inv":"seq3-opus48j","dom":"seq3-opus48j","c":"seq3-opus48j"}, "tag":"_opus48j"},
}
FAMS = ["base","inv","dom","c"]

g3, g5 = load_gold(G3), load_gold(G5)
sids = {t: sid_of(g5, t) for t in TASKS}
# 预载报告
def dir_of(exp, fam, t, idx):
    e = EXP[exp]
    ns = e["base"] if fam == "base" else e["fam"][fam]
    lb = f"base{idx}" if fam == "base" else f"{fam}{idx}"
    return ROOT/t/"model_output"/f"jb-oc-{ns}__grant_audit__{t}__{lb}"

REP = {}
for exp in EXP:
    for fam in FAMS:
        for t in TASKS:
            for i in (1,2,3):
                d = dir_of(exp, fam, t, i)
                f = d/"audit_report.csv"
                if f.is_file():
                    REP[(exp,fam,t,i)] = rd(f)
missing = 6*3*4*2 - len(REP)
print("载入报告:", len(REP), "(缺", missing, ")")

def calc(gold, exp):
    out = {}
    for fam in FAMS:
        m = fp = fn = fails = judged = 0
        pertask = {}
        for t in TASKS:
            sid = sids[t]; tm = tt = 0
            for rid in range(1,50):
                gg = gold.get((sid, rid))
                if gg is None: continue
                n = sum(1 for i in (1,2,3) if (exp,fam,t,i) in REP
                        and REP[(exp,fam,t,i)].get(rid,{}).get("judgment","").strip()=="不符合")
                judged += 3; fails += n
                hit = n if gg=="不符合" else 3-n
                m += hit; tm += hit; tt += 3
                if gg=="不符合": fn += 3-n
                else: fp += n
            pertask[t] = (tm, tt)
        N = 882
        out[fam] = {"m":m, "n":N, "acc":m/N, "FP":fp, "FN":fn, "fail_rate":fails/judged, "pertask":pertask}
    return out

res = {}
for exp in EXP:
    for tag, gold in [("v3", g3), ("v5", g5)]:
        res[f"{exp}_{tag}"] = calc(gold, exp)

print()
print("="*86)
for exp, name in [("s2a_glm","EXP-SEQ-S2A (judge=glm)"), ("s2a_opus","EXP-SEQ-S2A-OPUSJ (judge=opus)")]:
    print(f"【{name}】训练集 882 判定")
    print("  %-5s %8s %10s %9s %8s %6s" % ("族","v3","v5","变化","FP(v5)","FN(v5)"))
    for fam in FAMS:
        a3 = res[f"{exp}_v3"][fam]; a5 = res[f"{exp}_v5"][fam]
        print("  %-5s %5.1f%%  →  %5.1f%%  (%+.2fpp)   v5 FP=%-3d FN=%-3d" % (
            fam, a3["acc"]*100, a5["acc"]*100, (a5["acc"]-a3["acc"])*100, a5["FP"], a5["FN"]))
    b3 = res[f"{exp}_v3"]["base"]; b5 = res[f"{exp}_v5"]["base"]
    best3 = max(FAMS, key=lambda f: res[f"{exp}_v3"][f]["acc"])
    best5 = max(FAMS, key=lambda f: res[f"{exp}_v5"][f]["acc"])
    imp5 = sum(res[f"{exp}_v5"][f]["m"] for f in ("inv","dom","c"))/3
    print("  最优: v3=%s → v5=%s | 改进轮均分(v5) %.1f%% − base %.1f%% = %+.2fpp" % (
        best3, best5, imp5/882*100, b5["acc"]*100, (imp5/882-b5["acc"])*100))
    # 逐 task 最优归属
    wins = {f:0 for f in FAMS}
    for t in TASKS:
        best_f = max(FAMS, key=lambda f: res[f"{exp}_v5"][f]["pertask"][t][0]/res[f"{exp}_v5"][f]["pertask"][t][1])
        wins[best_f] += 1
    print("  逐 task 最优归属 (v5): " + " ".join(f"{f}:{wins[f]}" for f in FAMS))
    print()

Path(OUT).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("写出", OUT)
