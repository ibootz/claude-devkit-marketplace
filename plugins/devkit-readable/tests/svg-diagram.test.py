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
        findings = [f for f in findings if not isinstance(f, render.Note)]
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
        assert render.DEPRECATED in findings and isinstance(render.DEPRECATED, render.Note) and '"theme"' not in svg
        assert "var(--primary, #456789)" in svg
        seen.add(key)
        print(f"PASS  {key}")
    assert seen == set(render.LAYOUT_KEYS), seen
print("九种布局全部通过")


# ---- 图宽：旧描述不加新字段时宽度不变；max_width 收窄；图例折行；theme 只提示；扇入错开；共用主干分道
OLD_WIDTHS = {"canvas-freeform": 956, "entities-exam": 676, "grid-flow": 904, "lanes-approval": 1080,
              "layers-architecture": 1200, "matrix-priority": 809, "sequence-login": 1224,
              "tasks-release": 1186, "tree-org": 1216}
for stem, want in OLD_WIDTHS.items():
    info = {}
    render.render(json.loads((SKILL / f"examples/{stem}.json").read_text(encoding="utf-8")), info=info)
    assert info["width"] == want, (stem, info)
print("PASS  旧样例不加新字段时 viewBox 宽不变")

for stem in ("grid-narrow", "layers-narrow", "layers-architecture", "lanes-approval", "tree-org"):
    info = {}
    spec = json.loads((SKILL / f"examples/{stem}.json").read_text(encoding="utf-8"))
    svg, findings = render.render(spec, max_width=900, info=info)
    lints = [f for f in findings if not isinstance(f, render.Note)]
    assert info["width"] <= 900 and not lints, (stem, info, lints)
print("PASS  max_width 900 时三列、四层、泳道、树都能压进且无 LINT")

info = {}
_, findings = render.render(json.loads((SKILL / "examples/grid-flow.json").read_text(encoding="utf-8")), max_width=500, info=info)
assert info["width"] > 500 and any("over max_width 500" in f for f in findings), findings
print("PASS  压不进时报 LINT 并给拆图建议")

tiny = {"nodes": [{"id": "a", "title": "甲", "row": 0, "col": 0}]}
bare = {}
render.render(tiny, info=bare)
tiny["legend"] = [{"role": r, "label": f"图例说明{k}"} for k, r in enumerate(("start", "ai", "manual", "success", "warn"))]
info = {}
svg, _ = render.render(tiny, info=info)
assert info["width"] == bare["width"] and info["height"] > bare["height"] + 4 * 16 and svg.count(">图例说明") == 5, (bare, info)
print("PASS  图例比主体宽时折行，不撑宽整图")

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / "old.json"
    src.write_text(json.dumps({"theme": "excalidraw", "nodes": [{"id": "a", "title": "甲"}]}), encoding="utf-8")
    run = subprocess.run([sys.executable, str(SKILL / "scripts/render.py"), str(src), "-o", str(Path(tmp) / "old.svg")],
                         capture_output=True, text=True)
    assert run.returncode == 0 and run.stderr == "" and "NOTE theme" in run.stdout and "SIZE viewBox" in run.stdout, run
print("PASS  theme 字段只给 NOTE、退出码 0；stdout 报告 viewBox 宽与正文字号")

fanin = {"nodes": [{"id": "a", "title": "甲", "row": 0, "col": 0}, {"id": "b", "title": "乙", "row": 1, "col": 0},
                   {"id": "t", "title": "汇总", "row": 2, "col": 2}],
         "edges": [{"from": "a", "to": "t"}, {"from": "b", "to": "t"}]}
cross = {"nodes": [{"id": "a", "title": "甲", "row": 0, "col": 0}, {"id": "b", "title": "乙", "row": 0, "col": 1},
                   {"id": "c", "title": "丙", "row": 2, "col": 2}, {"id": "d", "title": "丁", "row": 2, "col": 0},
                   {"id": "m", "title": "中", "row": 1, "col": 1}],
         "edges": [{"from": "a", "to": "c"}, {"from": "b", "to": "d"}]}
for name, spec in (("扇入", fanin), ("共用主干", cross)):
    _, findings = render.render(spec)
    assert not findings, (name, findings)
print("PASS  扇入箭头错开入口、无关两边的共用主干分到平行通道")
