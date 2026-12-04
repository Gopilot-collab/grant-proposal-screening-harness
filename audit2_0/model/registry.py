"""LLM provider 注册表，供 app 与 eval 切换模型。"""
import os
from collections.abc import Awaitable, Callable

from model.ali import ALI_MODEL, aliAPI
from model.custom import CUSTOM_MODEL, customAPI
from model.doubao import DOUBAO_MODEL, doubaoAPI
from model.hunyuan import HUNYUAN_MODEL, hunyuanAPI
from model.local import LOCAL_MODEL, localAPI

LLMCallable = Callable[..., Awaitable[str]]

PROVIDERS: dict[str, LLMCallable] = {
    "hunyuan": hunyuanAPI,
    "doubao": doubaoAPI,
    "ali": aliAPI,
    "custom": customAPI,
    "local": localAPI,
}

# 模型名参与指纹计算：供应商一换模型，旧结果缓存应当失效。
MODEL_NAMES: dict[str, str] = {
    "hunyuan": HUNYUAN_MODEL,
    "doubao": DOUBAO_MODEL,
    "ali": ALI_MODEL,
    "custom": CUSTOM_MODEL,
    "local": LOCAL_MODEL,
}

DEFAULT_PROVIDER = "hunyuan"


def resolve_provider(provider: str | None = None) -> str:
    return (provider or os.environ.get("AUDIT_LLM_PROVIDER") or DEFAULT_PROVIDER).lower()


def resolve_model_name(provider: str | None = None) -> str:
    return MODEL_NAMES.get(resolve_provider(provider), "")


def get_llm_api(provider: str | None = None) -> LLMCallable:
    name = resolve_provider(provider)
    if name not in PROVIDERS:
        available = ", ".join(sorted(PROVIDERS))
        raise ValueError(f"未知模型 provider: {name}，可选: {available}")
    return PROVIDERS[name]
