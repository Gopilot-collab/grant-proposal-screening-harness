# -*- coding: utf-8 -*-
"""test4_compare.py — 加 harness vs 不加 harness 的逐规则对照分析。

两组严格对齐（同 4 任务、同 3 次 rollout、同 solver 模型 qwen3.8-max、同数据集）：
  A 组 "加 harness"  : 命名空间 jb-oc-libtest__<task>__lib1-3   （用 seq 库学到的 task3 harness）
  B 组 "不加 harness": 命名空间 jb-oc-basetest__<task>__base1-3（v0 base harness，空占位）

输出四块：
  1. 汇总表：两组的金标精度、不符合率、逐任务对照
  2. 逐规则 delta：49 条规则上两组的不符合率差、判定转移矩阵
  3. 逐报告配对：同一 (task, rollout序) 上两组各条规则的判定是否一致
  4. T1 确定性规则（6 条可计算规则）上的表现对照

数据来源：
  金标: 旧工作区 eval_run/eval/gold/gold_labels_v3_202611.csv（GBK, tab）
  PDF:  audit2_rubric/grant_pkg/grant_audit/taskN/task_folder/*.pdf
  报告: results/grant_test4/<group>/jb/dataset/grant_audit/taskN/model_output/*/audit_report.csv
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

GOLD_CSV = Path("<EVAL_ROOT>/eval_run/eval/gold/gold_labels_v3_202611.csv")
PKG = Path(__file__).resolve().parent.parent / "grant_pkg" / "grant_audit"
ROOT = Path(__file__).resolve().parent.parent.parent / "results" / "grant_test4"
OUT_DIR = Path(__file__).resolve().parent.parent / "test4_check"
OUT_DIR.mkdir(exist_ok=True)

TASKS = ["task9", "task13", "task16", "task20"]
T1_RULES = {1, 7, 21, 23, 26, 28}

GROUPS = {
    "with_harness": ("jb-oc-libtest", ["lib1", "lib2", "lib3"]),
    "without_harness": ("jb-oc-basetest", ["base1", "base2", "base3"]),
}


def load_gold() -> dict:
    gold = {}
    with open(GOLD_CSV, encoding="gbk", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            gold[(r["sample_id"].strip(), int(r["rule_id"]))] = r["gold_label"].strip()
    return gold


def norm_stem(p: Path) -> str:
    return p.stem.replace("（", "_").replace("）", "_")


def match_sample_id(gold: dict, pdf: Path) -> str:
    """金标 sample_id = PDF 文件名 stem（括号转下划线，可能截断）。双向前缀匹配且必须唯一。
    2025-228 有 4 个样本撞号，纯前缀匹配会撞错 → 必须唯一。"""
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
    """报告目录名 = f"{ns}__{task}__{label}"，task 本身已含 "grant_audit/" 前缀，
    落盘时 "/" 被换成 "__" → 实际形如 jb-oc-libtest__grant_audit__task9__lib1。"""
    ns, _ = GROUPS[group]
    flat = f"{ns}__{task.replace('/', '__')}__{label}"
    d = ROOT / group / "jb" / "dataset" / "grant_audit" / task / "model_output" / flat
    f = d / "audit_report.csv"
    if f.is_file():
        return f
    # 兜底：直接扫该任务的 model_output，按后缀匹配
    mo = ROOT / group / "jb" / "dataset" / "grant_audit" / task / "model_output"
    if mo.is_dir():
        for cand in sorted(mo.glob(f"*__{label}")):
            if (cand / "audit_report.csv").is_file():
                return cand / "audit_report.csv"
    return None


def load_group(group: str, gold: dict, task_sid: dict) -> list[dict]:
    """返回该组所有报告的判定字典 [{task,label,rep}]"""
    out = []
    ns, labels = GROUPS[group]
    for task in TASKS:
        for label in labels:
            f = find_report(group, task, label)
            if not f:
                continue
            out.append({"task": task, "label": label, "rep": read_report(f), "path": str(f)})
    return out


def main() -> None:
    gold = load_gold()
    print(f"金标 v3 载入: {len(gold)} 条")

    task_sid = {}
    for task in TASKS:
        task_sid[task] = match_sample_id(gold, find_pdf(task))
        print(f"  {task} → {task_sid[task]}")

    # ---------- 载入两组 ----------
    data = {}
    for group in GROUPS:
        rows = load_group(group, gold, task_sid)
        data[group] = rows
        print(f"{group}: 载入 {len(rows)} 份报告")

    if not data["with_harness"] or not data["without_harness"]:
        print("\n[!] 两组未齐备，无法对照。缺：",
              "加harness" if not data["with_harness"] else "",
              "不加harness" if not data["without_harness"] else "")
        # 仍然输出已载入部分的统计
        for group, rows in data.items():
            for r in rows:
                print(f"    {group} {r['task']} {r['label']}: {len(r['rep'])} 条")

    # ---------- 1. 汇总表 ----------
    print("\n" + "=" * 78)
    print("=== 1. 汇总：金标精度对照（加 harness vs 不加 harness）===")
    print("=" * 78)
    summary = {}
    for group, rows in data.items():
        m = t = 0
        m_t1 = t_t1 = 0
        fail = 0
        judged = 0
        for r in rows:
            sid = task_sid[r["task"]]
            for rid in range(1, 50):
                g = gold.get((sid, rid))
                if g is None:
                    continue
                t += 1
                s = r["rep"].get(rid)
                if s is not None:
                    judged += 1
                    if s == "不符合":
                        fail += 1
                if s == g:
                    m += 1
                if rid in T1_RULES:
                    t_t1 += 1
                    m_t1 += (s == g)
        summary[group] = {
            "n_reports": len(rows),
            "gold_match": m, "gold_total": t,
            "gold_acc": m / t if t else 0,
            "t1_match": m_t1, "t1_total": t_t1,
            "t1_acc": m_t1 / t_t1 if t_t1 else 0,
            "fail_count": fail, "judged_count": judged,
            "fail_rate": fail / judged if judged else 0,
        }
        s = summary[group]
        print(f"  {group:<18} 报告 {s['n_reports']:>2} 份 | 金标 {s['gold_match']}/{s['gold_total']} = "
              f"{s['gold_acc']:.1%} | T1 {s['t1_match']}/{s['t1_total']} = {s['t1_acc']:.1%} | "
              f"不符合率 {s['fail_rate']:.1%}")

    if len(summary) == 2:
        a, b = summary["with_harness"], summary["without_harness"]
        print(f"\n  Δ 精度（加 - 不加）= {(a['gold_acc'] - b['gold_acc'])*100:+.1f}pp")
        print(f"  Δ T1 精度          = {(a['t1_acc'] - b['t1_acc'])*100:+.1f}pp")
        print(f"  Δ 不符合率（加 - 不加）= {(a['fail_rate'] - b['fail_rate'])*100:+.1f}pp")
        ga = sum(1 for v in gold.values() if v == "不符合")
        print(f"  （金标整体不符合率 = {ga/len(gold):.1%}）")

    # ---------- 2. 逐规则 delta ----------
    print("\n" + "=" * 78)
    print("=== 2. 逐规则对照（49 条）===")
    print("=" * 78)
    rule_rows = []
    for rid in range(1, 50):
        line = {"rule": rid}
        for group, rows in data.items():
            if not rows:
                continue
            nf = nj = mm = tg = 0
            gold_nf = 0
            for r in rows:
                sid = task_sid[r["task"]]
                g = gold.get((sid, rid))
                if g is None:
                    continue
                tg += 1
                s = r["rep"].get(rid)
                if s is not None:
                    nj += 1
                    if s == "不符合":
                        nf += 1
                if s == g:
                    mm += 1
                if g == "不符合":
                    gold_nf += 1
            line[group] = {
                "fail_rate": nf / nj if nj else 0,
                "n_judged": nj, "n_total": tg,
                "gold_match": mm, "gold_acc": mm / tg if tg else 0,
                "gold_fail_rate": gold_nf / tg if tg else 0,
            }
        if len(line) == 3:
            w, wo = line["with_harness"], line["without_harness"]
            line["delta_fail_rate"] = w["fail_rate"] - wo["fail_rate"]
            line["delta_gold_acc"] = w["gold_acc"] - wo["gold_acc"]
            rule_rows.append(line)

    if rule_rows:
        print(f"{'规则':<5}{'金标不符率':<11}{'加harness':<12}{'不加harness':<13}{'Δ不符率':<10}{'Δ金标精度'}")
        for row in sorted(rule_rows, key=lambda x: -abs(x["delta_fail_rate"])):
            w, wo = row["with_harness"], row["without_harness"]
            print(f"R{row['rule']:<4}{w['gold_fail_rate']:<11.1%}{w['fail_rate']:<12.1%}"
                  f"{wo['fail_rate']:<13.1%}{row['delta_fail_rate']:<+10.1%}{row['delta_gold_acc']:<+10.1%}")

    # ---------- 3. 逐报告配对（同 task 同序号的 rollout 两两比）----------
    print("\n" + "=" * 78)
    print("=== 3. 逐报告配对（同一 task + 同一序号，两组逐规则判定）===")
    print("=" * 78)
    pair_rows = []
    idx = {}
    for group, rows in data.items():
        for r in rows:
            idx[(group, r["task"], r["label"])] = r
    for task in TASKS:
        _, wlabels = GROUPS["with_harness"]
        _, blabels = GROUPS["without_harness"]
        for i, (wl, bl) in enumerate(zip(wlabels, blabels), 1):
            rw = idx.get(("with_harness", task, wl))
            rb = idx.get(("without_harness", task, bl))
            if not rw or not rb:
                continue
            sid = task_sid[task]
            same = diff = 0
            d_list = []
            for rid in range(1, 50):
                g = gold.get((sid, rid))
                if g is None:
                    continue
                sw = rw["rep"].get(rid)
                sb = rb["rep"].get(rid)
                if sw == sb:
                    same += 1
                else:
                    diff += 1
                    d_list.append({"rule": rid, "with": sw, "without": sb, "gold": g})
            agree_gold_w = sum(1 for rid in range(1, 50)
                               if (g := gold.get((sid, rid))) and rw["rep"].get(rid) == g)
            agree_gold_b = sum(1 for rid in range(1, 50)
                               if (g := gold.get((sid, rid))) and rb["rep"].get(rid) == g)
            pair_rows.append({
                "task": task, "pair": i, "with_label": wl, "without_label": bl,
                "same": same, "diff": diff, "total": same + diff,
                "agreement": same / (same + diff) if (same + diff) else 0,
                "gold_match_with": agree_gold_w, "gold_match_without": agree_gold_b,
                "diff_detail": d_list,
            })
            print(f"  {task:<8}第{i}次  判定一致 {same}/{same+diff} = {same/(same+diff):.1%} | "
                  f"金标命中 加={agree_gold_w} 不加={agree_gold_b} ({agree_gold_w-agree_gold_b:+d})")

    # ---------- 4. T1 规则专项 ----------
    print("\n" + "=" * 78)
    print("=== 4. T1 确定性规则（6 条可计算规则）专项 ===")
    print("=" * 78)
    for group, rows in data.items():
        if not rows:
            continue
        mm = tt = 0
        for r in rows:
            sid = task_sid[r["task"]]
            for rid in T1_RULES:
                g = gold.get((sid, rid))
                if g is None:
                    continue
                tt += 1
                mm += (r["rep"].get(rid) == g)
        print(f"  {group:<18} T1 精度 {mm}/{tt} = {mm/tt:.1%}")

    # ---------- 落盘 ----------
    (OUT_DIR / "summary.json").write_text(
        json.dumps({"summary": summary, "task_sid": task_sid}, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "per_rule.json").write_text(
        json.dumps(rule_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "per_pair.json").write_text(
        json.dumps(pair_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果已写入 {OUT_DIR}/")


if __name__ == "__main__":
    main()
