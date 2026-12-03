# -*- coding: utf-8 -*-
"""consistency_metrics.py — 按【三票一致性 + 漏判优先】口径评估 test4 与 batch6。

评价口径（用户定义）：
  1. 三票一致性：同一 task 的 3 次 rollout 对同一条规则判定是否完全一致
     - 全体 49 条上的三票全一致率
     - 金标为「不符合」（真实缺陷）的规则上的三票全一致率 ← 决定漏判风险
  2. 漏判优先：误报（FP）可接受，漏判（FN）越少越好
     - 以 3 票多数为最终判定，计算 FN / FP / 召回

输出：audit2_rubric/test4_check/consistency_metrics.json
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

GOLD_CSV = Path("<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv")
PKG = Path(__file__).resolve().parent.parent / "grant_pkg" / "grant_audit"
ROOT = Path(__file__).resolve().parent.parent.parent
OUT = Path(__file__).resolve().parent.parent / "test4_check"
OUT.mkdir(exist_ok=True)

T4_ROOT = ROOT / "results" / "grant_test4"
B6_ROOT = ROOT / "results" / "grant_batch6_qwen38max" / "jb" / "dataset" / "grant_audit"


def load_gold() -> dict:
    gold = {}
    with open(GOLD_CSV, encoding="gbk", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
    return gold


GOLD = load_gold()
SIDS = {k[0] for k in GOLD}


def norm(p: Path) -> str:
    return p.stem.replace("（", "_").replace("）", "_")


def match(task: str) -> str | None:
    pdfs = sorted((PKG / task / "task_folder").glob("*.pdf"))
    if not pdfs:
        return None
    stem = norm(pdfs[0])
    cands = [s for s in SIDS if stem.startswith(s) or s.startswith(stem)]
    if len(cands) != 1:
        raise ValueError(f"{task}: sample_id 匹配不唯一 -> {cands}")
    return cands[0]


def read_rep(path: Path) -> dict[int, str] | None:
    if not path.is_file():
        return None
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r["judgment"].strip()
                        for r in csv.DictReader(f) if r.get("rule_id")}
        except (UnicodeDecodeError, UnicodeError):
            continue
    return None


def t4_rep(group: str, task: str, label: str) -> dict[int, str] | None:
    ns = "jb-oc-libtest" if group == "with_harness" else "jb-oc-basetest"
    p = (T4_ROOT / group / "jb" / "dataset" / "grant_audit" / task / "model_output"
         / f"{ns}__grant_audit__{task}__{label}" / "audit_report.csv")
    return read_rep(p)


def b6_rep(task: str, label: str) -> dict[int, str] | None:
    d = B6_ROOT / task / "model_output"
    if not d.is_dir():
        return None
    for cand in sorted(d.glob(f"*__{label}")):
        r = read_rep(cand / "audit_report.csv")
        if r:
            return r
    return None


def analyze(repfn, tasks: list[str], groups: dict[str, list[str]], label_of) -> dict:
    out = {}
    for gname, labels in groups.items():
        unan = tot = unan_d = tot_d = 0
        fn = fp = tp = 0
        per = {}
        for task in tasks:
            sid = match(task)
            reps = [repfn(gname, task, l) if label_of else repfn(task, l) for l in labels]
            if sid is None or any(r is None for r in reps):
                continue
            u = n = ud = nd = 0
            for rid in range(1, 50):
                gv = GOLD.get((sid, rid))
                if gv is None:
                    continue
                js = [r.get(rid) for r in reps]
                n += 1
                if len(set(js)) == 1:
                    u += 1
                if gv == "不符合":
                    nd += 1
                    if len(set(js)) == 1:
                        ud += 1
                maj = "不符合" if js.count("不符合") >= 2 else "符合"
                if gv == "不符合":
                    if maj == "符合":
                        fn += 1
                    else:
                        tp += 1
                elif maj == "不符合":
                    fp += 1
            per[task] = {"unan": u, "n": n, "unan_defect": ud, "n_defect": nd}
            unan += u; tot += n; unan_d += ud; tot_d += nd
        out[gname] = {
            "unan": unan, "tot": tot, "unan_rate": unan / tot if tot else 0,
            "unan_defect": unan_d, "tot_defect": tot_d,
            "unan_defect_rate": unan_d / tot_d if tot_d else 0,
            "fn": fn, "fp": fp, "tp": tp,
            "recall": tp / (tp + fn) if (tp + fn) else 0,
            "per_task": per,
        }
    return out


def main() -> None:
    TASKS4 = ["task9", "task13", "task16", "task20"]
    G4 = {"加 harness": ("with_harness", ["lib1", "lib2", "lib3"]),
          "不加 harness": ("without_harness", ["base1", "base2", "base3"])}
    r4 = {}
    for gname, (gkey, labels) in G4.items():
        unan = tot = unan_d = tot_d = 0
        fn = fp = tp = 0
        per = {}
        for task in TASKS4:
            sid = match(task)
            reps = [t4_rep(gkey, task, l) for l in labels]
            if any(r is None for r in reps):
                print(f"  [warn] {gname}/{task} 报告缺失")
                continue
            u = n = ud = nd = 0
            for rid in range(1, 50):
                gv = GOLD.get((sid, rid))
                if gv is None:
                    continue
                js = [r.get(rid) for r in reps]
                n += 1
                if len(set(js)) == 1:
                    u += 1
                if gv == "不符合":
                    nd += 1
                    if len(set(js)) == 1:
                        ud += 1
                maj = "不符合" if js.count("不符合") >= 2 else "符合"
                if gv == "不符合":
                    if maj == "符合":
                        fn += 1
                    else:
                        tp += 1
                elif maj == "不符合":
                    fp += 1
            per[task] = {"unan": u, "n": n, "unan_defect": ud, "n_defect": nd}
            unan += u; tot += n; unan_d += ud; tot_d += nd
        r4[gname] = {
            "unan": unan, "tot": tot, "unan_rate": unan / tot,
            "unan_defect": unan_d, "tot_defect": tot_d, "unan_defect_rate": unan_d / tot_d,
            "fn": fn, "fp": fp, "tp": tp, "recall": tp / (tp + fn), "per_task": per,
        }

    TASKS6 = ["task2", "task3", "task5", "task7", "task15", "task18"]
    G6 = {"base": ["base1", "base2", "base3"], "inv": ["inv1", "inv2", "inv3"],
          "dom": ["dom1", "dom2", "dom3"], "c": ["c1", "c2", "c3"]}
    r6 = analyze(b6_rep, TASKS6, G6, False)

    def show(title, res, keys):
        print("=" * 84)
        print(title)
        print("=" * 84)
        for g in keys:
            v = res[g]
            print(f"  {g:<14} 三票一致 {v['unan']}/{v['tot']} = {v['unan_rate']:.1%} | "
                  f"真实缺陷上一致 {v['unan_defect']}/{v['tot_defect']} = {v['unan_defect_rate']:.1%}")
            print(f"  {'':<14} 漏判 FN={v['fn']}  误报 FP={v['fp']}  真实缺陷捕获 {v['tp']}  召回 {v['recall']:.1%}")

    show("test4 —— 三票一致性 + 漏判优先", r4, list(G4))
    w, b = r4["加 harness"], r4["不加 harness"]
    print(f"\n  Δ 三票一致性 {(w['unan_rate']-b['unan_rate'])*100:+.1f}pp | "
          f"Δ 真实缺陷上一致性 {(w['unan_defect_rate']-b['unan_defect_rate'])*100:+.1f}pp | "
          f"Δ 漏判 {w['fn']-b['fn']:+d} | Δ 召回 {(w['recall']-b['recall'])*100:+.1f}pp")
    print("\n  逐任务三票一致性：")
    for t in TASKS4:
        pw, pb = w["per_task"][t], b["per_task"][t]
        print(f"    {t:<8} 加 {pw['unan']}/{pw['n']} = {pw['unan']/pw['n']:.1%}   "
              f"不加 {pb['unan']}/{pb['n']} = {pb['unan']/pb['n']:.1%}   "
              f"Δ {(pw['unan']/pw['n']-pb['unan']/pb['n'])*100:+.1f}pp")

    show("\nbatch6 —— 同一口径", r6, list(G6))
    bb, cc = r6["base"], r6["c"]
    print(f"\n  base vs c: Δ 三票一致 {(cc['unan_rate']-bb['unan_rate'])*100:+.1f}pp | "
          f"Δ 真实缺陷上一致 {(cc['unan_defect_rate']-bb['unan_defect_rate'])*100:+.1f}pp | "
          f"Δ 漏判 {cc['fn']-bb['fn']:+d} | Δ 召回 {(cc['recall']-bb['recall'])*100:+.1f}pp")

    payload = {"test4": r4, "batch6": r6}
    (OUT / "consistency_metrics.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {OUT/'consistency_metrics.json'}")


if __name__ == "__main__":
    main()
