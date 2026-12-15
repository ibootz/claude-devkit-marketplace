"""网页组件、老稿兼容、装配和首帧预算。只依赖 BeautifulSoup。"""
from html import escape
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from bs4 import BeautifulSoup

PLUGIN = Path(__file__).resolve().parents[1]
SKILL = PLUGIN / "skills/tech-doc"
sys.path.insert(0, str(SKILL / "scripts"))
import doc_styles
import html_pack
import web_checks
import wiki


def run(*args, warnings=False):
    result = subprocess.run([sys.executable, html_pack.__file__, *args], text=True,
                            capture_output=True, check=True)
    if args[0] == "new":
        assert "公开发布的互动式网页" in result.stdout and "展开全部" in result.stdout
    else:
        assert "设计复核" in result.stdout.splitlines()[-1]
        assert "交付前跑 web_review.py 外审" in result.stdout.splitlines()[-1]
        if not warnings:
            assert "警告 0 条" in result.stdout and not result.stderr, result.stderr
    return result.stderr


def check(body, source=None):
    soup = BeautifulSoup(html_pack.template_html("预算", body), "html.parser")
    warnings = []
    web_checks.inspect_web(soup, warnings, source)
    return warnings


def table(n):
    return "<table><tr><th>表头</th></tr>" + "<tr><td>项</td></tr>" * n + "</table>"


def calibration():
    # ai-architecture.final.html 执行脚本后逐节取桌面、窄屏非空白字数的较大值。
    # check_kit.js 去掉 SVG、收起正文、隐藏控件和另一种布局。仅分发匿名长度快照。
    counts = (205, 235, 189, 375, 201)
    body = "".join('<section><div class="cards">' + "甲"*n + "</div></section>" for n in counts)
    assert not check(body)
    sample = PLUGIN.parents[1] / ".scratch/tech-doc-html-theme/sample-doc/document.md"
    if sample.exists():
        # 有原稿时逐节原样保留段落和整表，给线性内容加新壳标记才启用预算。
        blocks = []
        for part in re.split(r"(?m)^## ", sample.read_text(encoding="utf-8")):
            blocks.append("<section>")
            for paragraph in part.split("\n\n"):
                if paragraph.startswith("|"):
                    lines = paragraph.splitlines()
                    rows = []
                    for i, line in enumerate(lines):
                        if i == 1:
                            continue
                        cell = "td" if i else "th"
                        cells = [f"<{cell}>{escape(x)}</{cell}>" for x in line.strip("|").split("|")]
                        rows.append("<tr>" + "".join(cells) + "</tr>")
                    blocks.append("<table>" + "".join(rows) + "</table>")
                elif not paragraph.startswith("!["):
                    blocks.append("<p>" + escape(paragraph) + "</p>")
            blocks.append("</section>")
        linear = "".join(blocks)
    else:
        # 无私有夹具时用等价的超长段落和附录 A 的行数。
        linear = "<section><p>" + "正文"*500 + "</p>" + table(24) + "</section>"
    warnings = check(linear)
    for key in ("缺少默认可见的主视觉", "文字过密", "原样表格"):
        assert any(key in w for w in warnings), warnings
    assert not check('<section><svg></svg>' + "字 "*400 + '</section>')
    assert "文字过密" in check('<section><svg></svg>' + "字"*401 + '</section>')[0]
    assert not check('<section><svg></svg>' + table(6) + '</section>')
    assert "原样表格" in check(table(7))[0]
    assert not check('<section><div data-views><div data-view="甲">1.5</div><div data-view="乙">'
                     + linear + '</div></div><details data-drawer><summary>详情</summary>'
                     + linear + '</details><div hidden>12</div></section>', "共 1.5")
    assert len(check('<section><details><summary>图</summary><svg></svg></details></section>')) == 1
    assert len(check('<section><details open><summary>图</summary><svg></svg>' + table(7)
                     + '</details></section>')) == 1
    print("PASS  首帧校准、400 字与 6 行边界、折叠与切换")


def test_cli(folder):
    body = '''<section data-nav="路线"><h2>走哪条路？</h2>
    <div data-views><p data-view="甲">审批 23</p><p data-view="乙">切换</p></div>
    <details data-drawer><summary>审批</summary><p>审批 345</p></details></section>'''
    for style in doc_styles.STYLE_IDS:
        doc = folder / (style + ".html")
        run("new", doc, "--title", style, "--style", style)
        raw = doc.read_text(encoding="utf-8")
        assert "data-tech-doc" in raw and "{{WEB_" not in raw
        for name in ("web.css", "web.js"):
            assert (SKILL / "assets" / name).read_text(encoding="utf-8") in raw
        doc.write_text(raw.replace("</main>", body + "</main>"), encoding="utf-8")
        run("pack", doc)
        soup = BeautifulSoup(doc.read_text(encoding="utf-8"), "html.parser")
        assert soup.nav.a.text == "路线" and soup.nav.a["href"] == "#" + soup.section["id"]
        assert not soup.select("link,script[src]")
    print("PASS  十种风格 new → pack、内联与导航")
    source = folder / "source.md"
    source.write_text("123 和 2.3", encoding="utf-8")
    warnings = run("pack", doc, "--source", source, warnings=True)
    assert "数字 23" in warnings and "345" not in warnings
    source = folder / "source.HTML"
    source.write_text('<head><title>23</title></head><p id="23">123</p><script>23</script>'
                      '<style>p{width:23px}</style><p hidden>23</p><span style="display:none">23</span>'
                      '<details><summary>口径</summary>23</details>', encoding="utf-8")
    assert "数字 23" in run("pack", doc, "--source", source, warnings=True)
    source.write_text("<p>共 <b>23</b> 个</p>", encoding="utf-8")
    run("pack", doc, "--source", source)
    data = {"entries": [{"id": "review", "title": "审批", "summary": "人工核对"}]}
    for _ in range(2):
        raw, stats = wiki.build(doc.read_text(encoding="utf-8"), data)
        assert stats["links"] == 2, stats
        doc.write_text(raw, encoding="utf-8")
        run("pack", doc)
        soup = BeautifulSoup(doc.read_text(encoding="utf-8"), "html.parser")
        assert len(soup.select("dialog#wiki-pop")) == 1 and not soup.select("summary .wk")
        assert len(soup.select("main .wk")) == 2 and wiki.embedded(str(soup)) == data
    old = folder / "old.html"
    old.write_text('<nav class="toc"></nav><main><section><h1>旧</h1><p>' + '甲'*401 +
                   '</p>' + table(7) + '</section></main>', encoding="utf-8")
    run("pack", old)
    fragment = folder / "fragment.html"
    fragment.write_text('<h1>片段</h1><svg></svg><a href="old.html">旧</a>', encoding="utf-8")
    out = folder / "book.html"
    warnings = run("assemble", old, fragment, doc, "--title", "合篇", "-o", out, warnings=True)
    assert all(x in warnings for x in ("主视觉", "过密", "原样表格"))
    soup = BeautifulSoup(out.read_text(encoding="utf-8"), "html.parser")
    assert soup.html["data-tech-doc"] == "web" and soup.select_one('a[href="#part-old"]')
    assert [a["href"] for a in soup.nav.select("a")] == ["#" + s["id"] for s in soup.main.select("section")]
    assert soup.select_one('main .wk')["data-k"] == soup.select_one('#wiki-store article')["data-id"]
    assert len(soup.select("dialog#wiki-pop")) == 1
    assert [a.text for a in soup.nav.select("a")] == ["旧", "片段", "路线"]
    print("PASS  数字核对、网页词条重建、旧稿兼容、合篇分节与跳转")


calibration()
with tempfile.TemporaryDirectory() as tmp:
    test_cli(Path(tmp))
