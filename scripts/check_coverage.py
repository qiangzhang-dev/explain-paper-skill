"""Compare expected paper labels with a saved Markdown article or a full Page read."""
import argparse
import json
from pathlib import Path
import re
import sys
import unicodedata


def identifiers(value):
    """Accept 1-4,7,A.1,S2 or other individual alphanumeric labels."""
    out = []
    for item in value.split(","):
        item = item.strip()
        if re.fullmatch(r"\d+\s*-\s*\d+", item):
            first, last = map(int, item.split("-"))
            if not 0 <= last - first <= 5000:
                raise argparse.ArgumentTypeError("请检查编号范围")
            out.extend(map(str, range(first, last + 1)))
        elif re.fullmatch(r"[\w.]+(?:-[\w.]+)*", item):
            out.append(item)
        else:
            raise argparse.ArgumentTypeError("请按 1-5,7,A.1,S2 这样的格式提供编号")
    return list(dict.fromkeys(out))


def read_blocks(raw, is_page):
    if not is_page:
        # Keep fenced math together even with internal blank lines.
        return re.findall(r"(?ms)^" + fence + r"\w*[^\n]*\n.*?^" + fence
                          + r"[ \t]*$|^\S.*?(?=\n\s*\n|\Z)", raw.strip()), []
    data = json.loads(raw)
    data = data.get("structuredContent", data)
    if data.get("selection") and not data["selection"].get("whole_page_complete"):
        raise ValueError("请提供完整页面，不能用局部搜索结果查缺。")
    content = data.get("content") or data
    page_id = content["page_id"]
    blocks = content["blocks"]
    ids = {block["id"] for block in blocks}
    texts = [block["markdown"] for block in blocks]
    anchors = re.findall(r"/space/" + re.escape(page_id) + r"#([A-Za-z0-9_-]+)", "\n".join(texts))
    return texts, sorted(set(anchors) - ids)


def clean(text):
    text = re.sub(r"!\[[^]]*\]\([^)]+\)", "", text)
    text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", text)
    return unicodedata.normalize("NFKC", text).replace("**", "").strip()


PREFIX = {"图": r"(?:图|Fig(?:ure)?\.?)", "表": r"(?:表|Table)",
          "式": r"(?:式|Eq(?:uation)?\.?|\\tag\{)"}


def contains_number(text, kind, number):
    groups = r"(?:[A-Za-z0-9.]+\)?\s*[,、]\s*\(?\s*)*" if kind == "式" else ""
    return re.search(PREFIX[kind] + r"\s*\(?\s*" + groups + re.escape(number)
                     + r"(?![A-Za-z0-9]|\.\d)", text, re.I) is not None


def is_caption(block, kind, number):
    # Ignore link lists, alt text and ordinary references in the running prose.
    visible = clean(block)
    if re.match(r"^#{1,6}\s", visible):
        return contains_number(visible.splitlines()[0], kind, number)
    bold = re.match(r"^\s*\*\*([^\n]+?)\*\*", block)
    if bold:
        visible = clean(bold.group(1))
    elif re.search(r"[。！？]|\n|^\[", visible) or block.lstrip().startswith("["):
        return False
    return re.match(PREFIX[kind] + r"\s*" + re.escape(number) +
                    r"(?:$|[\s:、—-]|\.(?!\d))", visible, re.I) is not None


def check(blocks, kind, number):
    captions = []
    for i, block in enumerate(blocks):
        if kind == "式":
            if not block.lstrip().startswith(("|", "#")) and contains_number(clean(block), kind, number):
                captions.append(i)
        elif is_caption(block, kind, number):
            captions.append(i)
    if not captions:
        return "缺少可见编号" if kind == "式" else "缺少带编号的独立图题、表题或小标题"
    for i in captions:
        for j in range(max(0, i - 2), min(len(blocks), i + 3)):
            block = blocks[j].strip()
            if kind == "式":
                if re.search(math_pattern, block, re.S):
                    return None
            elif kind == "表" and re.search(r"(?m)^\|[ :|-]*-{2,}[ :|-]*\|[ \t]*$", block):
                return None
            elif not block.startswith((fence, "|")):
                for alt in re.findall(r"!\[([^]]*)\]\([^)]+\)", block):
                    if contains_number(unicodedata.normalize("NFKC", alt), kind, number):
                        return None
    return "邻近未找到公式块" if kind == "式" else "邻近未找到同编号图片或对应表格，请核对正文、图注和图片说明"


fence = chr(96) * 3
math_pattern = (r"^" + fence + r"math\s+\S.*?" + fence +
                r"|\$\$\s*\S.+?\$\$|\\\[\s*\S.+?\\\]")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("article", nargs="?", default="-", help="UTF-8 Markdown 路径，或 - 从标准输入读取")
    parser.add_argument("--page-json", action="store_true", help="输入为完整的 Page read_page 结果或 content 对象")
    for arg in ("figures", "tables", "equations"):
        parser.add_argument("--" + arg, type=identifiers, default=[], help="例如 1-5,7,A.1,S2")
    args = parser.parse_args()
    groups = [("图", args.figures), ("表", args.tables), ("式", args.equations)]
    if not any(nums for _, nums in groups):
        parser.error("请从原文核对清单中至少提供一组编号")
    try:
        raw = sys.stdin.read() if args.article == "-" else Path(args.article).read_text(encoding="utf-8-sig")
        blocks, missing = read_blocks(raw, args.page_json)
        if not blocks:
            raise ValueError("无可查正文")
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    issues = ["页内链接目标不存在 " + item for item in missing]
    for kind, nums in groups:
        for number in nums:
            finding = check(blocks, kind, number)
            if finding:
                issues.append(f"{kind} {number}  {finding}")
    print("  ".join(f"{kind} {len(nums)} 项" for kind, nums in groups if nums))
    for line in issues:
        print(line)
    print(f"需复核 {len(issues)} 项。仅查编号、邻近内容和可核对的页内链接，请另核原文、解释和实际显示。")
    return int(bool(issues))


if __name__ == "__main__":
    sys.exit(main())
