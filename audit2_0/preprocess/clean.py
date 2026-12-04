import re


def clean_text_with_meta(text, fallback_pages=None):
    """清洗页眉等噪声，并返回 (正文, 正文总页数, 页数来源)。

    页数来源必须是清洗函数自己说的，不能由调用方拿 last_page_num 去和
    body_pages 比较反推 —— 页眉存在时两者本来就相等，会误判成兜底。
    """
    lines = text.splitlines()
    cleaned = []
    i = 0
    last_page_num = None

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        match = re.match(r"^Page\s+(\d+)\s+of\s+(\d+)$", stripped)
        if match:
            last_page_num = int(match.group(1))
            if i + 1 < len(lines) and lines[i + 1].strip().isdigit():
                i += 2
            else:
                i += 1
            continue
        cleaned_line = "".join(c for c in line if c.isprintable() or c in "\n\r\t")
        cleaned.append(cleaned_line)
        i += 1

    if last_page_num is None:
        if fallback_pages:
            return "\n".join(cleaned), int(fallback_pages), "fallback_body_pages"
        return "\n".join(cleaned), None, "none"

    return "\n".join(cleaned), last_page_num, "page_header"


def clean_text_pageofnum(text, fallback_pages=None):
    """清洗页眉等噪声。

    fallback_pages: 正文里匹配不到「Page x of y」页眉时的兜底页数。
    原实现在这种情况下返回 None，prompt 里就变成「全文总页数 = None」，
    模型只能自由发挥 —— 这是规则1不可复现的主因之一。

    需要知道页数来源时用 clean_text_with_meta()。
    """
    cleaned, last_page_num, _ = clean_text_with_meta(text, fallback_pages)
    return cleaned, last_page_num
