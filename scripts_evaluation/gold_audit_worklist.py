#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gold_audit_worklist.py — 金标不完备性裁决工作单 + test4 同类反事实。

背景: 用户人工复核发现 EXP-SEQ-B6 的「误报」实为真缺陷(金标漏报)。
      若成立, 「改进轮净降精度」不成立, 反而是改进轮更强。

产出:
  A. batch6 争议条目工作单(36 条 (task,rule)) — 含模型给出的定位/原文/缺陷说明
  B. test4 同类争议条目工作单(含 agg 相对 seq/base 的多报条目)
  C. 两组实验的反事实精度曲线(裁决 K 条后的真实精度)
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

GOLD_CSV = Path("<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv")
PKG = Path("audit2_rubric/grant_pkg/grant_audit")
B6 = Path("results/grant_batch6_qwen38max/jb/dataset/grant_audit")
T4A = Path("results/grant_test4_agg/jb/dataset/grant_audit")
T4S = Path("results/grant_test4/with_harness/jb/dataset/grant_audit")
T4B = Path("results/grant_test4/without_harness/jb/dataset/grant_audit")
OUT = Path("audit2_rubric/gold_audit")
OUT.mkdir(parents=True, exist_ok=True)

B6_TASKS = ["task2", "task3", "task5", "task7", "task15", "task18"]
T4_TASKS = ["task9", "task13", "task16", "task20"]


def load_gold():
    gold = {}
    with open(GOLD_CSV, encoding="gbk", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
    return gold


def match_sid(gold, task):
    pdf = sorted((PKG / task / "task_folder").glob("*.pdf"))[0]
    stem = pdf.stem.replace("（", "_").replace("）", "_")
    sids = {k[0] for k in gold}
    c = [s for s in sids if stem.startswith(s) or s.startswith(stem)]
    if len(c) != 1:
        raise ValueError(f"{task} -> {c}")
    return c[0]


def read_report(path):
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r for r in csv.DictReader(f) if r.get("rule_id")}
        except UnicodeDecodeError:
            continue
    raise ValueError(path)


def cut(s, n=300):
    s = (s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------- batch6 ----------------
def build_b6(gold):
    FAMILIES = {
        "base": ("jb-oc-agg3", ["base1", "base2", "base3"]),
        "inv": ("jb-oc-seq3", ["inv1", "inv2", "inv3"]),
        "dom": ("jb-oc-seq3", ["dom1", "dom2", "dom3"]),
        "c": ("jb-oc-seq3", ["c1", "c2", "c3"]),
    }
    data = {}
    for t in B6_TASKS:
        for fam, (ns, labels) in FAMILIES.items():
            for lb in labels:
                f = B6 / t / "model_output" / f"{ns}__grant_audit__{t}__{lb}" / "audit_report.csv"
                if f.is_file():
                    data[(t, fam, lb)] = read_report(f)
    sids = {t: match_sid(gold, t) for t in B6_TASKS}

    def nf(t, fam, rid):
        ns, labels = FAMILIES[fam]
        return sum(1 for lb in labels
                   if (t, fam, lb) in data
                   and data[(t, fam, lb)].get(rid, {}).get("judgment", "").strip() == "不符合")

    rows = []
    for t in B6_TASKS:
        for rid in range(1, 50):
            g = gold.get((sids[t], rid))
            if g is None or g == "不符合":
                continue
            b, i, d, c = nf(t, "base", rid), nf(t, "inv", rid), nf(t, "dom", rid), nf(t, "c", rid)
            if d <= b and c <= b and i <= b:
                continue
            best = max([("inv", i), ("dom", d), ("c", c)], key=lambda x: x[1])[0]
            samp = None
            for lb in FAMILIES[best][1]:
                row = data.get((t, best, lb), {}).get(rid)
                if row and row["judgment"].strip() == "不符合":
                    samp = (best, lb, row)
                    break
            rows.append({
                "task": t, "rule_id": rid,
                "rule_text": data[(t, "base", "base1")].get(rid, {}).get("rule_text", ""),
                "base_nf": b, "inv_nf": i, "dom_nf": d, "c_nf": c,
                "gold": g,
                "sample_fam": samp[0] if samp else "", "sample_label": samp[1] if samp else "",
                "evidence_locator": samp[2].get("evidence_locator", "").strip() if samp else "",
                "evidence_text": samp[2].get("evidence_text", "").strip() if samp else "",
                "defect_detail": samp[2].get("defect_detail", "").strip() if samp else "",
                "verdict": "",   # ← 人工填: 金标正确 / 模型正确(金标漏报)
            })
    rows.sort(key=lambda x: (-(x["dom_nf"] - x["base_nf"]), x["task"], x["rule_id"]))
    return rows


def b6_stats(gold, rows, K):
    """裁决前 K 条为金标漏报后的 base / dom 真实精度"""
    FAMILIES = {"base": ("jb-oc-agg3", ["base1", "base2", "base3"]),
                "dom": ("jb-oc-seq3", ["dom1", "dom2", "dom3"])}
    n_total = len(B6_TASKS) * 3 * 49
    acc = {}
    for fam, (ns, labels) in FAMILIES.items():
        m = 0
        for t in B6_TASKS:
            sid = match_sid(gold, t)
            for rid in range(1, 50):
                g = gold.get((sid, rid))
                if g is None:
                    continue
                n_nf = 0
                for lb in labels:
                    f = B6 / t / "model_output" / f"{ns}__grant_audit__{t}__{lb}" / "audit_report.csv"
                    if f.is_file():
                        row = read_report(f).get(rid)
                        if row and row["judgment"].strip() == "不符合":
                            n_nf += 1
                gold_new = "不符合" if any(r["task"] == t and r["rule_id"] == rid for r in rows[:K]) else g
                if gold_new == "不符合":
                    m += n_nf
                else:
                    m += (3 - n_nf)
        acc[fam] = m / n_total
    return acc["base"], acc["dom"]


# ---------------- test4 ----------------
def build_t4(gold):
    GROUPS = {
        "agg": (T4A, "jb-oc-aggtest__grant_audit__{task}__{label}", ["lib1", "lib2", "lib3"]),
        "seq": (T4S, "jb-oc-libtest__grant_audit__{task}__{label}", ["lib1", "lib2", "lib3"]),
        "base": (T4B, "jb-oc-basetest__grant_audit__{task}__{label}", ["base1", "base2", "base3"]),
    }
    data = {}
    for t in T4_TASKS:
        for g, (root, tmpl, labels) in GROUPS.items():
            for lb in labels:
                f = root / t / "model_output" / tmpl.format(task=t, label=lb) / "audit_report.csv"
                if f.is_file():
                    data[(t, g, lb)] = read_report(f)
    sids = {t: match_sid(gold, t) for t in T4_TASKS}

    def nf(t, g, rid):
        root, tmpl, labels = GROUPS[g]
        return sum(1 for lb in labels
                   if (t, g, lb) in data
                   and data[(t, g, lb)].get(rid, {}).get("judgment", "").strip() == "不符合")

    rows = []
    for t in T4_TASKS:
        for rid in range(1, 50):
            g = gold.get((sids[t], rid))
            if g is None or g == "不符合":
                continue
            a, s, b = nf(t, "agg", rid), nf(t, "seq", rid), nf(t, "base", rid)
            if a <= b and a <= s:
                continue
            samp = None
            for lb in GROUPS["agg"][2]:
                row = data.get((t, "agg", lb), {}).get(rid)
                if row and row["judgment"].strip() == "不符合":
                    samp = row
                    break
            rows.append({
                "task": t, "rule_id": rid,
                "rule_text": data[(t, "agg", "lib1")].get(rid, {}).get("rule_text", ""),
                "agg_nf": a, "seq_nf": s, "base_nf": b, "gold": g,
                "evidence_locator": samp.get("evidence_locator", "").strip() if samp else "",
                "evidence_text": samp.get("evidence_text", "").strip() if samp else "",
                "defect_detail": samp.get("defect_detail", "").strip() if samp else "",
                "verdict": "",
            })
    rows.sort(key=lambda x: (-(x["agg_nf"] - x["base_nf"]), x["task"], x["rule_id"]))
    return rows


def t4_stats(gold, rows, K):
    GROUPS = {"agg": (T4A, "jb-oc-aggtest__grant_audit__{task}__{label}", ["lib1", "lib2", "lib3"]),
              "seq": (T4S, "jb-oc-libtest__grant_audit__{task}__{label}", ["lib1", "lib2", "lib3"]),
              "base": (T4B, "jb-oc-basetest__grant_audit__{task}__{label}", ["base1", "base2", "base3"])}
    n_total = len(T4_TASKS) * 3 * 49
    acc = {}
    for g, (root, tmpl, labels) in GROUPS.items():
        m = 0
        for t in T4_TASKS:
            sid = match_sid(gold, t)
            for rid in range(1, 50):
                gg = gold.get((sid, rid))
                if gg is None:
                    continue
                n_nf = 0
                for lb in labels:
                    f = root / t / "model_output" / tmpl.format(task=t, label=lb) / "audit_report.csv"
                    if f.is_file():
                        row = read_report(f).get(rid)
                        if row and row["judgment"].strip() == "不符合":
                            n_nf += 1
                gnew = "不符合" if any(r["task"] == t and r["rule_id"] == rid for r in rows[:K]) else gg
                m += n_nf if gnew == "不符合" else (3 - n_nf)
        acc[g] = m / n_total
    return acc


def main():
    gold = load_gold()
    b6 = build_b6(gold)
    t4 = build_t4(gold)

    # 工作单 CSV
    for name, rows, cols in [
        ("batch6_裁决工作单", b6, ["task", "rule_id", "rule_text", "base_nf", "inv_nf", "dom_nf", "c_nf",
                              "evidence_locator", "evidence_text", "defect_detail", "verdict"]),
        ("test4_裁决工作单", t4, ["task", "rule_id", "rule_text", "agg_nf", "seq_nf", "base_nf",
                               "evidence_locator", "evidence_text", "defect_detail", "verdict"]),
    ]:
        p = OUT / f"{name}.csv"
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({k: cut(str(r.get(k, "")), 1200) for k in cols})
        print(f"写出 {p} ({len(rows)} 条)")

    # 反事实曲线
    print("\n=== batch6 反事实(裁决前 K 条为金标漏报) ===")
    print(f"  {'K':>4}{'base真实精度':>14}{'dom真实精度':>14}{'dom−base':>11}")
    for K in [0, 4, 8, 12, 18, 24, len(b6)]:
        bm, dm = b6_stats(gold, b6, K)
        print(f"  {K:>4}{bm*100:>13.1f}%{dm*100:>13.1f}%{(dm-bm)*100:>+10.2f}pp")

    print("\n=== test4 反事实(裁决前 K 条为金标漏报) ===")
    print(f"  {'K':>4}{'base':>12}{'seq':>12}{'agg':>12}{'agg−base':>11}{'agg−seq':>11}")
    for K in [0, 3, 6, 9, 12, len(t4)]:
        a = t4_stats(gold, t4, K)
        print(f"  {K:>4}{a['base']*100:>11.1f}%{a['seq']*100:>11.1f}%{a['agg']*100:>11.1f}%"
              f"{(a['agg']-a['base'])*100:>+10.2f}pp{(a['agg']-a['seq'])*100:>+10.2f}pp")

    (OUT / "disputes.json").write_text(
        json.dumps({"batch6": b6, "test4": t4}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {OUT / 'disputes.json'}")


if __name__ == "__main__":
    main()
