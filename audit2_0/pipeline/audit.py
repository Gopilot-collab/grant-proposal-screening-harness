"""纯审核管线：PDF 字节入 → 报告出，不写数据库。"""

from __future__ import annotations

import asyncio
import logging
import time

from config import (
    LLM_VOTE_ROUNDS,
    LOCAL_MODULE_CONCURRENCY,
    MODULE_CONCURRENCY,
    REFERENCE_YEAR,
)
from model import get_llm_api
from model.registry import resolve_model_name, resolve_provider
from postprocess import parse_review_str, process_review_results, vote_merge
from preprocess import clean_text_with_meta, extract_pdf, splitpdf_with_report
from prompt import prompt_rule
from services.fingerprint import build_fingerprint

logger = logging.getLogger("PDF-Audit-API")


def resolve_module_concurrency(provider: str, n_modules: int) -> int:
    """决定这轮跑几个模块并行。

    优先级：AUDIT_MODULE_CONCURRENCY（显式指定）> 按 provider 的自动策略。
    自动策略的依据是「有没有本地 slot 预算」：
      - local：本机 llama-server 的 n_slots / 线程数是硬约束，默认串行；
      - 云端 provider：请求发到别人机房，并发只会更省时间，默认全并发。

    返回值恒 ≥ 1 且 ≤ 模块数，调用方无需再兜底。
    """
    if not n_modules:
        return 1
    if MODULE_CONCURRENCY and MODULE_CONCURRENCY > 0:
        wanted = MODULE_CONCURRENCY
    elif provider == "local":
        wanted = LOCAL_MODULE_CONCURRENCY
    else:
        wanted = n_modules
    return max(1, min(wanted, n_modules))


async def build_prompts_from_pdf(pdf_bytes: bytes) -> tuple[list[str], dict]:
    """前处理到 prompt 生成，不调用 LLM。

    返回 (prompts, meta)，meta 含 modules 键列表、页数来源、图像标记等，
    这些都会影响输出，因此全部记录以便复现时比对。
    """
    (
        truncated_text,
        has_global_image,
        has_section23_image,
        has_tech_route_image,
        body_pages,
    ) = await asyncio.to_thread(extract_pdf, pdf_bytes)
    if not truncated_text:
        raise ValueError("PDF内容为空")
    cleaned_text, last_page_num, page_num_source = await asyncio.to_thread(
        clean_text_with_meta, truncated_text, body_pages
    )
    modules, missing_sections = await asyncio.to_thread(
        splitpdf_with_report, cleaned_text
    )
    prompts = prompt_rule(
        modules,
        last_page_num,
        has_global_image,
        has_section23_image,
        has_tech_route_image,
        REFERENCE_YEAR,
    )
    meta = {
        "module_keys": list(modules.keys()),
        "module_lengths": {k: len(v or "") for k, v in modules.items()},
        # 模板里没有的章节。为空不代表没问题 —— 章节缺失会让依赖它的规则
        # 直接走「证据不足→不符合」，必须在结果里显性可见。
        "missing_sections": missing_sections,
        "last_page_num": last_page_num,
        "body_pages": body_pages,
        "page_num_source": page_num_source,
        "reference_year": REFERENCE_YEAR,
        "has_global_image": has_global_image,
        "has_section23_image": has_section23_image,
        "has_tech_route_image": has_tech_route_image,
        "prompt_count": len(prompts),
        "prompt_lengths": [len(p) for p in prompts],
    }
    return prompts, meta


async def audit_pdf_bytes(
    pdf_bytes: bytes,
    item_id: str,
    pdf_source: str = "",
    priority: int = 0,
    cache_lookup=None,
) -> dict:
    """从 PDF 字节流执行完整审核管线，不写数据库。

    priority: 该 PDF 在 API 阶段的优先级（数值越小越优先，按提交顺序）。
    cache_lookup: 可选回调 (cache_key) -> result|None，用于结果复用。
                  由调用方注入，保持本层不直接依赖数据库。
    """
    start_time = time.time()
    logger.info(f"开始处理PDF: {item_id}")
    try:
        prompts, meta = await build_prompts_from_pdf(pdf_bytes)

        provider = resolve_provider()
        model = resolve_model_name(provider)
        fingerprint = build_fingerprint(pdf_bytes, prompts, provider, model)

        if cache_lookup is not None:
            cached = cache_lookup(fingerprint["cache_key"])
            if cached is not None:
                logger.info(
                    f"{item_id} 命中结果缓存 cache_key={fingerprint['cache_key'][:12]}…，"
                    "跳过 LLM 调用"
                )
                return {
                    "item_id": item_id,
                    "pdf_source": pdf_source,
                    "status": "success",
                    "processing_time": round(time.time() - start_time, 2),
                    "result": cached,
                    "rule_count": len(cached.get("审查结果", [])),
                    "missing_rules": [],
                    "vote_rounds": 0,
                    # 命中缓存时没有真正调用模型，并发度不适用
                    "module_concurrency": None,
                    "cached": True,
                    "fingerprint": fingerprint,
                    "meta": meta,
                }

        llm_api = get_llm_api(provider)
        rounds = max(1, LLM_VOTE_ROUNDS or 1)

        async def run_module(prompt: str) -> list[list[dict]]:
            """返回该模块的 N 次采样结果（N=1 时为单元素列表）。"""
            if rounds == 1:
                return [parse_review_str(await llm_api(prompt, priority=priority))]
            if provider == "local":
                # 投票的 N 次采样并发跑同样会打满本地服务（模块级限流管不到
                # 模块内部），本地一律排队串行，投票语义不受顺序影响。
                serial: list[list[dict]] = []
                for _ in range(rounds):
                    serial.append(
                        parse_review_str(await llm_api(prompt, priority=priority))
                    )
                return serial
            raws = await asyncio.gather(
                *[llm_api(prompt, priority=priority) for _ in range(rounds)]
            )
            return [parse_review_str(raw) for raw in raws]

        # 模块级调度：并发度由 resolve_module_concurrency 统一决定。
        # 云端走并发（默认全部模块并行），本地 CPU 默认串行——6 路并发 prefill
        # 会互相抢占线程与 llama-server slot，长请求被回收后输出截断、JSON 解析
        # 失败，表现为整模块规则缺失并被强制补「不符合」（2026-11-05 实测 19/49）。
        concurrency = resolve_module_concurrency(provider, len(prompts))
        meta["module_concurrency"] = concurrency
        logger.info(
            f"{item_id} 模块调度：{len(prompts)} 模块 × 并发 {concurrency}"
            f"（provider={provider}，{'串行' if concurrency == 1 else '并发'}）"
        )

        # 注意：Semaphore 必须在循环外创建一次。建在协程内部的话每个任务各拿
        # 一把独立信号量，等于完全没有限流（首版就踩了这个坑）。
        sem = asyncio.Semaphore(concurrency) if concurrency > 1 else None

        async def run_module_guarded(prompt: str) -> list[list[dict]]:
            """受并发度约束的单模块执行器（并发=1 时等价于纯串行）。"""
            if sem is None:
                return await run_module(prompt)
            async with sem:
                return await run_module(prompt)

        if concurrency == 1:
            per_module = [await run_module(p) for p in prompts]
        else:
            # gather 保持返回顺序与 prompts 一致，便于逐模块对账。
            per_module = await asyncio.gather(*[run_module_guarded(p) for p in prompts])

        all_reviews = []
        for candidates in per_module:
            all_reviews.extend(vote_merge(candidates))

        final_report, missing_rules = process_review_results(all_reviews)
        processing_time = round(time.time() - start_time, 2)

        if missing_rules:
            logger.warning(
                f"{item_id} 模型漏返回规则 {missing_rules}，已按「证据不足→不符合」补齐"
            )

        return {
            "item_id": item_id,
            "pdf_source": pdf_source,
            "status": "success",
            "processing_time": processing_time,
            "result": final_report,
            # 必须是「最终报告」的条数而非 all_reviews 的条数：后者是归一化和
            # 去重之前的原始条数，模型多吐一条就会误判成「规则条数异常」。
            "rule_count": len(final_report.get("审查结果", [])),
            "missing_rules": missing_rules,
            "vote_rounds": rounds,
            # 实际生效的模块并发度。它不进 cache_key（属于调度参数，与指纹
            # 「只含决定输出内容的要素」的约定一致），但必须落进结果便于追溯：
            # 并发过高导致的截断型缺失，只能靠这个字段和 missing_rules 一起定位。
            "module_concurrency": concurrency,
            "cached": False,
            "fingerprint": fingerprint,
            "meta": meta,
        }
    except Exception as e:
        processing_time = round(time.time() - start_time, 2)
        logger.error(f"处理失败 {item_id}: {e}")
        return {
            "item_id": item_id,
            "pdf_source": pdf_source,
            "status": "error",
            "processing_time": processing_time,
            "error_message": str(e),
        }
