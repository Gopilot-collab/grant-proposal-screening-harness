#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge_xdom_local.py — 本地判分 xdom1/xdom2 (24 份, judge=claude-sonnet-5, 逐份 RUBRICS)。"""
import json, subprocess, sys, time
from pathlib import Path

BASE = Path("<RESULTS_ROOT>/xdom_judge")
JUDGE = BASE / "judge.py"
PY = str(Path("harness2/.venv/Scripts/python.exe").resolve())
OUTD = BASE / "results_local"
OUTD.mkdir(exist_ok=True)

import urllib.request, ssl
from pathlib import Path as P
cfgs = json.loads((P("<LOCAL_PATH>/.workbuddy/models.json")).read_text(encoding="utf-8"))
cfg = [c for c in cfgs if "sonnet-5" in str(c.get("id", "")) and "isimcere" in str(c.get("url", ""))][0]
API_BASE = cfg["url"].replace("/chat/completions", "")
API_KEY = cfg["apiKey"]
MODEL = cfg["id"]

RUBS = {
    "licensing": str(BASE / "licensing_examiners_and_inspectors/task1/RUBRICS.json"),
    "court": str(BASE / "court_clerks/task1/RUBRICS.json"),
}
MOS = sorted((BASE / "outputs/model_output").iterdir())
tasks = []
for mo in MOS:
    name = mo.name
    rub = RUBS["licensing"] if "xdom1" in name else RUBS["court"]
    tasks.append((name, str(mo), rub))
print("待判分:", len(tasks), "份 | judge:", MODEL)

t0 = time.time()
done = 0
for i, (name, outdir, rub) in enumerate(tasks, 1):
    det = OUTD / f"{name}_details.json"
    if det.exists() and json.loads(det.read_text(encoding="utf-8")).get("passed_count") is not None \
       and json.loads(det.read_text(encoding="utf-8")).get("total_score", 0) > 0:
        print(f"[{i}/{len(tasks)}] {name} 已有有效结果, 跳过")
        continue
    cmd = [PY, JUDGE, "--output-dir", outdir, "--rubrics-file", rub,
           "--judge-model", MODEL, "--api-base", API_BASE, "--api-key", API_KEY,
           "--evaluated-model", name, "--max-workers", "8",
           "--details-file", str(det), "--result-file", str(OUTD / f"{name}_reward.json")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    try:
        d = json.loads(det.read_text(encoding="utf-8"))
        ts, ms = d.get("total_score"), d.get("max_score")
        ok = (ts or 0) > 0
    except Exception:
        ts, ms, ok = None, None, False
    print(f"[{i}/{len(tasks)}] {name[:60]} -> {ts}/{ms} {'OK' if ok else 'FAIL'} | {time.time()-t0:.0f}s")
    done += 1
print(f"完成 {done} 份 | 总耗时 {time.time()-t0:.0f}s")
