import re


def _rule_number(review: dict) -> int | None:
    """从「规则内容」里抽出规则序号。

    兼容 "12.xxx" / "12、xxx" / "12 xxx" / "规则12.xxx" 等写法；
    抽不到返回 None（无法参与排序与补齐）。
    """
    content = str(review.get("规则内容", "") or "").strip()
    m = re.match(r"^(?:规则)?\s*(\d+)\s*[\.、．:：\s]", content)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*[\.、．]", content)
    return int(m.group(1)) if m else None


def normalize_reviews(review_list, expected_count=None, fill_missing=True):
    """把解析结果规范成「按规则号升序、无重复、条数确定」的形态。

    模型偶尔会漏输出一两条、或多吐一条重复项。原实现下前者直接导致
    rule_count != 49 → 整份判 error，于是在用户看来就是「这次跑出来不一样」。
    补齐策略与 prompt 既有约定一致：证据不足 → 不符合。

    Returns: (normalized_list, missing_rule_numbers)
    """
    if expected_count is None:
        from config import EXPECTED_RULE_COUNT

        expected_count = EXPECTED_RULE_COUNT

    by_number: dict[int, dict] = {}
    unordered: list[dict] = []

    for review in review_list or []:
        num = _rule_number(review)
        if num is None:
            unordered.append(review)
            continue
        if num in by_number:
            continue  # 重复序号保留首次出现，保证结果稳定
        normalized = dict(review)
        normalized["是否符合"] = _coerce_verdict(review.get("是否符合", ""))
        by_number[num] = normalized

    missing = [n for n in range(1, expected_count + 1) if n not in by_number]

    ordered = [by_number[n] for n in sorted(by_number) if 1 <= n <= expected_count]
    ordered.extend(by_number[n] for n in sorted(by_number) if not 1 <= n <= expected_count)

    if fill_missing:
        for n in missing:
            ordered.append(
                {
                    "规则内容": f"{n}.（模型未返回本条，按证据不足判定）",
                    "是否符合": "不符合",
                    "理由": "模型未返回本条结果，依据「证据不足默认判定为不符合」补齐。",
                }
            )
        ordered.sort(key=lambda r: (_rule_number(r) or 0))

    ordered.extend(unordered)
    return ordered, missing


def _coerce_verdict(value) -> str:
    """把模型输出收敛到「符合」/「不符合」两档。"""
    text = str(value or "").strip()
    if text == "不符合":
        return "不符合"
    if text == "符合":
        return "符合"
    # 兜底：含「不符合」字样优先判不符合（与系统的保守倾向一致）
    return "不符合" if "不符合" in text else "符合" if "符合" in text else "不符合"


def vote_merge(candidates):
    """对同一模块的多次采样结果做多数投票。

    candidates: [[{规则内容,理由,是否符合}, ...], ...]（同一 prompt 的 N 次结果）

    平票时判「不符合」，与 prompt「证据不足默认不符合」的保守倾向保持一致。
    """
    rounds = [c for c in (candidates or []) if c]
    if not rounds:
        return []
    if len(rounds) == 1:
        return rounds[0]

    grouped: dict[int, dict] = {}
    votes: dict[int, dict[str, int]] = {}

    for result in rounds:
        for review in result:
            num = _rule_number(review)
            if num is None:
                continue
            verdict = _coerce_verdict(review.get("是否符合", ""))
            votes.setdefault(num, {"符合": 0, "不符合": 0})
            votes[num][verdict] += 1
            # 记录当前领先方的理由，平票时保留先出现者
            cur = grouped.get(num)
            if cur is None:
                grouped[num] = dict(review)
                grouped[num]["是否符合"] = verdict
            elif votes[num][verdict] > votes[num][_other(verdict)]:
                grouped[num] = dict(review)
                grouped[num]["是否符合"] = verdict

    merged = []
    for num in sorted(grouped):
        v = votes.get(num, {"符合": 0, "不符合": 0})
        # 平票 → 不符合
        final = "符合" if v["符合"] > v["不符合"] else "不符合"
        item = dict(grouped[num])
        item["是否符合"] = final
        if v["符合"] != 0 and v["不符合"] != 0:
            item["理由"] = (
                f"[多次采样投票 {v['符合']} 符合 / {v['不符合']} 不符合] "
                + str(item.get("理由", ""))
            )
        merged.append(item)
    return merged


def _other(verdict: str) -> str:
    return "不符合" if verdict == "符合" else "符合"


def process_review_results(review_list):
    """
    处理评审结果：合并数据、转换格式、统计不符合规则序号。

    Args:
        review_list: 解析后的评审结果列表（每个元素是符合格式的字典）

    Returns:
        组装好的最终结果（字典格式，可直接转为 JSON）
    """
    from config import EXPECTED_RULE_COUNT, NORMALIZE_MISSING_RULES

    normalized, missing = normalize_reviews(
        review_list,
        expected_count=EXPECTED_RULE_COUNT,
        fill_missing=NORMALIZE_MISSING_RULES,
    )

    final_result = {
        "审查结果": [],
        "统计": "",
    }
    non_compliant_rules = []

    for review in normalized:
        processed_item = {
            "规则内容（需带规则序号）": review.get("规则内容", ""),
            "评估结果": review.get("是否符合", ""),
            "理由": review.get("理由", ""),
        }
        final_result["审查结果"].append(processed_item)

        if review.get("是否符合", "") == "不符合":
            num = _rule_number(review)
            if num is not None:
                non_compliant_rules.append(str(num))

    final_result["统计"] = (
        "、".join(non_compliant_rules) + "、" if non_compliant_rules else ""
    )
    return final_result, missing
