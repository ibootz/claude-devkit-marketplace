# devkit-style-plain-talk

说人话输出风格：一语中的、几句话讲明白、能表格不成段；不专业化、不掉书袋、不自造词（来源判据归 `devkit-discipline` 3.1）。

## 怎么切换风格

原生 output style 功能已废弃，官方 `explanatory-output-style` 插件的实现方式就是「SessionStart 注入一段风格指令」。本插件同理。切换 = `/plugin` 里启停：

| 想要的风格 | 操作 |
|---|---|
| 说人话（干练） | 开 `devkit-style-plain-talk`，关其他风格插件 |
| ADHD 友好 | 开 `devkit-style-adhd`，关本插件 |
| 教学讲解（带 ★ Insight） | 开 `explanatory-output-style@claude-plugins-official`，关本插件 |
| 默认 | 全关 |

同时开多个风格插件不会报错，但两段风格指令会互相打架，效果不可预期——一次只开一个。改动后新会话生效（hook 在会话启动时加载）。

`devkit-readable` 的洞察框是**附加件不是风格**（只加一条「何时给 ★ Insight 框」的规则，不规定句子长短和段落形态），可以和本插件同时开着。

## 与 devkit-discipline 的分工（3.9.0 拆分 + 3.10.0 重构）

风格与纪律分开管，判据是「换一个读者，这条还成立吗」：

| 条款 | 归属 | 原因 |
|---|---|---|
| 术语与指代、引用自带信息、列表编号（原 3.1/3.2/3.6） | 本插件 | 行文风格，应随所选风格切换 |
| 拍板材料的四要素：起源 / 现状与期望的差距 / 影响范围 / 带行号的现场证据（3.3） | devkit-discipline | **信息**要求，任何读者都需要，风格无权豁免 |
| 这四要素用什么**形状**呈现 | 本插件第 9 条（完整段落） | **形态**要求，换个读者最优解就变 |
| 求真（3.4）、简体中文（3.5） | devkit-discipline | 纪律与正确性，不能随风格切换丢失 |

第三行是 3.10.0 新增的分界。此前 3.3 直接写着「核心内容必须用完整段落、禁止短语罗列」，这在引入 `adhd-output-style` 时撞车了——上游 ADHD 规则要求「列表封顶 5 条」。重构后纪律只管四要素齐不齐，形状由风格插件各自定义：本插件用完整段落，ADHD 插件用「推荐项在前 + 选项排序 + 每项一行代价」，信息量相同、形状不同。

本插件第 9 条完整承接了这件事：拍板材料四要素一条不少，且**详尽优先于简短**——第 1 条到第 3 条的简短要求在这里让位。

## 2026-08-05 压缩改写

风格正文（当时是 `hooks/session-start.sh` 的 `STYLE` 字符串，1.6.1 起是 `style/plain-talk.md`）从 1003 字符压到 **717 字符**，压缩
手法是合并「不过于专业化」与「不掉书袋」为一条、收紧各条例句，未删除任何一条规则的
信息——四要素、8 类命名权威来源等清单原样保留。条款从 10 条降为 9 条，本文件里所有
「第 N 条」引用已同步更新。8 类命名权威来源的枚举措辞与 `wenyan-output-style` /
`adhd-output-style` 两份对齐一致（「类名/方法名/字段名/枚举值/常量/路由」「需求与设计
产物（PRD/spec/原型/view spec）」），三份此前各写各的，现在统一。measured 方式：
`echo '{"hook_event_name":"SessionStart"}' | node hooks/session-start.js`，取输出 JSON
的 `hookSpecificOutput.additionalContext` 字段用 Python `len()` 计数（字符不是字节）。

子代理不受本插件影响（SessionStart 注入不进子代理），它们仍从 working-discipline 的 SubagentStart 注入拿到完整表达约束——子代理是产出 md 文档的主力，文档质量条款对它们保持全量。

## 1.5.0：第 5 条「不自造词」补注释通道

八类权威来源默认标识符本身就是可读的名字，真实代码里大量标识符不是（`tech_level`、拼音缩写、纯编号列）。1.5.0 在第 5 条里补了四条注释通道——entity 类字段注释、数据库表/列注释、i18n 文案与其 key 注释、代码行内注释与 javadoc，并写死它们是八类的**取值通道**而非第九类来源：注释只把八类里读不出的名字翻译出来，不是独立的命名权威。

同批改的还有 `working-discipline` 3.27.0 的 3.1 与 `wenyan-output-style` 1.5.0 的「禁生造名词」——当时同一条规则有三份表达。

## 1.6.0：第 5 条改成指向 working-discipline 3.1

`working-discipline` 3.37.0 把名词来源规则收拢到 3.1（完整版在其 `references/expression.md` 的 `SEC:naming`），`wenyan-output-style` 1.10.0 已删掉自己那份。本插件第 5 条随之从完整的八类来源与注释通道改成一句指针，注入长度 867→560 字符。名词来源规则此后只在 `working-discipline` 一处维护；停用 `working-discipline` 时本风格不再携带完整清单。

## 1.6.1：钩子由 bash + 内联 Python 改为 JS

`hooks/session-start.sh` 换成 `hooks/session-start.js`（`node` 调起），风格正文从脚本里的字符串挪到 `style/plain-talk.md`。旧版要先在 bash 里找 `python3`，Windows 上会被 Microsoft Store 的零字节桩骗过，报错又被吞掉，风格静默不生效。迁移前后注入文本逐字一致（`cmp` 比对）。

## 维护约定

- 风格文本在 `style/plain-talk.md`，`hooks/session-start.js` 只负责读出并注入；改完新会话生效。
- 注入走 `additionalContext`，纯注入零拦截，不受 hook 克制原则的判据要求约束（见仓库 `.claude/rules/project/hook-restraint.md` 的适用边界节）。
- 版本登记三处：本目录 `plugin.json` + 仓库两份 marketplace 清单，改版本跑 `node scripts/check-versions.js`。
