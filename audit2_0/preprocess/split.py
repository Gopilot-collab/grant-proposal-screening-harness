import logging
import re

logger = logging.getLogger("PDF-Audit-API")

# 章节可接受的写法。
# 元组结构：(规范章节名, 字面标题变体列表, 可带序号前缀的关键字列表)
#
# 变体必须写完整标题（含「八、」这样的章号前缀）—— 这样即使变体文案出现在正文里
# （例如封面区的「申请人信息」），也不会被误当成章节标题。
# 关键字会套用 `^[一二三…|\d+][、.）] 关键字` 模式，必须带序号前缀才命中，
# 因此选词可以短一些，但仍避开过于通用的词（不用「预算表」「研究基础」这类）。
SECTION_SPECS = [
    ("二、立项依据", ["二、立项依据与研究内容"], ["立项依据"]),
    (
        "三、项目的研究内容、研究目标，以及拟解决的关键科学问题",
        [
            "三、项目的研究内容、研究目标及拟解决的关键科学问题",
            "三、研究内容、研究目标，以及拟解决的关键科学问题",
        ],
        ["拟解决的关键科学问题"],
    ),
    (
        "四、拟采取的研究方案及可行性分析",
        ["四、拟采取的研究方案及可行性分析（包括研究方法、技术路线、实验手段、关键技术等）"],
        ["拟采取的研究方案"],
    ),
    (
        "五、本项目的特色与创新之处",
        ["五、项目的特色与创新之处", "五、本项目的特色与创新"],
        ["特色与创新之处"],
    ),
    (
        "六、年度研究计划及预期研究结果",
        ["六、年度研究计划及预期研究成果", "六、年度研究计划与预期成果"],
        ["年度研究计划"],
    ),
    (
        "七、研究基础与工作条件",
        ["七、研究基础与工作条件（与本项目相关的研究工作积累和已取得的研究工作成绩）"],
        ["研究基础与工作条件"],
    ),
    (
        "八、申请人简介",
        ["八、申请人简历", "八、申请人情况", "八、申请人信息"],
        ["申请人简介", "申请人简历", "申请人情况"],
    ),
    (
        "项目预算表",
        ["项目经费预算表", "经费预算表"],
        ["项目预算表", "项目经费预算表", "经费预算表"],
    ),
]

CANONICAL_TITLES = [spec[0] for spec in SECTION_SPECS]


def _is_cross_reference(text, start, end):
    line_start = text.rfind("\n", 0, start) + 1
    prefix = text[line_start:start]
    if re.search(r'详见[""「]?$|见[""「]?$', prefix):
        return True
    suffix = text[end : end + 5]
    return suffix.lstrip().startswith("部分")


def _build_patterns(canonical, variants, keywords):
    """为一个章节构造全部候选正则。"""
    patterns = []
    for title in [canonical, *variants]:
        patterns.append(rf"(?m)^\s*{re.escape(title)}\b")
    for keyword in keywords:
        patterns.append(
            rf"^\s*(?:[一二三四五六七八九十]+|\d+)\s*[、.）]\s*{re.escape(keyword)}"
        )
    # 项目预算表允许无序号前缀出现（表格标题常不带章号）
    if canonical == "项目预算表":
        for title in [canonical, *variants]:
            patterns.append(re.escape(title))
    return patterns


def _find_section_heading(full_title, keyword, text, start_pos=0):
    """保持旧签名可用：单个标题 + 单个关键字。"""
    patterns = _build_patterns(full_title, [], [keyword] if keyword else [])
    if full_title == "项目预算表":
        patterns.append(re.escape(full_title))

    candidates = []
    for pat in patterns:
        for m in re.finditer(pat, text, re.MULTILINE):
            if m.start() < start_pos:
                continue
            if _is_cross_reference(text, m.start(), m.end()):
                continue
            candidates.append(m)

    return min(candidates, key=lambda m: m.start()) if candidates else None


def _find_heading_for_spec(spec, text, start_pos=0):
    canonical, variants, keywords = spec
    candidates = []
    for pat in _build_patterns(canonical, variants, keywords):
        for m in re.finditer(pat, text, re.MULTILINE):
            if m.start() < start_pos:
                continue
            if _is_cross_reference(text, m.start(), m.end()):
                continue
            candidates.append(m)
    return min(candidates, key=lambda m: m.start()) if candidates else None


def _split_core(text):
    """核心切分逻辑，返回 (modules, missing_sections)。"""
    text = "".join(c for c in text if c.isprintable() or c in "\n\r\t")

    pattern = r"课题名称"
    all_pa = list(re.finditer(pattern, text))
    second_ktmc_start = all_pa[1].start() if len(all_pa) >= 2 else None

    matches = []
    search_start = 0
    for spec in SECTION_SPECS:
        match = _find_heading_for_spec(spec, text, search_start)
        matches.append(match)
        if match:
            search_start = match.end()

    titles = CANONICAL_TITLES
    modules = {}

    if second_ktmc_start is not None:
        modules["封面"] = text[:second_ktmc_start].strip()
        if matches[0]:
            modules["一、课题项目概览"] = text[
                second_ktmc_start : matches[0].start()
            ].strip()
        else:
            modules["一、课题项目概览"] = text[second_ktmc_start:].strip()
    else:
        modules["封面"] = ""
        if matches[0]:
            modules["一、课题项目概览"] = text[: matches[0].start()].strip()
        else:
            modules["一、课题项目概览"] = text.strip()

    missing_sections = []

    for i, title in enumerate(titles):
        match = matches[i]
        if not match:
            modules[title] = ""
            missing_sections.append(title)
            logger.warning(f"未匹配到标题：{title}")
            continue

        next_match = None
        for j in range(i + 1, len(matches)):
            if matches[j]:
                next_match = matches[j]
                break

        start = match.end()
        end = next_match.start() if next_match else len(text)

        if start < end:
            modules[title] = text[start:end].strip()
        else:
            modules[title] = ""
            logger.warning(f"标题 {title} 的结束位置早于或等于开始位置，无法提取内容")

    if missing_sections:
        logger.info(f"本文档缺失章节（对应规则可能判证据不足）：{missing_sections}")

    return modules, missing_sections


def splitpdf_with_report(text):
    """切分并返回 (modules, missing_sections)。

    missing_sections: 模板里没有、被切成空字符串的章节名列表。
    调用方应把它写进 meta —— 否则下游看到的是一堆「证据不足→不符合」，
    却看不出根源是章节没切到，还是模型判错。
    """
    return _split_core(text)


def splitpdf(text):
    modules, _ = _split_core(text)
    return modules
