#deepseek-v4-pro 	TPM:1000000 / QPM:60
#	hy3-preview 	TPM:1000000 / QPM:60
import asyncio
import logging
import os

from openai import AsyncOpenAI

from model.common import api_semaphore
from model.params import build_completion_kwargs, create_completion

logger = logging.getLogger("PDF-Audit-API")

# 模型名提升为常量：结果指纹需要记录它，模型一换缓存即失效。
HUNYUAN_MODEL = os.environ.get("HUNYUAN_MODEL", "glm-5.2")

_hunyuan_client = None


def get_hunyuan_client() -> AsyncOpenAI:
    global _hunyuan_client
    if _hunyuan_client is None:
        _hunyuan_client = AsyncOpenAI(
            # 兼容旧的非标准变量名，推荐改用 HUNYUAN_API_KEY
            api_key=os.environ.get("HUNYUAN_API_KEY")
            or os.environ.get("chenlei-yanfa200"),
            base_url="https://tokenhub.tencentmaas.com/v1",
        )
    return _hunyuan_client


async def hunyuanAPI(prompt, priority=0, retry_count=3):
    """异步调用混元 API，带重试机制。

    priority: 优先级（数值越小越优先，按 PDF 提交顺序传入）。
    """
    client = get_hunyuan_client()
    kwargs = build_completion_kwargs(
        HUNYUAN_MODEL, [{"role": "user", "content": prompt}]
    )
    for attempt in range(retry_count):
        try:
            async with api_semaphore.context(priority):
                completion = await create_completion(client, kwargs)
                return completion.choices[0].message.content
        except Exception as e:
            logger.error(f"API调用失败 (尝试 {attempt+1}/{retry_count}): {e}")
            if attempt < retry_count - 1:
                logger.info("等待3秒后重试...")
                await asyncio.sleep(3)
            else:
                logger.critical(f"API调用彻底失败，已达到最大重试次数 {retry_count}")
                return ""
    return ""
