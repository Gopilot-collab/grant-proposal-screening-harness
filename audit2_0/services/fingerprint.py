"""复现指纹：把「这份结果是怎么跑出来的」固化成可比对的字符串。

解决的问题：结果不可复现时，光看结果无法判断是
  a) 输入变了（PDF/前处理/prompt 模板）
  b) 模型变了（provider / 模型名 / 采样参数）
  c) 还是纯模型随机性
有了指纹就能把 c 单独隔离出来。
"""

from __future__ import annotations

import hashlib
import json

from config import MODEL_WEIGHTS_SHA256, PIPELINE_VERSION
from model.params import sampling_signature


def pdf_sha256(pdf_bytes: bytes) -> str:
    return hashlib.sha256(pdf_bytes).hexdigest()


def prompt_sha256(prompts: list[str]) -> str:
    """对 6 段 prompt 整体取指纹。

    逐段拼接而非整体 join，避免不同分段方式产生相同的拼接结果。
    """
    h = hashlib.sha256()
    for i, p in enumerate(prompts):
        h.update(f"[{i}]".encode("utf-8"))
        h.update(len(p).to_bytes(8, "big"))
        h.update(p.encode("utf-8"))
    return h.hexdigest()


def build_fingerprint(
    pdf_bytes: bytes,
    prompts: list[str],
    provider: str,
    model: str,
) -> dict:
    """构造完整指纹。

    cache_key 只含「决定输出内容」的要素，不含 item_id / 时间 / 并发顺序。
    """
    pdf_fp = pdf_sha256(pdf_bytes)
    prompt_fp = prompt_sha256(prompts)
    sampling = sampling_signature()

    payload = {
        "pipeline_version": PIPELINE_VERSION,
        "pdf_sha256": pdf_fp,
        "prompt_sha256": prompt_fp,
        "provider": provider,
        "model": model,
        "sampling": sampling,
    }
    # 本地部署时可锁定权重文件；云端 Provider 通常留空
    if MODEL_WEIGHTS_SHA256:
        payload["weights_sha256"] = MODEL_WEIGHTS_SHA256
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    cache_key = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return {
        **payload,
        "cache_key": cache_key,
    }
