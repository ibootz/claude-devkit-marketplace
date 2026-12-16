"""文档站网页：阅读预算、结构检查、旧稿兼容、合篇与打印痕迹。只依赖 BeautifulSoup。"""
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

PRINT = re.compile(r"print|打印|data-expand|展开全部", re.I)


def run(*args, warnings=False, code=0):
    result = subprocess.run([sys.executable, html_pack.__file__, *map(str, args)], text=True, capture_output=True)
    assert result.returncode == code, (result.returncode, result.stdout, result.stderr)
    if code:
        return result.stderr
    if args[0] == "new":
        assert "公开发布的互动式网页" in result.stdout and not PRINT.search(result.stdout)
    else:
        assert "设计复核" in result.stdout.splitlines()[-1]
        assert "交付前跑 web_review.py 外审" in result.stdout.splitlines()[-1]
        if not warnings:
            assert "警告 0 条" in result.stdout and not result.stderr, result.stderr
    return result.stderr


def page(body, slug="p", title="页", extra=""):
    return f'<article data-page="{slug}" data-title="{title}"{extra}>{body}</article>'


def check(body, source=None, minutes=html_pack.DEFAULT_MINUTES, wrap=True):
    raw = html_pack.template_html("预算", page(body) if wrap else body, minutes=minutes)
    soup = BeautifulSoup(raw, "html.parser")
    warnings = []
    web_checks.inspect_web(soup, warnings, source)
    return warnings


def table(n):
    return "<table><tr><th>表头</th></tr>" + "<tr><td>项</td></tr>" * n + "</table>"


def budget():
    limit = html_pack.DEFAULT_MINUTES * web_checks.CHARS_PER_MINUTE
    assert not check("<section><svg></svg>" + "字" * limit + "</section>")
    over = check("<section><svg></svg>" + "字" * (limit + 1) + "</section>")
    assert len(over) == 1 and "上限不是目标" in over[0] and str(limit) in over[0], over
    # 阅读分钟写进 meta，预算跟着变；参考页与收起内容不计。
    assert "超过阅读时间 1 分钟" in check("<svg></svg>" + "字" * 301, minutes=1)[0]
    body = (page("<svg></svg>" + "字" * 200, "a") + page("字" * 400, "ref", "参考", " data-ref")
            + page('<div class="cards">' + "字" * 50 + '</div><details><summary>依据</summary>' + "字" * 400
                   + '</details><details data-drawer><summary>原文</summary>' + "字" * 400 + "</details>", "b"))
    assert not check(body, minutes=1, wrap=False)
    # 主视觉：每个主线页至少一个，callout 不算；收起的图不算。
    assert "「页」页缺少默认可见的主视觉" in check('<aside class="callout tip"><b>注</b>只有提示</aside>')[0]
    assert len(check("<details><summary>图</summary><svg></svg></details>")) == 1
    assert not check('<div data-views><div data-view="甲"><svg></svg></div><div data-view="乙">文</div></div>')
    # 表格行数边界、原生 select、悬空页内链接。
    assert not check("<svg></svg>" + table(6))
    assert "原样表格" in check("<svg></svg>" + table(7))[0]
    # 参考页本来放长表，不报；主线页照报。
    assert not check(page("<svg></svg>", "a") + page(table(30), "ref", "明细", " data-ref"), wrap=False)
    # 数字比对含参考页；data-no-numcheck 内的数字（编写日期、版本号）不比对。
    ref = page("<svg></svg>", "a") + page("共 77 项", "ref", "明细", " data-ref")
    assert any("数字 77" in w for w in check(ref, source="无", wrap=False))
    assert not check(page('<svg></svg><p data-no-numcheck>2026-12-16 编写</p>', "a"), source="无", wrap=False)
    assert "原生 <select>" in check("<svg></svg><select><option>甲</option></select>")[0]
    assert "#nowhere" in check('<svg></svg><a href="#nowhere">去</a>')[0]
    assert not check('<svg></svg><h2 id="here">这</h2><a href="#here">去</a><a href="#p">本页</a>')
    print("PASS  阅读时间预算、参考页与收起不计、主视觉、表格、select、悬空链接")


def names():
    cases = ((page("<svg></svg>", "a") + page("<svg></svg>", "a"), "slug 重复"),
             (page('<svg></svg><p id="x">1</p><p id="x">2</p>', "a"), "id 重复"),
             (page('<svg></svg><p id="b">1</p>', "a") + page("<svg></svg>", "b"), "同名"))
    for body, key in cases:
        soup = BeautifulSoup(html_pack.template_html("重名", body), "html.parser")
        try:
            web_checks.inspect_web(soup, [])
        except web_checks.CheckError as error:
            assert key in str(error), error
        else:
            raise AssertionError(key)
    print("PASS  页 slug 与 id 重复报错")


def no_print():
    """assets（deck 除外）、scripts、tests 下不留打印能力。Python 的 print( 与 agy 的 --print 参数不算。"""
    allowed = re.compile(r"\bprint\(|--print(?:-timeout|=)|\bprint-timeout\b")
    # deck 自带打印，属豁免：style 测试解析 deck 样式前先剥掉它的打印块。
    exempt = {("tech-doc-style.test.py", r'css = re.sub(r"@media print')}
    hits = []
    for root in (SKILL / "assets", SKILL / "scripts", PLUGIN / "tests"):
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix not in (".py", ".js", ".css", ".html", ".json"):
                continue
            if path.name in ("deck-template.html", "tech-doc-web.test.py") or "deck" in path.name:
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if any(path.name == f and line.strip().startswith(t) for f, t in exempt):
                    continue
                if PRINT.search(allowed.sub("", line)):
                    hits.append(f"{path.relative_to(PLUGIN)}:{n}: {line.strip()[:80]}")
    assert not hits, "\n".join(hits)
    print("PASS  打印痕迹为 0（deck 除外）")


ROUTE_BODY = """<section><h2>走哪条路？</h2>
<div data-views><p data-view="甲">审批 23</p><p data-view="乙">切换</p></div>
<details data-drawer><summary>审批</summary><p>审批 345</p></details></section>"""


def test_cli(folder):
    for style in doc_styles.STYLE_IDS:
        doc = folder / (style + ".html")
        run("new", doc, "--title", style, "--style", style, "--minutes", 8, "--reader", "运维 <组长>")
        raw = doc.read_text(encoding="utf-8")
        assert "data-tech-doc" in raw and "{{" not in raw
        assert '<meta name="tech-doc-read-minutes" content="8">' in raw
        assert 'content="运维 &lt;组长&gt;"' in raw
        for name in ("web.css", "web.js"):
            assert (SKILL / "assets" / name).read_text(encoding="utf-8") in raw
        assert 'data-page="overview"' in raw and 'class="callout tip"' in raw and 'class="lead"' in raw
        run("pack", doc)
        once = doc.read_text(encoding="utf-8")
        run("pack", doc)
        assert doc.read_text(encoding="utf-8") == once, "pack 两次结果应一致"
        doc.write_text(re.sub(r"(<main[^>]*>).*?(</main>)",
                              lambda m: m[1] + page(ROUTE_BODY, "route", "路线") + m[2], once, flags=re.S),
                       encoding="utf-8")
        run("pack", doc)
        soup = BeautifulSoup(doc.read_text(encoding="utf-8"), "html.parser")
        art = soup.select_one("main > article")
        assert art["id"] == "route" and art.select_one("header.page-head h1").text == "路线"
        assert len(soup.select("main h1")) == 1 and not soup.select("select,link,script[src]")
        assert (style == doc_styles.STYLE_IDS[0]) == (not soup.html.has_attr("data-style"))
        assert soup.select_one('meta[name="tech-doc-read-minutes"]')["content"] == "8"
    print("PASS  十种风格 new → pack、meta、示例页、pack 幂等")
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
    # --source 可给多次或给目录：数字取各份并集。
    srcdir = folder / "srcs"
    (srcdir / "sub").mkdir(parents=True)
    (srcdir / "a.md").write_text("123", encoding="utf-8")
    (srcdir / "sub" / "b.txt").write_text("2.3", encoding="utf-8")
    (srcdir / "skip.json").write_text("23", encoding="utf-8")
    assert "数字 23" in run("pack", doc, "--source", srcdir, warnings=True), "目录里 json 不算原文"
    (srcdir / "sub" / "c.md").write_text("共 23 个", encoding="utf-8")
    run("pack", doc, "--source", srcdir)
    run("pack", doc, "--source", srcdir / "a.md", "--source", srcdir / "sub" / "c.md")
    assert "原文不存在" in run("pack", doc, "--source", folder / "missing.md", code=1)
    data = {"entries": [{"id": "review", "title": "审批", "summary": "人工核对"}]}
    for _ in range(2):
        raw, stats = wiki.build(doc.read_text(encoding="utf-8"), data)
        assert stats["links"] == 2, stats
        doc.write_text(raw, encoding="utf-8")
        run("pack", doc)
        soup = BeautifulSoup(doc.read_text(encoding="utf-8"), "html.parser")
        assert len(soup.select("dialog#wiki-pop")) == 1 and not soup.select("summary .wk")
        assert len(soup.select("main .wk")) == 2 and wiki.embedded(str(soup)) == data
    # 旧稿：hero、data-nav，没有 article。整个 main 当一页，标题取 hero 的 h1。
    old = folder / "old.html"
    old.write_text('<!doctype html><html lang="zh-CN" data-tech-doc="web"><head><title>旧稿</title>'
                   '<style>:root{--x:1}</style></head><body><nav class="toc"><button data-expand>展开</button></nav>'
                   '<main><header class="hero"><h1>旧稿</h1><p>答案</p></header>'
                   '<section data-nav="甲"><h2>甲</h2><svg></svg></section></main>'
                   '<footer><div class="version">v1 · 来源</div></footer></body></html>', encoding="utf-8")
    run("pack", old)
    soup = BeautifulSoup(old.read_text(encoding="utf-8"), "html.parser")
    art = soup.select_one("main > article")
    assert art["data-page"] == "main" and art["data-title"] == "旧稿"
    assert len(soup.select("main article[data-page]")) == 1
    assert len(soup.select("main h1")) == 1 and not soup.select("header.hero") and soup.select_one("header.site")
    assert not soup.select("nav.toc,[data-expand]") and "v1 · 来源" in soup.select_one("footer .version").text
    # 缺 data-title 时取首个 h1（不留在正文）或首个 h2。
    notitle = folder / "notitle.html"
    notitle.write_text(html_pack.template_html("缺标题", '<article data-page="a"><h1>甲标题</h1><svg></svg></article>'
                                               '<article data-page="b"><h2>乙小节</h2><svg></svg></article>'),
                       encoding="utf-8")
    run("pack", notitle)
    soup = BeautifulSoup(notitle.read_text(encoding="utf-8"), "html.parser")
    assert [a["data-title"] for a in soup.select("main > article")] == ["甲标题", "乙小节"]
    assert [h.text for h in soup.select("main h1")] == ["甲标题", "乙小节"]
    print("PASS  数字核对、网页词条重建、旧稿兼容、缺 data-title 回退")
    # 合篇：每个片段一页，slug 去序号，h1 只作页标题，文件链接改成页路由。
    fragment = folder / "02-intro.html"
    fragment.write_text('<h1>片段</h1><p class="lead">答</p><svg></svg><a href="old.html">旧</a>', encoding="utf-8")
    multi = folder / "03-two.html"
    multi.write_text("<main>" + page("<svg></svg>", "alpha", "甲页", ' data-tab="查阅" data-group="附"')
                     + page("<svg></svg>", "beta", "乙页", " data-ref") + "</main>", encoding="utf-8")
    out = folder / "book.html"
    run("assemble", old, fragment, multi, doc, "--title", "合篇", "-o", out, "--minutes", 20)
    soup = BeautifulSoup(out.read_text(encoding="utf-8"), "html.parser")
    arts = soup.select("main > article[data-page]")
    assert [a["data-page"] for a in arts] == ["old", "intro", "alpha", "beta", "route"], [a["data-page"] for a in arts]
    assert [a["data-title"] for a in arts] == ["旧稿", "片段", "甲页", "乙页", "路线"]
    for art in arts:
        heads = [h.get_text(strip=True) for h in art.select("h1,h2,h3")]
        assert heads.count(art["data-title"]) == 1, (art["data-title"], heads)
    assert len(soup.select("main h1")) == len(arts)
    assert arts[2]["data-tab"] == "查阅" and arts[2]["data-group"] == "附" and arts[3].has_attr("data-ref")
    assert soup.select_one('#intro a[href="#old"]')
    assert soup.select_one("main .wk")["data-k"] == soup.select_one("#wiki-store article")["data-id"]
    assert len(soup.select("dialog#wiki-pop")) == 1 and len(soup.select("main")) == 1
    assert soup.select_one('meta[name="tech-doc-read-minutes"]')["content"] == "20"
    same = folder / "sub"
    same.mkdir()
    (same / "old.html").write_text("<h1>重名</h1><svg></svg>", encoding="utf-8")
    run("assemble", old, same / "old.html", "--title", "重名", "-o", folder / "dup.html")
    slugs = [a["data-page"] for a in BeautifulSoup((folder / "dup.html").read_text(encoding="utf-8"),
                                                   "html.parser").select("main > article")]
    assert len(set(slugs)) == 2, slugs
    print("PASS  合篇：每片段一页、去序号、无重复标题、保留分区分组、文件链接、重名去重")


budget()
names()
no_print()
with tempfile.TemporaryDirectory() as tmp:
    test_cli(Path(tmp))
