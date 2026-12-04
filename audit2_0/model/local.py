"""本地部署模型 Provider（vLLM / Ollama / llama.cpp / Xinference 的 OpenAI 兼容接口）。

为什么值得本地化（相对云端 API 的真实优势，与模型大小无关）：
  1. 权重固定 —— 本地权重文件可算 sha256 并写入指纹，杜绝厂商静默更新
  2. 框架可控 —— 可关闭动态批处理、固定 kernel、开启确定性算法
  3. 可用 grammar-constrained decoding（GBNF / XGrammar / Outlines）
     强制输出合法 JSON，云端 API 用不了 —— 这是消除「格式类不可复现」的杀手锏

注意事项（踩坑点）：
  - vLLM 默认开 continuous batching，不同批次组合会影响浮点归约顺序，
    追求确定性时应压低并发或固定 seed（vLLM 的 per-request seed 有性能损耗）
  - llama.cpp server 的 seed 通常是进程级而非请求级，需以固定方式重启服务
  - 本地模型未必支持 response_format=json_schema，create_completion 会自动降级，
    但建议改用 grammar 约束来兜底，效果比 json_schema 更硬

用法：
  export AUDIT_LLM_PROVIDER=local
  export LOCAL_BASE_URL=http://127.0.0.1:8000/v1
  export LOCAL_MODEL=qwen2.5-7b-instruct
"""

from __future__ import annotations

import asyncio
import logging
import os

from openai import AsyncOpenAI

from config import LOCAL_MAX_RETRIES, LOCAL_TIMEOUT_SEC
from model.common import api_semaphore
from model.params import build_completion_kwargs, create_completion

logger = logging.getLogger("PDF-Audit-API")

LOCAL_BASE_URL = os.environ.get("LOCAL_BASE_URL", "http://127.0.0.1:8000/v1")
LOCAL_MODEL = os.environ.get("LOCAL_MODEL", "qwen2.5-7b-instruct")
# 本地模型通常不需要 api_key，但客户端要求非空字符串
LOCAL_API_KEY = os.environ.get("LOCAL_API_KEY", "local")

_local_client = None


def get_local_client() -> AsyncOpenAI:
    global _local_client
    if _local_client is None:
        _local_client = AsyncOpenAI(
            base_url=LOCAL_BASE_URL,
            api_key=LOCAL_API_KEY,
            # 本地推理慢（长模块 prefill 可达 10+ 分钟），SDK 默认 600s 会把请求
            # 打到超时并在服务端 cancel 任务，必须放大。
            timeout=LOCAL_TIMEOUT_SEC,
            max_retries=LOCAL_MAX_RETRIES,
        )
    return _local_client


async def localAPI(prompt, priority=0, retry_count=3):
    """调用本地部署的 OpenAI 兼容服务。"""
    client = get_local_client()
    kwargs = build_completion_kwargs(LOCAL_MODEL, [{"role": "user", "content": prompt}])
    for attempt in range(retry_count):
        try:
            async with api_semaphore.context(priority):
                completion = await create_completion(client, kwargs)
                return completion.choices[0].message.content
        except Exception as e:
            logger.error(f"本地模型调用失败 (尝试 {attempt+1}/{retry_count}): {e}")
            if attempt < retry_count - 1:
                await asyncio.sleep(3)
            else:
                logger.critical(f"本地模型调用彻底失败，已达最大重试次数 {retry_count}")
                return ""
    return ""
