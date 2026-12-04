#RPM 500 TPM 2000000
import asyncio
import logging
import os

from openai import AsyncOpenAI

from model.common import api_semaphore
from model.params import build_completion_kwargs, create_completion
from model.usage import record_token_usage

logger = logging.getLogger("PDF-Audit-API")

# 模型名提升为常量：结果指纹需要记录它，模型一换缓存即失效。
ALI_MODEL = os.environ.get("ALI_MODEL", "glm-5.2")

# 端点可配置化。原来的实现把 base_url 硬编码在代码里，换 maas 实例
# 只能改源码；现在默认沿用原值，可用环境变量 ALI_BASE_URL 覆盖。
ALI_BASE_URL = os.environ.get(
    "ALI_BASE_URL",
    "<YOUR_COMPATIBLE_MODE_ENDPOINT>",
)

_ali_client = None


def get_ali_client() -> AsyncOpenAI:
    global _ali_client
    if _ali_client is None:
        _ali_client = AsyncOpenAI(
            api_key=os.environ.get("DASHSCOPE_API_KEY"),
            base_url=ALI_BASE_URL,
        )
    return _ali_client


async def aliAPI(prompt, priority=0, retry_count=3):
    client = get_ali_client()
    kwargs = build_completion_kwargs(ALI_MODEL, [{"role": "user", "content": prompt}])
    for attempt in range(retry_count):
        try:
            async with api_semaphore.context(priority):
                completion = await create_completion(client, kwargs)
                if completion.usage:
                    await record_token_usage(
                        completion.usage, provider="ali", model=ALI_MODEL
                    )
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


if __name__ == "__main__":
    print(asyncio.run(aliAPI("你好，请介绍一下你自己")))
