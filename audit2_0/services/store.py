"""SQLite 任务状态存储。"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime
from typing import Any

from config import DB_PATH, RESULT_CACHE_MAX_AGE_DAYS

# 复现指纹列：用于追溯「这份结果是怎么跑出来的」以及结果缓存命中。
# 以 ALTER TABLE 增量添加，已有 audit.db 无需重建。
FINGERPRINT_COLUMNS: dict[str, str] = {
    "pdf_sha256": "TEXT",
    "prompt_sha256": "TEXT",
    "provider": "TEXT",
    "model_name": "TEXT",
    "pipeline_version": "TEXT",
    "sampling_params": "TEXT",
    "cache_key": "TEXT",
}

# 非指纹列：只用于观测。「这次结果是不是命中缓存拿的」是验证可复现性的
# 最直接指标 —— 同一份 PDF 第二次跑若 cached=1，说明没再问过模型。
EXTRA_COLUMNS: dict[str, str] = {
    "cached": "INTEGER DEFAULT 0",
    "rule_count": "INTEGER",
}


# ---------- 结果缓存（独立于任务表） ----------
# 为什么不直接查 audit_items：「重新投递同一个 item_id」时那条 URL 会被
# INSERT OR REPLACE 整行重置（上传场景的 item_id 就是内容哈希，重复上传
# 必然命中同一 id），旧结果连同 cache_key 一起被抹掉，缓存等于没做。
# 独立表只在任务成功时追加/覆盖，任务状态流转不影响它。
CACHE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS result_cache (
    cache_key TEXT PRIMARY KEY,
    item_id TEXT,
    result TEXT,
    rule_count INTEGER,
    provider TEXT,
    model_name TEXT,
    pipeline_version TEXT,
    create_time TEXT
)
"""


def _connect() -> sqlite3.Connection:
    return sqlite3.connect(str(DB_PATH))


_migrated = False


def _ensure_migrated() -> None:
    """首次写/查指纹列前做一次增量迁移（进程内只做一次）。"""
    global _migrated
    if _migrated:
        return
    with _connect() as conn:
        _ensure_columns(conn)
        conn.execute(CACHE_TABLE_SQL)
    _migrated = True


def _ensure_columns(conn: sqlite3.Connection) -> None:
    cursor = conn.cursor()
    cursor.execute("PRAGMA table_info(audit_items)")
    existing = {row[1] for row in cursor.fetchall()}
    for column, decl in {**FINGERPRINT_COLUMNS, **EXTRA_COLUMNS}.items():
        if column not in existing:
            cursor.execute(f"ALTER TABLE audit_items ADD COLUMN {column} {decl}")
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_items_cache_key ON audit_items(cache_key)"
    )
    conn.commit()


def init_db() -> None:
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_items (
                item_id TEXT PRIMARY KEY,
                pdf_url TEXT,
                status TEXT,
                result TEXT,
                error_message TEXT,
                processing_time REAL,
                create_time TEXT
            )
            """
        )
        conn.commit()
        _ensure_columns(conn)
        conn.execute(CACHE_TABLE_SQL)


def insert_waiting(item_id: str, pdf_url: str, create_time: str | None = None) -> None:
    if create_time is None:
        create_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT OR REPLACE INTO audit_items
            (item_id, pdf_url, status, create_time)
            VALUES (?, ?, ?, ?)
            """,
            (item_id, pdf_url, "waiting", create_time),
        )
        conn.commit()


def insert_waiting_batch(items: list[tuple[str, str]]) -> None:
    """items: [(item_id, pdf_url), ...]"""
    current_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    with _connect() as conn:
        cursor = conn.cursor()
        for item_id, pdf_url in items:
            cursor.execute(
                """
                INSERT OR REPLACE INTO audit_items
                (item_id, pdf_url, status, create_time)
                VALUES (?, ?, ?, ?)
                """,
                (item_id, pdf_url, "waiting", current_time),
            )
        conn.commit()


def set_processing(item_id: str) -> None:
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE audit_items SET status = ? WHERE item_id = ?",
            ("processing", item_id),
        )
        conn.commit()


def set_success(
    item_id: str,
    result: Any,
    processing_time: float,
    fingerprint: dict | None = None,
    cached: bool = False,
) -> None:
    """写入成功结果，并同时落盘复现指纹。"""
    _ensure_migrated()
    fp = fingerprint or {}
    parsed_rows = _count_rules(result)
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE audit_items
            SET status = 'success', result = ?, error_message = NULL, processing_time = ?,
                pdf_sha256 = ?, prompt_sha256 = ?, provider = ?, model_name = ?,
                pipeline_version = ?, sampling_params = ?, cache_key = ?,
                cached = ?, rule_count = ?
            WHERE item_id = ?
            """,
            (
                json.dumps(result, ensure_ascii=False),
                processing_time,
                fp.get("pdf_sha256"),
                fp.get("prompt_sha256"),
                fp.get("provider"),
                fp.get("model"),
                fp.get("pipeline_version"),
                json.dumps(fp.get("sampling") or {}, ensure_ascii=False, sort_keys=True),
                fp.get("cache_key"),
                1 if cached else 0,
                parsed_rows,
                item_id,
            ),
        )
        conn.commit()

    if not cached:
        # 缓存命中时结果本就来自这张表，无需回写
        save_result_cache(
            cache_key=fp.get("cache_key"),
            item_id=item_id,
            result=result,
            fingerprint=fp,
        )


def save_result_cache(
    cache_key: str | None,
    item_id: str,
    result: Any,
    fingerprint: dict | None = None,
) -> None:
    """成功结果入缓存表。同一 cache_key 以最新一次为准，key 为空则不写。"""
    if not cache_key:
        return
    _ensure_migrated()
    fp = fingerprint or {}
    create_time = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO result_cache
            (cache_key, item_id, result, rule_count, provider, model_name,
             pipeline_version, create_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cache_key,
                item_id,
                json.dumps(result, ensure_ascii=False),
                _count_rules(result),
                fp.get("provider"),
                fp.get("model"),
                fp.get("pipeline_version"),
                create_time,
            ),
        )
        conn.commit()


def clear_result_cache(cache_key: str | None = None) -> int:
    """清空结果缓存（不带 key 则全清）。改 prompt / 换权重想强制重跑时用。

    返回删除行数。
    """
    _ensure_migrated()
    with _connect() as conn:
        cursor = conn.cursor()
        if cache_key:
            cursor.execute("DELETE FROM result_cache WHERE cache_key = ?", (cache_key,))
        else:
            cursor.execute("DELETE FROM result_cache")
        deleted = cursor.rowcount
        conn.commit()
    return deleted


def _count_rules(result: Any) -> int | None:
    """统计 result 里的规则条数。

    result 可能是最终报告 {"审查结果": [...]}，也可能直接是 rows 列表。
    """
    rows = result
    if isinstance(result, dict):
        rows = result.get("审查结果")
    if isinstance(rows, (list, tuple)):
        return len(rows)
    return None


def find_cached_result(cache_key: str) -> dict | None:
    """按指纹命中历史成功结果（读独立缓存表，不受任务状态流转影响）。

    命中意味着 (PDF, prompt, provider, model, 采样参数, 管线版本) 全部一致，
    直接复用即可保证同一份 PDF 永远得到同一份报告。
    """
    if not cache_key:
        return None
    _ensure_migrated()
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT result, create_time
            FROM result_cache
            WHERE cache_key = ? AND result IS NOT NULL
            LIMIT 1
            """,
            (cache_key,),
        )
        row = cursor.fetchone()

    if not row:
        return None

    result_raw, create_time = row
    if RESULT_CACHE_MAX_AGE_DAYS and create_time:
        try:
            created = datetime.strptime(create_time, "%Y-%m-%d %H:%M:%S")
            if (datetime.now() - created).days > RESULT_CACHE_MAX_AGE_DAYS:
                return None
        except ValueError:
            pass

    try:
        return json.loads(result_raw)
    except (TypeError, ValueError):
        return None


def set_error(
    item_id: str, error_message: str, processing_time: float = 0
) -> None:
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE audit_items
            SET status = 'error', result = NULL, error_message = ?, processing_time = ?,
                cached = 0, rule_count = NULL
            WHERE item_id = ?
            """,
            (error_message, processing_time, item_id),
        )
        conn.commit()


def list_items_raw() -> list[tuple]:
    """返回 SELECT * 原始元组列表，保持 /audit/all_items 兼容。"""
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM audit_items")
        return cursor.fetchall()


def list_items() -> list[dict]:
    """结构化任务列表（不含完整 result，供前端列表使用）。"""
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT item_id, pdf_url, status, error_message, processing_time, create_time,
                   CASE WHEN result IS NOT NULL AND status = 'success' THEN 1 ELSE 0 END AS has_result
            FROM audit_items
            ORDER BY create_time DESC, item_id DESC
            """
        )
        rows = cursor.fetchall()

    items: list[dict] = []
    for row in rows:
        item_id, pdf_url, status, error_message, processing_time, create_time, has_result = row
        items.append(
            {
                "item_id": item_id,
                "pdf_url": pdf_url,
                "status": status,
                "error_message": error_message,
                "processing_time": processing_time,
                "create_time": create_time,
                "has_result": bool(has_result),
            }
        )
    return items


def get_item(item_id: str) -> dict | None:
    """返回结构化任务记录；不存在返回 None。"""
    _ensure_migrated()
    with _connect() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT item_id, pdf_url, status, result, error_message, processing_time, create_time,
                   pdf_sha256, prompt_sha256, provider, model_name, pipeline_version,
                   sampling_params, cache_key, cached, rule_count
            FROM audit_items
            WHERE item_id = ?
            """,
            (item_id,),
        )
        row = cursor.fetchone()

    if not row:
        return None

    (
        item_id_,
        pdf_url,
        status,
        result,
        error_message,
        processing_time,
        create_time,
        pdf_sha256,
        prompt_sha256,
        provider,
        model_name,
        pipeline_version,
        sampling_params,
        cache_key,
        cached,
        rule_count,
    ) = row

    fingerprint = None
    if cache_key:
        try:
            sampling = json.loads(sampling_params) if sampling_params else {}
        except (TypeError, ValueError):
            sampling = {}
        fingerprint = {
            "pdf_sha256": pdf_sha256,
            "prompt_sha256": prompt_sha256,
            "provider": provider,
            "model": model_name,
            "pipeline_version": pipeline_version,
            "sampling": sampling,
            "cache_key": cache_key,
        }

    return {
        "item_id": item_id_,
        "pdf_url": pdf_url,
        "status": status,
        "result": json.loads(result) if result and status == "success" else None,
        "error_message": error_message,
        "processing_time": processing_time,
        "create_time": create_time,
        "cached": bool(cached),
        "rule_count": rule_count,
        "fingerprint": fingerprint,
    }
