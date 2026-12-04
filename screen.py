#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""screen.py — 仓库统一入口：提交申报书 PDF + 大模型 + API key，一键完成 49 条规则审查。

用法（最简）:
    python screen.py --pdf 你的申报书.pdf --provider ali --api-key sk-xxx

任意 OpenAI 兼容厂商（DeepSeek / 智谱 / Moonshot / OpenAI / xAI …）:
    python screen.py --pdf 你的申报书.pdf --provider custom \
        --base-url https://api.deepseek.com --model deepseek-chat --api-key sk-xxx

常用:
    python screen.py --pdf a.pdf --provider ali --api-key k --model glm-5.2 --out report.json
    python screen.py --pdf a.pdf --provider local --base-url http://127.0.0.1:8000/v1
    python screen.py --pdf a.pdf --dry-prompt                 # 只跑前处理+prompt 生成，不调 LLM
    python screen.py --pdf a.pdf --export-task tasks/my_doc    # 导出 harness2 任务目录（不调 LLM）

本脚本同时是 audit2_0（部署管线）与 harness2（训练框架）之间的桥：
    audit2_0 → harness2: --export-task 用与部署管线相同的前处理逻辑，把任意 PDF
        打包成 harness2 任务目录（proposal_text / appendix_text / RULES /
        TASK_INSTRUCTIONS / PDF），免去手工渲染文本；
    规则源共享: audit2_0 六个 prompt 模块与本仓库 rules/RULES.txt 使用同一套
        规则编号（1-49），由 tools/check_rules_sync.py 守护一致性。
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import re
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
AUDIT_DIR = REPO_ROOT / "audit2_0"
RULES_SRC = REPO_ROOT / "rules" / "RULES.txt"
INSTR_SRC = REPO_ROOT / "rules" / "TASK_INSTRUCTIONS.txt"

# audit2_0 的模块以扁平方式互相 import（from config import ...），
# 把它的目录插到 sys.path 前面即可在仓库根直接复用整条管线。
sys.path.insert(0, str(AUDIT_DIR))

# Windows 控制台默认编码可能是 GBK / cp437，中文输出会崩，强制切 UTF-8。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("screen")

# ============ provider → 环境变量映射 ============
# key 必须在 import audit2_0 各 provider 模块**之前**写入 os.environ，
# 因为它们在模块顶层读取环境变量构造客户端。
PROVIDER_ENV: dict[str, dict[str, str]] = {
    "hunyuan": {"key": "HUNYUAN_API_KEY", "model": "HUNYUAN_MODEL"},
    "doubao": {"key": "DOUBAO_API_KEY", "model": "DOUBAO_MODEL"},
    "ali": {"key": "DASHSCOPE_API_KEY", "model": "ALI_MODEL", "base_url": "ALI_BASE_URL"},
    # 通用 OpenAI 兼容提供商：任意国内外厂商均可（DeepSeek / 智谱 / Moonshot /
    # OpenAI / xAI / 硅基流动 …），配 --base-url + --model 使用。
    "custom": {"key": "CUSTOM_API_KEY", "model": "CUSTOM_MODEL", "base_url": "CUSTOM_BASE_URL"},
    "local": {"key": "LOCAL_API_KEY", "model": "LOCAL_MODEL", "base_url": "LOCAL_BASE_URL"},
}

# 与 audit2_0/preprocess/extract.py 的截断逻辑保持同步（正文/附件切分点）。
TERMINAL_SENTENCE = "对其他来源资金的经费来源、资金具体开支用途做简要说明。"
FALLBACK_MARKER = "三、其他来源资金"

TASK_README = """# harness2 任务目录（由 screen.py --export-task 生成）

task_folder/ 内含：
- proposal_text.txt      正文文本渲染（含逐页标记 ===== 第 N 页 =====，页码与原 PDF 一致）
- appendix_text.txt      正文之后的附件材料渲染（页码同原 PDF；无附件时为空）
- RULES.txt              49 条形式审查规则
- TASK_INSTRUCTIONS.txt  求解器任务说明
- {pdf_name}        原 PDF 副本

下一步：按 harness2/docs/SETUP.md 装配求解器并挂载任务目录，得到 49 条规则的
逐条判定、证据定位与缺陷说明。复现论文工作流（含学到的 harness 库挂载）见
仓库根 README「与 harness2 的衔接」一节。
"""


def _apply_env(provider: str, api_key: str | None, model: str | None, base_url: str | None) -> None:
    """把命令行参数写入对应 provider 的环境变量（不覆盖用户 shell 已导出的值）。"""
    mapping = PROVIDER_ENV[provider]
    if api_key:
        os.environ[mapping["key"]] = api_key
    if model:
        os.environ[mapping["model"]] = model
    if base_url and "base_url" in mapping:
        os.environ[mapping["base_url"]] = base_url


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="申报书 PDF 一键形式审查（49 条规则）",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--pdf", required=True, help="申报书 PDF 路径")
    parser.add_argument(
        "--provider",
        default=None,
        help="大模型提供商 provider: hunyuan / doubao / ali / custom / local；"
        "custom = 任意 OpenAI 兼容厂商（国内外均可，配 --base-url + --model）；"
        "local = OpenAI 兼容本地端点；默认取环境变量 AUDIT_LLM_PROVIDER，再默认 hunyuan",
    )
    parser.add_argument("--api-key", default=None, help="对应提供方的 API key（等效环境变量见 audit2_0/README）")
    parser.add_argument("--model", default=None, help="覆盖默认模型名（如 glm-5.2、qwen3.8-max）")
    parser.add_argument(
        "--base-url",
        default=None,
        help="自定义 OpenAI 兼容端点（custom / local / ali 提供商支持）",
    )
    parser.add_argument("--item-id", default=None, help="任务标识（默认取 PDF 文件名主干）")
    parser.add_argument("--out", default=None, help="结果 JSON 落盘路径")
    parser.add_argument(
        "--dry-prompt",
        action="store_true",
        help="只跑前处理与 prompt 生成，不调用 LLM（自检用）",
    )
    parser.add_argument(
        "--export-task",
        metavar="DIR",
        default=None,
        help="把 PDF 打包成 harness2 任务目录（proposal/appendix/RULES/说明/PDF），不调用 LLM",
    )
    return parser.parse_args(argv)


# ============ harness2 任务导出（audit2_0 → harness2 桥） ============

def _render_pages(pdf_bytes: bytes) -> list[str]:
    """逐页抽取文本，页序与原 PDF 一致。优先 pypdf，单页失败降级 PyMuPDF。"""
    from pypdf import PdfReader
    import fitz

    reader = PdfReader(io.BytesIO(pdf_bytes))
    fitz_doc = fitz.open(stream=io.BytesIO(pdf_bytes), filetype="pdf")
    pages = []
    for idx in range(len(reader.pages)):
        try:
            text = reader.pages[idx].extract_text() or ""
        except Exception:
            text = fitz_doc[idx].get_text() or ""
        pages.append(text)
    return pages


def _split_body_appendix(pages: list[str]) -> tuple[str, str, int]:
    """复刻 audit2_0 前处理的截断规则，把全文切成（正文, 附件, 截断页码）。

    主规则：正文中首次出现终止语句「对其他来源资金的经费来源……」处截断；
    兜底：全文最后一次出现「三、其他来源资金」处截断；两者都没有则全文为正文。
    """
    joined = "\n".join(pages)
    m = re.search(re.escape(TERMINAL_SENTENCE), joined)
    if m:
        cut = m.end()
    else:
        pos = joined.rfind(FALLBACK_MARKER)
        cut = pos + len(FALLBACK_MARKER) if pos != -1 else len(joined)

    body = joined[:cut]
    appendix = joined[cut:]

    # 计算截断发生在第几页（1-based），供日志参考
    cut_page = len(pages)
    cum = 0
    for i, p in enumerate(pages):
        cum += len(p) + 1
        if cut <= cum:
            cut_page = i + 1
            break

    body_marked = _mark_pages_from_raw(body, pages)
    appendix_marked = _mark_appendix(appendix, pages, cut_page)
    return body_marked, appendix_marked, cut_page


def _mark_pages_from_raw(raw: str, pages: list[str]) -> str:
    """给原始拼接文本重新按页打标记：逐页消费 raw 直到耗尽。"""
    chunks = []
    remaining = raw
    for i, p in enumerate(pages):
        if not remaining:
            break
        if remaining.startswith(p):
            take = p
        else:
            # 兜底：页面文本可能被 pypdf/fitz 差异轻微扰动，按页长近似切分
            take = remaining[: len(p)]
        chunks.append(f"===== 第 {i + 1} 页 =====\n{take.rstrip()}")
        remaining = remaining[len(take):].lstrip("\n")
    if remaining.strip():
        # 截断点落在页中间时，剩余字符属于最后一页，补进末尾 chunk
        if chunks:
            chunks[-1] += "\n" + remaining.strip()
        else:
            chunks.append(f"===== 第 1 页 =====\n{remaining.strip()}")
    return "\n".join(chunks)


def _mark_appendix(raw: str, pages: list[str], cut_page: int) -> str:
    """附件部分重新打标记：页码沿用原 PDF 物理页码。"""
    if not raw.strip():
        return ""
    chunks = []
    remaining = raw.lstrip("\n")
    for i in range(cut_page - 1, len(pages)):
        if not remaining:
            break
        p = pages[i]
        take = remaining[: len(p)] if not remaining.startswith(p) else p
        chunks.append(f"===== 第 {i + 1} 页 =====\n{take.rstrip()}")
        remaining = remaining[len(take):].lstrip("\n")
    if remaining.strip():
        if chunks:
            chunks[-1] += "\n" + remaining.strip()
        else:
            chunks.append(f"===== 第 {cut_page} 页 =====\n{remaining.strip()}")
    return "\n".join(chunks)


def export_task(pdf_path: Path, out_dir: Path) -> Path:
    """把申报书 PDF 打包成 harness2 任务目录。"""
    if not RULES_SRC.is_file():
        raise FileNotFoundError(f"未找到规则文件: {RULES_SRC}")
    if not INSTR_SRC.is_file():
        raise FileNotFoundError(f"未找到任务说明: {INSTR_SRC}")

    pdf_bytes = pdf_path.read_bytes()
    pages = _render_pages(pdf_bytes)
    if not any(p.strip() for p in pages):
        raise ValueError(
            "PDF 无文本层（疑似扫描件/图片版）。本系统靠提取文本工作，"
            "请先做 OCR 或改用文字版 PDF。"
        )
    body, appendix, cut_page = _split_body_appendix(pages)

    task_folder = out_dir / "task_folder"
    task_folder.mkdir(parents=True, exist_ok=True)
    (task_folder / "proposal_text.txt").write_text(body + "\n", encoding="utf-8")
    (task_folder / "appendix_text.txt").write_text(
        (appendix + "\n") if appendix else "（本申报书无附件材料）\n",
        encoding="utf-8",
    )
    shutil.copy2(RULES_SRC, task_folder / "RULES.txt")
    shutil.copy2(INSTR_SRC, task_folder / "TASK_INSTRUCTIONS.txt")
    shutil.copy2(pdf_path, task_folder / pdf_path.name)
    (out_dir / "README.txt").write_text(
        TASK_README.format(pdf_name=pdf_path.name), encoding="utf-8"
    )
    logger.info(
        "任务目录已生成: %s（正文 %d 页 / 附件 %d 页）",
        out_dir,
        cut_page,
        len(pages) - cut_page + 1 if appendix else 0,
    )
    return out_dir


# ============ 主流程 ============

async def _run(args: argparse.Namespace) -> int:
    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        logger.error(f"PDF 不存在: {pdf_path}")
        return 1

    # ---- 模式一：导出 harness2 任务目录（不调 LLM） ----
    if args.export_task:
        export_task(pdf_path, Path(args.export_task))
        return 0

    # ---- 环境变量准备（必须先于 audit2_0 的 provider import） ----
    from model.registry import resolve_provider, PROVIDERS

    provider = resolve_provider(args.provider)
    if provider not in PROVIDERS:
        available = ", ".join(sorted(PROVIDERS))
        logger.error(f"未知 provider: {provider}（可选: {available}）")
        return 1
    _apply_env(provider, args.api_key, args.model, args.base_url)

    # ---- 模式二：dry-prompt 自检 ----
    if args.dry_prompt:
        from pipeline.audit import build_prompts_from_pdf

        prompts, meta = await build_prompts_from_pdf(pdf_path.read_bytes())
        payload = {
            "item_id": args.item_id or pdf_path.stem,
            "pdf_source": str(pdf_path.resolve()),
            "mode": "dry-prompt",
            "n_prompts": len(prompts),
            "meta": meta,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if args.out:
            Path(args.out).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return 0

    # ---- 模式三：完整审查（前处理 → 6 模块 prompt → LLM → 49 条判定） ----
    from config import EXPECTED_RULE_COUNT
    from pipeline.audit import audit_pdf_bytes

    if not args.api_key:
        env_key = PROVIDER_ENV[provider]["key"]
        if not os.environ.get(env_key):
            logger.warning(
                "未提供 --api-key，且环境变量 %s 为空——LLM 调用可能失败", env_key
            )

    item_id = args.item_id or pdf_path.stem
    result = await audit_pdf_bytes(
        pdf_path.read_bytes(), item_id, pdf_source=str(pdf_path.resolve()), priority=0
    )
    if result.get("status") == "success" and result.get("rule_count") != EXPECTED_RULE_COUNT:
        result = {
            **result,
            "status": "error",
            "error_message": (
                f"规则条数异常: 期望 {EXPECTED_RULE_COUNT}, 实际 {result.get('rule_count', 0)}"
            ),
        }

    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        logger.info(f"结果已写入: {args.out}")
    return 0 if result.get("status") == "success" else 1


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
