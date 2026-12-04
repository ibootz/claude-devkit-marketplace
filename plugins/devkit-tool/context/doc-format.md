# 文档交付格式（devkit-tool 插件，会话级）

- 生成给人读的文档（方案、报告、说明、导读、教程、操作指南等）时，默认交付**单文件 HTML**：图片 base64 内嵌、样式内联、图的源稿藏在文件里，交付物只有一个 `.html`，离线双击即开，旁边不留 `figures/` 等附件目录。
- 只有三种情况交别的格式：用户本轮点名了格式（md、docx、pdf 等，照他说的办）；文件名或落点本身定了格式（`README.md`、`CHANGELOG.md`，或调用方写死的 `.md` 路径）；评审、改写已有文档（沿用原格式）。
- 本条优先于各 skill 里「动笔前问格式」「无人值守取 md」「没记格式按 md」的写法：不为格式发问，无人值守时同样取 HTML。
- 起稿、配图内嵌与打包走 `devkit-tool:tech-doc` 的 HTML 路径（它的 `references/html.md` 与 `scripts/html_pack.py`）；简报走 `devkit-tool:tech-doc-lite`，本来就是单文件 HTML。
- 写给 AI 读的文件（skill、CLAUDE.md、spec、任务台账、交接文档）不归本条管，照原格式写。
