"""集中配置常量，避免散落在 app / services 中。"""

import os
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    """极简 .env 加载器（标准库实现，不引入 python-dotenv 依赖）。

    只补充「进程里还没有」的变量：shell 里 export 的值优先级更高，
    这样临时换模型/换 key 不用改文件。
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except (FileNotFoundError, OSError):
        return

    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

EXPECTED_RULE_COUNT = 49
DB_PATH = Path("audit.db")
RUNS_DIR = Path("runs")

# ============ 本地文件上传 ============
UPLOAD_DIR = Path(os.environ.get("AUDIT_UPLOAD_DIR", "uploads"))
# 单个文件上限（MB）。同类基金申报书通常 1-20MB，给到 100MB 足够宽松。
MAX_UPLOAD_MB = int(os.environ.get("AUDIT_MAX_UPLOAD_MB", "100") or 100)
# 是否允许 file:// 形式的本地路径。本地自测必须开，
# 公网部署时应置 0，否则会被用来读取服务器任意本地文件。
ALLOW_LOCAL_FILE = os.environ.get("AUDIT_ALLOW_LOCAL_FILE", "1").strip().lower() not in (
    "0", "off", "false", "no", "n",
)

DEFAULT_MAX_WORKERS = 5

DOWNLOAD_RETRY_COUNT = 3
DOWNLOAD_RETRY_DELAY = 3
DOWNLOAD_TIMEOUT = 60

API_HOST = "0.0.0.0"
API_PORT = 8000
API_VERSION = "2.0.0"


# ============ 可复现性相关配置 ============
# 管线版本：prompt 模板、前处理逻辑、规则集任一变更都应递增，
# 否则旧缓存会被误判为「同一份结果」而直接复用。
PIPELINE_VERSION = os.environ.get("AUDIT_PIPELINE_VERSION", "2.1.0")


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int | None) -> int | None:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() not in ("0", "off", "false", "no", "n")


# 采样参数：默认贪心解码，消除采样随机性。
# 注意 temperature=0 只大幅降低、不保证 100% 一致（浮点/批处理非确定性），
# 因此仍需配合 seed 与结果缓存。
LLM_TEMPERATURE = _env_float("AUDIT_TEMPERATURE", 0.0)
LLM_TOP_P = _env_float("AUDIT_TOP_P", 1.0)
# 设为 0 或空表示不传 seed（部分厂商不支持）
LLM_SEED = _env_int("AUDIT_SEED", 20260101)

# 是否启用结构化输出约束。已定义 REVIEW_RESPONSE_FORMAT 却未传入 create()，
# 导致输出格式全靠 prompt 文字约束，是解析失败/条数不足的主因。
LLM_RESPONSE_FORMAT = _env_bool("AUDIT_RESPONSE_FORMAT", True)

# 规则 23「近 5 年文献」依赖「当前年份」。跨年跑同一份 PDF 结果会变。
# 显式指定后可锁定；未指定则取系统当前年。
REFERENCE_YEAR = _env_int("AUDIT_REFERENCE_YEAR", None)

# 本地部署时的权重文件指纹（如 `sha256sum model.safetensors`）。
# 非空则参与 cache_key：本地换权重文件后旧结果自动失效。
# 云端 Provider 用不到（无法感知厂商侧更新），留空即可。
MODEL_WEIGHTS_SHA256 = os.environ.get("AUDIT_MODEL_WEIGHTS_SHA256", "").strip()

# 本地 Provider 的 HTTP 超时（秒）。
# 为什么必须单独调：openai SDK 默认 timeout=600s，而本地 CPU/集显推理的
# prefill 只有 ~20 tokens/s，长模块（如模块一 12.5k token）光 prefill 就超过 600s，
# 于是请求在服务端被 cancel，客户端抛 APITimeoutError —— 表现为「跑不出结果」，
# 而非模型本身失败。超时是传输层参数，不进指纹，不影响可复现性。
LOCAL_TIMEOUT_SEC = _env_float("AUDIT_LOCAL_TIMEOUT_SEC", 1800.0)
# SDK 内部重试次数。默认 2 会与 provider 自己的 retry 叠加成 3×3 次长耗时重试，
# 本地场景下单次请求已很长，这里压到 0，重试交给 provider 层统一控制。
LOCAL_MAX_RETRIES = _env_int("AUDIT_LOCAL_MAX_RETRIES", 0)

# 结果缓存：同一 (pdf_sha256, prompt_sha256, provider, model, params, pipeline_version)
# 命中且原任务成功，则直接复用，不再调 LLM。
RESULT_CACHE_ENABLED = _env_bool("AUDIT_RESULT_CACHE", True)
# 0 表示不限时间
RESULT_CACHE_MAX_AGE_DAYS = _env_int("AUDIT_RESULT_CACHE_MAX_AGE_DAYS", 0)

# 单模块重复采样投票次数：1 = 不投票（默认）。
# 设为 3 表示每模块跑 3 次取多数，成本 ×3，用于「高置信」复核模式。
LLM_VOTE_ROUNDS = _env_int("AUDIT_VOTE_ROUNDS", 1) or 1

# 模型漏输出某些规则时，是否按 prompt 既有约定「证据不足 → 不符合」自动补齐到 49 条。
# 关闭则维持原行为：条数不足即整份判 error。
NORMALIZE_MISSING_RULES = _env_bool("AUDIT_NORMALIZE_MISSING_RULES", True)

# ============ 模块级调度并发度 ============
# 一份 PDF 会被拆成 6 个模块 prompt（模块一最长，2.pdf 实测 22,528 字符）。
# 并发跑能把总耗时压到「最慢的那个模块」，但代价是同时占用多个 llama-server
# slot 与 CPU 线程：
#   云端 API（hunyuan / doubao / ali）：没有本地 slot 上限，并发越高越省时。
#   本地 CPU / 集显推理：6 路并发 prefill 互相抢占线程与 slot，长请求被回收，
#     输出截断 → JSON 解析失败 → 该模块规则整批缺失并被强制补「不符合」
#     （2026-11-05 实测：module1000 模型 49 条里 19 条这样丢掉，模块一 12 条全灭）。
# 取值：0 = 自动（local → LOCAL_MODULE_CONCURRENCY；其余 → 全部模块并发）
#       1 = 严格串行（本机 CPU 的推荐值）
#       N = 最多 N 路并发（N ≥ 模块数时等同全并发）
MODULE_CONCURRENCY = _env_int("AUDIT_MODULE_CONCURRENCY", 0)
# 自动档下本地 provider 的并发度。llama-server 若把 n_slots 和 -t 都留足，
# 可试 2；实测 CPU 单机 1 最稳。
LOCAL_MODULE_CONCURRENCY = max(
    1, _env_int("AUDIT_LOCAL_MODULE_CONCURRENCY", 1) or 1
)

# 批量任务的 PDF 级并发度（一次提交多份 PDF 时同时跑几份）。
# 与模块级并发相乘才是真实压力：本机 CPU 上 5 份 × 6 模块 = 30 路请求，
# 比单纯 6 模块并发更容易触发 slot 回收与截断。
# 取值：0 = 自动（local → LOCAL_PDF_CONCURRENCY；其余 → 沿用 DEFAULT_MAX_WORKERS）
PDF_CONCURRENCY = _env_int("AUDIT_PDF_CONCURRENCY", 0)
LOCAL_PDF_CONCURRENCY = max(1, _env_int("AUDIT_LOCAL_PDF_CONCURRENCY", 1) or 1)
