"""网页稿按组件的初始状态检查。旧稿由调用方跳过。"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup, Comment, Tag

TEXT_LIMIT = 400
ROW_LIMIT = 6
VISUAL = "img,svg,.cards,.flow,.rows,[data-views],[data-filter] [data-group],table[data-bars]"
NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)*(?![\d.])")


def read_source(path):
    """HTML 只取正文首帧，排除属性、脚本和内嵌图源。"""
    raw = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() not in (".html", ".htm"):
        return raw
    soup = BeautifulSoup(raw, "html.parser")
    return visible_text(soup.body or soup)


def visible_text(tag):
    return " ".join(n.strip() for n in visible(tag, svg_text=True) if isinstance(n, str) and n.strip())


def visible(root, *, svg_text=False):
    """遍历首帧。预算省略图内文案，计入所有切换按钮的标题。"""
    if not isinstance(root, Tag):
        if not isinstance(root, Comment):
            yield str(root)
        return
    if (root.name in ("head", "title", "style", "script", "template", "noscript", "metadata", "defs")
            or (root.name == "dialog" and not root.has_attr("open")) or root.has_attr("hidden")
            or re.search(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b",
                         root.get("style", ""), re.I)):
        return
    if root.has_attr("data-view"):
        yield root["data-view"]
        if root.find_previous_sibling(attrs={"data-view": True}):
            return
    yield root
    if root.name == "svg" and not svg_text:
        return
    if root.name == "details" and not root.has_attr("open"):
        if root.summary:
            yield from visible(root.summary, svg_text=svg_text)
        return
    for child in root.children:
        yield from visible(child, svg_text=svg_text)


def inspect_web(soup, warnings, source=None):
    if not soup.select_one('html[data-tech-doc="web"] main'):
        return
    nodes = list(visible(soup.main))
    shown = {id(n) for n in nodes if isinstance(n, Tag)}
    visuals = {id(v) for v in soup.main.select(VISUAL)} & shown
    for section in soup.main.select("section"):
        if id(section) not in shown:
            continue
        label = section.get("data-nav") or section.get("id") or "未命名节"
        content = list(visible(section))
        if not any(id(n) in visuals for n in content):
            warnings.append(f"「{label}」缺少默认可见的主视觉，按 web.md 选择一个组件")
        size = sum(len("".join(n.split())) for n in content if isinstance(n, str))
        if size > TEXT_LIMIT:
            warnings.append(f"「{label}」默认可见文字过密（{size} 字，超过 {TEXT_LIMIT}），把细节收进详情")
    for i, table in enumerate(soup.main.select("table:not([data-bars])"), 1):
        if id(table) in shown:
            count = sum(id(row) in shown and row.find("td", recursive=False) is not None
                        for row in table.select("tr"))
            if count > ROW_LIMIT:
                warnings.append(f"第 {i} 张原样表格有 {count} 行数据，超过 {ROW_LIMIT} 行，请收进详情")
    if source is not None:
        known = set(NUMBER.findall(source))
        for num in dict.fromkeys(x for n in nodes if isinstance(n, str) for x in NUMBER.findall(n)):
            if num not in known:
                warnings.append(f"原文未找到数字 {num}，请核对")
