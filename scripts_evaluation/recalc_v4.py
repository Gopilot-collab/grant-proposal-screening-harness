import csv, json
from pathlib import Path
from collections import defaultdict

GOLD_V4 = Path("audit2_rubric/gold_audit/gold_labels_v4_20261124.csv")
def load_gold(p):
    g={}
    enc = "gbk"
    for r in csv.DictReader(p.open(encoding=enc), delimiter="\t"):
        g[(r["sample_id"].strip(), int(r["rule_id"]))]=r["gold_label"].strip()
    return g
def rd(p):
    for enc in ("utf-8-sig","utf-8","gbk"):
        try:
            with open(p,encoding=enc,newline="") as f:
                return {int(r["rule_id"]):r for r in csv.DictReader(f) if r.get("rule_id")}
        except UnicodeDecodeError: continue
    return {}
def sid_of(gold,task):
    pdf=sorted((Path("audit2_rubric/grant_pkg/grant_audit")/task/"task_folder").glob("*.pdf"))[0]
    stem=pdf.stem.replace("（","_").replace("）","_")
    return [s for s in {k[0] for k in gold} if stem.startswith(s) or s.startswith(stem)][0]

# ---- test4: 三组 ----
T4={"agg":("results/grant_test4_agg/jb/dataset/grant_audit","jb-oc-aggtest__grant_audit__{task}__{label}",["lib1","lib2","lib3"]),
    "seq":("results/grant_test4/with_harness/jb/dataset/grant_audit","jb-oc-libtest__grant_audit__{task}__{label}",["lib1","lib2","lib3"]),
    "base":("results/grant_test4/without_harness/jb/dataset/grant_audit","jb-oc-basetest__grant_audit__{task}__{label}",["base1","base2","base3"])}
T4T=["task9","task13","task16","task20"]
# ---- batch6: base vs dom ----
B6F={"base":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-agg3__grant_audit__{task}__{label}",["base1","base2","base3"]),
     "dom":("results/grant_batch6_qwen38max/jb/dataset/grant_audit","jb-oc-seq3__grant_audit__{task}__{label}",["dom1","dom2","dom3"])}
B6T=["task2","task3","task5","task7","task15","task18"]

def calc(gold, groups, tasks):
    out={}
    for g,(root,tmpl,labs) in groups.items():
        m=0; fp=0; fn=0; tp=0; fails=0; judged=0
        pertask={}
        for t in tasks:
            sid=sid_of(gold,t); tm=0; tt=0
            for rid in range(1,50):
                gg=gold.get((sid,rid))
                if gg is None: continue
                n_nf=0
                for lb in labs:
                    f=Path(root)/t/"model_output"/tmpl.format(task=t,label=lb)/"audit_report.csv"
                    if f.is_file():
                        row=rd(f).get(rid)
                        if row and row["judgment"].strip()=="不符合": n_nf+=1
                m += n_nf if gg=="不符合" else (3-n_nf)
                tm += n_nf if gg=="不符合" else (3-n_nf); tt+=3
                if gg=="不符合":
                    tp+=n_nf; fn+=3-n_nf
                else:
                    fp+=n_nf
                fails+=n_nf; judged+=3
            pertask[t]=(tm,tt)
        out[g]={"m":m,"n":len(tasks)*3*49,"acc":m/(len(tasks)*3*49),"FP":fp,"FN":fn,"TP":tp,
                "fail_rate":fails/judged if judged else 0,"pertask":pertask}
    return out

g3=load_gold(Path("<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv"))
g4=load_gold(GOLD_V4)

print("="*84)
print("=== test4 三组 · 金标 v3 vs v4 ===")
print("="*84)
a3=calc(g3,T4,T4T); a4=calc(g4,T4,T4T)
print(f"  {'组':<8}{'v3':>12}{'v4':>12}{'变化':>10}")
for g in ["base","seq","agg"]:
    print(f"  {g:<8}{a3[g]['m']}/{a3[g]['n']}={a3[g]['acc']*100:5.1f}%{a4[g]['m']}/{a4[g]['n']}={a4[g]['acc']*100:5.1f}%"
          f"{(a4[g]['acc']-a3[g]['acc'])*100:+9.2f}pp")
print(f"\n  v4: seq−base = {(a4['seq']['acc']-a4['base']['acc'])*100:+.2f}pp")
print(f"  v4: seq−agg  = {(a4['seq']['acc']-a4['agg']['acc'])*100:+.2f}pp")
print(f"  v4: agg−base = {(a4['agg']['acc']-a4['base']['acc'])*100:+.2f}pp")
print(f"\n  v4 FP/FN: base FP={a4['base']['FP']} FN={a4['base']['FN']} | seq FP={a4['seq']['FP']} FN={a4['seq']['FN']} | agg FP={a4['agg']['FP']} FN={a4['agg']['FN']}")
print(f"  v4 不符合率: base {a4['base']['fail_rate']*100:.1f}% | seq {a4['seq']['fail_rate']*100:.1f}% | agg {a4['agg']['fail_rate']*100:.1f}%")

print("\n=== test4 逐任务 (v4) ===")
print(f"  {'任务':<8}{'base':>10}{'seq':>10}{'agg':>10}{'seq−base':>11}")
for t in T4T:
    row=[a4[g]['pertask'][t][0]/a4[g]['pertask'][t][1]*100 for g in ["base","seq","agg"]]
    print(f"  {t:<8}{row[0]:>9.1f}%{row[1]:>9.1f}%{row[2]:>9.1f}%{row[1]-row[0]:>+10.1f}pp")

print("\n"+"="*84)
print("=== batch6 base vs dom (金标 v3, 该实验的金标未修订) ===")
print("="*84)
b6=calc(g3,B6F,B6T)
for g in ["base","dom"]:
    print(f"  {g:<6}{b6[g]['m']}/{b6[g]['n']} = {b6[g]['acc']*100:.1f}%   FP={b6[g]['FP']} FN={b6[g]['FN']}")
print(f"  dom − base = {(b6['dom']['acc']-b6['base']['acc'])*100:+.2f}pp  (复核修正后口径)")
print(f"  原始金标口径: base 79.8% vs dom 76.4% = -3.40pp")

out={"test4_v3":{g:{k:v for k,v in a3[g].items() if k!="pertask"} for g in a3},
     "test4_v4":{g:{k:v for k,v in a4[g].items() if k!="pertask"} for g in a4},
     "test4_v4_pertask":{g:a4[g]["pertask"] for g in a4},
     "batch6":{g:{k:v for k,v in b6[g].items() if k!="pertask"} for g in b6}}
Path("audit2_rubric/gold_audit/accuracy_v4.json").write_text(json.dumps(out,ensure_ascii=False,indent=1),encoding="utf-8")
print("\n写出 audit2_rubric/gold_audit/accuracy_v4.json")
