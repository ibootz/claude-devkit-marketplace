# /// script
# requires-python = ">=3.9"
# dependencies = ["beautifulsoup4>=4.12", "playwright>=1.40"]
# ///
"""在真实 Chromium 里跑 web.js：单页无左栏、多页路由、#id 跨页定位、前进后退、无效 hash、
搜索快捷键、一次 Esc 关闭、输入法组词不拦截、抽屉。Chromium 不可用时输出 SKIP 并退出 0。"""
from pathlib import Path
import subprocess
import sys
import tempfile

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
        nojs = browser.new_context(java_script_enabled=False).new_page()
        nojs.goto(multi)
        assert nojs.evaluate("[...document.querySelectorAll('main>article')].filter(a=>a.offsetParent).length") == 3
        assert not nojs.locator(".side").first.is_visible()
        print("PASS  无 JS 时各页顺序平铺")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
