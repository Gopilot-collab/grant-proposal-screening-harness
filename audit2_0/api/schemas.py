from typing import Union

from pydantic import BaseModel, HttpUrl


class PDFItem(BaseModel):
    url: HttpUrl
    id: str


class LocalPDFItem(BaseModel):
    """本地文件任务：url 可以是 http(s):// 也可以是 file://。

    PDFItem 的 url 强校验为 HttpUrl，无法承载 file://，
    因此单独定义。两者都有 id / url，worker 侧无差别消费。
    """

    url: str
    id: str


AnyPDFItem = Union[PDFItem, LocalPDFItem]
