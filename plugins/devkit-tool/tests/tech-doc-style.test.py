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
        if not ok:
            FAILED.append(name)
    return ids


def check_new(script, template, ids):
    print(script + " new")
    default = root(ASSETS / template)
    check("模板与现代极简逐字一致", default, root(STYLES / "modern-minimalist.css"))
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [sys.executable, str(SKILL / "scripts" / script), "new"]
        for name in (None, "terminal-cli-mobile", "unknown"):
            path = Path(tmp) / f"{name}.html"
            args = ["--style", name] if name else []
            run = subprocess.run([*cmd, str(path), "--title", "测试", *args], capture_output=True, text=True)
            if name == "unknown":
                check("未知 id 报错、列出全部风格且不写文件",
                      run.returncode != 0 and all(s in run.stderr for s in ids) and not path.exists(), True)
            else:
                expected = root(STYLES / f"{name}.css") if name else default
                check(name or "缺省", root(path) if run.returncode == 0 else run.stderr, expected)


style_ids = check_styles()
check_new("html_pack.py", "doc-template.html", style_ids)
check_new("deck.py", "deck-template.html", style_ids)
if FAILED:
    print(f"\n{len(FAILED)} 条失败")
    sys.exit(1)
print("\n全部通过")
