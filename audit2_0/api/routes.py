"""HTTP 路由：只负责请求校验与调用 store / batch。"""

from __future__ import annotations

import time
from typing import List

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    HTTPException,
    Query,
    UploadFile,
)

from api.schemas import LocalPDFItem, PDFItem
from config import API_VERSION, DEFAULT_MAX_WORKERS
from services.batch import process_all_items
from services.localfile import LocalFileTooLarge, save_upload
from services.store import get_item, insert_waiting_batch, list_items, list_items_raw

router = APIRouter()


@router.get("/audit/health", tags=["健康检查"])
def health_check():
    return {
        "status": "success",
        "service": "内容审查API",
        "version": API_VERSION,
    }


@router.post("/audit")
async def audit(audit_request: List[PDFItem], background_tasks: BackgroundTasks):
    if not audit_request:
        raise HTTPException(status_code=400, detail="请求体不能为空")
    total_items = len(audit_request)

    insert_waiting_batch(
        [(item.id, str(item.url)) for item in audit_request]
    )

    run_id = time.strftime("%Y%m%d_%H%M%S")
    background_tasks.add_task(
        process_all_items, audit_request, total_items, DEFAULT_MAX_WORKERS, run_id
    )
    return {
        "status": "success",
        "run_id": run_id,
        "message": (
            f"审查任务已创建，共 {total_items} 个任务，run_id={run_id}，"
            f"失败记录见 runs/{run_id}/errors.json，可通过 GET /audit/{{item_id}} 查询状态"
        ),
    }


def _load_uploads(files: List[UploadFile]) -> List[LocalPDFItem]:
    """读取上传的 PDF 字节 → 落盘 → 组装任务项。"""
    if not files:
        raise HTTPException(status_code=400, detail="请至少上传一个 PDF 文件")

    items: List[LocalPDFItem] = []
    for upload in files:
        data = upload.file.read()
        if not data:
            raise HTTPException(
                status_code=400, detail=f"文件为空: {upload.filename}"
            )
        if not data.startswith(b"%PDF"):
            raise HTTPException(
                status_code=400,
                detail=f"不是有效的 PDF 文件（缺少 %PDF 文件头）: {upload.filename}",
            )
        try:
            saved = save_upload(upload.filename or "upload.pdf", data)
        except LocalFileTooLarge as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        items.append(LocalPDFItem(id=saved["item_id"], url=saved["url"]))

    return items


@router.post("/audit/upload", tags=["本地文件上传"])
async def audit_upload(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(..., description="一个或多个 PDF 文件"),
    wait: bool = Query(
        False, description="true = 同步等待全部处理完并返回摘要（自测推荐）",
    ),
):
    """上传本地 PDF 进行审查，补齐 /audit 只能吃公网 URL 的限制。

    上传内容按 sha256 落盘到 config.UPLOAD_DIR，item_id 也取内容短哈希，
    因此同一份 PDF 重复上传不会产生冗余任务，且能命中结果缓存。
    """
    items = _load_uploads(files)
    total_items = len(items)

    insert_waiting_batch([(item.id, item.url) for item in items])
    run_id = time.strftime("%Y%m%d_%H%M%S")

    if wait:
        await process_all_items(items, total_items, DEFAULT_MAX_WORKERS, run_id)
        summaries = []
        for item in items:
            row = get_item(item.id) or {}
            summaries.append(
                {
                    "item_id": item.id,
                    "url": item.url,
                    "status": row.get("status", "unknown"),
                    "cached": row.get("cached", False),
                    "fingerprint": row.get("fingerprint"),
                    "rule_count": row.get("rule_count"),
                    "processing_time": row.get("processing_time"),
                    "error_message": row.get("error_message"),
                }
            )
        return {
            "status": "success",
            "run_id": run_id,
            "total": total_items,
            "items": summaries,
            "message": "同步执行完毕，明细可用 GET /audit/{item_id} 获取",
        }

    background_tasks.add_task(
        process_all_items, items, total_items, DEFAULT_MAX_WORKERS, run_id
    )
    return {
        "status": "success",
        "run_id": run_id,
        "total": total_items,
        "items": [{"item_id": i.id, "url": i.url} for i in items],
        "message": (
            f"审查任务已创建，共 {total_items} 个任务，run_id={run_id}，"
            f"失败记录见 runs/{run_id}/errors.json，"
            f"可通过 GET /audit/{{item_id}} 查询状态"
        ),
    }


@router.get("/audit/items", tags=["查询任务列表"])
def get_items():
    """结构化任务列表（前端用，不含完整 result）。"""
    return list_items()


@router.get("/audit/all_items", tags=["查询所有任务"])
def get_all_items():
    return list_items_raw()


@router.get("/audit/{item_id}")
def get_item_result(item_id: str):
    """获取单个项目的处理结果"""
    row = get_item(item_id)
    if not row:
        return {"item_id": item_id, "status": "failure"}
    return row
