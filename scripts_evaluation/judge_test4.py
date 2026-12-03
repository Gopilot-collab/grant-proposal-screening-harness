# -*- coding: utf-8 -*-
"""judge_test4.py — 对 test4 两组的 24 份报告做 RUBRICS 判分。

与 batch6 判分同口径（上游 job-bench-eval/eval/judge.py），但 judge 模型可选：
  --judge-model qwen3.7-plus   （实测：25/25 零解析失败，与 glm-5.3 一致性 1.000）
  --judge-model glm-5.3        （实测：20/25，5 条 JSON 解析失败 → 分数虚高）

用法（远端）:
  /home/ubuntu/harness2/dependencies/job-bench-eval/.venv/bin/python judge_test4.py \
      --judge-model qwen3.7-plus --out /tmp/test4_judged.json
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path("/home/ubuntu/harness2")
JUDGE_PY = REPO / "dependencies/job-bench-eval/eval/judge.py"
DATA = REPO / "runs/jb/dataset/grant_audit"
TASKS = ["task9", "task13", "task16", "task20"]
GROUPS = {
    "with_harness": ("jb-oc-libtest", ["lib1", "lib2", "lib3"]),
    "without_harness": ("jb-oc-basetest", ["base1", "base2", "base3"]),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge-model", default="qwen3.7-plus")
    ap.add_argument("--api-base", default="https://dashscope.aliyuncs.com/compatible-mode/v1")
    ap.add_argument("--out", default="/tmp/test4_judged.json")
    ap.add_argument("--max-workers", default="8")
    a = ap.parse_args()

    py = REPO / "dependencies/job-bench-eval/.venv/bin/python"
    key = os.environ.get("JUDGE_API_KEY") or os.environ.get("DASHSCOPE_API_KEY")
    if not key:
        print("no judge api key", file=sys.stderr)
        return 1

    rows = []
    for group, (ns, labels) in GROUPS.items():
        for task in TASKS:
            rubrics = REPO / "dependencies/job-bench-eval/dataset/main/grant_audit" / task / "RUBRICS.json"
            if not rubrics.is_file():
                print(f"  skip {group}/{task}: no RUBRICS.json", flush=True)
                continue
            for label in labels:
                run_dir = DATA / task / "model_output" / f"{ns}__{task}__{label}"
                if not (run_dir / "audit_report.csv").is_file():
                    print(f"  skip {group}/{task}/{label}: no report", flush=True)
                    continue
                cmd = [
                    str(py), str(JUDGE_PY),
                    "--output-dir", str(run_dir),
                    "--rubrics-file", str(rubrics),
                    "--judge-model", a.judge_model,
                    "--api-base", a.api_base,
                    "--max-workers", a.max_workers,
                    "--max-retries", "3",
                    "--timeout-per-rubric", "240",
                    "--evaluated-model", f"{group}__{task}__{label}",
                ]
                env = {**os.environ, "JUDGE_API_KEY": key}
                print(f"  judging {group}/{task}/{label} ...", flush=True)
                try:
                    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=3600)
                    ok = r.returncode == 0
                    err = "" if ok else (r.stderr or "")[-200:]
                except Exception as exc:
                    ok, err = False, f"{type(exc).__name__}: {exc}"
                rows.append({"group": group, "task": task, "label": label,
                             "run_dir": str(run_dir), "judged": ok, "error": err})
                print(f"    -> {'ok' if ok else 'FAIL ' + err}", flush=True)

    # 汇总各份得分
    summary = {}
    for row in rows:
        jf = Path(row["run_dir"]) / "glm-5-3_judge.json"
        for cand in Path(row["run_dir"]).glob("*_judge.json"):
            jf = cand
            break
        if jf.is_file():
            try:
                d = json.loads(jf.read_text(encoding="utf-8"))
                row["total_score"] = d.get("total_score")
                row["max_score"] = d.get("max_score")
                row["passed_count"] = d.get("passed_count")
                row["total_count"] = d.get("total_count")
            except Exception as exc:
                row["judge_parse_error"] = str(exc)[:100]

    print("\n=== 判分汇总 ===")
    for group in GROUPS:
        rs = [r for r in rows if r["group"] == group and r.get("total_score") is not None]
        if not rs:
            print(f"  {group}: 无判分结果")
            continue
        scores = [r["total_score"] for r in rs]
        print(f"  {group:<18} n={len(rs)} 均分={sum(scores)/len(scores):.2f} "
              f"min={min(scores)} max={max(scores)}")
        for r in sorted(rs, key=lambda x: (x["task"], x["label"])):
            print(f"    {r['task']:<8}{r['label']:<8} {r['total_score']}/{r['max_score']}")

    Path(a.out).write_text(json.dumps({"rows": rows, "judge_model": a.judge_model},
                                       ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n写出 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
