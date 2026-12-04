"""SiliconFlow 连通性自检脚本（非 provider，未被 registry 注册）。

原实现把建客户端与发起请求写在模块顶层，一旦被任何模块 import 就会真实
调用外部 API 并打印结果。改为 __main__ 保护，避免误触发。
"""

import os

from openai import OpenAI


def main() -> None:
    client = OpenAI(
        api_key=os.environ.get("SILICONFLOW_API_KEY"),
        base_url="https://api.siliconflow.cn/v1",
    )
    response = client.chat.completions.create(
        model="zai-org/GLM-5.2",
        messages=[
            {"role": "system", "content": "你是一个有用的助手"},
            {"role": "user", "content": "你好，请介绍一下你自己"},
        ],
    )
    print(response.choices[0].message.content)


if __name__ == "__main__":
    main()
