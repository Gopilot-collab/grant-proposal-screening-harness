# 通用 OpenAI 兼容提供商：任何提供 OpenAI 兼容 Chat Completions 接口的
# 国内外厂商（DeepSeek / 智谱 / Moonshot / OpenAI / xAI / 硅基流动 …）
# 都可用本 provider 接入：设 CUSTOM_BASE_URL + CUSTOM_MODEL + CUSTOM_API_KEY。
import asyncio
import logging
import os

from openai import AsyncOpenAI

from model.common import api_semaphore
from model.params import build_completion_kwargs, create_completion
from model.usage import record_token_usage

logger = logging.getLogger("PDF-Audit-API")

CUSTOM_MODEL = os.environ.get("CUSTOM_MODEL", "")
CUSTOM_BASE_URL = os.environ.get("CUSTOM_BASE_URL", "")

_custom_client = None


def get_custom_client() -> AsyncOpenAI:
    global _custom_client
    if _custom_client is None:
        if not CUSTOM_BASE_URL:
            raise ValueError(
                "custom provider 需要设置 CUSTOM_BASE_URL"
                "（厂商的 OpenAI 兼容端点，如 https://api.deepseek.com）"
            )
        _custom_client = AsyncOpenAI(
            api_key=os.environ.get("CUSTOM_API_KEY"),
            base_url=CUSTOM_BASE_URL,
        )
    return _custom_client


async def customAPI(prompt, priority=0, retry_count=3):
    """异步调用任意 OpenAI 兼容端点，带重试机制。

    priority: 优先级（数值越小越优先，按 PDF 提交顺序传入）。
    """
    if not CUSTOM_MODEL:
        logger.error("custom provider 需要设置 CUSTOM_MODEL（如 deepseek-chat）")
        return ""
    client = get_custom_client()
    kwargs = build_completion_kwargs(
        CUSTOM_MODEL, [{"role": "user", "content": prompt}]
    )
    for attempt in range(retry_count):
        try:
            async with api_semaphore.context(priority):
                completion = await create_completion(client, kwargs)
                if completion.usage:
                    await record_token_usage(
                        completion.usage, provider="custom", model=CUSTOM_MODEL
                    )
                return completion.choices[0].message.content
        except Exception as e:
            logger.error(f"custom API 调用失败 (尝试 {attempt+1}/{retry_count}): {e}")
            if attempt < retry_count - 1:
                logger.info("等待3秒后重试...")
                await asyncio.sleep(3)
            else:
                logger.critical(f"custom API 调用彻底失败，已达到最大重试次数 {retry_count}")
                return ""
    return ""
