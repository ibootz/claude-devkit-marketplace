#!/usr/bin/env python3
"""tech-doc 的 scripts/deck.py 词条判定回归（离线，不开浏览器）。

为什么这份用例存在：一份对客简报连交 4 版都没挂一个词条——词条原是条件式可选步骤，
上下文压缩后那段说明丢了，而 `deck.py check` 不看词条、退出码 0 提醒 0，没有任何一环拦住。
使用者 2026-12-01 定：每份简报都挂词条，不分读者熟不熟。本用例钉住：
- 全稿没有一处 data-auto（wiki.py build 挂上的词条链接）时判不合格，提示里给出 wiki.md 路径；
- --pre-wiki（第四步、还没挂词条的那几轮）时没词条不判不合格；
- 有词条时，一处都没挂的正文页逐页提醒，封面与附页不提醒。

跑法（deck.py 依赖 beautifulsoup4）：
    uv run --with beautifulsoup4 python plugins/devkit-tool/tests/tech-doc-deck-wiki.test.py
"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, "..", "skills", "tech-doc", "scripts", "deck.py")
spec = importlib.util.spec_from_file_location("deck", os.path.abspath(TARGET))
deck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deck)

FAILED = []


def check(label, got, want):
    if got == want:
        print(f"  PASS  {label}")
    else:
        print(f"  FAIL  {label}\n        got:  {got!r}\n        want: {want!r}")
        FAILED.append(label)


WK = '<span class="wk" data-k="x" data-auto tabindex="0">词</span>'
COVER = '<section class="slide cover"><h1>标题</h1></section>'
APPX = '<section class="slide appendix"><h2>附页</h2></section>'


def main_page(linked):
    return f'<section class="slide"><h2>结论</h2><p>{WK if linked else "正文"}</p></section>'


def run(pages, pre_wiki=False):
    soup = deck.BeautifulSoup("<div id='stage'>" + "".join(pages) + "</div>", "html.parser")
    rep = deck.Report()
    n = deck.check_wiki(soup.select("section.slide"), rep, pre_wiki)
    return n, rep


print("没有词条")
n, rep = run([COVER, main_page(False), main_page(False)])
check("可点处数为 0", n, 0)
check("判一条不合格", len(rep.fails), 1)
check("提示里给出 wiki.md 路径", str(deck.WIKI_MD) in rep.fails[0], True)
check("不另出逐页提醒", len(rep.warns), 0)

print("--pre-wiki 下没有词条")
n, rep = run([COVER, main_page(False)], pre_wiki=True)
check("不判不合格", len(rep.fails), 0)
check("也不提醒", len(rep.warns), 0)

print("有词条但有一页没挂")
n, rep = run([COVER, main_page(True), main_page(False), APPX])
check("可点处数为 1", n, 1)
check("不判不合格", len(rep.fails), 0)
check("只提醒第 3 页（封面、附页不提醒）", [w.split("：")[0] for w in rep.warns], ["第 3 页"])

print("每页都挂了")
n, rep = run([COVER, main_page(True), main_page(True)])
check("无不合格无提醒", (len(rep.fails), len(rep.warns)), (0, 0))

print("svg 里的 data-auto 不计入词条")
svg_only = f'<section class="slide"><h2>结论</h2><p>正文</p><svg><text>{WK}</text><foreignObject>{WK}</foreignObject></svg></section>'
n, rep = run([COVER, svg_only])
check("仅 svg 里有 data-auto 时可点处数为 0", n, 0)
check("仅 svg 里有 data-auto 时判不合格", len(rep.fails), 1)
n, rep = run([COVER, main_page(True), svg_only])
check("正文页只有 svg 里有 data-auto 时逐页提醒", (n, [w.split("：")[0] for w in rep.warns]), (1, ["第 3 页"]))

if FAILED:
    print(f"\n{len(FAILED)} 条失败")
    sys.exit(1)
print("\n全部通过")
