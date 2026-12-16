"""文档站网页稿的成品检查：按页、按默认可见内容判。旧稿由 pack 先规整成一页再检查。"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup, Comment, Tag

ROW_LIMIT = 6
CHARS_PER_MINUTE = 300
DEFAULT_MINUTES = 15
VISUAL = "img,svg,.cards,.flow,.rows,[data-views],[data-filter] [data-group],table[data-bars]"
NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)*(?![\d.])")


class CheckError(ValueError):
    """结构错误：页 slug 或 id 重复。pack 据此以退出码 1 失败。"""


SOURCE_SUFFIXES = (".md", ".markdown", ".txt", ".html", ".htm")
NO_NUMCHECK = "data-no-numcheck"


def read_sources(paths):
    """--source 可给多次，也可给目录（递归取 md、txt、html）。各份原文拼在一起，数字取并集。"""
    files = []
    for path in paths:
        if path.is_dir():
            files += sorted(f for f in path.rglob("*") if f.is_file() and f.suffix.lower() in SOURCE_SUFFIXES)
        elif path.is_file():
            files.append(path)
        else:
            raise FileNotFoundError(f"原文不存在：{path}")
    if not files:
        raise FileNotFoundError("原文目录里没有 md、txt 或 html 文件：" + "、".join(map(str, paths)))
    return "\n\n".join(read_source(f) for f in files)


def read_source(path):
    """HTML 只取正文首帧，排除属性、脚本和内嵌图源。"""
    raw = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() not in (".html", ".htm"):
        return raw
    soup = BeautifulSoup(raw, "html.parser")
    return visible_text(soup.body or soup)


def visible_text(tag):
    return " ".join(n.strip() for n in visible(tag, svg_text=True) if isinstance(n, str) and n.strip())


def visible(root, *, svg_text=False, skip=None):
    """遍历默认可见内容。预算省略图内文案，计入所有切换按钮的标题。skip 给属性名时跳过带它的子树。"""
    if not isinstance(root, Tag):
        if not isinstance(root, Comment):
            yield str(root)
        return
    if (root.name in ("head", "title", "style", "script", "template", "noscript", "metadata", "defs")
            or (root.name == "dialog" and not root.has_attr("open")) or root.has_attr("hidden")
            or (skip and root.has_attr(skip))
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
            yield from visible(root.summary, svg_text=svg_text, skip=skip)
        return
    for child in root.children:
        yield from visible(child, svg_text=svg_text, skip=skip)


def pages_of(soup):
    """main 下的 article[data-page]；没有时整个 main 算一页。"""
    arts = soup.main.find_all("article", attrs={"data-page": True}, recursive=False)
    return arts or [soup.main]


def page_label(page):
    return page.get("data-title") or page.get("data-page") or "正文"


def read_minutes(soup):
    meta = soup.select_one('meta[name="tech-doc-read-minutes"]')
    try:
        value = int((meta.get("content") if meta else "") or DEFAULT_MINUTES)
    except ValueError:
        return DEFAULT_MINUTES
    return value if value > 0 else DEFAULT_MINUTES


def check_names(soup, pages):
    slugs = [p.get("data-page") for p in pages if p.has_attr("data-page")]
    dup = sorted({s for s in slugs if slugs.count(s) > 1})
    if dup:
        raise CheckError(f"页 slug 重复，路由会错位：{', '.join(dup)}")
    owners = {}
    for tag in soup.find_all(id=True):
        owners.setdefault(tag["id"], []).append(tag)
    dup = [k for k, v in owners.items() if len(v) > 1]
    if dup:
        raise CheckError(f"id 重复，页内跳转会错位：{', '.join(dup[:10])}")
    clash = [p["data-page"] for p in pages if p.has_attr("data-page")
             and any(t is not p for t in owners.get(p["data-page"], []))]
    if clash:
        raise CheckError(f"页 slug 与别处的 id 同名，#路由会指错：{', '.join(clash)}")


def inspect_web(soup, warnings, source=None):
    if not soup.select_one('html[data-tech-doc="web"] main'):
        return
    pages = pages_of(soup)
    check_names(soup, pages)
    minutes = read_minutes(soup)
    nodes, total = [], 0
    for page in pages:
        content = list(visible(page))
        nodes.extend(content)
        if page.has_attr("data-ref"):
            continue
        shown = {id(n) for n in content if isinstance(n, Tag)}
        visuals = [v for v in page.select(VISUAL) if id(v) in shown and not v.find_parent(class_="page-head")]
        if not visuals:
            warnings.append(f"「{page_label(page)}」页缺少默认可见的主视觉，按 web.md 选择一个组件（callout 不算）")
        total += sum(len("".join(n.split())) for n in content if isinstance(n, str))
    budget = minutes * CHARS_PER_MINUTE
    if total > budget:
        warnings.append(f"主线页默认可见文字 {total} 字，超过阅读时间 {minutes} 分钟 × {CHARS_PER_MINUTE} 字 = {budget} 字。"
                        "这是上限不是目标：把细节收进抽屉、折叠或 data-ref 参考页，或调大 --minutes")
    shown = {id(n) for n in nodes if isinstance(n, Tag)}
    for i, table in enumerate(soup.main.select("table:not([data-bars])"), 1):
        # 参考页本来就是放长表的地方，不查行数。
        if id(table) in shown and not table.find_parent("article", attrs={"data-ref": True}):
            count = sum(id(row) in shown and row.find("td", recursive=False) is not None
                        for row in table.select("tr"))
            if count > ROW_LIMIT:
                warnings.append(f"第 {i} 张原样表格有 {count} 行数据，超过 {ROW_LIMIT} 行，请收进详情")
    ids = {t["id"] for t in soup.find_all(id=True)} | {p["data-page"] for p in pages if p.has_attr("data-page")}
    missing = [a["href"] for a in soup.main.select('a[href^="#"]') if len(a["href"]) > 1 and a["href"][1:] not in ids]
    if missing:
        warnings.append(f"页内链接指向不存在的 id：{', '.join(dict.fromkeys(missing))}")
    if (soup.body or soup).find("select"):
        warnings.append("页面里有原生 <select>：改用 data-filter 分段按钮或自定义下拉，原生下拉与外壳风格不一致")
    if source is not None:
        known = set(NUMBER.findall(source))
        # 参考页同样比对；作者自己加的数字（编写日期、版本号）放进带 data-no-numcheck 的元素里免比对。
        texts = (n for page in pages for n in visible(page, skip=NO_NUMCHECK) if isinstance(n, str))
        for num in dict.fromkeys(x for n in texts for x in NUMBER.findall(n)):
            if num not in known:
                warnings.append(f"原文未找到数字 {num}，请核对")
