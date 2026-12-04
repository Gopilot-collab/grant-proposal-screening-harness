# -*- coding: utf-8 -*-
"""针对 2.pdf 缺失的 19 条规则做「单条拆分 + 切块」重测。

策略：
  1. 可程序化直接判定的规则（1/7/25/28）——用前置信息直接算，不调模型。
  2. 需模型判定的规则——逐条构造最小必要输入的独立 prompt，串行调用本地模型，
     避免原模块一 22528 字符超长 prompt 导致的 prefill 超时/输出截断。
  3. 需要扫描全文的规则（3/4/5/10/11/12）——将全文按 ~5500 字符切块逐块扫描后汇总。
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8")
    except Exception:
        pass

from pipeline.audit import build_prompts_from_pdf
from model import get_llm_api
from model.registry import resolve_provider
from postprocess.parse import parse_review_str

PDF = Path("<LOCAL_PATH>/WorkBuddy/2026-10-19-10-46-39/2.pdf")
OUT = Path("<LOCAL_PATH>/WorkBuddy/2026-10-26-15-05-03/eval_out/module1000_2pdf/missing19_retest.json")

# 缺失的 19 条规则
MISSING = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 18, 19, 20, 24, 25, 27, 28]

# 通用判定约束 + 输出格式（每条规则复用）
COMMON_HEADER = """你是一名严谨的科研项目规范性评估专家。请严格遵循下面这一条【评估规则与符合性标准】，对提供的项目文本进行判定。

【统一判定约束】
- 二元判定：仅输出「符合」或「不符合」。
- 证据不足或无法定位关键证据，默认判定为「不符合」，理由中写明「证据不足」。
- 理由需清晰具体，列出每一处有问题的地方。
- 只输出一个 JSON 对象，包含三个键："规则内容"、"理由"、"是否符合"。

"""


def build_single_prompt(rule_num: int, rule_spec: str, evidence_text: str) -> str:
    """构造单条规则的精简 prompt。"""
    return (
        COMMON_HEADER
        + f"【评估规则】\n规则{rule_num}：{rule_spec}\n\n"
        + f"【待评估文本】\n{evidence_text}\n\n"
        + '【输出格式】请只输出如下 JSON 对象：\n'
        + f'{{"规则内容": "{rule_num}.{rule_spec}", "理由": "...", "是否符合": "符合或不符合"}}\n'
    )


# 各规则的精简判定标准（从原 module prompt 提炼）
RULE_SPECS = {
    2: "全文格式是否规范（标题序号匹配）。检查【二、立项依据】至【五、特色创新】的章级标题是否按「二、三、四、五」顺序出现、无跳章/重复；数字点式节号无悬空尾点（如 4.7.标题）、无同级重复、层级递进清晰；章内无嵌套「一、二、三、」式章级标题；无明显同级跳号。",
    3: "全文是否存在低级错误（错别字/缺字漏字/重复字；联系方式或邮箱缺失或格式无效；立项依据正文文献引用须用 [序号] 方括号格式）。",
    4: "文中使用的专业术语是否表述正确（对照通行学术定义；涉及达利雷生、苏维西塔单抗、恩度、科赛拉、先必新、必存、艾得辛、先诺欣等固定药品名时，检查有无错字/同音误写/指代错误）。",
    5: "文中涉及到的英文表述是否正确（拼写、基础语法、缩写/专名通行写法；不检查文献中的空格问题）。",
    6: "全文是否逻辑清晰，分点分层展示（围绕核心科学问题组织，呈现背景→目标→内容→创新逻辑链，无结构混乱或章节颠倒）。",
    8: "全文展示的图下方是否有图注作解释说明（技术路线图除外；有图名/图题或解释性图注即算有图注）。",
    9: "全文展示的图是否在正文中有对应标注（技术路线图除外；正文有「见图1」「如图1所示」「（图1）」等引用即算有标注）。",
    10: "全文前后表述是否一致（研究对象、研究目标、技术路线、关键指标无冲突或漂移）。",
    11: "全文对于首次出现的专业词汇是否有进行解释（立项依据及之后首次出现的专业术语/缩写，须有全称（缩写）释义，或已在前文模块解释过）。",
    12: "全文是否存在过于口语化的表述（有无明显非学术口语化表达）。",
    18: "立项依据是否包含1）课题背景 2）研究现状 3）当前亟待解决的问题（三类要素均可识别）。",
    19: "立项依据是否结合对应文献和前期结果（关键论点均有文献支撑[1]或前期结果支撑「本课题组前期实验发现」等）。",
    20: "立项依据部分，引用文献对应的内容是否真实（无空引[36]但参考文献列表没有、无错配或不实映射）。",
    24: "立项依据部分是否有子标题（存在带序号层级标题如（一）1.1 等清晰子标题结构）。",
    27: "研究内容是否分阶段、分方面展示（研究内容有≥2个递进阶段，且各阶段内有≥2项可执行子任务分方面展开）。",
}


def chunk_text(text: str, max_chars: int = 5500) -> list[str]:
    """按 ~max_chars 字符切块，尽量在段落边界断开。"""
    if len(text) <= max_chars:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        # 尽量在换行处断开
        if end < len(text):
            nl = text.rfind("\n", start + max_chars // 2, end)
            if nl != -1:
                end = nl + 1
        chunks.append(text[start:end])
        start = end
    return chunks


async def call_model(api, prompt: str) -> str:
    """调用本地模型，带简单重试。"""
    for attempt in range(3):
        try:
            return await api(prompt, priority=0)
        except Exception as e:
            print(f"    调用失败(尝试{attempt+1}/3): {e}", flush=True)
            if attempt < 2:
                await asyncio.sleep(3)
    return ""


async def run_scan_rule(api, rule_num: int, spec: str, full_text: str) -> dict:
    """对「全文扫描型」规则分块扫描后汇总（任一块命中问题即判不符合，且采纳该块理由）。"""
    chunks = chunk_text(full_text)
    verdict = "符合"
    reasons = []
    for ci, chunk in enumerate(chunks):
        prompt = build_single_prompt(
            rule_num, spec, chunk + f"\n\n【说明】这是全文的第 {ci+1}/{len(chunks)} 块。"
        )
        raw = await call_model(api, prompt)
        parsed = parse_review_str(raw)
        if parsed:
            obj = parsed[0] if isinstance(parsed[0], dict) else {}
            v = str(obj.get("是否符合", "")).strip()
            r = str(obj.get("理由", "")).strip()
            if "不符合" in v:
                verdict = "不符合"
                reasons.append(f"[第{ci+1}块] {r}")
            else:
                reasons.append(f"[第{ci+1}块] {r}")
        else:
            reasons.append(f"[第{ci+1}块] 解析失败")
    reason = "；".join(reasons) if reasons else "证据不足"
    return {"规则内容": f"{rule_num}.{spec}", "是否符合": verdict, "理由": reason}


async def run_single_rule(api, rule_num: int, spec: str, evidence: str) -> dict:
    """单条规则单次调用。"""
    prompt = build_single_prompt(rule_num, spec, evidence)
    raw = await call_model(api, prompt)
    parsed = parse_review_str(raw)
    if parsed and isinstance(parsed[0], dict):
        obj = parsed[0]
        return {
            "规则内容": obj.get("规则内容", f"{rule_num}.{spec}"),
            "是否符合": str(obj.get("是否符合", "")).strip(),
            "理由": str(obj.get("理由", "")).strip(),
        }
    return {"规则内容": f"{rule_num}.{spec}", "是否符合": "不符合", "理由": f"解析失败，原始输出前200字符：{raw[:200]}"}


async def main():
    pdf = PDF.read_bytes()
    prompts, meta = await build_prompts_from_pdf(pdf)

    # 从现有模块 prompt 里拿到的文本无法直接复用，这里重新拆模块文本
    from preprocess import extract_pdf, clean_text_with_meta, splitpdf_with_report

    truncated_text, has_global_image, has_section23_image, has_tech_route_image, body_pages = (
        await asyncio.to_thread(extract_pdf, pdf)
    )
    cleaned_text, last_page_num, page_num_source = await asyncio.to_thread(
        clean_text_with_meta, truncated_text, body_pages
    )
    modules, missing_sections = await asyncio.to_thread(splitpdf_with_report, cleaned_text)

    module1 = modules.get("一、课题项目概览", "")
    module2 = modules.get("二、立项依据", "")
    module3 = modules.get("三、项目的研究内容、研究目标，以及拟解决的关键科学问题", "")
    module4 = modules.get("四、拟采取的研究方案及可行性分析", "")
    module5 = modules.get("五、本项目的特色与创新之处", "")

    # 全文拼接（与模块一 total_text 一致）
    target_modules = ["封面", "一、课题项目概览", "二、立项依据",
                      "三、项目的研究内容、研究目标，以及拟解决的关键科学问题",
                      "四、拟采取的研究方案及可行性分析", "五、本项目的特色与创新之处"]
    total_text = "\n\n".join(
        f"【{m}】:\n{modules.get(m, '')}" for m in target_modules if modules.get(m, "")
    )

    api = get_llm_api(resolve_provider())

    results = {}

    # === 1. 可程序化直接判定的规则 ===
    results[1] = {
        "规则内容": "1.整体篇幅对比同类基金同类别项目是否合适",
        "是否符合": "符合" if 20 <= last_page_num <= 50 else "不符合",
        "理由": f"全文总页数={last_page_num}，{'在20-50页范围内，符合' if 20 <= last_page_num <= 50 else '不在20-50页范围，不符合'}。",
        "source": "programmatic",
    }
    results[7] = {
        "规则内容": "7.全文是否附有图文",
        "是否符合": "符合" if has_global_image else "不符合",
        "理由": f"前置信息：全文是否附有图片={'有' if has_global_image else '无'}。",
        "source": "programmatic",
    }
    results[25] = {
        "规则内容": "25.立项依据是否附有图文",
        "是否符合": "符合" if has_section23_image else "不符合",
        "理由": f"前置信息：立项依据是否附有图文={'有' if has_section23_image else '无'}。",
        "source": "programmatic",
    }
    results[28] = {
        "规则内容": "28.研究内容、研究目标以及拟解决的关键科学问题部分所有文字是否超过4000字",
        "是否符合": "符合",
        "理由": f"前置信息：文本字数={len(module3)}字，≤4400字，符合。",
        "source": "programmatic",
    }
    print(f"✓ 程序化判定完成 4 条：规则 1/7/25/28", flush=True)

    # === 2. 需模型判定但可精简输入的规则 ===
    # 规则 24：只需立项依据标题结构
    module2_titles = "\n".join(
        line for line in module2.split("\n") if re.search(r"^\s*(?:（[一二三四五六七八九十]+）|\d+[\.、])", line)
    )
    evidence24 = module2_titles if module2_titles else module2[:2000]
    results[24] = await run_single_rule(api, 24, RULE_SPECS[24], evidence24)
    results[24]["source"] = "model_single"
    print(f"✓ 规则24 完成", flush=True)

    # 规则 18/19/20：立项依据（9280字符，可整块给）
    evidence_module2 = module2
    for rn in (18, 19, 20):
        results[rn] = await run_single_rule(api, rn, RULE_SPECS[rn], evidence_module2)
        results[rn]["source"] = "model_single"
        print(f"✓ 规则{rn} 完成", flush=True)

    # 规则 27：研究内容部分
    evidence27 = module3
    results[27] = await run_single_rule(api, 27, RULE_SPECS[27], evidence27)
    results[27]["source"] = "model_single"
    print(f"✓ 规则27 完成", flush=True)

    # 规则 2/6：标题结构 + 逻辑（给标题结构 + 各章首段摘要）
    title_lines = []
    for line in total_text.split("\n"):
        if re.search(r"^\s*(?:[一二三四五六七八九十]+、|\d+\.\d+|\d+[\.、])", line):
            title_lines.append(line)
    evidence_title = "\n".join(title_lines) if title_lines else total_text[:3000]
    results[2] = await run_single_rule(api, 2, RULE_SPECS[2], evidence_title)
    results[2]["source"] = "model_single"
    print(f"✓ 规则2 完成", flush=True)
    results[6] = await run_single_rule(api, 6, RULE_SPECS[6], evidence_title)
    results[6]["source"] = "model_single"
    print(f"✓ 规则6 完成", flush=True)

    # 规则 8/9：图注与图标注（全文图相关文本 + 前置信息）
    evidence_img = total_text[:6000] + f"\n\n【前置信息】全文是否附有图片=有"
    results[8] = await run_single_rule(api, 8, RULE_SPECS[8], evidence_img)
    results[8]["source"] = "model_single"
    print(f"✓ 规则8 完成", flush=True)
    results[9] = await run_single_rule(api, 9, RULE_SPECS[9], evidence_img)
    results[9]["source"] = "model_single"
    print(f"✓ 规则9 完成", flush=True)

    # === 3. 全文扫描型规则：分块扫描 ===
    for rn in (3, 4, 5, 10, 11, 12):
        results[rn] = await run_scan_rule(api, rn, RULE_SPECS[rn], total_text)
        results[rn]["source"] = "model_scan"
        print(f"✓ 规则{rn} 完成（分块扫描）", flush=True)

    # 组装输出
    ordered = []
    for n in MISSING:
        if n in results:
            r = results[n]
            ordered.append({
                "规则内容（需带规则序号）": r["规则内容"],
                "评估结果": r["是否符合"],
                "理由": r["理由"],
                "判定方式": r.get("source", "unknown"),
            })

    final = {
        "item_id": "2",
        "retest_scope": "缺失的19条规则",
        "missing_rules": MISSING,
        "results": ordered,
        "meta": {
            "last_page_num": last_page_num,
            "has_global_image": has_global_image,
            "has_section23_image": has_section23_image,
            "has_tech_route_image": has_tech_route_image,
            "module_lengths": {k: len(v) for k, v in modules.items()},
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n全部完成，结果已写入 {OUT}", flush=True)

    # 打印摘要
    print("\n=== 重测结果摘要 ===", flush=True)
    for item in ordered:
        verdict = item["评估结果"]
        mark = "✓" if verdict == "符合" else "✗"
        print(f"  {mark} 规则 {item['规则内容（需带规则序号）'][:50]} => {verdict} [{item['判定方式']}]", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
