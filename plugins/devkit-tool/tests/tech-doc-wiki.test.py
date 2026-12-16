#!/usr/bin/env python3
"""tech-doc 的 scripts/wiki.py 挂链接与取原文判据回归（离线，只用标准库）。

为什么这份用例存在：这些判据都是一次真实简报里被使用者点名过的漏挂、挂错：
- 词面每次出现都挂（使用者 2026-12-13 定：处处可悬停看释义）。更早曾「同页只挂第一次」，
  结果第 2 页加粗的关键词不可点；之后改成「重点标记每次挂、普通正文只挂第一次」，读者在正文里
  第二次碰到同一个词时又摸不到解释。
- 一词多义的常用词全局屏蔽，只能经 pages 按页指定；长词面优先。
- 引用式 markdown 链接 [x][y] 曾漏剥，弹窗里露出方括号。
- 重跑 build 要幂等（PACK 之后还会再跑）。

跑法：python3 plugins/devkit-tool/tests/tech-doc-wiki.test.py
"""

import importlib.util
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "skills", "tech-doc", "scripts", "wiki.py")
spec = importlib.util.spec_from_file_location("wiki", os.path.abspath(TARGET))
wiki = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wiki)

FAILED = []


def check(label, got, want):
    if got == want:
        print(f"  PASS  {label}")
    else:
        print(f"  FAIL  {label}\n        got:  {got!r}\n        want: {want!r}")
        FAILED.append(label)


def linked(html_text, word):
    return html_text.count(f'data-auto tabindex="0">{word}</span>')


DECK = """<html><head><style>.x{}
</style></head><body><div id="viewport"><div id="stage">
<!-- 每页一个 <section class="slide">，示例不算页 -->
<section class="slide cover"><h1>双写方案</h1><p class="sub">双写先行</p></section>
<section class="slide"><h2>先<b>双写</b></h2><p class="lead">项目先做双写</p>
<p>双写期间照常，双写之后切读。<a href="https://example.com">双写说明</a></p>
<aside class="notes">双写备注</aside></section>
<section class="slide"><h2>本项目要延后</h2><p>项目组在等，本项目未定。</p></section>
<div class="crumb chrome" id="crumb"></div>
</div></div><script>x()</script>
</body></html>"""

DATA = {
    "block": ["项目"],
    "pages": {"3": {"本项目": "proj"}},
    "entries": [
        {"id": "dw", "title": "双写", "summary": "AI 理解：新旧库同时写", "quotes": []},
        {"id": "proj", "title": "迁移项目", "aliases": ["项目"], "summary": "AI 理解：本次迁移", "quotes": []},
        {"id": "cut", "title": "切读", "summary": "AI 理解：读切到新库", "quotes": []},
    ],
}

print("挂链接判据")
out, st = wiki.build(DECK, DATA)
pages = wiki.pages_of(out[slice(*wiki.split_deck(out))])
check("模板注释里的 <section class=\"slide\"> 不算一页", len(pages), 3)
p1, p2, p3 = pages
check("h1 封面标题不挂", "<h1>双写方案</h1>" in p1, True)
check("封面正文挂上", linked(p1, "双写"), 1)
check("第 2 页：h2>b、.lead、正文两处，每次出现都挂", linked(p2, "双写"), 4)
check("超链接内部不挂", '<a href="https://example.com">双写说明</a>' in p2, True)
check("讲稿备注不挂", "<aside class=\"notes\">双写备注</aside>" in p2, True)
check("屏蔽词「项目」不经 pages 不挂（.lead 里也不挂）", linked(p2, "项目"), 0)
check("pages 指定的长词面「本项目」h2 与正文都挂", linked(p3, "本项目"), 2)
check("屏蔽词「项目组」里的项目不挂", "项目组" in wiki.page_text(p3) and linked(p3, "项目"), 0)
check("切读在第 2 页正文首次出现时挂", linked(p2, "切读"), 1)
svg_sec = '<section class="slide"><p>正文词</p><svg><svg><text>图内词</text></svg></svg></section>'
check("page_text 排除内联 svg 及其嵌套子树文字",
      "正文词" in wiki.page_text(svg_sec) and "图内词" not in wiki.page_text(svg_sec), True)

print("幂等")
again, _ = wiki.build(out, wiki.embedded(out))
check("用嵌入的词条库重跑，输出逐字相同", again == out, True)
check("剥离后与原稿一致", wiki.strip_injected(out) == DECK, True)

print("校验")
bad = dict(DATA, pages={"2": {"不存在的词面": "dw"}})
try:
    wiki.build(DECK, bad)
    check("pages 词面不在该页正文要报不合格", "没报", "报")
except wiki.Fail as e:
    check("pages 词面不在该页正文要报不合格", "没有词面" in str(e), True)

zero = dict(DATA, pages={"1": {"双写方案": "dw"}})  # 只出现在 h1 里
_, st = wiki.build(DECK, zero)
check("pages 词面一处都没挂上时提醒", any("一处都没挂上" in w for w in st["warns"]), True)

print("取原文")
check("引用式与行内 markdown 链接只留文字",
      wiki.strip_md_links("见 [设计 4.2][d-4.2] 与 [附录](https://example.com/a)。"), "见 设计 4.2 与 附录。")
with tempfile.TemporaryDirectory() as d:
    Path(d, "doc.md").write_text("# 标题\n**双写**：新旧库同时写，见 [设计][d1]。\n", encoding="utf-8")
    data = {"entries": [
        {"id": "a", "title": "A", "quotes": [{"src": "doc.md", "line": 2}]},
        {"id": "b", "title": "B", "quotes": [{"src": "doc.md", "line": 2, "text": "新旧库同时写"}]},
        {"id": "c", "title": "C", "quotes": [{"src": "doc.md", "line": 2, "text": "新旧库分开写"}]},
    ]}
    errs = wiki.fill_quotes(data, [Path(d)])
    check("按行取原文并剥链接", data["entries"][0]["quotes"][0]["text"], "**双写**：新旧库同时写，见 设计。")
    check("给定片段是原文子串时保留片段", data["entries"][1]["quotes"][0]["text"], "新旧库同时写")
    check("给定片段不是原文子串时报错", len(errs) == 1 and errs[0].startswith("c:"), True)

print("释义标签")
e = {"summary": "「新旧库同时写」", "quotes": [{"text": "**双写**：新旧库同时写"}]}
check("「」片段是原文子串 → 原文摘句", "原文摘句" in wiki.summary_html(e), True)
e = {"summary": "「先拆『订单』写入」", "quotes": [{"text": "先拆「订单」写入，再切读"}]}
check("原文自带「」改写成『』 → 原文摘句", "原文摘句" in wiki.summary_html(e), True)
e = {"summary": "「先拆「订单」写入」", "quotes": [{"text": "先拆「订单」写入，再切读"}]}
check("内层仍用「」会截断摘句 → AI 整理", "AI 整理" in wiki.summary_html(e), True)
e = {"summary": "就是两边都写", "quotes": [{"text": "**双写**：新旧库同时写"}]}
check("其余写法 → AI 整理", "AI 整理" in wiki.summary_html(e), True)

if FAILED:
    print(f"\n{len(FAILED)} 条失败")
    sys.exit(1)
print("\n全部通过")
