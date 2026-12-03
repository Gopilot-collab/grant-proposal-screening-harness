# -*- coding: utf-8 -*-
"""test4_rule_diff.py — agg / seq / 金标 三方逐规则判定差异分析。

口径与 test4_fourway.py 完全一致:
  - 金标: gold_labels_v3_202611.csv (GBK/TAB), sample_id 双向唯一前缀匹配
  - 报告: 每组 3 次独立推理, 每条规则取多数票 (2:1 或 3:0) 作为该组判定
  - "不符合" = 判定为不符合的规则集合

输出:
  1. 每 task: agg 与金标不一致的 rule (分方向: agg多报 / agg漏报)
  2. 每 task: agg 与 seq 不一致的 rule (分方向: agg更严 / seq更严)
  3. 三集合韦恩图数据 (A=agg不符合, S=seq不符合, G=金标不符合)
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
LABELS = ["lib1", "lib2", "lib3"]

PATHS = {
    "agg": (ROOT_AGG, "jb-oc-aggtest__grant_audit__{task}__{label}"),
    "seq": (ROOT_SEQ / "with_harness", "jb-oc-libtest__grant_audit__{task}__{label}"),
}

# 各 task 的规则主题（来自 RULES.txt 的模块划分），用于结果解读
RULE_TOPIC = {}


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
        raise ValueError(f"sample_id 不唯一: {pdf.name} -> {cands}")
    return cands[0]


def find_pdf(task: str) -> Path:
    return sorted((PKG / task / "task_folder").glob("*.pdf"))[0]


def read_report(path: Path) -> dict[int, str]:
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, encoding=enc, newline="") as f:
                return {int(r["rule_id"]): r["judgment"].strip()
                        for r in csv.DictReader(f) if r.get("rule_id")}
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ValueError(f"无法解码: {path}")


def load_group(group: str, task: str) -> list[dict[int, str]]:
    """返回该组该 task 的 3 次 rollout 的判定字典列表"""
    root, tmpl = PATHS[group]
    reps = []
    for label in LABELS:
        d = root / "jb" / "dataset" / "grant_audit" / task / "model_output" / tmpl.format(task=task, label=label)
        f = d / "audit_report.csv"
        if f.is_file():
            reps.append(read_report(f))
    return reps


def majority(reps: list[dict[int, str]]) -> tuple[dict[int, str], dict[int, str]]:
    """返回 (多数票判定, 票型) —— 票型: '3:0' / '2:1' / '1:2' / '0:3'"""
    out = {}
    votes = {}
    for rid in range(1, 50):
        vs = [r.get(rid) for r in reps if rid in r]
        if not vs:
            continue
        nf = sum(1 for v in vs if v == "不符合")
        if nf * 2 > len(vs):
            out[rid] = "不符合"
            votes[rid] = f"{nf}:{len(vs) - nf}"
        else:
            out[rid] = "符合"
            votes[rid] = f"{len(vs) - nf}:{nf}"
    return out, votes


def rule_text(task: str, rid: int) -> str:
    """从 RULES.txt 取规则文本（短标签）"""
    f = PKG / task / "task_folder" / "RULES.txt"
    if not f.is_file():
        return ""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            txt = f.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return ""
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith(f"规则{rid}") or line.startswith(f"{rid}."):
            return line[:70]
    return ""


def main() -> None:
    gold = load_gold()
    task_sid = {t: match_sample_id(gold, find_pdf(t)) for t in TASKS}

    result = {"tasks": {}, "venn_global": {}, "venn_by_task": {}}
    print("=" * 100)
    print("test4 (agg) 逐规则差异分析 · 金标 v3 口径 · 每组取 3 次推理的多数票")
    print("=" * 100)

    # 全局累积集合
    A_all, S_all, G_all = set(), set(), set()

    for task in TASKS:
        sid = task_sid[task]
        agg_reps = load_group("agg", task)
        seq_reps = load_group("seq", task)
        agg, agg_votes = majority(agg_reps)
        seq, seq_votes = majority(seq_reps)

        A, S, G = set(), set(), set()
        for rid in range(1, 50):
            g = gold.get((sid, rid))
            if g is None:
                continue
            if agg.get(rid) == "不符合":
                A.add(rid)
            if seq.get(rid) == "不符合":
                S.add(rid)
            if g == "不符合":
                G.add(rid)
        A_all |= {(task, r) for r in A}
        S_all |= {(task, r) for r in S}
        G_all |= {(task, r) for r in G}

        # --- agg vs 金标 ---
        agg_vs_gold_diff = sorted(A ^ G)               # 判定不一致的 rule
        agg_fp = sorted(A - G)                          # agg判不符合, 金标符合 (多报)
        agg_fn = sorted(G - A)                          # 金标判不符合, agg判符合 (漏报)

        # --- agg vs seq ---
        agg_vs_seq_diff = sorted(A ^ S)
        agg_stricter = sorted(A - S)                    # agg更严
        seq_stricter = sorted(S - A)                    # seq更严

        result["tasks"][task] = {
            "sid": sid,
            "agg_vs_gold_diff": agg_vs_gold_diff,
            "agg_vs_gold_fp": agg_fp,
            "agg_vs_gold_fn": agg_fn,
            "agg_vs_seq_diff": agg_vs_seq_diff,
            "agg_stricter": agg_stricter,
            "seq_stricter": seq_stricter,
            "agg_votes": {str(k): v for k, v in agg_votes.items()},
            "seq_votes": {str(k): v for k, v in seq_votes.items()},
            "gold": {str(r): gold.get((sid, r), "") for r in range(1, 50)},
            "agg_maj": {str(r): agg.get(r, "") for r in range(1, 50)},
            "seq_maj": {str(r): seq.get(r, "") for r in range(1, 50)},
            "rule_text": {str(r): rule_text(task, r) for r in range(1, 50)},
        }

        print(f"\n{'=' * 100}")
        print(f"【{task}】{sid}")
        print(f"{'=' * 100}")

        print(f"\n  ▸ agg 与金标不一致的 rule（共 {len(agg_vs_gold_diff)} 条）")
        if not agg_vs_gold_diff:
            print("    （无）")
        for rid in agg_vs_gold_diff:
            g = gold.get((sid, rid), "")
            a = agg.get(rid, "")
            mark = "多报(agg判不符合/金标符合)" if a == "不符合" else "漏报(金标判不符合/agg判符合)"
            vt = agg_votes.get(rid, "")
            print(f"    R{rid:<3} agg={a:<5} 金标={g:<5} [{vt}] {mark}  | {rule_text(task, rid)}")

        print(f"\n  ▸ agg 与 seq 不一致的 rule（共 {len(agg_vs_seq_diff)} 条）")
        if not agg_vs_seq_diff:
            print("    （无）")
        for rid in agg_vs_seq_diff:
            a = agg.get(rid, "")
            s = seq.get(rid, "")
            mark = "agg更严" if a == "不符合" else "seq更严"
            print(f"    R{rid:<3} agg={a:<5} seq={s:<5} 票型 agg[{agg_votes.get(rid,'')}] seq[{seq_votes.get(rid,'')}]  | {mark}")

        # 韦恩（按 task）
        venn = {
            "A": len(A), "S": len(S), "G": len(G),
            "AS": len(A & S), "AG": len(A & G), "SG": len(S & G),
            "ASG": len(A & S & G),
            "A_only": len(A - S - G), "S_only": len(S - A - G), "G_only": len(G - A - S),
            "AS_only": len((A & S) - G), "AG_only": len((A & G) - S), "SG_only": len((S & G) - A),
        }
        result["venn_by_task"][task] = venn
        print(f"\n  ▸ 三集合关系（不符合的 rule 数）："
              f"agg={venn['A']} seq={venn['S']} 金标={venn['G']} | "
              f"agg∩seq={venn['AS']} agg∩金标={venn['AG']} seq∩金标={venn['SG']} 三者共同={venn['ASG']}")

    # 全局韦恩
    vg = {
        "A": len(A_all), "S": len(S_all), "G": len(G_all),
        "AS": len(A_all & S_all), "AG": len(A_all & G_all), "SG": len(S_all & G_all),
        "ASG": len(A_all & S_all & G_all),
        "A_only": len(A_all - S_all - G_all), "S_only": len(S_all - A_all - G_all),
        "G_only": len(G_all - A_all - S_all),
        "AS_only": len((A_all & S_all) - G_all), "AG_only": len((A_all & G_all) - S_all),
        "SG_only": len((S_all & G_all) - A_all),
        "total_points": len(A_all | S_all | G_all),
    }
    result["venn_global"] = vg
    result["global_sets"] = {
        "A": sorted(f"{t}:R{r}" for t, r in A_all),
        "S": sorted(f"{t}:R{r}" for t, r in S_all),
        "G": sorted(f"{t}:R{r}" for t, r in G_all),
    }

    print(f"\n\n{'=' * 100}")
    print("【全局韦恩】4 task 合计 196 个判定点")
    print(f"{'=' * 100}")
    print(f"  agg 判不符合   A = {vg['A']}")
    print(f"  seq 判不符合   S = {vg['S']}")
    print(f"  金标判不符合   G = {vg['G']}")
    print(f"  A∩S = {vg['AS']}   A∩G = {vg['AG']}   S∩G = {vg['SG']}   A∩S∩G = {vg['ASG']}")
    print(f"  仅 agg = {vg['A_only']}   仅 seq = {vg['S_only']}   仅金标 = {vg['G_only']}")
    print(f"  A∩S 但非金标 = {vg['AS_only']}   A∩金标但非 seq = {vg['AG_only']}   S∩金标但非 agg = {vg['SG_only']}")

    (OUT_DIR / "rule_diff.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {OUT_DIR / 'rule_diff.json'}")


if __name__ == "__main__":
    main()
