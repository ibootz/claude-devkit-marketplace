#!/usr/bin/env python3
"""检查 tech-doc 文档和简报的风格令牌、对比度及 new 命令。

跑法（两个命令都依赖 beautifulsoup4）：
    uv run --with beautifulsoup4 python plugins/devkit-tool/tests/tech-doc-style.test.py
"""

import math
import re
import subprocess
import sys
import tempfile
from itertools import combinations
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "tech-doc"
ASSETS = SKILL / "assets"
STYLES = ASSETS / "styles"
ROOT = re.compile(r":root\s*\{[^{}]*\}")
CHARTS = [f"chart-{i}" for i in range(1, 6)]
TOKENS = ["background", "foreground", "card", "card-foreground", "muted", "muted-foreground",
          "border", "primary", "primary-foreground", "accent", "accent-foreground", "destructive",
          *CHARTS, "radius", "font-sans", "font-mono"]
FONT_END = '"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif'
FAILED = []


def check(label, got, want):
    if got == want:
        print(f"  PASS  {label}")
    else:
        print(f"  FAIL  {label}\n        got:  {got!r}\n        want: {want!r}")
        FAILED.append(label)


def root(path):
    return ROOT.search(path.read_text(encoding="utf-8")).group()


def linear_rgb(hex_color):
    channels = (int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5))
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in channels)


def luminance(color):
    r, g, b = linear_rgb(color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


def oklab(color):
    r, g, b = linear_rgb(color)
    l = (0.4122214708*r + 0.5363325363*g + 0.0514459929*b) ** (1/3)
    m = (0.2119034982*r + 0.6806995451*g + 0.1073969566*b) ** (1/3)
    s = (0.0883024619*r + 0.2817188376*g + 0.6299787005*b) ** (1/3)
    return (0.2104542553*l + 0.7936177850*m - 0.0040720468*s,
            1.9779984951*l - 2.4285922050*m + 0.4505937099*s,
            0.0259040371*l + 0.7827717662*m - 0.8086757660*s)


def resolve(expr, values):
    """解析模板与渲染器使用的 var 和两色 sRGB 混合，回退色不参与计算。"""
    expr = re.sub(r"var\(--([\w-]+)[^)]*\)", lambda m: values[m[1]], expr)
    if expr.startswith("#"):
        return expr
    match = re.fullmatch(r"color-mix\(in srgb,\s*(#\w+) (\d+)%,\s*(#\w+)\)", expr)
    assert match, expr
    a, percent, b = match.groups()
    p = int(percent) / 100
    return "#" + "".join(f"{round(int(a[i:i+2], 16)*p + int(b[i:i+2], 16)*(1-p)):02x}"
                         for i in (1, 3, 5))


def rules(template):
    css = (ASSETS / template).read_text(encoding="utf-8").split("</style>")[0]
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"@media print\s*\{(?:[^{}]|\{[^{}]*\})*\}", "", css)
    result = {}
    for selector, props in re.findall(r"([^{}]+)\{([^{}]+)\}", css):
        result.setdefault(selector.strip(), {}).update(
            x.strip().split(":", 1) for x in props.split(";") if ":" in x)
    return result


DECK = rules("deck-template.html")
DOC = rules("web.css")
WIKI = rules("wiki.css")
sys.path.insert(0, str(SKILL.parents[2] / "devkit-readable/skills/svg-diagram/scripts"))
import render


def web_components(values, ratio):
    """网页外壳与组件。装饰性灰边（分隔线、卡片边）不要求 3:1；焦点环、当前标签与目录线、数据线要求。"""
    page = DOC["body"]["background"]
    for selector in ("body", "a", "kbd", ".meta,figcaption,small,.status", ".tabs a", ".otp a", ".kicker",
                     ".trail .sep", ".flow p", ".track button", "[data-bars] caption", ".otp-mini>summary",
                     ".results .r-path", ".note-list .n-where", ".annot-ctx", ".pbar input::placeholder",
                     ".callout.tip", ".callout.info,.callout:not(.tip):not(.warn)", ".callout.warn"):
        ratio(selector, DOC[selector]["color"], page)
    for selector in ("code", "pre", ".tag", ".pill", ".ask,.primary", ".cards>*", ".flow li", ".toast",
                     ".ask-float", ".mnav-body .tabs-m a[aria-current]", "html[data-tech-doc] #wiki-pop .wbox"):
        rule = DOC[selector]
        ratio(selector, rule["color"], rule["background"])
    for selector in (".seg button", ".results .r-path", ".find"):
        ratio(selector + " 浅底", DOC[selector]["color"], "var(--muted)")
    for selector in (".callout.tip", ".callout.info,.callout:not(.tip):not(.warn)", ".callout.warn"):
        ratio(selector + " 底", DOC[selector]["color"], DOC[selector]["background"])
    ratio(".seg 选中", DOC[".seg button[aria-pressed=true]"]["color"], DOC[".seg button[aria-pressed=true]"]["background"])
    for selector, prop in ((":focus-visible", "outline"), (".flow li:not(:last-child)::after", "border"),
                           (".rows summary::after", "border"), (".track button::after", "border")):
        ratio(selector, DOC[selector][prop].split("solid ")[1].split()[0], page, True)
    for selector, prop in ((".tabs a[aria-current]", "border-bottom-color"), (".otp a[aria-current]", "border-left-color"),
                           ("[data-bars] i", "background"), (".track button[aria-pressed=true]::after", "background"),
                           ("html[data-tech-doc] .wk", "border-bottom")):
        ratio(selector, DOC[selector][prop].split()[-1], page, True)


def dark_values():
    """默认风格的深色块：只给 modern-minimalist，外加对比度检查。"""
    css = (ASSETS / "web.css").read_text(encoding="utf-8")
    block = re.search(r"html\[data-theme=dark\]:not\(\[data-style\]\)\{([^{}]*)\}", css).group(1)
    return dict(re.findall(r"--([\w-]+):\s*([^;]+)", block))


def check_dark(base):
    values = {**base, **dark_values()}
    assert set(dark_values()) <= set(TOKENS)
    texts, strokes = {}, {}

    def ratio(label, fg, bg, stroke=False):
        (strokes if stroke else texts)[label] = contrast(resolve(fg, values), resolve(bg, values))

    web_components(values, ratio)
    for ratios, limit in ((texts, 4.5), (strokes, 3)):
        for label, value in ratios.items():
            if value < limit:
                check("深色 " + label, round(value, 3), f"≥ {limit}")
    print(f"    深色组件最小对比度  文字 {min(texts.values()):.3f}  描边 {min(strokes.values()):.3f}")


def components(name, values):
    texts, strokes = {}, {}

    def ratio(label, fg, bg, stroke=False):
        target = strokes if stroke else texts
        target[label] = contrast(resolve(fg, values), resolve(bg, values))

    for selector in ("#nav button", "#nav button:hover", ".tbd", ".tag", ".cover .kicker",
                     ".crumb span", ".crumb span.done", ".crumb span.on", ".quote", "table.t th",
                     ".card.rec::before", ".tag.blue", ".tag.green", ".tag.rose", ".tag.amber", ".tag.violet"):
        rule = DECK[selector]
        ratio(selector, rule["color"], rule["background"])
    ratio("待定描边", DECK[".tbd"]["border"].split(" solid ")[1], DECK[".tbd"]["background"], True)
    for selector in (".card", ".card.blue", ".card.green", ".card.rose", ".card.amber",
                     ".card.violet", ".card.rec"):
        bg = DECK[selector]["background"]
        for item in (".card p,.card li", ".card .foot", ".card .idx", ".hl", ".hl.green", ".hl.amber", ".hl.rose"):
            ratio(selector + item, DECK[item]["color"], bg)
        border = DECK[selector].get("border-color") or DECK[selector]["border"].split(" solid ")[1]
        ratio(selector, border, bg, True)
    for selector in (".kpi .num", ".kpi.green .num", ".kpi.amber .num", ".kpi.rose .num",
                     ".kpi.violet .num", ".kpi .label"):
        ratio(selector, DECK[selector]["color"], DECK[".kpi"]["background"])
    for selector in (".steps li", ".steps li.on", ".steps li.warn", ".steps li.bad"):
        ratio(selector, DECK[".steps li span"]["color"], DECK[selector]["background"])
    for selector in (".ask h3", ".ask li"):
        ratio(selector, DECK[selector]["color"], DECK[".ask"]["background"])
    ratio("封面链接", DECK["a"]["color"], DECK[".slide"]["background"])
    for selector in ("code", ".tag"):
        ratio(selector, DOC[selector]["color"], DOC[selector]["background"])

    web_components(values, ratio)
    for selector in ("#wiki-tip", "#wiki-tip .wtq", "#wiki-tip .wtag,#wbody .wtag",
                     "#wiki-pop .wbox", "#wiki-pop .wbar button", "#wbody blockquote.wq"):
        rule = WIKI[selector]
        ratio(selector, rule.get("color", "var(--card-foreground)"), rule["background"])
    ratio("词条出处", WIKI["#wiki-tip .wtmore"]["color"], WIKI["#wiki-tip"]["background"])
    ratio("词条摘要", WIKI["#wiki-tip .wtag,#wbody .wtag"]["color"], WIKI["#wiki-tip .wtag.ok,#wbody .wtag.ok"]["background"])
    config = render.drawing_config({"--" + k: v for k, v in values.items()})
    for role, style in config["roles"].items():
        for label in ("text", "desc"):
            ratio(role + label, style[label], style["fill"])
        for bg in (style["fill"], "var(--background)", "var(--muted)"):
            ratio(role + bg, style["stroke"], bg, True)
    # 瑞士风格锁定了相同的主色和警示色。成图的三种描边仍须逐对可辨。
    roles = ("primary", "ai", "warn")
    for x, y in combinations(roles, 2):
        a, b = (values[render.ROLE_TOKENS[k][2:]] for k in (x, y))
        if name == "swiss-modernism-2-0" and (x, y) == ("primary", "warn"):
            assert a == b == "#e30613" and config["roles"]["warn"]["dash"]
        else:
            assert math.dist(oklab(a), oklab(b)) >= 0.08, (name, x, y, a, b)
        a, b = (resolve(config["roles"][k]["stroke"], values) for k in (x, y))
        assert math.dist(oklab(a), oklab(b)) >= 0.08, (name, x, y, a, b)
    for ratios, limit in ((texts, 4.5), (strokes, 3)):
        for label, value in ratios.items():
            if value < limit:
                check(name + " " + label, round(value, 3), f"≥ {limit}")
    print(f"    组件最小对比度  文字 {min(texts.values()):.3f}  描边 {min(strokes.values()):.3f}")


def check_css():
    for name in ("doc-template.html", "deck-template.html", "wiki.css", "web.css"):
        css = (ASSETS / name).read_text(encoding="utf-8")
        if name.endswith(".html"):
            css = css.split("<style>")[1].split("</style>")[0]
        css = ROOT.sub("", css)
        if name == "web.css":
            # 深色令牌块是唯一允许写字面色值的地方，由 check_dark 单独核对比度。
            css = re.sub(r"html\[data-theme=dark\]:not\(\[data-style\]\)\{[^{}]*\}", "", css, count=1)
        assert set(re.findall(r"var\(--([\w-]+)", css)) <= set(TOKENS)
        bare = re.sub(r"var\([^)]+\)", "", css)
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|(?:rgb|hsl)a?\(", bare), name
        if name == "wiki.css":
            assert "var(--muted," not in css and "var(--muted)" not in css
            assert all("var(--radius," in r for r in re.findall(r"border-radius:([^;}]+)", css))
    assert DECK["#nav button:hover"]["color"] == "var(--accent-foreground)"
    for selector, prop in (("html.deck,html.deck body", "background"), ("html.deck .slide", "box-shadow")):
        assert "color-mix(" in DECK[selector][prop]


def check_styles():
    table = (SKILL / "references/styles.md").read_text(encoding="utf-8")
    ids = re.findall(r"^\| `([\w-]+)` \|", table, re.M)
    check("风格表和 CSS 文件一一对应", (len(ids), sorted(ids)),
          (10, sorted(p.stem for p in STYLES.glob("*.css"))))
    print("对比度（:1）  正文 辅字 主色 主色字 强调字 卡片字 警示 图1 图2 图3 图4 图5 | 最小 ΔE_OK")
    for name in ids:
        css = (STYLES / f"{name}.css").read_text(encoding="utf-8")
        pairs = re.findall(r"--([\w-]+):\s*([^;]+);", css)
        values = dict(pairs)
        if (not re.fullmatch(r"/\* .* \*/\n:root\s*\{[^{}]*\}\s*", css)
                or sorted(k for k, _ in pairs) != sorted(TOKENS)
                or not all(values[k].endswith(FONT_END) for k in ("font-sans", "font-mono"))):
            check(f"{name} 单个 :root、20 个令牌和字体后缀", css, "格式正确")
            continue
        bg = values["background"]
        text = [contrast(values[k], bg) for k in ("foreground", "muted-foreground", "primary")]
        text.extend(contrast(values[k + "-foreground"], values[k]) for k in ("primary", "accent", "card"))
        text.append(contrast(values["destructive"], bg))
        charts = [contrast(values[k], bg) for k in CHARTS]
        # 五色逐对比较，取 OKLab 空间的最短距离，避免近似色只差一个 RGB 分量也通过。
        distance = min(math.dist(a, b) for a, b in combinations([oklab(values[k]) for k in CHARTS], 2))
        ok = min(text) >= 4.5 and min(charts) >= 3 and distance >= 0.08
        print(f"  {'PASS' if ok else 'FAIL'}  {name:25}", " ".join(f"{x:.3f}" for x in text + charts),
              f"| {distance:.4f}")
        components(name, values)
        if name == "modern-minimalist":
            check_dark(values)
        if not ok:
            FAILED.append(name)
    return ids


def check_new(script, template, ids):
    print(script + " new")
    default = root(ASSETS / template)
    check("模板与现代极简逐字一致", default, root(STYLES / "modern-minimalist.css"))
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [sys.executable, str(SKILL / "scripts" / script), "new"]
        for name in (None, *ids, "unknown"):
            path = Path(tmp) / f"{name}.html"
            args = ["--style", name] if name else []
            run = subprocess.run([*cmd, str(path), "--title", "测试", *args], capture_output=True, text=True)
            if name == "unknown":
                check("未知 id 报错、列出全部风格且不写文件",
                      run.returncode != 0 and all(s in run.stderr for s in ids) and not path.exists(), True)
            else:
                expected = root(STYLES / f"{name}.css") if name else default
                meta = f'<meta name="tech-doc-style" content="{name}">'
                raw = path.read_text(encoding="utf-8")
                if name and name != "modern-minimalist":
                    assert meta in raw
                else:
                    assert "tech-doc-style" not in raw
                    if name:
                        assert raw == (Path(tmp) / "None.html").read_text(encoding="utf-8")
                check(name or "缺省", root(path) if run.returncode == 0 else run.stderr, expected)


check_css()
style_ids = check_styles()
check_new("html_pack.py", "doc-template.html", style_ids)
check_new("deck.py", "deck-template.html", style_ids)
if FAILED:
    print(f"\n{len(FAILED)} 条失败")
    sys.exit(1)
print("\n全部通过")
