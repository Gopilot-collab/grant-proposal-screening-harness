import json
import logging

logger = logging.getLogger("PDF-Audit-API")


def _salvage_objects(processed_str: str) -> list:
    """尽力从截断/损坏的 JSON 文本中逐个提取完整对象。

    模型在长输出时可能被截断（缺结尾 `]`、字符串未闭合等），整段 json.loads
    会失败。这里用 json.JSONDecoder.raw_decode 从文本中逐段捞出每个完整的
    JSON 对象，最大化挽救已生成完成的规则项，而不是整批丢弃。
    """
    decoder = json.JSONDecoder()
    results = []
    s = processed_str
    idx = 0
    while idx < len(s):
        # 跳到下一个 '{' 或 '['
        brace = s.find("{", idx)
        bracket = s.find("[", idx)
        candidates = [c for c in (brace, bracket) if c != -1]
        if not candidates:
            break
        start = min(candidates)
        try:
            obj, end = decoder.raw_decode(s, start)
        except json.JSONDecodeError:
            # 当前起点解析失败，跳过这个字符继续找下一个
            idx = start + 1
            continue
        if isinstance(obj, dict):
            results.append(obj)
        elif isinstance(obj, list):
            results.extend(o for o in obj if isinstance(o, dict))
        idx = end
    return results


def parse_review_str(review_str):
    """
    将 JSON 字符串解析为 Python 列表。
    优先直接解析；失败时从文本中提取 [...] 片段再解析；
    仍失败则逐个打捞完整对象，最大限度挽救已生成完成的规则项。
    """
    if not review_str:
        logger.warning("警告：输入字符串为空，无法解析")
        return []

    if not isinstance(review_str, str):
        logger.warning(f"警告：输入不是字符串格式，类型为 {type(review_str)}，无法解析")
        return []

    processed_str = review_str.strip()
    if processed_str.startswith("\ufeff"):
        processed_str = processed_str[1:]
    if (processed_str.startswith('"') and processed_str.endswith('"')) or (
        processed_str.startswith("'") and processed_str.endswith("'")
    ):
        processed_str = processed_str[1:-1]

    if not processed_str:
        logger.warning("警告：预处理后字符串为空，无法解析")
        return []

    try:
        parsed_data = json.loads(processed_str)
        if not isinstance(parsed_data, list):
            parsed_data = [parsed_data]
        return parsed_data
    except json.JSONDecodeError as e:
        logger.error(f"JSON 直接解析失败: {e}")

    logger.critical("JSON 直接解析失败，尝试从文本中提取数组片段")
    try:
        start_idx = processed_str.find("[")
        end_idx = processed_str.rfind("]")
        if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
            json_fragment = processed_str[start_idx : end_idx + 1]
            parsed_data = json.loads(json_fragment)
            if not isinstance(parsed_data, list):
                parsed_data = [parsed_data]
            logger.info(f"从片段中解析成功，包含 {len(parsed_data)} 个评审项")
            return parsed_data
    except Exception as e:
        logger.error(f"片段提取和解析也失败：{e}")

    # 兜底：逐个打捞完整对象，挽救截断输出中已完成的规则项
    salvaged = _salvage_objects(processed_str)
    if salvaged:
        logger.warning(f"JSON 整段解析失败，但逐个打捞出 {len(salvaged)} 个完整对象")
        return salvaged

    logger.critical("JSON 解析彻底失败，返回空列表")
    return []
