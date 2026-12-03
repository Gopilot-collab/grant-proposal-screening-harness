# -*- coding: utf-8 -*-
"""vote_detail.py — test4 三票细节分析：每个 task × 组，49 规则的三票判定模式分解 + 多数票精度。"""
import json
from pathlib import Path
from collections import Counter

REPORTS = Path("<REPO_ROOT>/results/grant_test4_libharness")
GOLD_CSV = Path("<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv")
PKG = Path("<REPO_ROOT>/audit2_rubric/grant_pkg/grant_audit")
OUT = Path("<REPO_ROOT>/audit2_rubric/test4_check")

TASKS = ["task9", "task13", "task16", "task20"]
LABELS = {"base": ["base1", "base2", "base3"], "lib": ["lib1", "lib2", "lib3"]}
PREFIX = {"base": "jb-oc-basetest__grant_audit__", "lib": "jb-oc-libtest__grant_audit__"}


def load_gold():
    import csv
    gold = {}
    with open(GOLD_CSV, encoding="gbk", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
    return gold


def norm_stem(p):
    return p.stem.replace("（", "_").replace("）", "_")


def match_sample_id(gold, pdf):
    stem = norm_stem(pdf)
    cands = [sid for (sid, _r) in {(k[0], 0) for k in gold}
             if stem.startswith(sid) or sid.startswith(stem)]
    assert len(cands) == 1, f"{pdf.name}: {cands}"
    return cands[0]


def read_report(path):
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            import csv
            with open(path, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r["judgment"].strip()
                        for r in csv.DictReader(f) if r.get("rule_id")}
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ValueError(path)


def main():
    gold = load_gold()
    sids = {}
    for t in TASKS:
        pdf = sorted((PKG / t / "task_folder").glob("*.pdf"))[0]
        sids[t] = match_sample_id(gold, pdf)

    result = {}
    print("=== 三票判定模式分解（每 task × 组 × 49 规则） ===")
    print(f"{'task':<8}{'组':<6}{'3:0符合':>8}{'3:0不符':>9}{'2:1→符合':>9}{'2:1→不符':>9}{'一致率':>7}{'多数票精度':>10}")
    for t in TASKS:
        for rt in ("base", "lib"):
            reps = [read_report(REPORTS / t / "model_output" / (PREFIX[rt] + t + "__" + lbl) / "audit_report.csv")
                    for lbl in LABELS[rt]]
            pat = Counter()
            maj_ok = 0
            split_rules = []
            for rid in range(1, 50):
                votes = [rep.get(rid) for rep in reps]
                c = Counter(votes)
                top, n = c.most_common(1)[0]
                if n == 3:
                    pat["3:0" + top] += 1
                else:
                    pat["2:1" + top] += 1
                    split_rules.append(rid)
                g = gold.get((sids[t], rid))
                if top == g:
                    maj_ok += 1
            unan = pat["3:0符合"] + pat["3:0不符合"]
            # 每票单独精度
            per_acc = []
            for rep in reps:
                per_acc.append(sum(1 for rid in range(1, 50) if rep.get(rid) == gold.get((sids[t], rid))))
            result[f"{t}_{rt}"] = {
                "pattern": dict(pat), "unan": unan, "maj_acc": maj_ok / 49,
                "split_rules": split_rules,
                "per_vote_acc": per_acc,
            }
            print(f"{t:<8}{rt:<6}{pat['3:0符合']:>8}{pat['3:0不符合']:>9}"
                  f"{pat['2:1符合']:>9}{pat['2:1不符合']:>9}"
                  f"{unan/49:>6.0%}{maj_ok/49:>10.1%}")

    print("\n=== 每一票的单独精度（x/49） ===")
    for t in TASKS:
        for rt in ("base", "lib"):
            accs = result[f"{t}_{rt}"]["per_vote_acc"]
            print(f"  {t:<8}{rt:<6}" + "  ".join(f"{lbl}={a}/49 ({a/49:.1%})"
                  for lbl, a in zip(LABELS[rt], accs)))

    print("\n=== 2:1 分裂的规则号 ===")
    for t in TASKS:
        for rt in ("base", "lib"):
            sr = result[f"{t}_{rt}"]["split_rules"]
            print(f"  {t:<8}{rt:<6}{sr}")

    (OUT / "vote_detail.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已写入 {OUT}/vote_detail.json")


if __name__ == "__main__":
    main()
