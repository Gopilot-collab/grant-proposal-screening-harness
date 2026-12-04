"""本地文件读取与上传落盘。

设计要点：
1. 上传的文件按内容哈希命名（content-addressed）。同一份 PDF 重复上传
   落到的路径一致，配合 fingerprint 缓存可直接复现历史结果，也为
   「改 prompt / 换模型后重跑对比」提供稳定的输入。
2. file:// 只是一层薄封装 —— worker 依旧走 `download_pdf`，不必为本地
   文件单开一条分支，避免出现两套 behaviour。
3. ALLOW_LOCAL_FILE 关掉时拒绝一切 file://，公网部署必须关闭，
   否则接口可被用来读取服务器上的任意本地文件。
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from urllib.parse import unquote, urlparse

from config import ALLOW_LOCAL_FILE, MAX_UPLOAD_MB, UPLOAD_DIR

logger = logging.getLogger("PDF-Audit-API")

LOCAL_SCHEME = "file"


class LocalFileDisabled(Exception):
    """本地文件读取被配置禁用。"""


class LocalFileTooLarge(Exception):
    """上传文件超过上限。"""

    def __init__(self, size: int, limit_mb: int):
        self.size = size
        self.limit_mb = limit_mb
        super().__init__(f"文件过大: {size / 1048576:.1f}MB，上限 {limit_mb}MB")


def is_local_url(url: str) -> bool:
    return str(url).startswith(f"{LOCAL_SCHEME}://")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _url_to_path(url: str) -> Path:
    """file:///D:/x/y.pdf 与 file://./rel.pdf 都转成可读路径。"""
    parsed = urlparse(str(url))
    # Windows 盘符：urlparse("file:///D:/a.pdf").path == "/D:/a.pdf"
    path = unquote(parsed.path).lstrip("/")
    if not path:
        path = unquote(parsed.netloc)
    return Path(path)


def read_local_file(url: str) -> bytes:
    """读取 file:// 指向的本地 PDF。"""
    if not ALLOW_LOCAL_FILE:
        raise LocalFileDisabled(
            "本地文件读取已禁用（AUDIT_ALLOW_LOCAL_FILE=0），如需开启请显式配置"
        )
    path = _url_to_path(url)
    if not path.is_file():
        raise FileNotFoundError(f"本地文件不存在: {path}")
    data = path.read_bytes()
    if not data:
        raise ValueError(f"本地文件为空: {path}")
    return data


def save_upload(filename: str, data: bytes) -> dict:
    """把上传内容写入 uploads/，返回可供 worker 消费的任务描述。

    返回 dict 含 item_id / url / sha256 / size / path。
    """
    if not data:
        raise ValueError("上传内容为空")
    limit = MAX_UPLOAD_MB * 1024 * 1024
    if len(data) > limit:
        raise LocalFileTooLarge(len(data), MAX_UPLOAD_MB)

    digest = sha256_bytes(data)
    suffix = Path(filename or "upload.pdf").suffix.lower() or ".pdf"
    if suffix != ".pdf":
        suffix = ".pdf"

    target_dir = UPLOAD_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{digest[:16]}{suffix}"
    if not target.exists():
        target.write_bytes(data)

    return {
        # item_id 用内容短哈希，同一份 PDF 重传不会在库里堆积重复任务
        "item_id": f"upload_{digest[:12]}",
        "url": target.resolve().as_uri(),
        "sha256": digest,
        "size": len(data),
        "path": str(target.resolve()),
        "filename": filename or target.name,
    }
