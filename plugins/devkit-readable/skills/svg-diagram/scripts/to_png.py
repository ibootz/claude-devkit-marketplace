# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "playwright>=1.40.0",
# ]
# ///
"""Rasterize SVGs with Chromium and check text fit using the active document tokens.

Usage
    uv run <skill-dir>/scripts/to_png.py out.svg [--tokens page.html] [--scale 2]
    uv run <skill-dir>/scripts/to_png.py --install-browser

Fonts come from the system and the --font-sans / --font-mono token values.
Exit codes are 0 for success, 1 for input/browser errors, and 2 for text overflow.
"""
from __future__ import annotations

import argparse
import html
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

INSTALL_HINT = f"uv run '{Path(__file__).resolve()}' --install-browser"
MEASURE_JS = """
() => {
  const out = [];
  for (const t of document.querySelectorAll('text[data-maxw]')) {
    const w = t.getComputedTextLength();
    const max = parseFloat(t.getAttribute('data-maxw'));
    if (w > max + 1) out.push({text: t.textContent, width: Math.round(w), max});
  }
  return out;
}
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="SVG -> PNG using document tokens, with text-fit check")
    ap.add_argument("svgs", nargs="*", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="output path (only with a single SVG)")
    ap.add_argument("--scale", type=float, default=2)
    ap.add_argument("--tokens", type=Path, help="JSON tokens or CSS/HTML :root declarations")
    ap.add_argument("--install-browser", action="store_true")
    a = ap.parse_args()
    if a.install_browser:
        return subprocess.call([sys.executable, "-m", "playwright", "install", "chromium"])
    if not a.svgs:
        ap.error("give at least one SVG")
    if a.output and len(a.svgs) > 1:
        ap.error("-o works with a single SVG only")
    for svg in a.svgs:
        if not svg.is_file():
            print(f"ERROR {svg}: not found", file=sys.stderr)
            return 1
    from playwright.sync_api import sync_playwright

    from render import read_tokens, SpecError
    try:
        tokens = read_tokens(a.tokens) if a.tokens else {}
    except (OSError, ValueError, SpecError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1
    declarations = ";".join(f"{k}:{v}" for k, v in tokens.items())
    bad = 0
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:
            reason = next((line for line in str(e).splitlines() if "FATAL:" in line), str(e).splitlines()[0])
            print(f"ERROR cannot launch Chromium ({e.__class__.__name__}): {reason}", file=sys.stderr)
            if "Executable doesn" in str(e):
                print(f"Run: {INSTALL_HINT}", file=sys.stderr)
            return 1
        page = browser.new_page(device_scale_factor=a.scale)
        for svg in a.svgs:
            text = svg.read_text(encoding="utf-8")
            page.set_content('<html style="' + html.escape(declarations, quote=True) + '"><body style="margin:0;background:transparent">' + text + "</body></html>")
            page.evaluate("() => document.fonts.ready")
            box = page.locator("svg").first.bounding_box()
            page.set_viewport_size({"width": int(box["width"]) + 1, "height": int(box["height"]) + 1})
            out = a.output or svg.with_suffix(".png")
            page.locator("svg").first.screenshot(path=str(out))
            print(out)
            for o in page.evaluate(MEASURE_JS):
                bad += 1
                print(f"OVERFLOW {svg.name}: {o['text']!r} is {o['width']}px, box allows {o['max']:.0f}px "
                      f"-- shorten it, add a line break, or raise col_width", file=sys.stderr)
        browser.close()
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
