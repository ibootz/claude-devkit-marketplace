# tech-doc 与 tech-doc-lite 合并：每次动笔前问前置问题

Status: done（2026-12-13 用户确认设计摘要后实现，devkit-tool 8.0.0）

## 目标

把 `plugins/devkit-tool/skills/tech-doc-lite/` 并入 `plugins/devkit-tool/skills/tech-doc/`，删除 tech-doc-lite。
合并后的 tech-doc 每次被调用、动笔之前，先向用户问一组前置问题，按答案决定交付格式与写法。

基线：devkit-tool 7.2.0（commit a14df8d，2026-12-13 另一会话提交，改过两个技能）。实现前先 `git log` 确认基线之后无新改动。

## 已拍板（用户 2026-12-13，第 1 轮「全部按推荐，Q4 用正文问」）

| 编号 | 决定 |
|---|---|
| Q1 | 沿用名字 `tech-doc`；tech-doc-lite 的 references、scripts、assets 搬入 tech-doc，作为「幻灯片」分支；删除 tech-doc-lite；devkit-tool 升 major（`devkit-tool:tech-doc-lite` 调用名失效）。 |
| Q2 | 推翻 2026-12-04 的「不为格式发问」。`plugins/devkit-tool/context/doc-format.md` 第 5 行改写；单文件 HTML 降为格式题的推荐项；在改写处注明覆盖了 12-04 的决定。 |
| Q3 | 每次调用都把全部前置问题一次列出，用从用户原话推断的值预填，用户可回「按推荐」。无人值守（子代理、headless）按默认值写，并在回执里列出每题取值。上游技能可把答案传入，已传的题不再问。 |
| Q4 | 在回复正文里问：题目编号、选项用字母，用户回「1a 2b」式串。不用 `AskUserQuestion`（每题 ≤4 选项装不下用途题；有自动答首项的实测记录）。 |
| Q5 | 读者选 AI → 本技能停下，转 `writing-for-agents`，后续题不再问。 |
| Q6 | 用途题 9 个选项 + 「其他」：演示/汇报、方案评审待拍板、提需求、调研/分析报告、事故/项目复盘、进展同步/周报、操作指南/教程、参考手册、导读/README。 |
| Q7 | 在用户给的四题（人/AI、技术/非技术、格式、用途）之外新增四题：读者对项目熟悉度（零上下文/了解背景/本组同事）、读者看完做什么（拍板/照做/了解）、有人讲还是自己看（仅幻灯片时问）、阅读时间（3 分钟/15 分钟/细读）。交付渠道并入格式题选项说明；「完整版 + 简报都要」作为格式题的一个选项。 |

## 必须清理的 tech-doc-lite 引用（2026-12-13 grep 核实）

- `plugins/devkit-tool/skills/tech-doc/SKILL.md:18` 简报路由
- `plugins/devkit-tool/context/doc-format.md:6`
- `plugins/devkit-tool/unit-tests.json:4-5`
- `plugins/devkit-tool/tests/tech-doc-lite-wiki.test.py:21`、`tech-doc-lite-deck-wiki.test.py:20`（写死脚本路径）
- 仓根 `README.md:34`；`plugins/devkit-tool/README.md:281`、`:337`（目录树）
- `plugins/devkit-tool/README.md:108-149` 是历史变更记录，原样保留

上游技能按第 2 轮 Q12 改：
- `new-thing-understand/SKILL.md:60` 写死「交付格式不问」；
- `new-thing-leverage/SKILL.md:32` 没有「不问」，写的是「交付格式沿用 `run-log.md` 里 new-thing-understand 记下的那项；没记的按 md」——格式继承自上游；`:66` 只点名调 tech-doc。

## 已拍板（用户 2026-12-13，第 2 轮「全部按推荐」）

| 编号 | 决定 |
|---|---|
| Q8 | 题序：先问「人还是 AI」（答 AI 即停、转 writing-for-agents），再问用途；其余题照样全部列出，预填值按用途推出；「有人讲还是自己看」只在格式选了幻灯片时出现。 |
| Q9 | 预填映射：演示/汇报、进展同步 → HTML 幻灯片，稿型 sync；方案评审 → 单文件 HTML，要讲给领导时「完整版 + 简报」，简报稿型 decision；提需求、调研/分析报告、复盘、操作指南/教程 → 单文件 HTML；参考手册、导读/README → md。非技术读者：业务说法、不出代码标识符、术语首现即解释；技术读者可引代码与路径。熟悉度「本组同事」省全景图与基础术语解释，「零上下文」两者必有。阅读时间：3 分钟 → 幻灯片 ≤5 页 / 文档约一屏结论加附录；15 分钟 → ≤10 页 / 约五屏；细读不设限。 |
| Q10 | 别扭组合（如非技术 + 参考手册、有人讲 + md）不拦：预填处加一行提示与建议，用户坚持就照办。 |
| Q11 | `references/doc-types.md` 新增两节骨架。提需求：背景 → 给谁用 → 要什么 → 验收标准 → 不做什么 → 优先级 → 待确认。复盘：时间线 → 影响 → 根因 → 做得好的 → 改进项（每项写负责人和日期）。 |
| Q12 | 上游传参：调用参数里写一行 `前置已定：` 加各题取值（如 `前置已定：读者=人 技术=是 用途=导读 格式=HTML`），已传的题不再问。new-thing-understand 在开工访谈里一并问前置问题再传入，删去 `:60`「交付格式不问」；new-thing-leverage 继承 `run-log.md` 里记下的全部前置答案，`:32`「没记的按 md」改为「没记的就问」。 |
| Q13 | `context/doc-format.md` 改写为「写给人读的文档，先调 tech-doc，由它问前置问题」；删「不为格式发问」与「本条优先于各 skill 里问格式」；保留「写给 AI 读的文件不归本条管」；注明覆盖 2026-12-04 决定。 |
| Q14 | 文件布局：SKILL.md 只放前置问题、分支路由、两条流程共用的规则；完整文档步骤移到 `references/doc.md`；幻灯片步骤（原 tech-doc-lite 正文）移到 `references/deck.md`；scripts、assets 合并到同一目录。 |

## 实现时的硬约束

- 改 `plugins/**` 前按仓根 CLAUDE.md 读技能：writing-for-agents、skill-creator、plugin-dev:skill-development、plugin-dev:plugin-structure。
- description + when_to_use 合计 ≤400 字符；触发词要并入原 tech-doc-lite 的「简报 / 做成 PPT / 给领导汇报」。
- devkit-tool 升 major（8.0.0），跑 `node scripts/check-versions.js`；跑 `plugins/devkit-tool/unit-tests.json` 里的测试（路径改后）。
- 改完按用户 2026-12-12 明令直接 commit-push 并刷缓存。

## Comments

- 2026-12-13 实现完成：lite 正文移为 `tech-doc/references/deck.md`，tech-doc 原五步移为 `references/doc.md`，SKILL.md 只留八道前置问题、答案到写法的映射与路由；doc-types.md 加「需求说明」「复盘」；doc-format.md、new-thing-understand、new-thing-leverage 改为经「前置已定：」一行传前置答案；两份 README 与版本号（8.0.0）同步。实现时的一处细化：第 1 轮问人 / AI 与用途两题（Q8 的混合顺序），用户原话已说清的那题不问。检查：description 302 字符、check-versions 四方一致、两组回归用例通过、tech-doc 目录内 md 相对链接无死链。
- 实现后按 advisor 复核补改：第 1、2 题原话已说清时不跳过，与 3～8 题合成一轮预填待确认（守 Q3「每次都问」）；「前置已定：」可带 类型=，new-thing 各篇据此定类型；docx/pdf 点名时提示改选。

- 2026-12-13 用户追问「agent 途中写临时文档也要问八题太重」，拍板 1a 2a 3a（devkit-tool 8.1.0）：前置问题分两档——新写正式交付物必问；临时文档、改写已有文档、原话已说清、约一屏以内、前置已定、无人值守由 AI 自定，回复开头列一行取值；devkit-discipline 必调 tech-doc 不改。**覆盖**上文 Q3「每次调用都把全部前置问题一次列出」中「每次」的范围。
