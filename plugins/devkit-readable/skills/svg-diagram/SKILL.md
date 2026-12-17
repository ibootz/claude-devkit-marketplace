---
name: svg-diagram
description: "画架构图、流程图、时序图、泳道图、甘特图、ER 图和组织架构图的默认工具。写 JSON 描述，自动布局并渲染 SVG / PNG，含重叠与溢出检查，样式跟随文档令牌。用户说「画流程图」「出张图放文档里」或 show-me 需要成品图时使用。要 .excalidraw 文件或可拖拽白板时用 excalidraw-diagram。"
---

# SVG Diagram

Write a small JSON spec and let `scripts/render.py` compute layout and check overlaps. Colors, fonts and corner radius come from the containing document's design tokens.

`<skill-dir>` is the absolute directory containing this SKILL.md. Resolve script paths against that directory before running commands.

## Steps

1. **Pick the layout** from what the diagram has to show:

   | The reader needs to see | Layout | Spec key |
   |---|---|---|
   | Layers or groups of parts (product architecture, tech stack, module map) | layers | `zones` |
   | Steps, branches, states and the transitions between them | grid | `nodes` + `edges` |
   | Who calls whom, in what order | sequence | `participants` + `messages` |
   | A hierarchy (org chart, module breakdown) | tree | `tree` |
   | Who does which step of a process (cross-team flow, approval) | swimlane | `lanes` + `steps` + `edges` |
   | Tasks, milestones and dependencies over time (schedule, release plan) | gantt | `tasks` |
   | Tables, their fields and cardinalities (data model) | ER | `entities` + `relations` |
   | Items placed on two axes (priority, effort vs. value) | quadrant | `matrix` |

   Use `canvas` free coordinates when no row above fits; it still colors through the semantic roles.

   One diagram, one layout. A system that needs both its layers and a request path gets two diagrams.

2. **Write the spec** to `<name>.json` next to where the figure will live. Read [`references/dsl.md`](references/dsl.md) for every field; start from the closest file in `examples/`:
   - `examples/layers-architecture.json`: layered product architecture.
   - `examples/grid-flow.json`: flow with a decision, a group, a code block.
   - `examples/grid-narrow.json`, `examples/layers-narrow.json`: three-column flow and layers that fit a web page (`max_width` 900).
   - `examples/sequence-login.json`: sequence with a self-call and dashed returns.
   - `examples/tree-org.json`, `lanes-approval.json`, `tasks-release.json`, `entities-exam.json`, `matrix-priority.json`, `canvas-freeform.json`: one per remaining layout.

   Give every card a `title` of a few words; put the detail in `desc` (one short line). Use roles for meaning, not decoration: 2–4 roles per diagram plus `plain`, and a `legend` entry for each role used.

   Write every label for a reader new to the system: the main text says what happens in business terms, and the code name rides underneath. A label made only of an endpoint, method, table or field (`tag/adopt(tagCode+tagId)`, `adopt_status=1`) tells that reader nothing. In sequence diagrams put the business sentence in `label` and the endpoint / table / field in the message's `desc`; in flows keep edge labels to a short business word and move the explanation into the node's `desc`. Give a status value its meaning (`adopt=0（未采纳）`). Give each participant a `desc` saying what it is ("AI 打标服务"), since service names alone rarely say.

3. **Render**:

   ```bash
   python3 <skill-dir>/scripts/render.py <name>.json -o <name>.svg [--tokens page.html] [--inline]
   uv run <skill-dir>/scripts/to_png.py <name>.svg          # writes <name>.png beside it
   ```

   `to_png.py` uses Chromium and installed system fonts. Pass `--tokens page.html` when rasterizing with the page's values. It does not modify the SVG.

   `render.py` prints a `SIZE` line with the viewBox width, the body text size and the web-readable max width (body px × 57; 912 for 16px text). For a figure going into a tech-doc web page, set `"max_width"` in the spec to that max (or the page's figure limit): the renderer tightens spacing and wraps card text until the figure fits, and reports with a LINT what still does not. Fields and floors: `references/dsl.md` § Width budget.

   Exit 2 from either script means it drew the diagram but found problems, printed as `LINT ...` or `OVERFLOW ...` lines on stderr; `NOTE ...` lines on stdout are information and keep exit 0. Fix the spec and render again until both exit 0. The findings and their usual fixes are in `references/dsl.md` § Findings. First run of `to_png.py` on a machine: `uv run <skill-dir>/scripts/to_png.py --install-browser`. Windows: `python` or `py -3` instead of `python3`.

4. **Check the result** in the target HTML page or read the rendered PNG before handing it over. Lint cannot see a misleading grouping, a missing step, or an arrow that points the wrong way. Fix the spec, not the SVG: hand edits are lost on the next render.

Done when the relevant commands exit 0 and the figure shows every intended part and relation at its final size.

## Styling follows tokens

For an HTML page, read its `:root` variables and render with `--tokens page.html --inline`. Put the resulting `<svg>` fragment directly in the page so CSS variables inherit. Omitting `--tokens` also allows inline colors and fonts to inherit, but pass the page when its radius needs to be baked into geometry or its values should become standalone fallbacks.

For Markdown and PNG, omit `--tokens` to use `tokens/default.json`, or pass the document's token file. See [references/tokens.md](references/tokens.md) for all token purposes, role mapping, supported inputs and radius handling.

Check text contrast on its fill at 4.5:1 and meaningful strokes at 3:1. Color alone cannot identify a role, so pair it with labels, shapes or a line pattern. Keep one semantic role mapping across the document.

## Editing an existing diagram

The spec travels inside every SVG. When only the SVG is at hand, recover the spec, edit it, and re-render:

```bash
python3 <skill-dir>/scripts/render.py --extract old.svg > old.json
```

## Where files go

For HTML, embed the SVG and retain its metadata. For other formats, keep the spec, SVG and any PNG together in the document’s `figures/` directory or the location selected by `devkit-readable:show-me`. Markdown references the PNG (renders everywhere) or the SVG (sharper, browsers and most md previews). Subagents check that the PNG's modification time is later than the render they just ran before reading it.
