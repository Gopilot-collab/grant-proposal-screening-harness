"""批量任务编排：下载 → 管线 → 校验 → 写库。"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from config import (
    DEFAULT_MAX_WORKERS,
    EXPECTED_RULE_COUNT,
    LOCAL_PDF_CONCURRENCY,
    PDF_CONCURRENCY,
    RESULT_CACHE_ENABLED,
)
from model.registry import resolve_provider
from pipeline.audit import audit_pdf_bytes
from services.download import download_pdf
from services.errors import build_error_entry, save_errors_json
from services.store import find_cached_result, set_error, set_processing, set_success

if TYPE_CHECKING:
    from api.schemas import AnyPDFItem

logger = logging.getLogger("PDF-Audit-API")


def resolve_pdf_concurrency(max_workers: int) -> int:
    """决定批量任务同时跑几份 PDF。

    模块级并发（pipeline.audit.resolve_module_concurrency）管「一份 PDF 内部」，
    这里管「几份 PDF 之间」。两者相乘才是对本地推理服务的真实压力：
    AUDIT_MODULE_CONCURRENCY=1 只管住单份，5 份并发照样能把 llama-server 打满。

    云端 → 保持调用方给的 max_workers；本地 → 默认 1 份一份跑。
    显式设置 AUDIT_PDF_CONCURRENCY 时以它为准（便于压测多份并行）。
    """
    if PDF_CONCURRENCY and PDF_CONCURRENCY > 0:
        return PDF_CONCURRENCY
    if resolve_provider() == "local":
        return max(1, min(max_workers, LOCAL_PDF_CONCURRENCY))
    return max(1, max_workers)


async def process_pdf(pdf_url: str, item_id: str, priority: int = 0):
    """下载 PDF 并执行审核，生成评估报告并写入数据库。

    priority: 该 PDF 在 API 阶段的优先级（数值越小越优先，按提交顺序）。
    """
    url_str = str(pdf_url)
    pdf_bytes = await download_pdf(url_str)
    if not pdf_bytes:
        result = {
            "item_id": item_id,
            "pdf_url": url_str,
            "status": "error",
            "processing_time": 0,
            "error_message": "PDF下载失败",
        }
        set_error(item_id, result["error_message"], 0)
        return result

    # 命中指纹缓存时不再调 LLM，直接复用历史结果 —— 可复现性的最后一道保险
    cache_lookup = find_cached_result if RESULT_CACHE_ENABLED else None
    audit_result = await audit_pdf_bytes(
        pdf_bytes, item_id, url_str, priority=priority, cache_lookup=cache_lookup
    )
    processing_time = audit_result.get("processing_time", 0)

    if audit_result["status"] == "success":
        rule_count = audit_result.get("rule_count", 0)
        if rule_count != EXPECTED_RULE_COUNT:
            error_message = (
                f"规则条数异常: 期望 {EXPECTED_RULE_COUNT}, 实际 {rule_count}"
            )
            set_error(item_id, error_message, processing_time)
            return {
                "item_id": item_id,
                "pdf_url": url_str,
                "status": "error",
                "processing_time": processing_time,
                "error_message": error_message,
                "rule_count": rule_count,
                "parsed_rows": rule_count,
            }

        set_success(
            item_id,
            audit_result["result"],
            processing_time,
            audit_result.get("fingerprint"),
            cached=audit_result.get("cached", False),
        )
        return {
            "item_id": item_id,
            "pdf_url": url_str,
            "status": "success",
            "processing_time": processing_time,
            "result": audit_result["result"],
            "cached": audit_result.get("cached", False),
            "fingerprint": audit_result.get("fingerprint"),
        }

    error_message = audit_result.get("error_message", "未知错误")
    set_error(item_id, error_message, processing_time)
    return {
        "item_id": item_id,
        "pdf_url": url_str,
        "status": "error",
        "processing_time": processing_time,
        "error_message": error_message,
    }


async def process_all_items(
    items: list[AnyPDFItem],
    total_items: int,
    max_workers: int = DEFAULT_MAX_WORKERS,
    run_id: str = "",
):
    """使用异步队列控制并发处理"""
    requested = max_workers
    max_workers = resolve_pdf_concurrency(max_workers)
    if max_workers != requested:
        logger.info(
            f"批量并发度按 provider 下调：{requested} → {max_workers}"
            f"（本地 model，避免多份 PDF × 多模块同时抢推理服务）"
        )
    completed_count = 0
    count_lock = asyncio.Lock()
    errors: list[dict] = []
    errors_lock = asyncio.Lock()
    queue: asyncio.Queue = asyncio.Queue()

    for priority, item in enumerate(items):
        await queue.put((priority, item))

    async def record_failure(
        item: AnyPDFItem, error: str, parsed_rows: int | None = None
    ) -> None:
        async with errors_lock:
            errors.append(
                build_error_entry(item.id, str(item.url), error, parsed_rows)
            )
            if run_id:
                try:
                    save_errors_json(run_id, errors)
                except Exception as save_err:
                    logger.warning(f"流式写盘 errors.json 失败: {save_err}")

    async def worker():
        nonlocal completed_count
        while True:
            try:
                priority, item = queue.get_nowait()
            except asyncio.QueueEmpty:
                break

            try:
                set_processing(item.id)
                result = await process_pdf(item.url, item.id, priority=priority)
                if result.get("status") != "success":
                    await record_failure(
                        item,
                        result.get("error_message", "未知错误"),
                        result.get("parsed_rows"),
                    )
                    async with count_lock:
                        completed_count += 1
                    logger.error(
                        f"任务 {completed_count}/{total_items} 处理失败: {item.id} - "
                        f"{result.get('error_message')}"
                    )
                else:
                    async with count_lock:
                        completed_count += 1
                    logger.info(
                        f"任务 {completed_count}/{total_items} 处理完成: {item.id}"
                    )
            except Exception as e:
                error_message = str(e)
                set_error(item.id, error_message)
                await record_failure(item, error_message)
                async with count_lock:
                    completed_count += 1
                logger.error(
                    f"任务 {completed_count}/{total_items} 处理失败: {item.id} - {e}"
                )
            finally:
                queue.task_done()

    workers = [asyncio.create_task(worker()) for _ in range(max_workers)]
    await queue.join()
    await asyncio.gather(*workers)
    if run_id:
        save_errors_json(run_id, errors)
