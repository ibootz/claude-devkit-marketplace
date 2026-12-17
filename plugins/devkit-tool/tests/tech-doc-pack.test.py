"""离线检查词条图、简报预算、合篇与图源往返。"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from bs4 import BeautifulSoup

SKILL = Path(__file__).resolve().parents[1] / "skills/tech-doc"
sys.path.insert(0, str(SKILL / "scripts"))
import deck
import doc_styles
import html_pack as pack
import wiki


def svg(title):
    spec = json.dumps({"nodes": [{"id": "a", "title": title}]}, ensure_ascii=False)
    return (f'<svg viewBox="0 0 1200 200" width="1200" height="200">'
            f'<metadata id="diagram-spec"><![CDATA[{spec}]]></metadata>'
            f'<text>{title}</text></svg>')


def check_popup(soup):
    # 在 Node 中执行打包后的脚本。用真实图库和词条的 data-fig 驱动点击与放大。
    js = soup.select_one("#wiki-pop + script").string
    source = soup.select_one('#wiki-figs > svg[data-fig]')
    figure = soup.select_one('#wiki-store article figure.wf')
    assert source.text == "审批图" and source["data-fig"] == figure["data-fig"]
    harness = """
const assert = require('node:assert/strict');
const events = {}, ids = {};
let image, zoomed = false;
const fig = {getAttribute: () => FIG, appendChild: im => image=im,
             classList:{toggle:k=>zoomed=(k==='big')}};
const clone = {};
const svg = {getAttribute: () => KEY, cloneNode: deep => deep && clone};
const article = {querySelector: () => ({textContent:'审批'})};
const window = {addEventListener(){}};
const document = {
  getElementById: k => ids[k] ||= {querySelectorAll: () => [fig]},
  querySelectorAll: selector => selector.includes('svg') ? [svg] : [],
  querySelector: () => article, body:{appendChild(){}},
  addEventListener: (key, handler) => events[key]=handler,
  createElement: () => ({setAttribute(){}})
};
""".replace("FIG", json.dumps(figure["data-fig"])).replace("KEY", json.dumps(source["data-fig"]))
    subprocess.run(["node", "-"], input=harness + js + """
events.click({target:{closest:()=>({getAttribute:()=>'approve'})},preventDefault(){},stopPropagation(){}});
assert.equal(image,clone);
image.onclick();
assert.ok(zoomed);
""", text=True, check=True)


def check_wiki(tmp):
    path, pic = tmp / "deck.html", tmp / "flow.svg"
    pic.write_text(svg("审批图"), encoding="utf-8")
    data = {"entries": [{"id": "approve", "title": "审批", "figs": ["flow"]}],
            "figs": {"flow": {"src": str(pic), "caption": "流程"}}}
    body = ('<svg viewBox="0 0 1200 200"><svg><text>仅图中【推断】order_service /api/v1/orders app.py '
            + "审批"*120 + '</text><foreignObject><code>svg_code</code><b>图内重点</b>'
            '<span class="wk" data-k="approve" data-auto tabindex="0">审批</span></foreignObject></svg></svg>')
    html = ('<html data-kind="sync"><head><style></style></head><body><div id="stage">'
            '<section class="slide cover"></section><section class="slide"><h2>审批</h2>'
            f'<p class="lead">导语</p>{body}</section><div id="crumb"></div></div></body></html>')
    assert "仅图中" not in wiki.page_text(f'<section class="slide"><h2>审批</h2>{body}</section>')
    try:
        wiki.build(html, dict(data, pages={"2": {"仅图中": "approve"}}))
        raise AssertionError("仅图中出现的词面不应通过校验")
    except wiki.Fail as exc:
        assert "没有词面" in str(exc)
    raw, stats = wiki.build(html, data)
    assert body in raw and stats["links"] == 1
    args = SimpleNamespace(doc=path, max_width=0, output=None)
    path.write_text(raw, encoding="utf-8")
    for _ in range(2):
        pack.cmd_pack(args)
        raw = path.read_text(encoding="utf-8")
        soup = BeautifulSoup(raw, "html.parser")
        check_popup(soup)
        report = deck.Report()
        slides, _ = deck.check_static(soup, raw, report)
        assert not report.fails and not report.warns, vars(report)
        links = deck.check_wiki(slides, report, pre_wiki=False)
        assert links == 1 and not report.fails and not report.warns, (links, vars(report))
        pic.unlink(missing_ok=True)
        rebuilt, stats = wiki.build(raw, wiki.embedded(raw))
        assert stats["links"] == 1 and wiki.Figures(rebuilt).gallery == wiki.Figures(raw).gallery
        wiki.review(rebuilt, tmp)
        assert "仅图中" not in (tmp / "slides.txt").read_text(encoding="utf-8")
        assert "图内重点" not in (tmp / "hl_unlinked.txt").read_text(encoding="utf-8")
        path.write_text(rebuilt, encoding="utf-8")
    # 对照：同一类强度标签和代码标识符写在 svg 之外时仍触发提醒。
    bad_html = ('<html data-kind="sync"><head><style></style></head><body><div id="stage">'
                '<section class="slide cover"></section><section class="slide"><h2>结论</h2>'
                '<p class="lead">导语</p><p>【推断】order_service</p></section>'
                '<div id="crumb"></div></div></body></html>')
    bad_rep = deck.Report()
    deck.check_static(BeautifulSoup(bad_html, "html.parser"), bad_html, bad_rep)
    assert any("强度标签" in w for w in bad_rep.warns) and any("代码标识符" in w for w in bad_rep.warns), bad_rep.warns
    subprocess.run(["node", "-"], input=f"""
const measure = {deck.MEASURE_JS};
const svg = {{viewBox:{{baseVal:{{width:1200}}}},getBoundingClientRect:()=>({{width:540}}),
             getAttribute:()=>'流程'}};
const sl = {{children:[],getBoundingClientRect:()=>({{bottom:720}}),querySelector:()=>null,
            querySelectorAll: s=>s==='svg' ? [svg] : []}};
const document = {{querySelectorAll:()=>[sl]}};
require('node:assert/strict').equal(measure()[0].imgs[0].ratio, 0.45);
""", text=True, check=True)
    print("PASS  词条图打包、弹窗克隆与放大、删源重建、挂词、预算、缩放")


def check_parts(tmp):
    parts = []
    for name in ("first", "second"):
        folder = tmp / name
        folder.mkdir()
        (folder / "overview.svg").write_text(svg(name), encoding="utf-8")
        parts.append(folder / "index.html")
    out = tmp / "combined.html"
    args = SimpleNamespace(parts=parts, output=out, title="合篇", max_width=0, style=None)
    for style in doc_styles.STYLE_IDS:
        for i, path in enumerate(parts):
            body = f'<h1>{path.parent.name}</h1><img src="overview.svg" alt="示例">'
            path.write_text(pack.template_html(path.stem, body, style if not i else None), encoding="utf-8")
        pack.cmd_assemble(args)
        pack.cmd_pack(SimpleNamespace(doc=out, output=None, max_width=0))
        raw = out.read_text(encoding="utf-8")
        assert doc_styles.ROOT.search(raw).group() == doc_styles.ROOT.search(parts[0].read_text(encoding="utf-8")).group()
        assert [s["data-diagram"] for s in BeautifulSoup(raw, "html.parser").select("main svg")] == ["overview", "overview-2"]
        folder = tmp / style
        pack.cmd_extract(SimpleNamespace(doc=out, outdir=folder))
        assert {json.loads(p.read_text(encoding="utf-8"))["nodes"][0]["title"]
                for p in folder.glob("*.json")} == {"first", "second"}
    for path in parts:
        pack.cmd_pack(SimpleNamespace(doc=path, output=None, max_width=0))
    args.style = "ocean-depths"
    pack.cmd_assemble(args)
    soup = BeautifulSoup(out.read_text(encoding="utf-8"), "html.parser")
    assert soup.select_one('meta[name="tech-doc-style"]')["content"] == "ocean-depths"
    assert len(soup.select("main")) == 1
    assert [s["data-name"] for s in soup.select(".diagram-src")] == ["overview", "overview-2"]
    assert [s["data-diagram"] for s in soup.select("main svg")] == ["overview", "overview-2"]
    for path in parts:
        path.write_text('<img data-diagram="overview" src="overview.svg" alt="示例">', encoding="utf-8")
    args.style = None
    pack.cmd_assemble(args)
    soup = BeautifulSoup(out.read_text(encoding="utf-8"), "html.parser")
    assert not soup.select('meta[name="tech-doc-style"]')
    assert [s["data-diagram"] for s in soup.select("main svg")] == ["overview", "overview-2"]
    print("PASS  十套风格合篇、重打包与提取、显式覆盖、同名图源")


def check_repack(tmp):
    """成品当源稿换掉 main 再 pack：图源不长 -2 副本，旧图的源稿随之清掉。"""
    folder = tmp / "repack"
    folder.mkdir()
    (folder / "flow.svg").write_text(svg("flow"), encoding="utf-8")
    (folder / "arch.svg").write_text(svg("arch"), encoding="utf-8")
    doc = folder / "doc.html"
    doc.write_text(pack.template_html("重打包", '<img src="flow.svg" alt="流程">'), encoding="utf-8")
    pack.cmd_pack(SimpleNamespace(doc=doc, output=None, max_width=0))
    main = re.compile(r"(<main[^>]*>).*?(</main>)", re.S)
    for body, names in (('<img src="flow.svg" alt="流程">', ["flow"]),
                        ('<img src="flow.svg" alt="流程">', ["flow"]),
                        ('<img src="arch.svg" alt="架构">', ["arch"])):
        raw = main.sub(lambda m: m[1] + body + m[2], doc.read_text(encoding="utf-8"))
        doc.write_text(raw, encoding="utf-8")
        pack.cmd_pack(SimpleNamespace(doc=doc, output=None, max_width=0))
        soup = BeautifulSoup(doc.read_text(encoding="utf-8"), "html.parser")
        assert [s["data-name"] for s in soup.select(".diagram-src")] == names, soup.select(".diagram-src")
        assert [s["data-diagram"] for s in soup.select("main svg")] == names
    print("PASS  换 main 后重复 pack：图源份数不变、无引用的旧源稿清掉")


def check_read_width(tmp):
    """位图宽于 --max-width 被缩小时，没写 data-read-width 的按原图宽一半补上；作者写了的原样保留；没缩的不补。"""
    try:
        from PIL import Image
    except ImportError:
        print("SKIP  缺 Pillow，跳过缩图后可读宽度")
        return
    folder = tmp / "readw"
    folder.mkdir()
    Image.new("RGB", (3000, 400), "white").save(folder / "big.png")
    Image.new("RGB", (800, 200), "white").save(folder / "small.png")
    doc = folder / "doc.html"
    doc.write_text(pack.template_html("缩图", '<img src="big.png" alt="大"><img src="big.png" alt="指定" data-read-width="900">'
                                       '<img src="small.png" alt="小">'), encoding="utf-8")
    pack.cmd_pack(SimpleNamespace(doc=doc, output=None, max_width=2000))
    imgs = BeautifulSoup(doc.read_text(encoding="utf-8"), "html.parser").select("main img")
    assert [i.get("data-read-width") for i in imgs] == ["1500", "900", None], [i.attrs for i in imgs]
    print("PASS  缩图后按原图宽一半补 data-read-width，作者值保留，未缩不补")


with tempfile.TemporaryDirectory() as directory:
    check_read_width(Path(directory))
    check_repack(Path(directory))
    check_wiki(Path(directory))
    check_parts(Path(directory))
