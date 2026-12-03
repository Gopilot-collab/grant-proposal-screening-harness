#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""final_summary.py — 三个实验的 v3(原始金标) / v4(复核修正) 双口径最终汇总。"""
import csv, json
from pathlib import Path

PKG = Path("audit2_rubric/grant_pkg/grant_audit")
G3 = "<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv"
G4 = "audit2_rubric/gold_audit/gold_labels_v4_20261124.csv"

def load_gold(p):
    g = {}
    for r in csv.DictReader(open(p, encoding="gbk"), delimiter="\t"):
        g[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
    return g

def rd(p):
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(p, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r for r in csv.DictReader(f) if r.get("rule_id")}
        except UnicodeDecodeError:
            continue
    return {}

def sid_of(gold, task):
    pdf = sorted((PKG / task / "task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（", "_").replace("）", "_")
    return [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)][0]

def calc(gold, groups, tasks, changed=None):
    changed = changed or set()
    out = {}
    for g, (root, tmpl, labs) in groups.items():
        m = fp = fn = tp = fails = judged = 0
        pertask = {}
        for t in tasks:
            sid = sid_of(gold, t); tm = tt = 0
            for rid in range(1, 50):
                gg = gold.get((sid, rid))
                if gg is None: continue
                n = 0
                for lb in labs:
                    f = Path(root) / t / "model_output" / tmpl.format(task=t, label=lb) / "audit_report.csv"
                    if f.is_file():
                        row = rd(f).get(rid)
                        if row and row["judgment"].strip() == "不符合": n += 1
                gnew = "不符合" if (t, rid) in changed else gg
                hit = n if gnew == "不符合" else (3 - n)
                m += hit; tm += hit; tt += 3
                if gnew == "不符合":
                    tp += n; fn += 3 - n
                else:
                    fp += n
                fails += n; judged += 3
            pertask[t] = (tm, tt)
        n = len(tasks) * 3 * 49
        out[g] = {"m": m, "n": n, "acc": m/n, "FP": fp, "FN": fn, "TP": tp,
                  "fail_rate": fails/judged, "pertask": pertask}
    return out

# ---- batch6 争议条目 (36 条, 全部裁决为金标漏报) ----
disp = list(csv.DictReader(open("audit2_rubric/gold_audit/batch6_裁决工作单.csv", encoding="utf-8-sig")))
b6_changed = {(r["task"], int(r["rule_id"])) for r in disp if r.get("verdict") == "model"}
print("batch6 裁决为模型对的条目:", len(b6_changed), "/", len(disp))

# ---- test4 争议条目 (21 条, 已裁决 14 条模型对) ----
t4disp = list(csv.DictReader(open("audit2_rubric/gold_audit/test4_seq_vs_base_裁决工作单.csv", encoding="utf-8-sig")))
t4_changed = {(r["task"], int(r["rule_id"])) for r in t4disp if r.get("verdict") == "model"}
print("test4 裁决为模型对的条目:", len(t4_changed), "/", len(t4disp))

T4 = {"agg":("results/grant_test4_agg/jb/dataset/grant_audit","jb-oc-aggtest__grant_audit__{task}__{label}",["lib1","lib2","lib3"]),
      "seq":("results/grant_test4/with_harness/jb/dataset/grant_audit","jb-oc-libtest__grant_audit__{task}__{label}",["lib1","lib2","lib3"]),
      "base":("results/grant_test4/without_harness/jb/dataset/grant_audit","jb-oc-basetest__grant_audit__{task}__{label}",["base1","base2","base3"])}
T4T = ["task9","task13","task16","task20"]
B6 = {"base":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-agg3__grant_audit__{task}__{label}",["base1","base2","base3"]),
      "dom":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-seq3__grant_audit__{task}__{label}",["dom1","dom2","dom3"]),
      "inv":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-seq3__grant_audit__{task}__{label}",["inv1","inv2","inv3"]),
      "c":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-seq3__grant_audit__{task}__{label}",["c1","c2","c3"])}
B6T = ["task2","task3","task5","task7","task15","task18"]

g3 = load_gold(G3); g4 = load_gold(G4)
res = {}
print("\n" + "=" * 88)
print("最终汇总：v3 原始金标口径 vs v4 复核修正口径")
print("=" * 88)

print("\n【实验一】EXP-SEQ-B6（seq 模式 · 训练集内 6 标书 · 882 判定）")
r3 = calc(g3, B6, B6T); r4 = calc(g3, B6, B6T, b6_changed)
for g in ["base", "inv", "dom", "c"]:
    print(f"  {g:<5} v3 {r3[g]['acc']*100:5.1f}%  →  修正 {r4[g]['acc']*100:5.1f}%   ({(r4[g]['acc']-r3[g]['acc'])*100:+.2f}pp)")
print(f"  最优: v3 = {max(r3, key=lambda k: r3[k]['acc'])} | 修正后 = {max(r4, key=lambda k: r4[k]['acc'])}")
res["batch6_v3"] = {g: {k: v for k, v in r3[g].items() if k != "pertask"} for g in r3}
res["batch6_fix"] = {g: {k: v for k, v in r4[g].items() if k != "pertask"} for g in r4}

print("\n【实验二】EXP-TEST4-AGG（跨任务迁移 4 新标书 · 588 判定）")
a3 = calc(g3, T4, T4T); a4 = calc(g4, T4, T4T)
for g in ["base", "seq", "agg"]:
    print(f"  {g:<5} v3 {a3[g]['acc']*100:5.1f}%  →  v4 {a4[g]['acc']*100:5.1f}%   ({(a4[g]['acc']-a3[g]['acc'])*100:+.2f}pp)   FP={a4[g]['FP']} FN={a4[g]['FN']}")
print(f"  v4: seq−base {(a4['seq']['acc']-a4['base']['acc'])*100:+.2f}pp | seq−agg {(a4['seq']['acc']-a4['agg']['acc'])*100:+.2f}pp | agg−base {(a4['agg']['acc']-a4['base']['acc'])*100:+.2f}pp")
print("\n  逐任务 (v4):")
for t in T4T:
    row = [a4[g]['pertask'][t][0]/a4[g]['pertask'][t][1]*100 for g in ["base", "seq", "agg"]]
    print(f"    {t:<8} base {row[0]:5.1f}%  seq {row[1]:5.1f}%  agg {row[2]:5.1f}%   seq−base {row[1]-row[0]:+5.1f}pp")
res["test4_v3"] = {g: {k: v for k, v in a3[g].items() if k != "pertask"} for g in a3}
res["test4_v4"] = {g: {k: v for k, v in a4[g].items() if k != "pertask"} for g in a4}
res["test4_v4_pertask"] = {g: a4[g]["pertask"] for g in a4}
Path("audit2_rubric/gold_audit/final_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print("\n写出 audit2_rubric/gold_audit/final_summary.json")
