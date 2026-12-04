"""批量评测：用当前 .env 配置的本地模型跑多份 PDF 审核，输出 JSON 结果。

用法（必须在 repo_audit2 目录下运行，以加载 .env）：
  python run_eval_batch.py --pdf "C:/.../golden projects/xxx.pdf" --out out_dir
  python run_eval_batch.py --list sampled_6.txt --out out_dir
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

# 强制 UTF-8 输出，避免 Windows 控制台 GBK 报错
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

from pipeline.audit import audit_pdf_bytes


async def run_one(pdf_path: Path, out_dir: Path) -> dict:
    pdf_bytes = pdf_path.read_bytes()
    item_id = pdf_path.stem
    result = await audit_pdf_bytes(pdf_bytes, item_id, pdf_source=str(pdf_path))
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{item_id}.json"
    out_file.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    status = result.get("status")
    rule_count = result.get("rule_count", 0)
    print(f"[{status}] {item_id} -> 规则 {rule_count} 条, 耗时 {result.get('processing_time')}s", flush=True)
    return result


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", action="append", default=[], help="单份 PDF 路径（可多次）")
    parser.add_argument("--list", default=None, help="PDF 路径清单文件（每行一个）")
    parser.add_argument("--out", required=True, help="结果输出目录")
    args = parser.parse_args()

    pdfs: list[Path] = [Path(p) for p in args.pdf]
    if args.list:
        with open(args.list, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    pdfs.append(Path(line))

    if not pdfs:
        print("未指定任何 PDF", file=sys.stderr)
        raise SystemExit(1)

    out_dir = Path(args.out)
    print(f"共 {len(pdfs)} 份 PDF，结果写入 {out_dir}", flush=True)

    for pdf in pdfs:
        if not pdf.exists():
            print(f"[跳过] PDF 不存在: {pdf}", flush=True)
            continue
        await run_one(pdf, out_dir)

    print("全部完成", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
