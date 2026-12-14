# Design tokens

SVG diagrams use the same shadcn-style CSS variable names as the document that contains them. The renderer reads `tokens/default.json` when no document is available. A document with a `:root` declaration is the source of truth when one is available.

| Token | Purpose |
|---|---|
| `--background` | Diagram canvas background |
| `--foreground` | Primary text and high-contrast marks |
| `--card` | Card and neutral surface base |
| `--card-foreground` | Text on cards |
| `--muted` | Quiet surfaces and code blocks |
| `--muted-foreground` | Secondary text and annotations |
| `--border` | Neutral outlines and separators |
| `--primary` | Main emphasis and primary role |
| `--primary-foreground` | Text on primary marks |
| `--accent` | Secondary emphasis |
| `--accent-foreground` | Text on accent marks |
| `--destructive` | Errors, danger, and rejected states |
| `--chart-1` | First categorical series |
| `--chart-2` | Second categorical series |
| `--chart-3` | Third categorical series |
| `--chart-4` | Fourth categorical series |
| `--chart-5` | Fifth categorical series |
| `--radius` | Card and zone corner radius |
| `--font-sans` | Proportional text. The fallback stack ends with `"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif` |
| `--font-mono` | Code and technical labels |

## Role mapping

| Role | Base token |
|---|---|
| `plain` | `--muted-foreground` / `--card` |
| `primary` | `--primary` |
| `ai` | `--chart-1` |
| `platform` | `--chart-2` |
| `success` | `--chart-3` |
| `start` | `--chart-4` |
| `warn` | `--destructive` |
| `manual` | `--chart-5` |
| `data` | `--muted-foreground` |
| `external` | `--muted-foreground` / `--card` |

中性卡片用 `--card` 填充。描边用 `--muted-foreground`。`external` 用长虚线。
其余角色的填充按 sRGB 混合 12% 基础色与 88% `--card`。
描边按 sRGB 混合 85% 基础色与 15% `--card-foreground`。
`warn` 用短虚线，描边中基础色占 55%。
卡片标题和说明都用 `--card-foreground`。
强调线用基础色。角色承载语义时加图例。

## Supplying tokens

Read the containing HTML page when a diagram is going into that page. Otherwise use `tokens/default.json`. Pass either file to the renderer with `--tokens <file>`. JSON accepts the same token-to-value shape as `default.json`. CSS and HTML inputs are scanned for declarations inside `:root`, and those values override the defaults.

Resolve `<skill-dir>` to the directory containing SKILL.md. For example, put `:root { --primary: #2563eb; --radius: .5rem; }` in a page stylesheet and run

```bash
python3 <skill-dir>/scripts/render.py flow.json --tokens page.html --inline -o flow.svg
```

The renderer reads literal `:root` blocks from CSS or inline `<style>` elements in source order, resolves simple `var(--name)` references and fills missing values from the defaults. It does not evaluate media queries, external stylesheets or scripts. For conditional values, pass a JSON snapshot of the desired computed tokens. Embed the fragment directly so live page variables override the SVG fallbacks. Standalone SVG and PNG use the fallbacks. Passing `--tokens` to `to_png.py` overrides color and font values without rebuilding geometry.

Colors and fonts follow page variables at runtime. `--radius` is read during rendering and baked into path geometry because SVG path calculations cannot use a CSS variable. Use nonnegative px or unitless values, or em/rem based on 16 px. Cards and zones cap the radius at a quarter of the shorter side. Re-render the spec after changing the radius.
