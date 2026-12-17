# /// script
# requires-python = ">=3.9"
# dependencies = ["beautifulsoup4>=4.12", "pillow>=10", "playwright>=1.40"]
# ///
"""在真实 Chromium 里跑 web.js：单页无左栏、多页路由、#id 跨页定位、前进后退、无效 hash、
搜索快捷键、一次 Esc 关闭、输入法组词不拦截、抽屉；组件按实际宽度排版（折叠行箭头、路线折行、阶段条、
宽图横滑）、窄屏触控区、搜索列小节、深色位图。Chromium 不可用时输出 SKIP 并退出 0。"""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

SKILL = Path(__file__).resolve().parents[1] / "skills/tech-doc"
sys.path.insert(0, str(SKILL / "scripts"))
import html_pack
import wiki

MULTI = """
<article data-page="start" data-title="开始" data-tab="从头读" data-group="入门">
<p class="lead">一句答案。</p><section><h2>为什么</h2><svg></svg><p>主线段落。</p>
<aside class="callout"><b>默认</b>不写类型</aside><aside class="callout info"><b>信息</b>写了 info</aside>
<details data-drawer><summary>看依据</summary><p id="basis">依据原文在抽屉里。</p></details></section>
</article>
<article data-page="next" data-title="第二页" data-tab="从头读" data-group="入门">
<section><h2>怎么做</h2><div class="cards"><article><h3>甲</h3><p>说明</p></article></div>
<p>跳到 <a href="#far">远处</a>。</p></section></article>
<article data-page="ref" data-title="术语" data-tab="查阅" data-group="参考" data-ref>
<section><h2>词表</h2><p>填充</p><div style="height:1600px"></div><p id="far">远处的独特句子。</p></section></article>
"""
FLOW = "".join(f"<li><h3>步骤{i}</h3><p>说明</p></li>" for i in range(1, 7))
STEPS = "".join(f'<div data-view="第{i}步阶段"><p>第 {i} 步做什么。</p></div>' for i in range(1, 8))
WIDE_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 200" width="1400" height="200">'
            + "".join(f'<text x="{40 + 220 * i}" y="105" font-size="16">节点 {i}</text>' for i in range(6)) + "</svg>")
LAYOUT = f"""
<article data-page="parts" data-title="组件" data-tab="从头读"><p class="lead">答。</p>
<section><h2>折行与箭头</h2><div class="rows">
<details><summary><b>不带状态</b><span>短说明</span></summary><p>细节</p></details>
<details><summary><b>带状态</b><span>说明文字</span><small class="status">推断</small></summary><p>细节</p></details>
<details><summary><b>只有标题</b></summary><p>细节</p></details></div>
<ol class="flow">{FLOW}</ol></section>
<section><h2>阶段条</h2><div data-views="steps" aria-label="阶段">{STEPS}</div></section>
<section><h2>宽图</h2><figure><img src="wide.svg" alt="宽矢量图"><figcaption>矢量</figcaption></figure>
<figure><img src="wide.png" alt="宽位图"><figcaption>位图</figcaption></figure></section></article>
<article data-page="more" data-title="另一页" data-tab="从头读"><section><h2>订单拆分怎么做</h2><svg></svg>
<p>正文。</p></section></article>
"""


def png(path, width, height):
    """纯白 PNG，不依赖 Pillow。"""
    chunk = lambda kind, data: (struct.pack(">I", len(data)) + kind + data
                                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    rows = b"".join(b"\0" + b"\xff" * width * 3 for _ in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


# 箭头（::after）量不到盒子，按排在它前面的最后一个元素推算右边缘：该元素右边缘 + 列间距 + 箭头左外边距 + 宽。
# 窄屏说明文字 order:2 排到箭头后面（第二行），不算。三种折叠行应落在同一位置。
ARROW_X = """() => [...document.querySelectorAll('article.on .rows summary')].map(s => {
  const before = [...s.children].filter(c => parseInt(getComputedStyle(c).order) <= 0).pop();
  const after = getComputedStyle(s, '::after');
  return Math.round(before.getBoundingClientRect().right + parseFloat(getComputedStyle(s).columnGap)
    + parseFloat(after.marginLeft) + parseFloat(after.width));
})"""
SIZE = "sel => [...document.querySelectorAll(sel)].filter(e => e.offsetParent).map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; })"
SINGLE = '<article data-page="only" data-title="唯一"><section><h2>节</h2><svg></svg><p>文</p></section></article>'


def build(folder, name, body, terms=None):
    path = folder / name
    path.write_text(html_pack.template_html(name, body), encoding="utf-8")
    subprocess.run([sys.executable, html_pack.__file__, "pack", str(path)], check=True, capture_output=True)
    if terms:
        path.write_text(wiki.build(path.read_text(encoding="utf-8"), terms)[0], encoding="utf-8")
        subprocess.run([sys.executable, html_pack.__file__, "pack", str(path)], check=True, capture_output=True)
    return path.resolve().as_uri()


def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP  未安装 playwright")
        return 0
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            print("SKIP  Chromium 不可用：" + str(exc).splitlines()[0])
            return 0
        folder = Path(tmp)
        terms = {"entries": [{"id": "zx", "title": "主线", "summary": "只在词条里出现的释义甲乙丙"}]}
        multi, single = build(folder, "multi.html", MULTI, terms), build(folder, "single.html", SINGLE)
        errors = []
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))
        visible = lambda sel: page.locator(sel).first.is_visible()
        shown = lambda: page.evaluate("[...document.querySelectorAll('main>article')].filter(a=>a.offsetParent).map(a=>a.id)")

        page.goto(single)
        assert not visible(".side") and not visible(".row2") and visible(".otp"), "单页不显示左栏与分区标签"
        assert page.evaluate("document.documentElement.classList.contains('single')")
        print("PASS  单页无左栏、无标签行，保留本页目录")

        page.goto(multi)
        assert shown() == ["start"] and visible(".side") and visible(".tabs")
        assert page.locator(".tabs a").count() == 2
        assert not page.locator("select").count()
        page.click(".side a:has-text('第二页')")
        assert shown() == ["next"] and page.url.endswith("#next")
        page.click("main a[href='#far']")
        page.wait_for_timeout(300)
        assert shown() == ["ref"] and page.evaluate(
            "(() => {const r=document.getElementById('far').getBoundingClientRect(); return r.top>=0 && r.bottom<=innerHeight})()")
        page.go_back()
        page.wait_for_timeout(150)
        assert shown() == ["next"], shown()
        page.go_forward()
        page.wait_for_timeout(150)
        assert shown() == ["ref"]
        page.goto(multi + "#nope")
        page.wait_for_timeout(150)
        assert shown() == ["start"], shown()
        page.goto(multi + "#basis")
        page.wait_for_timeout(300)
        assert shown() == ["start"] and page.locator("dialog.drawer[open]").count() == 1, "#id 在抽屉里时打开抽屉"
        page.keyboard.press("Escape")
        assert page.locator("dialog.drawer[open]").count() == 0
        print("PASS  多页路由、#id 跨页定位、前进后退、无效 hash 回首页、抽屉定位")

        page.goto(multi)
        for key in ("Control+k", "Meta+k", "/"):
            page.locator("body").focus()
            page.keyboard.press(key)
            assert page.locator("dialog.palette[open]").count() == 1, key
            assert page.evaluate("document.activeElement.matches('.palette input')")
            page.keyboard.type("独特")
            page.evaluate("""() => {const i=document.querySelector('.palette input');
              i.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',isComposing:true,bubbles:true}));}""")
            assert page.locator("dialog.palette[open]").count() == 1, "输入法组词时 Esc 交给输入法"
            page.keyboard.press("Escape")
            assert page.locator("dialog.palette[open]").count() == 0, "一次 Esc 关闭搜索"
        page.keyboard.press("Control+k")
        page.keyboard.type("独特")
        page.wait_for_timeout(100)
        assert "术语" in page.locator(".results button").first.inner_text()
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        assert shown() == ["ref"]
        print("PASS  ⌘K / Ctrl+K / '/' 打开搜索、一次 Esc 关闭、输入法组词不拦截、回车跳到命中页")

        for query, expect in (("依据原文", "dialog.drawer[open]"), ("释义甲乙丙", "#wiki-pop[open]")):
            page.goto(multi + "#next")
            page.keyboard.press("Control+k")
            page.keyboard.type(query)
            page.wait_for_timeout(100)
            page.keyboard.press("Enter")
            page.wait_for_timeout(300)
            assert page.locator(expect).count() == 1, query
            page.keyboard.press("Escape")
        print("PASS  搜索收起内容回车打开抽屉、搜索词条回车打开词条")

        page.goto(multi)
        color = "c => getComputedStyle(document.querySelectorAll('.callout')[c]).borderColor"
        assert page.evaluate(color, 0) == page.evaluate(color, 1), "不写类型的 callout 按 info"
        mask = "c => getComputedStyle(document.querySelectorAll('.callout')[c], '::before').maskImage"
        assert page.evaluate(mask, 0) == page.evaluate(mask, 1) != "none"
        page.set_viewport_size({"width": 1000, "height": 800})
        assert not visible(".otp") and visible("article.on .otp-mini") and visible(".side")
        print("PASS  不写类型的 callout 按 info、768–1199 目录收到页顶")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(multi)
        assert visible(".burger") and not visible(".side") and not visible(".otp")
        page.click(".burger")
        assert page.locator("dialog.mnav[open]").count() == 1
        page.keyboard.press("Escape")
        print("PASS  窄屏汉堡导航")
        assert not errors, errors

        (folder / "wide.svg").write_text(WIDE_SVG, encoding="utf-8")
        png(folder / "wide.png", 2000, 400)
        layout = build(folder, "layout.html", LAYOUT)
        page.set_viewport_size({"width": 1440, "height": 900})
        page.goto(layout)
        page.wait_for_timeout(200)
        xs = page.evaluate(ARROW_X)
        assert len(xs) == 3 and max(xs) - min(xs) <= 2, ("宽屏折叠行箭头右对齐", xs)
        ends = page.evaluate("[...document.querySelectorAll('.flow li')].map(l => l.classList.contains('row-end'))")
        assert ends == [False, False, False, True, False, False], ("4+2 折行：第 4 项行尾不画箭头", ends)
        assert not page.evaluate("document.querySelector('.flow').classList.contains('stack')")
        assert not page.evaluate("document.querySelector('.track').classList.contains('stack')"), "宽屏阶段条横排"
        # 阶段条看得出可点：阶段名是带边框的标签、当前项高亮、条下常显提示并随切换更新。
        hint_text = "document.querySelector('.track-hint').textContent"
        assert page.evaluate(hint_text) == "共 7 步，点阶段名切换 · 当前第 1 步"
        lbl = page.evaluate("""(() => { const l = document.querySelectorAll('.track .lbl');
          return [l.length, getComputedStyle(l[0]).borderTopStyle, getComputedStyle(l[0]).borderTopColor !== getComputedStyle(l[1]).borderTopColor,
                  getComputedStyle(document.querySelector('.track button')).cursor]; })()""")
        assert lbl == [7, "solid", True, "pointer"], ("阶段名为可点标签、当前项与其余区分", lbl)
        page.locator(".track button").nth(2).click()
        assert page.evaluate(hint_text).endswith("当前第 3 步"), "提示随切换更新"
        page.locator("article.on figure img, article.on figure svg").first.click()
        page.wait_for_timeout(200)
        assert page.locator("dialog.gallery [data-zoom]").inner_text() == "放大", "宽屏图库默认适应全图"
        page.keyboard.press("Escape")
        # 宽屏保持整图可见（看细节点图进图库），不横滑；整图缩到可读字号以下时提示点图看大图。
        assert page.evaluate("[...document.querySelectorAll('main figure')].some(f => f.classList.contains('wide'))") is False
        hint = page.evaluate("""(() => { const f = document.querySelector('main figure'), h = f.querySelector('.fig-hint');
          return [f.classList.contains('shrunk'), getComputedStyle(h).display, getComputedStyle(h.querySelector('.fig-swipe')).display]; })()""")
        assert hint == [True, "block", "none"], ("宽屏缩小的图提示点图看大图、不提示横滑", hint)
        margin = page.evaluate("getComputedStyle(document.querySelector('main figure .fig-open')).marginLeft")
        assert margin == "0px", ("只剩点图提示时居中，不留左边距", margin)
        print("PASS  宽屏：折叠行箭头右对齐（有无状态、只有标题）、路线折行行尾无箭头、阶段条横排且可点标签与提示随切换更新")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(layout)
        page.wait_for_timeout(300)
        xs = page.evaluate(ARROW_X)
        assert max(xs) - min(xs) <= 2, ("窄屏折叠行箭头右对齐", xs)
        assert page.evaluate("document.querySelector('.flow').classList.contains('stack')"), "窄屏路线竖排"
        assert page.evaluate("document.querySelector('.track').classList.contains('stack')"), "窄屏阶段条竖排"
        track = page.evaluate("(() => { const t = document.querySelector('.track'); return [t.scrollWidth, t.clientWidth]; })()")
        assert track[0] <= track[1] + 1, ("阶段条不横向溢出", track)
        assert all(w >= 44 and h >= 44 for w, h in page.evaluate(SIZE, ".track button")), "阶段条触控区 ≥44"
        page.locator(".track button").nth(3).click()
        assert page.locator(".track button").nth(3).get_attribute("aria-pressed") == "true"
        figs = page.evaluate("""[...document.querySelectorAll('article.on figure')].map(f => {
          const box = f.querySelector('.fig-scroll'), pic = box.firstElementChild;
          return {wide: f.classList.contains('wide'), over: box.scrollWidth > box.clientWidth + 1,
                  hint: getComputedStyle(f.querySelector('.fig-hint')).display !== 'none',
                  width: pic.getBoundingClientRect().width};
        })""")
        assert all(f["wide"] and f["over"] and f["hint"] for f in figs), ("窄屏宽图横滑并带提示", figs)
        assert figs[0]["width"] >= 1400 * 11 / 16 - 1, ("矢量图文字保持 ≥11px", figs[0])
        assert figs[1]["width"] >= 1000 - 1, ("位图按半宽可读", figs[1])
        for sel in (".find", ".more", ".burger"):
            assert all(w >= 44 and h >= 44 for w, h in page.evaluate(SIZE, sel)), sel
        print("PASS  窄屏：箭头右对齐、路线竖排、阶段条竖排不溢出且触控 ≥44、宽图横滑带提示且字号可读、顶栏按钮 ≥44")

        page.locator("article.on figure img, article.on figure svg").first.click()
        page.wait_for_timeout(200)
        assert page.locator("dialog.gallery[open]").count() == 1
        assert all(h >= 44 for _, h in page.evaluate(SIZE, "dialog.gallery[open] button")), "图库按钮 ≥44"
        fit = """(() => { const s = document.querySelector('.stage'), p = s.querySelector('figure :is(img,svg)');
          return [p.getBoundingClientRect().width, s.clientWidth]; })()"""
        # 窄屏图库默认适应全图（看得到全貌和图例），不提示横滑；按「放大」切到可读宽度并提示横滑。
        pic_w, stage_w = page.evaluate(fit)
        assert pic_w <= stage_w, ("窄屏图库默认适应全图", pic_w, stage_w)
        assert page.evaluate("getComputedStyle(document.querySelector('.stage .fig-hint')).display") == "none"
        assert page.locator("dialog.gallery [data-zoom]").inner_text() == "放大"
        page.click("dialog.gallery [data-zoom]")
        assert page.evaluate(fit)[0] >= 1400 * 11 / 16 - 1, "按放大切到可读宽度"
        assert page.locator("dialog.gallery [data-zoom]").inner_text() == "适应全图"
        hint = page.evaluate("(() => { const h = document.querySelector('.stage .fig-hint'); return [getComputedStyle(h).display, getComputedStyle(h.querySelector('.fig-open')).display]; })()")
        assert hint == ["block", "none"], ("放大态提示横滑，不再提示点图", hint)
        page.keyboard.press("Escape")
        page.wait_for_timeout(100)
        back = page.evaluate("document.querySelector('article.on figure .fig-scroll > *').getBoundingClientRect().width")
        assert abs(back - 1400 * 11 / 16) <= 2, ("关闭图库后正文图回到可读宽度", back)
        page.locator("article.on figure img, article.on figure svg").first.click()
        page.wait_for_timeout(200)
        page.keyboard.press("Escape")
        page.keyboard.press("Control+k")
        page.wait_for_timeout(150)
        box = page.evaluate("(() => { const r = document.querySelector('dialog.palette').getBoundingClientRect(); return [r.top, r.bottom]; })()")
        assert box[0] >= 8 and box[1] <= 844 - 8, ("窄屏搜索弹层不贴边", box)
        assert all(h >= 44 for _, h in page.evaluate(SIZE, "dialog.palette[open] .pbar button")), "搜索关闭按钮 ≥44"
        subs = page.locator(".results button.sub")
        assert subs.count() == 4 and "订单拆分怎么做" in subs.nth(3).inner_text(), "空查询列出各页小节"
        subs.nth(3).click()
        page.wait_for_timeout(300)
        assert shown() == ["more"] and page.evaluate("location.hash").endswith(page.evaluate(
            "encodeURIComponent(document.querySelector('article.on h2').id)"))
        page.keyboard.press("Control+k")
        page.keyboard.type("订单")
        page.wait_for_timeout(150)
        assert "另一页 › 订单拆分怎么做" in page.locator(".results button").first.inner_text(), "标题命中写到小节"
        page.keyboard.press("Escape")
        trail = page.evaluate("(() => { const t = document.querySelector('.trail span:last-child'); return getComputedStyle(t).textOverflow; })()")
        assert trail == "ellipsis", "窄屏面包屑末段省略号"
        print("PASS  窄屏图库默认适应全图、按放大切到可读宽度并提示横滑、按钮 ≥44、面包屑省略号、搜索弹层留边、空查询列小节并跳转、标题命中路径到小节")

        page.goto(layout)
        page.evaluate("document.documentElement.dataset.theme = 'dark'")
        assert "brightness" in page.evaluate("getComputedStyle(document.querySelector('main img')).filter"), "深色位图压暗"
        print("PASS  深色模式位图压暗衬底")
        assert not errors, errors
        nojs = browser.new_context(java_script_enabled=False).new_page()
        nojs.goto(multi)
        assert nojs.evaluate("[...document.querySelectorAll('main>article')].filter(a=>a.offsetParent).length") == 3
        assert not nojs.locator(".side").first.is_visible()
        print("PASS  无 JS 时各页顺序平铺")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
