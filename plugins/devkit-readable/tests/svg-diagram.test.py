"""九种布局都继承页面令牌、--inline 无裸色值、缺省令牌与现代极简一致，且每个硬编码颜色字段只报告一次。"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/svg-diagram"
MM_CSS = Path(__file__).resolve().parents[2] / "devkit-tool/skills/tech-doc/assets/styles/modern-minimalist.css"
sys.path.insert(0, str(SKILL / "scripts"))
import render

default_tokens = json.loads((SKILL / "tokens/default.json").read_text(encoding="utf-8"))
mm_css = MM_CSS.read_text(encoding="utf-8")
mm_tokens = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", mm_css))
assert len(default_tokens) == 20 and default_tokens == mm_tokens, (
    set(default_tokens.items()) ^ set(mm_tokens.items())
)
print("PASS  tokens/default.json 与 modern-minimalist.css 20 个令牌逐项一致")

with tempfile.TemporaryDirectory() as tmp:
    tmp_dir = Path(tmp)
    page = tmp_dir / "page.html"
    page.write_text("<style>:root{--primary:#456789;--radius:0px;--background:#123456}</style>", encoding="utf-8")
    tokens = render.read_tokens(page)
    assert render.drawing_config({**render.DEFAULT_TOKENS, **tokens})["card"]["radius"] == 0

    mm_page = tmp_dir / "modern-minimalist.html"
    mm_page.write_text(f"<style>{mm_css}</style>", encoding="utf-8")

    seen = set()
    for path in sorted((SKILL / "examples").glob("*.json")):
        spec = json.loads(path.read_text(encoding="utf-8"))
        key = next(k for k in render.LAYOUT_KEYS if k in spec)
        out_svg = tmp_dir / f"{path.stem}.svg"
        run = subprocess.run(
            [sys.executable, str(SKILL / "scripts/render.py"), str(path),
             "--inline", "--tokens", str(mm_page), "-o", str(out_svg)],
            capture_output=True, text=True,
        )
        assert run.returncode == 0 and run.stderr == "", (key, run.returncode, run.stderr)
        cli_svg = out_svg.read_text(encoding="utf-8")
        assert cli_svg.startswith("<svg "), key
        body = re.sub(r"<metadata\b.*?</metadata>|<mask\b.*?</mask>", "", cli_svg, flags=re.S)
        no_var = re.sub(r"var\([^)]+\)", "", body)
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|(?:rgb|hsl)a?\(", no_var), (key, no_var)
        assert all(v == "none" for v in re.findall(r'\b(?:fill|stroke)="([^"]+)"', body)), key
        assert all(v.strip() == "none" or "var(--" in v for v in re.findall(r'(?:fill|stroke):([^;"]+)', body)), key

        svg, findings = render.render(spec, tokens, inline=True)
        assert not findings and svg.startswith("<svg ") and "var(--background, #123456)" in svg, (key, findings)
        item = spec[key]
        if isinstance(item, list):
            item = item[0]
        if key == "canvas":
            item = item["elements"][0]
        item["fill"] = "red"
        spec["legend"] = [{"role": "primary", "label": "主角色", "stroke": "blue"}]
        spec["theme"] = "old"
        item["extra"] = {"outline": "rgb(1,2,3)", "ink": "#abc"}
        svg, findings = render.render(spec, tokens)
        assert sum("sets a color" in f for f in findings) == 4, (key, findings)
        assert render.DEPRECATED in findings and '"theme"' not in svg
        assert "var(--primary, #456789)" in svg
        seen.add(key)
        print(f"PASS  {key}")
    assert seen == set(render.LAYOUT_KEYS), seen
print("九种布局全部通过")
