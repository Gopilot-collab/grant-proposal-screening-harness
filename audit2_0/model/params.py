"""LLM 采样参数集中构造。

可复现性的第一道闸门：把 temperature / top_p / seed / response_format
从「各 provider 各写各的、实际全用服务端默认」收敛到一处。

服务端默认 temperature 通常是 1.0，意味着同一份 prompt 每次采样结果都可能不同。
这里默认改为贪心解码（temperature=0），并显式传 seed。
"""

from __future__ import annotations

import logging

from config import (
    LLM_RESPONSE_FORMAT,
    LLM_SEED,
    LLM_TEMPERATURE,
    LLM_TOP_P,
)
from model.schemas import REVIEW_RESPONSE_FORMAT

logger = logging.getLogger("PDF-Audit-API")

# 厂商返回「不支持该参数」时的典型特征串
_UNSUPPORTED_HINTS = (
    "response_format",
    "unsupported",
    "not supported",
    "unknown parameter",
    "invalid_parameter",
    "extra_forbidden",
)


def build_completion_kwargs(model: str, messages: list[dict]) -> dict:
    """构造 chat.completions.create 的固定参数集。"""
    kwargs: dict = {
        "model": model,
        "messages": messages,
        "temperature": LLM_TEMPERATURE,
        "top_p": LLM_TOP_P,
    }
    if LLM_SEED is not None:
        kwargs["seed"] = LLM_SEED
    if LLM_RESPONSE_FORMAT:
        kwargs["response_format"] = REVIEW_RESPONSE_FORMAT
    return kwargs


def sampling_signature() -> dict:
    """采样参数指纹，用于结果缓存的 key 与落库追溯。"""
    return {
        "temperature": LLM_TEMPERATURE,
        "top_p": LLM_TOP_P,
        "seed": LLM_SEED,
        "response_format": bool(LLM_RESPONSE_FORMAT),
    }


def _looks_like_unsupported_param(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(hint in text for hint in _UNSUPPORTED_HINTS)


async def create_completion(client, kwargs: dict):
    """调用模型；若厂商不支持 response_format，自动降级重试一次。

    各家 OpenAI 兼容网关对 json_schema 的支持度不一，硬失败会让「启用结构化输出」
    这一改进无法落地，所以这里做一次保守降级，并留下 warning 提示。
    """
    try:
        return await client.chat.completions.create(**kwargs)
    except Exception as exc:  # noqa: BLE001 - 需要按消息内容判断降级
        if "response_format" not in kwargs or not _looks_like_unsupported_param(exc):
            raise
        logger.warning(
            f"该网关不支持 response_format，降级为纯文本输出后重试: {exc}"
        )
        fallback = {k: v for k, v in kwargs.items() if k != "response_format"}
        return await client.chat.completions.create(**fallback)
