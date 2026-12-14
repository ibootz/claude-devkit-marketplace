# /// script
# requires-python = ">=3.10"
# dependencies = ["beautifulsoup4>=4.12", "playwright>=1.40.0", "pillow>=10"]
# ///
"""tech-doc 简报（单文件 HTML 幻灯片）的起稿与检查。

子命令（uv 按上方 PEP 723 声明自动装依赖）：
    uv run deck.py new <deck.html> --title 标题 [--kind decision|sync] [--style <id>]
        按 assets/deck-template.html 起稿，只带一页封面；其余页按 references/pages.md 写进 #stage。
    uv run deck.py check <deck.html> [--shots 目录] [--no-browser] [--pre-wiki]
        静态检查每页的字数与组件预算（规则与 SKILL.md「每页预算」一致），再用 Chromium 打开：
        逐页测内容是否被裁掉、是否压到页脚、图是否缩得太小，确认翻页模式能起来；
        给了 --shots 时逐页截图 p01.png… 并拼一张总览 sheet.png。
        词条：每份简报都要挂（不分读者熟不熟），全稿一处可点的词条都没有判不合格；
        有词条时，正文页里一处都没挂的逐页提醒。--pre-wiki 只用于起稿第四步、还没跑过 WIKI build
        的那几轮，此时没词条不判不合格。
    uv run deck.py install-browser
        首次使用前装 Chromium（playwright 的浏览器缓存与 devkit-readable 里 svg-diagram 的 to_png.py 共用）。

退出码：0 通过（可能有「提醒」）；1 输入缺失、浏览器没装；2 有「不合格」项，stderr 逐条列出。
"""
from __future__ import annotations

import argparse
import copy
import re
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from bs4 import BeautifulSoup, Tag

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / "assets" / "deck-template.html"

# 每页预算：改这里要同步 SKILL.md「每页预算」一节
TITLE_MAX = 22          # 标题字数
LEAD_MAX = 54           # 导语字数（20px 字号一行约 56 字）
BODY_WARN, BODY_MAX = 160, 220   # 正文页可见字数（不含标题、导语、页脚出处、讲稿备注、待定角标）
SUMMARY_WARN, SUMMARY_MAX = 200, 260   # 一页结论页：结论框、三张卡、拍板框都算正文，放宽一档
CARDS_MAX = 4
CARD_ITEMS_MAX = 4
ITEM_WARN = 32          # 卡片里单条要点字数
TABLE_ROWS_MAX, TABLE_COLS_MAX = 6, 5
SRC_WARN = 90           # 页脚出处一行能放下的字数
MAIN_PAGES_WARN = {"decision": 10, "sync": 20}
IMG_RATIO_WARN = 0.6    # 图显示宽度 / 原始宽度，低于它图里的字会小于约 10px

STRENGTH_RE = re.compile(r"【(已证实|转述|推断|待确认|未核实|代码|有出处|判断|已实测|未实测)[^】]{0,30}】")
CODE_RE = re.compile(
    r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b"            # snake_case
    r"|\b[a-z]+[A-Z][A-Za-z0-9]+\b"             # camelCase
    r"|\b[\w-]+\.(?:java|py|js|ts|go|sql|xml|ya?ml|json|properties)\b"
    r"|(?<![\w.])/[a-z][\w-]*/[\w/-]+"          # 接口或文件路径
)


def text_len(s: str) -> int:
    return len("".join(s.split()))


class Report:
    def __init__(self) -> None:
        self.fails: list[str] = []
        self.warns: list[str] = []

    def fail(self, page: int | None, msg: str) -> None:
        self.fails.append(f"{'第 %d 页：' % page if page else ''}{msg}")

    def warn(self, page: int | None, msg: str) -> None:
        self.warns.append(f"{'第 %d 页：' % page if page else ''}{msg}")


def slide_kind(sl: Tag) -> str:
    cls = sl.get("class") or []
    if "cover" in cls:
        return "cover"
    if "appendix" in cls:
        return "appendix"
    return "main"


def visible_text(sl: Tag, drop: str) -> str:
    c = copy.copy(sl)
    for x in c.select(drop):
        x.decompose()
    return c.get_text(" ")


def check_static(soup: BeautifulSoup, raw: str, rep: Report) -> tuple[list[Tag], str]:
    for ph in ("{{TITLE}}", "{{SLIDES}}", "{{KIND}}"):
        if ph in raw:
            rep.fail(None, f"模板占位符 {ph} 没有替换")
    kind = (soup.html.get("data-kind") if soup.html else None) or "decision"
    if kind not in MAIN_PAGES_WARN:
        rep.fail(None, f"<html data-kind> 只能是 decision 或 sync，现在是 {kind!r}")
        kind = "decision"
    slides = soup.select("#stage > section.slide") or soup.select("section.slide")
    if not slides:
        rep.fail(None, "没有任何 <section class=\"slide\">")
        return slides, kind
    mains = [i for i, s in enumerate(slides, 1) if slide_kind(s) == "main"]
    if slide_kind(slides[0]) != "cover":
        rep.warn(1, "第一页不是封面（section 缺 class=\"cover\"）")
    if kind == "decision" and mains and "summary" not in (slides[mains[0] - 1].get("class") or []):
        rep.fail(mains[0], "决策汇报的第一张正文页必须是「一页结论」（section 带 class=\"summary\"），领导可能只看这一页")
    limit = MAIN_PAGES_WARN[kind]
    if len(mains) > limit:
        rep.warn(None, f"正文 {len(mains)} 页，超过 {kind} 类建议的 {limit} 页：把不影响结论的页挪进附页（class=\"appendix\"）")

    for i, sl in enumerate(slides, 1):
        # 仅静态检查忽略图内文字。浏览器测量仍加载原文件。
        if sl.find("svg"):
            sl = copy.copy(sl)
            for svg in sl.select("svg"):
                svg.decompose()
        if "TODO:" in sl.get_text():
            rep.fail(i, "还有 TODO: 占位没填")
        k = slide_kind(sl)
        if k == "cover":
            continue
        h2 = sl.find("h2")
        if h2 is None:
            (rep.fail if k == "main" else rep.warn)(i, "缺 <h2> 标题")
        if k == "appendix":
            continue
        title = h2.get_text(strip=True) if h2 else ""
        if text_len(title) > TITLE_MAX:
            rep.fail(i, f"标题 {text_len(title)} 字，上限 {TITLE_MAX}：只留结论本身「{title[:30]}」")
        leads = sl.select("p.lead")
        if len(leads) > 1:
            rep.fail(i, f"有 {len(leads)} 行导语，只能一行")
        for ld in leads:
            n = text_len(ld.get_text())
            if n > LEAD_MAX:
                rep.fail(i, f"导语 {n} 字，上限 {LEAD_MAX}（要一行放下）")
        if not leads and "summary" not in (sl.get("class") or []):
            rep.warn(i, "没有导语 <p class=\"lead\">：用一句话说这页想让人记住什么")
        body = visible_text(sl, "h2, p.lead, .src, aside.notes, .tbd")
        n = text_len(body)
        warn_n, max_n = (SUMMARY_WARN, SUMMARY_MAX) if "summary" in (sl.get("class") or []) else (BODY_WARN, BODY_MAX)
        if n > max_n:
            rep.fail(i, f"正文 {n} 字，上限 {max_n}：删推导、把细节挪进讲稿备注或附页")
        elif n > warn_n:
            rep.warn(i, f"正文 {n} 字，建议不超过 {warn_n}")
        cards = sl.select(".card")
        if len(cards) > CARDS_MAX:
            rep.fail(i, f"{len(cards)} 张卡片，上限 {CARDS_MAX}")
        for c in cards:
            items = c.select("li")
            if len(items) > CARD_ITEMS_MAX:
                h = c.find("h3")
                rep.fail(i, f"卡片「{h.get_text(strip=True) if h else ''}」有 {len(items)} 条要点，上限 {CARD_ITEMS_MAX}")
            long = [li.get_text(strip=True) for li in items if text_len(li.get_text()) > ITEM_WARN]
            if long:
                rep.warn(i, f"要点超过 {ITEM_WARN} 字：「{long[0][:24]}…」")
        for t in sl.select("table"):
            rows = [r for r in t.select("tr") if r.find("td")]
            cols = max((len(r.find_all(["td", "th"])) for r in t.select("tr")), default=0)
            if len(rows) > TABLE_ROWS_MAX:
                rep.fail(i, f"表格 {len(rows)} 行，上限 {TABLE_ROWS_MAX}：全量表挪附页，这页只留最要紧的几行")
            if cols > TABLE_COLS_MAX:
                rep.fail(i, f"表格 {cols} 列，上限 {TABLE_COLS_MAX}")
        srcs = sl.select(".src")
        if len(srcs) > 1:
            rep.warn(i, "页脚出处只要一个 .src")
        for s in srcs:
            if text_len(s.get_text()) > SRC_WARN:
                rep.warn(i, f"页脚出处 {text_len(s.get_text())} 字，超过一行（约 {SRC_WARN} 字）")
        shown = visible_text(sl, "aside.notes")
        m = STRENGTH_RE.search(shown)
        if m:
            rep.warn(i, f"出现逐句强度标签「{m.group(0)}」：已证实的不标，未定的用 <span class=\"tbd\">待定</span>，依据写进页脚")
        prose = visible_text(sl, ".src, aside.notes")
        codes = list(dict.fromkeys(CODE_RE.findall(prose)))
        if sl.select("code, pre") or codes:
            sample = "、".join(codes[:3]) or "<code>/<pre>"
            rep.warn(i, f"正文里有代码标识符（{sample}）：决策者读不懂，换成业务说法，原名放页脚或附页")
    return slides, kind


MEASURE_JS = r"""
() => {
  const out = [];
  document.querySelectorAll('#stage > section.slide').forEach((s, i) => {
    const r = s.getBoundingClientRect();
    const o = {page: i + 1, over: Math.max(s.scrollHeight - s.clientHeight, s.scrollWidth - s.clientWidth), footer: null, imgs: []};
    const src = s.querySelector(':scope > .src');
    const limit = src ? src.getBoundingClientRect().top - 4 : r.bottom - 40;
    let maxB = 0, who = '';
    for (const c of s.children) {
      if (c.matches('.src, aside.notes')) continue;
      const cs = getComputedStyle(c);
      if (cs.position === 'absolute' || cs.display === 'none') continue;
      const b = c.getBoundingClientRect().bottom;
      if (b > maxB) { maxB = b; who = c.tagName.toLowerCase() + (c.classList.length ? '.' + c.classList[0] : ''); }
    }
    if (maxB > limit) o.footer = {px: Math.round(maxB - limit), who, hasSrc: !!src};
    s.querySelectorAll('svg').forEach(svg => {
      const width = svg.viewBox.baseVal.width;
      if (svg.ownerSVGElement || !width) return;
      o.imgs.push({ratio: svg.getBoundingClientRect().width / width,
                   alt: svg.getAttribute('aria-label') || svg.querySelector('title')?.textContent || ''});
    });
    s.querySelectorAll('img').forEach(im => {
      if (!im.complete || !im.naturalWidth) { o.imgs.push({broken: true, alt: im.alt || ''}); return; }
      o.imgs.push({ratio: im.getBoundingClientRect().width / im.naturalWidth, alt: im.alt || ''});
    });
    out.push(o);
  });
  return out;
}
"""


WIKI_MD = SKILL_DIR / "references" / "wiki.md"


def check_wiki(slides: list[Tag], rep: Report, pre_wiki: bool) -> int:
    """数 wiki.py build 挂上的词条链接（带 data-auto 的 span），返回全稿可点处数。

    提示文案写全路径与下一步命令：上下文被压缩后，这条输出就是唯一还在的提醒。
    """
    per = [(i, slide_kind(sl), len(sl.select("[data-auto]:not(svg, svg *)"))) for i, sl in enumerate(slides, 1)]
    total = sum(n for _, _, n in per)
    if total == 0:
        if not pre_wiki:
            rep.fail(None, f"没挂词条，全稿没有一处可点的名词。每份简报都要挂，不分读者熟不熟："
                           f"读 {WIKI_MD} 照做，WIKI build 之后按 PACK pack → DECK check 重跑")
        return 0
    for i, k, n in per:
        if k == "main" and n == 0:
            rep.warn(i, "这页正文没有一处可点的词条：按 references/wiki.md 第 5 步「逐页名词审计」补挂；"
                        "确实没有要解释的词，在交付回复里写理由")
    return total


def check_browser(path: Path, slides: list[Tag], rep: Report, shots: Path | None) -> None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("缺 playwright：用 uv run 执行本脚本，依赖按脚本头的 PEP 723 声明自动安装", file=sys.stderr)
        raise SystemExit(1)
    url = path.resolve().as_uri()
    kinds = [slide_kind(s) for s in slides]
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # 浏览器没装
            print(f"Chromium 启动失败：{str(e).splitlines()[0]}\n先跑：uv run '{Path(__file__).resolve()}' install-browser",
                  file=sys.stderr)
            raise SystemExit(1)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url + "?mode=scroll")
        page.wait_for_load_state("load")
        page.evaluate("document.fonts.ready.then(() => true)")
        for o in page.evaluate(MEASURE_JS):
            i = o["page"]
            if o["over"] > 1:
                rep.fail(i, f"内容超出页面 {o['over']}px，超出部分被裁掉、读者看不到")
            if o["footer"]:
                f = o["footer"]
                where = "页脚出处" if f["hasSrc"] else "页面下沿"
                rep.fail(i, f"{f['who']} 压到{where}（多出 {f['px']}px）：删字、减卡片，或拆成两页")
            for im in o["imgs"]:
                if im.get("broken"):
                    rep.fail(i, f"图片没加载出来（alt：{im['alt']}）：路径不对，或还没跑 html_pack.py pack")
                elif im["ratio"] < IMG_RATIO_WARN and i <= len(kinds) and kinds[i - 1] != "appendix":
                    rep.warn(i, f"图被缩到 {im['ratio']:.0%}（alt：{im['alt']}），图里的字会很小：减少节点、拆图，或整图挪附页")
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            for old in list(shots.glob("p[0-9][0-9].png")) + [shots / "sheet.png"]:
                old.unlink(missing_ok=True)   # 删过页后不留上一轮多出来的截图
            files = []
            for n, el in enumerate(page.query_selector_all("#stage > section.slide"), 1):
                f = shots / f"p{n:02d}.png"
                el.screenshot(path=str(f))
                files.append(f)
            make_sheet(files, shots / "sheet.png")
        page.goto(url)
        page.wait_for_load_state("load")
        ok = page.evaluate("() => document.documentElement.classList.contains('deck') && "
                           "document.querySelectorAll('#stage > section.slide.active').length === 1")
        if not ok:
            rep.fail(None, "翻页模式没有起来：模板里的 <script> 或 #stage 结构被改坏了")
        for e in errors:
            rep.fail(None, f"页面脚本报错：{e.splitlines()[0]}")
        browser.close()


def make_sheet(files: list[Path], out: Path, cols: int = 3, w: int = 426) -> None:
    from PIL import Image, ImageDraw
    if not files:
        return
    h = int(w * 720 / 1280)
    gap, label = 12, 22
    rows = (len(files) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (w + gap) + gap, rows * (h + gap + label) + gap), (232, 232, 237))
    draw = ImageDraw.Draw(sheet)
    for k, f in enumerate(files):
        im = Image.open(f).convert("RGB").resize((w, h), Image.LANCZOS)
        x = gap + (k % cols) * (w + gap)
        y = gap + (k // cols) * (h + gap + label)
        draw.text((x, y + 4), f"p{k + 1:02d}", fill=(60, 60, 67))
        sheet.paste(im, (x, y + label))
    sheet.save(out)


def cmd_new(a) -> int:
    from doc_styles import styled_template

    out: Path = a.deck
    if out.exists():
        print(f"已存在，不覆盖：{out}", file=sys.stderr)
        return 1
    title = a.title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    cover = (
        '<section class="slide cover">\n'
        '  <div class="kicker">TODO: 稿型 · 日期</div>\n'
        f"  <h1>{title}</h1>\n"
        '  <p class="sub">TODO: 一句话结论</p>\n'
        '  <p class="meta">TODO: 讲者 · 听众 · 完整版链接</p>\n'
        '  <aside class="notes"><ul><li>TODO: 开场说什么</li></ul></aside>\n'
        "</section>\n"
    )
    t = styled_template(TEMPLATE, a.style)
    t = t.replace("{{TITLE}}", title).replace("{{KIND}}", a.kind).replace("{{SLIDES}}", cover)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(t, encoding="utf-8")
    print(f"已起稿 {out.resolve()}（{a.kind}）：在封面后面接着写各页；交付前要挂词条，见 {WIKI_MD}")
    return 0


def cmd_check(a) -> int:
    path: Path = a.deck
    if not path.is_file():
        print(f"输入不存在：{path}", file=sys.stderr)
        return 1
    raw = path.read_text(encoding="utf-8")
    soup = BeautifulSoup(raw, "html.parser")
    rep = Report()
    slides, kind = check_static(soup, raw, rep)
    links = check_wiki(slides, rep, a.pre_wiki) if slides else 0
    if slides and not a.no_browser:
        check_browser(path, slides, rep, a.shots)
    for m in rep.fails:
        print(f"不合格：{m}", file=sys.stderr)
    for m in rep.warns:
        print(f"提醒：{m}", file=sys.stderr)
    kinds = [slide_kind(s) for s in slides]
    summary = (f"{path.name}：{kind}，共 {len(slides)} 页（正文 {kinds.count('main')}、附页 {kinds.count('appendix')}）；"
               f"词条可点 {links} 处；不合格 {len(rep.fails)} 条，提醒 {len(rep.warns)} 条")
    if a.pre_wiki and not links:
        summary += "；--pre-wiki：还没挂词条，交付前必须挂，去掉 --pre-wiki 重跑才算通过"
    if a.no_browser:
        summary += "；没开浏览器，溢出与截图未检查"
    elif a.shots:
        summary += f"；截图在 {a.shots.resolve()}（总览 sheet.png）"
    print(summary)
    return 2 if rep.fails else 0


def cmd_install(_a) -> int:
    return subprocess.call([sys.executable, "-m", "playwright", "install", "chromium"])


def main() -> int:
    from doc_styles import add_style_argument

    ap = argparse.ArgumentParser(description="tech-doc 简报起稿与检查")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new")
    p.add_argument("deck", type=Path)
    p.add_argument("--title", required=True)
    p.add_argument("--kind", choices=sorted(MAIN_PAGES_WARN), default="decision")
    add_style_argument(p)
    p = sub.add_parser("check")
    p.add_argument("deck", type=Path)
    p.add_argument("--shots", type=Path)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--pre-wiki", action="store_true",
                   help="起稿第四步、还没跑过 WIKI build 时用：没词条不判不合格")
    sub.add_parser("install-browser")
    a = ap.parse_args()
    return {"new": cmd_new, "check": cmd_check, "install-browser": cmd_install}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
