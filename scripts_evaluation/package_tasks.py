# -*- coding: utf-8 -*-
"""打包 20 份同类基金审核任务为 JobBench dataset 结构（方案A：附确定性文本渲染）。

dataset/main/grant_audit/task{N}/
  RUBRICS.json                      <- rubrics/<sample_id>/RUBRICS.json
  task_folder/TASK_INSTRUCTIONS.txt <- TASK_INSTRUCTIONS_模板.txt (共用)
  task_folder/RULES.txt             <- RULES.txt (共用)
  task_folder/proposal_text.txt     <- text_render/task{N}.txt (正文渲染，方案A核心)
  task_folder/appendix_text.txt     <- text_render/task{N}_appendix.txt (附件渲染，如有)
  task_folder/<pdf_filename>        <- golden projects/<pdf_filename> (原始凭据)

task 编号 = samples.csv 行序 (task1 = 2025-021-同类项目)。
"""
import csv
import shutil
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
GOLD = Path("<EVAL_ROOT>/eval_run/eval/gold")
PDF_DIR = Path("<EVAL_ROOT>/golden projects")
TEXT_DIR = BASE / "grant_pkg" / "text_render"
OUT = BASE / "grant_pkg" / "grant_audit"

def main() -> int:
    samples = []
    with open(GOLD / "samples.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            samples.append((row["sample_id"], row["pdf_filename"]))
    assert len(samples) == 20, f"expected 20 samples, got {len(samples)}"

    problems = []
    for i, (sid, pdf_name) in enumerate(samples, 1):
        rub = BASE / "rubrics" / sid / "RUBRICS.json"
        pdf = PDF_DIR / pdf_name
        text = TEXT_DIR / f"task{i}.txt"
        task = OUT / f"task{i}"
        tf = task / "task_folder"
        tf.mkdir(parents=True, exist_ok=True)
        if not rub.is_file():
            problems.append(f"task{i}: missing {rub}")
            continue
        if not pdf.is_file():
            problems.append(f"task{i}: missing {pdf}")
            continue
        if not text.is_file():
            problems.append(f"task{i}: missing {text}")
            continue
        shutil.copy2(rub, task / "RUBRICS.json")
        shutil.copy2(pdf, tf / pdf_name)
        shutil.copy2(text, tf / "proposal_text.txt")
        appendix = TEXT_DIR / f"task{i}_appendix.txt"
        if appendix.is_file():
            shutil.copy2(appendix, tf / "appendix_text.txt")
        shutil.copy2(BASE / "TASK_INSTRUCTIONS_模板.txt", tf / "TASK_INSTRUCTIONS.txt")
        shutil.copy2(BASE / "RULES.txt", tf / "RULES.txt")

    if problems:
        print("PROBLEMS:", *problems, sep="\n  ")
        return 1
    # 校验：每个 task 目录的必备文件（PDF + proposal_text + 4 件套）
    for i in range(1, 21):
        t = OUT / f"task{i}"
        need = [t / "RUBRICS.json", t / "task_folder" / "TASK_INSTRUCTIONS.txt",
                t / "task_folder" / "RULES.txt", t / "task_folder" / "proposal_text.txt"]
        pdfs = list((t / "task_folder").glob("*.pdf"))
        for n in need + pdfs:
            if not n.is_file():
                print(f"task{i}: INCOMPLETE {n}")
                return 1
        if len(pdfs) != 1:
            print(f"task{i}: expected exactly 1 PDF, got {len(pdfs)}")
            return 1
    print(f"OK: 20 tasks staged at {OUT}")
    for i, (sid, pdf_name) in enumerate(samples, 1):
        print(f"  task{i}: {sid}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
