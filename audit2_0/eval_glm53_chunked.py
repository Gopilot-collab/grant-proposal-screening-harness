# -*- coding: utf-8 -*-
"""用 audit 切块逻辑对 2.pdf 切块，再逐条送 GLM-5.3 测评。

背景：GLM-5.3 对 prompt > ~9000 字符的模块会返回近乎空输出（实测模块一 22528
字符→"[\n" 2字符、模块三 12304→"[\n"、模块六 9639→"```"3字符），而 ≤8740 字符的
模块（二/四/五）能完整返回。

方案：
  1. 用 audit 的 extract_pdf / splitpdf_with_report 切块拿到各模块文本。
  2. 模块一（规则1-12）、模块三（规则18-26）、模块六（规则42-49）的规则按
     「单条拆分 + 最小必要文本」逐条送 GLM-5.3，每个 prompt 控制在 ~6000 字符内。
  3. 模块二/四/五的完整结果已在 glm53_6modules.json 里（上轮诊断），直接复用。
  4. 逐条串行调用，长超时（900s）+ 3 次重试。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8")
    except Exception:
        pass

from openai import AsyncOpenAI
from preprocess import extract_pdf, clean_text_with_meta, splitpdf_with_report
from postprocess.parse import parse_review_str

# 触发 config 的 _load_dotenv()，加载 .env 里的 DASHSCOPE_API_KEY
import config  # noqa: F401

PDF = Path("<LOCAL_PATH>/WorkBuddy/2026-10-19-10-46-39/2.pdf")
OUT_DIR = Path("<LOCAL_PATH>/WorkBuddy/2026-10-26-15-05-03/eval_out/glm53_2pdf")
PREV = OUT_DIR / "glm53_6modules.json"

BASE_URL = os.environ.get(
    "ALI_BASE_URL",
    "<YOUR_COMPATIBLE_MODE_ENDPOINT>",
)
MODEL = "glm-5.3"

# 通用判定约束
COMMON_HEADER = """你是一名严谨的科研项目规范性评估专家。请严格遵循下面这一条【评估规则与符合性标准】，对提供的项目文本进行判定。

【统一判定约束】
- 二元判定：仅输出「符合」或「不符合」。
- 证据不足或无法定位关键证据，默认判定为「不符合」，理由中写明「证据不足」。
- 理由需清晰具体，列出每一处有问题的地方。
- 只输出一个 JSON 对象，包含三个键："规则内容"、"理由"、"是否符合"。

"""

# 需要切块重测的规则（模块一/三/六）的精简判定标准
RULE_SPECS = {
    1: "整体篇幅对比同类基金同类别项目是否合适（20<=全文总页数<=50）。",
    2: "全文格式是否规范（标题序号匹配）。检查【二、立项依据】至【五、特色创新】的章级标题是否按「二、三、四、五」顺序出现、无跳章/重复；数字点式节号无悬空尾点、无同级重复、层级递进清晰；章内无嵌套「一、二、三、」式章级标题；无明显同级跳号。",
    3: "全文是否存在低级错误（错别字/缺字漏字/重复字；联系方式或邮箱缺失或格式无效；立项依据正文文献引用须用 [序号] 方括号格式）。",
    4: "文中使用的专业术语是否表述正确（对照通行学术定义；涉及达利雷生、苏维西塔单抗、恩度、科赛拉、先必新、必存、艾得辛、先诺欣等固定药品名时，检查有无错字/同音误写/指代错误）。",
    5: "文中涉及到的英文表述是否正确（拼写、基础语法、缩写/专名通行写法；不检查文献中的空格问题）。",
    6: "全文是否逻辑清晰，分点分层展示（围绕核心科学问题组织，呈现背景→目标→内容→创新逻辑链，无结构混乱或章节颠倒）。",
    7: "全文是否附有图文（前置信息为「有」则符合）。",
    8: "全文展示的图下方是否有图注作解释说明（技术路线图除外；有图名/图题或解释性图注即算有图注）。",
    9: "全文展示的图是否在正文中有对应标注（技术路线图除外；正文有「见图1」「如图1所示」「（图1）」等引用即算有标注）。",
    10: "全文前后表述是否一致（研究对象、研究目标、技术路线、关键指标无冲突或漂移）。",
    11: "全文对于首次出现的专业词汇是否有进行解释（立项依据及之后首次出现的专业术语/缩写，须有全称（缩写）释义，或已在前文模块解释过）。",
    12: "全文是否存在过于口语化的表述（有无明显非学术口语化表达）。",
    18: "立项依据是否包含1）课题背景 2）研究现状 3）当前亟待解决的问题（三类要素均可识别）。",
    19: "立项依据是否结合对应文献和前期结果（关键论点均有文献支撑[1]或前期结果支撑）。",
    20: "立项依据部分，引用文献对应的内容是否真实（无空引、无错配或不实映射）。",
    21: "参考文献总数是否在30-50篇之间。",
    22: "参考文献是否保持格式统一（属同一著录体系，仅允许合理差异）。",
    23: "参考文献中是否包含近5年的研究，引用近5年研究的数量是否合适（占比>=40%）。",
    24: "立项依据部分是否有子标题（存在带序号层级标题结构）。",
    25: "立项依据是否附有图文（前置信息为「有」则符合）。",
    26: "立项依据部分所有文字是否超过4000字（>4400字判不符合）。",
    42: "申请人及团队的研究领域与课题研究方向是否匹配。",
    43: "申请人及团队所在单位是否具备完成项目所需要的技术条件。",
    44: "申请人团队成员组成是否合理。",
    45: "申请人及团队的分工是否清晰、细化。",
    46: "申请人简介中，申请人发表的文章是否标注影响因子。",
    47: "申请人简介中，申请人发表的文章是否体现本人排序。",
    48: "申请人简介中，申请人发表的文章是否与本项目研究内容相关。",
    49: "项目经费预算中，参照同类基金同类项目，申请人填写的是否合理。",
}

# 各规则的最小必要证据文本来源
def build_evidence(modules, rule_num, meta):
    m1 = modules.get("一、课题项目概览", "")
    m2 = modules.get("二、立项依据", "")
    m3 = modules.get("三、项目的研究内容、研究目标，以及拟解决的关键科学问题", "")
    m4 = modules.get("四、拟采取的研究方案及可行性分析", "")
    m5 = modules.get("五、本项目的特色与创新之处", "")
    m6 = modules.get("六、年度研究计划及预期研究结果", "")
    m7 = modules.get("七、研究基础与工作条件", "")
    m8 = modules.get("八、申请人简介", "")
    budget = modules.get("项目预算表", "")
    last_page = meta.get("last_page_num", 0)

    # 标题结构（用于格式类规则）
    all_text = "\n".join(filter(None, [m1, m2, m3, m4, m5, m6, m7, m8, budget]))
    title_lines = [l for l in all_text.split("\n") if re.search(r"^\s*(?:[一二三四五六七八九十]+、|\d+\.\d+|\d+[\.、]|（[一二三四五六七八九十]+）)", l)]

    if rule_num == 1:
        return f"前置信息：全文总页数 = {last_page}。"
    if rule_num == 2:
        return "【全文标题结构】\n" + ("\n".join(title_lines) if title_lines else all_text[:3000])
    if rule_num in (3, 5, 10, 11, 12):
        # 全文扫描型，但控制长度：给立项依据+研究内容前段（核心正文）
        return (m2[:4000] + "\n\n" + m3[:2000]) if m2 else all_text[:5500]
    if rule_num == 4:
        return m1[:1500] + "\n\n" + m2[:3500] + "\n\n" + m3[:1000]
    if rule_num == 6:
        return "【全文标题结构】\n" + ("\n".join(title_lines) if title_lines else all_text[:3000])
    if rule_num == 7:
        return f"前置信息：全文是否附有图片 = {'有' if meta.get('has_global_image') else '无'}。"
    if rule_num == 8:
        return m2[:3500] + "\n\n" + m3[:1500]
    if rule_num == 9:
        return m2[:3500] + "\n\n" + m3[:1500]
    if rule_num in (18, 19, 20, 21, 22, 23, 24, 26):
        return m2[:5500]
    if rule_num == 25:
        return f"前置信息：立项依据是否附有图文 = {'有' if meta.get('has_section23_image') else '无'}。"
    if rule_num in (42, 43, 44, 45):
        return m7[:2500] + "\n\n" + m8[:2500]
    if rule_num in (46, 47, 48):
        return m8[:4000]
    if rule_num == 49:
        return budget[:3500]
    return all_text[:5500]


def build_single_prompt(rule_num, spec, evidence):
    return (
        COMMON_HEADER
        + f"【评估规则】\n规则{rule_num}：{spec}\n\n"
        + f"【待评估文本】\n{evidence}\n\n"
        + '【输出格式】请只输出如下 JSON 对象：\n'
        + f'{{"规则内容": "{rule_num}.{spec}", "理由": "...", "是否符合": "符合或不符合"}}\n'
    )


async def call_glm(client, prompt, retries=3):
    for attempt in range(retries):
        try:
            resp = await client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                top_p=1.0,
                seed=20260101,
            )
            return resp.choices[0].message.content
        except Exception as e:
            print(f"    调用失败(尝试{attempt+1}/{retries}): {type(e).__name__}: {e}", flush=True)
            if attempt < retries - 1:
                await asyncio.sleep(5)
    return ""


async def run_rule(client, rule_num, spec, evidence):
    prompt = build_single_prompt(rule_num, spec, evidence)
    print(f"  规则{rule_num} (evidence {len(evidence)}字符) 开始...", flush=True)
    t0 = time.time()
    raw = await call_glm(client, prompt)
    dt = time.time() - t0
    parsed = parse_review_str(raw)
    if parsed and isinstance(parsed[0], dict):
        obj = parsed[0]
        result = {
            "规则内容": obj.get("规则内容", f"{rule_num}.{spec}"),
            "是否符合": str(obj.get("是否符合", "")).strip(),
            "理由": str(obj.get("理由", "")).strip(),
        }
    else:
        result = {
            "规则内容": f"{rule_num}.{spec}",
            "是否符合": "不符合",
            "理由": f"解析失败({dt:.0f}s, 输出{len(raw)}字符): {raw[:150]}",
        }
    print(f"  规则{rule_num} 完成({dt:.0f}s) => {result['是否符合']}", flush=True)
    return result


async def main():
    api_key = os.environ.get("DASHSCOPE_API_KEY")
    client = AsyncOpenAI(api_key=api_key, base_url=BASE_URL, timeout=900.0)

    # 切块
    pdf = PDF.read_bytes()
    truncated_text, has_global_image, has_section23_image, has_tech_route_image, body_pages = (
        await asyncio.to_thread(extract_pdf, pdf)
    )
    cleaned_text, last_page_num, page_num_source = await asyncio.to_thread(
        clean_text_with_meta, truncated_text, body_pages
    )
    modules, missing_sections = await asyncio.to_thread(splitpdf_with_report, cleaned_text)

    meta = {
        "last_page_num": last_page_num,
        "has_global_image": has_global_image,
        "has_section23_image": has_section23_image,
        "has_tech_route_image": has_tech_route_image,
    }
    print(f"切块完成，模块: {list(modules.keys())}", flush=True)
    print(f"模块长度: {{k: len(v) for k,v in modules.items()}}", flush=True)

    # 需要切块重测的规则（模块一/三/六）
    rules_to_retest = [
        1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12,   # 模块一
        18, 19, 20, 21, 22, 23, 24, 25, 26,       # 模块三
        42, 43, 44, 45, 46, 47, 48, 49,            # 模块六
    ]

    results = {}
    for rn in rules_to_retest:
        evidence = build_evidence(modules, rn, meta)
        results[rn] = await run_rule(client, rn, RULE_SPECS[rn], evidence)

    # 复用上一轮模块二/四/五的完整结果
    prev_data = json.load(open(PREV, encoding="utf-8"))
    for entry in prev_data:
        if entry.get("module") in (2, 4, 5) and entry.get("full_raw"):
            parsed = parse_review_str(entry["full_raw"])
            for obj in parsed:
                if isinstance(obj, dict):
                    num = None
                    content = obj.get("规则内容", "")
                    m = re.match(r"^(\d+)", str(content).strip())
                    if m:
                        num = int(m.group(1))
                    if num and num not in results:
                        results[num] = {
                            "规则内容": content,
                            "是否符合": str(obj.get("是否符合", "")).strip(),
                            "理由": str(obj.get("理由", "")).strip(),
                            "来源": "上轮模块完整返回",
                        }
    print(f"\n已合并模块二/四/五结果，当前共 {len(results)} 条规则", flush=True)

    # 组装 49 条
    ordered = []
    for n in range(1, 50):
        if n in results:
            r = results[n]
            ordered.append({
                "规则内容（需带规则序号）": r["规则内容"],
                "评估结果": r["是否符合"],
                "理由": r["理由"],
            })
        else:
            ordered.append({
                "规则内容（需带规则序号）": f"{n}.（未返回）",
                "评估结果": "不符合",
                "理由": "未返回结果。",
            })

    comp = [i for i in ordered if i["评估结果"] == "符合"]
    noncomp = [i for i in ordered if i["评估结果"] == "不符合"]

    final = {
        "item_id": "2",
        "provider": "ali",
        "model": MODEL,
        "method": "audit切块 + 逐条送GLM-5.3",
        "total": len(ordered),
        "符合": len(comp),
        "不符合": len(noncomp),
        "审查结果": ordered,
    }
    out = OUT_DIR / "glm53_2pdf_chunked.json"
    out.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n=== GLM-5.3 切块测评完成 ===", flush=True)
    print(f"总规则 {len(ordered)}，符合 {len(comp)}，不符合 {len(noncomp)}", flush=True)
    print(f"结果已写入 {out}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
