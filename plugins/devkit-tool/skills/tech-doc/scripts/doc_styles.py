"""文档和简报起稿共用的风格选项与令牌替换。"""

import argparse
import re
from pathlib import Path

STYLES = Path(__file__).resolve().parent.parent / "assets" / "styles"
STYLE_IDS = (
    "modern-minimalist", "swiss-modernism-2-0", "spectrum-design-system",
    "apple-native-experience", "e-ink-paper", "slate", "anti-polish-raw-aesthetic",
    "neubrutalism", "ocean-depths", "terminal-cli-mobile",
)
ROOT = re.compile(r":root\s*\{[^{}]*\}")


def add_style_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--style", default=STYLE_IDS[0], choices=STYLE_IDS,
                        help="页面与内联图的风格（默认 %(default)s）")


def styled_template(template: Path, style: str) -> str:
    css = (STYLES / f"{style}.css").read_text(encoding="utf-8")
    block = ROOT.search(css)
    if not block:
        raise ValueError(f"{style}.css 缺少 :root 令牌")
    html = template.read_text(encoding="utf-8")
    result, count = ROOT.subn(lambda _: block.group(), html, count=1)
    if not count:
        raise ValueError(f"{template.name} 缺少 :root 令牌")
    return result
