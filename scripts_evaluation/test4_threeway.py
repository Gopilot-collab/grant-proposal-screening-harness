# -*- coding: utf-8 -*-
"""test4_threeway.py — agg / seq / baseline 三方对照分析。

三组严格对齐（同 4 任务 task9/13/16/20、同 3 次 rollout、同 solver qwen3.8-max、同数据集）:
  A "agg_harness"  : jb-oc-aggtest__<task>__lib1-3    (agg 模式 EXP-AGGMAX 学到的 harness)
  B "seq_harness"  : jb-oc-libtest__<task>__lib1-3    (seq 模式学到的 harness, 既有基线)
  C "no_harness"   : jb-oc-basetest__<task>__base1-3  (v0 空占位 harness, 既有基线)

指标口径与 test4_compare.py 完全一致（金标 v3, sample_id 双向唯一前缀匹配）:
  1. 汇总表: 金标精度 / T1六条 / 不符合率 / FP / FN / 召回 / 精度
  2. 逐规则 delta: 49 条规则上三组的不符合率差
  3. 逐报告配对: 同 (task, rollout序) 上各组判定一致率
  4. 判定转移矩阵: agg vs no_harness 的 符合/不符合 转移

注意判分模型差异:
  agg 组由 qwen3.8-max 判分; seq/no_harness 基线由 qwen3.7-plus 判分。
  金标匹配指标（判对/总判定）跨判分模型可比（判分模型只决定"报告判定是否满足规则要求"）;
  严格同口径对照见 test4_threeway_samejudge.py。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

GOLD_CSV = Path("<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv")
PKG = Path(__file__).resolve().parent.parent / "grant_pkg" / "grant_audit"
ROOT_SEQ = Path(__file__).resolve().parent.parent.parent / "results" / "grant_test4"
ROOT_AGG = Path(__file__).resolve().parent.parent.parent / "results" / "grant_test4_agg"
OUT_DIR = Path(__file__).resolve().parent.parent / "test4_check"
OUT_DIR.mkdir(exist_ok=True)

TASKS = ["task9", "task13", "task16", "task20"]
T1_RULES = {1, 7, 21, 23, 26, 28}

# 组 -> (根目录, 目录名模板, labels)
GROUPS = {
    "agg_harness": (ROOT_AGG, "jb-oc-aggtest__grant_audit__{task}__{label}", ["lib1", "lib2", "lib3"]),
    "seq_harness": (ROOT_SEQ / "with_harness", "jb-oc-libtest__grant_audit__{task}__{label}", ["lib1", "lib2", "lib3"]),
    "no_harness": (ROOT_SEQ / "without_harness", "jb-oc-basetest__grant_audit__{task}__{base}", ["base1", "base2", "base3"]),
}
LABEL_KEY = {"agg_harness": "lib", "seq_harness": "lib", "no_harness": "base"}


def load_gold() -> dict:
    gold = {}
    with open(GOLD_CSV, encoding="gbk", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
    return gold


def norm_stem(p: Path) -> str:
    return p.stem.replace("（", "_").replace("）", "_")


def match_sample_id(gold: dict, pdf: Path) -> str:
    stem = norm_stem(pdf)
    sids = {k[0] for k in gold}
    cands = [sid for sid in sids if stem.startswith(sid) or sid.startswith(stem)]
    if len(cands) != 1:
        raise ValueError(f"sample_id 匹配不唯一: {pdf.name} -> {cands}")
    return cands[0]


def find_pdf(task: str) -> Path:
    pdfs = sorted((PKG / task / "task_folder").glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(f"{task}: task_folder 下无 PDF")
    return pdfs[0]


def read_report(path: Path) -> dict[int, str]:
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r["judgment"].strip()
                        for r in csv.DictReader(f) if r.get("rule_id")}
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ValueError(f"无法解码报告: {path}")


def find_report(group: str, task: str, label: str) -> Path | None:
    root, tmpl, _ = GROUPS[group]
    flat = tmpl.format(task=task, label=label, base=label)
    d = root / "jb" / "dataset" / "grant_audit" / task / "model_output" / flat
    f = d / "audit_report.csv"
    if f.is_file():
        return f
    mo = root / "jb" / "dataset" / "grant_audit" / task / "model_output"
    if mo.is_dir():
        for cand in sorted(mo.glob(f"*__{label}")):
            if (cand / "audit_report.csv").is_file():
                return cand / "audit_report.csv"
    return None


def load_group(group: str) -> list[dict]:
    out = []
    for task in TASKS:
        for label in GROUPS[group][2]:
            f = find_report(group, task, label)
            if f:
                out.append({"task": task, "label": label, "rep": read_report(f), "path": str(f)})
    return out


def stats(rows: list[dict], gold: dict, task_sid: dict) -> dict:
    """口径与 test4_compare.py 完全一致:
    gold_match = 报告判定与金标相同的条数 (符合/不符合都算对)
    gold_total = 有金标的判定条数 (12 报告 x 49 规则 = 588)
    FP/FN/召回/精度 是相对"不符合"这一类的二分类口径。
    """
    gm = gt = 0          # gold_match / gold_total
    t1m = t1t = 0
    fails = judged = 0
    tp = fp = fn = 0
    for r in rows:
        sid = task_sid[r["task"]]
        for rid in range(1, 50):
            g = gold.get((sid, rid))
            if g is None:
                continue
            gt += 1
            s = r["rep"].get(rid)
            if s is not None:
                judged += 1
                if s == "不符合":
                    fails += 1
            if s == g:
                gm += 1
            # 二分类 (以"不符合"为正类)
            if g == "不符合":
                if s == "不符合":
                    tp += 1
                else:
                    fn += 1
            else:
                if s == "不符合":
                    fp += 1
            if rid in T1_RULES:
                t1t += 1
                if s == g:
                    t1m += 1
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    return {
        "n_reports": len(rows),
        "gold_match": gm, "gold_total": gt,
        "gold_acc": gm / gt if gt else 0.0,
        "t1_match": t1m, "t1_total": t1t,
        "t1_acc": t1m / t1t if t1t else 0.0,
        "fail_count": fails, "judged_count": judged,
        "fail_rate": fails / judged if judged else 0.0,
        "TP": tp, "FP": fp, "FN": fn,
        "recall": rec, "precision": prec,
    }


def main() -> None:
    gold = load_gold()
    print(f"金标 v3 载入: {len(gold)} 条")

    task_sid = {}
    for task in TASKS:
        task_sid[task] = match_sample_id(gold, find_pdf(task))
        print(f"  {task} -> {task_sid[task]}")

    data = {}
    for group in GROUPS:
        rows = load_group(group)
        data[group] = rows
        print(f"{group}: 载入 {len(rows)} 份报告")

    print("\n" + "=" * 90)
    print("1. 三方汇总")
    print("=" * 90)
    S = {g: stats(data[g], gold, task_sid) for g in GROUPS}
    hdr = f"{'组':<14}{'金标精度':>12}{'T1六条':>10}{'不符合率':>10}{'FP':>7}{'FN':>7}{'召回':>9}{'精度':>9}"
    print(hdr)
    print("-" * 90)
    for g in GROUPS:
        s = S[g]
        print(f"{g:<14}{s['gold_match']}/{s['gold_total']}={s['gold_acc']*100:5.1f}%"
              f"{s['t1_match']}/{s['t1_total']}={s['t1_acc']*100:4.0f}%"
              f"{s['fail_rate']*100:9.1f}%{s['FP']:7d}{s['FN']:7d}"
              f"{s['recall']*100:8.1f}%{s['precision']*100:8.1f}%")

    base = S["no_harness"]
    print("\n相对 baseline (无 harness) 的 delta:")
    for g in ("agg_harness", "seq_harness"):
        s = S[g]
        print(f"  {g:<14} 金标精度 {(s['gold_acc']-base['gold_acc'])*100:+6.2f}pp | "
              f"不符合率 {(s['fail_rate']-base['fail_rate'])*100:+6.2f}pp | "
              f"FP {s['FP']-base['FP']:+4d} | FN {s['FN']-base['FN']:+3d} | "
              f"召回 {(s['recall']-base['recall'])*100:+5.1f}pp | 精度 {(s['precision']-base['precision'])*100:+5.1f}pp")
    print("\nagg vs seq:")
    a, q = S["agg_harness"], S["seq_harness"]
    print(f"  金标精度 {(a['gold_acc']-q['gold_acc'])*100:+6.2f}pp | "
          f"不符合率 {(a['fail_rate']-q['fail_rate'])*100:+6.2f}pp | "
          f"FP {a['FP']-q['FP']:+4d} | FN {a['FN']-q['FN']:+3d} | "
          f"召回 {(a['recall']-q['recall'])*100:+5.1f}pp | 精度 {(a['precision']-q['precision'])*100:+5.1f}pp")

    print("\n" + "=" * 90)
    print("2. 逐任务对照")
    print("=" * 90)
    print(f"{'任务':<8}{'agg精度':>12}{'seq精度':>12}{'base精度':>12}{'agg-base':>11}")
    for task in TASKS:
        cells = []
        for g in GROUPS:
            rows = [r for r in data[g] if r["task"] == task]
            cells.append(stats(rows, gold, task_sid)["gold_acc"] if rows else 0.0)
        print(f"{task:<8}{cells[0]*100:11.1f}%{cells[1]*100:11.1f}%{cells[2]*100:11.1f}%"
              f"{(cells[0]-cells[2])*100:+10.2f}pp")

    print("\n" + "=" * 90)
    print("3. 逐规则 delta (不符合率, 49 条)")
    print("=" * 90)
    per_rule = {}
    for g in GROUPS:
        pr = {}
        for rid in range(1, 50):
            tot = nf = 0
            for r in data[g]:
                sid = task_sid[r["task"]]
                jd = r["rep"].get(rid)
                if jd is None or (sid, rid) not in gold:
                    continue
                tot += 1
                if jd == "不符合":
                    nf += 1
            pr[rid] = (nf / tot if tot else 0.0, tot)
        per_rule[g] = pr

    rows_out = []
    for rid in range(1, 50):
        a, q, b = (per_rule[g][rid][0] for g in ("agg_harness", "seq_harness", "no_harness"))
        ga = gold.get((task_sid["task9"], rid))
        rows_out.append({
            "rule_id": rid, "t1": rid in T1_RULES,
            "agg_fail_rate": a, "seq_fail_rate": q, "base_fail_rate": b,
            "agg_minus_base": a - b, "agg_minus_seq": a - q,
        })
    rows_out.sort(key=lambda x: -abs(x["agg_minus_base"]))
    print(f"{'规则':<6}{'T1':<5}{'agg不符':>9}{'seq不符':>9}{'base不符':>10}{'agg-base':>11}{'agg-seq':>10}")
    for r in rows_out[:15]:
        print(f"R{r['rule_id']:<5}{'是' if r['t1'] else '':<5}"
              f"{r['agg_fail_rate']*100:8.0f}%{r['seq_fail_rate']*100:8.0f}%{r['base_fail_rate']*100:9.0f}%"
              f"{r['agg_minus_base']*100:+10.0f}pp{r['agg_minus_seq']*100:+9.0f}pp")

    print("\n" + "=" * 90)
    print("4. 判定转移矩阵 (agg vs no_harness, 按报告配对)")
    print("=" * 90)
    trans = {"符合→符合": 0, "符合→不符合": 0, "不符合→符合": 0, "不符合→不符合": 0}
    agree = tot_c = 0
    for ra in data["agg_harness"]:
        # lib1-3 与 base1-3 按序配对
        idx = ra["label"].replace("lib", "")
        rq = next((x for x in data["no_harness"]
                   if x["task"] == ra["task"] and x["label"] == f"base{idx}"), None)
        if rq is None:
            continue
        for rid in ra["rep"]:
            a, b = ra["rep"][rid], rq["rep"].get(rid)
            if b is None:
                continue
            tot_c += 1
            if a == b:
                agree += 1
            trans[f"{b}→{a}"] += 1
    print(f"  判定一致率: {agree}/{tot_c} = {agree/tot_c*100:.1f}%" if tot_c else "  无配对")
    for k, v in trans.items():
        print(f"  {k}: {v}")

    out = {
        "summary": S,
        "per_rule": rows_out,
        "task_sid": task_sid,
        "transition": {"trans": trans, "agree": agree, "total": tot_c},
    }
    (OUT_DIR / "threeway_summary.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {OUT_DIR / 'threeway_summary.json'}")


def rq_label(rq) -> str:
    return rq["label"]


if __name__ == "__main__":
    main()
