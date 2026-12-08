# Claude DevKit Marketplace

Claude Code / Codex 插件市场，提供精选的开发工具集与生产力插件。

## 概述

本市场包含 **19 个插件**（以两份市场清单为准），覆盖核心开发、规范驱动工作流、技能生态、多模型协作、AI 工作纪律、浏览器自动化、协作方法论、输出风格、插件评测等场景。下面的编号清单只有 16 节——`devkit-clickable-paths` 至今只登记在市场清单与目录树里，没有单独的介绍段落，属于既有遗漏；`devkit-plugin-eval`（插件离线对照评测）尚在开发，介绍段落随它的使用说明一并补上。

原 `devkit-git`、`devkit-dev`、`devkit-issue` 已从市场移除，不再作为独立插件提供。

## 可用插件

### 1. devkit-tool

工具技能集（原 `devkit-core`），覆盖会话起法与交接、提交推送、submodule 同步、多模型协作与 Claude Code 自身运维辅助工具。

**Skills**:
- `codegraph-index` - codegraph 代码知识图谱建图决策与使用
- `orphan-process-cleaner` - 查找并清理 Claude Code 拉起的后台进程（逃逸 / 长驻两类，macOS 与 Linux）
- `marketplace-cache-sync` - 插件市场拉取 + 全部已安装插件缓存刷新（含未启用）
- `cascade-pull` - 带 submodule 的仓库同步拉取（只处理直接声明的一层，不递归）
- `cascade-push` - 嵌套 submodule 由内向外逐层提交推送（递归全嵌套树）
- `tech-doc` - 写给人读的技术文档：判类型、套骨架、生手读得懂的写法、图文分工配图、交付自检；6.30.0 新增
- `tech-doc-lite` - 简报：单文件 HTML 幻灯片，一页一个结论，逐页字数预算与溢出检查；6.46.0 新增
- `diagram-types` - 图型选型：从软件与业务、各行业数百种图型里挑最贴切的一种，说清各图型擅长表达什么；6.43.0 新增
- `discover-unknowns` - 开工前或做到一半时挖未知的头脑风暴：用户手动调用（`/devkit-tool:discover-unknowns`），6.37.0 起 AI 撞上一组会改变做法、只有用户能答的未知时也会自行调用；盲点扫描、多方向原型发散、一次一问收敛、参考复刻语义；6.29.0 由已删除的 devkit-discover-unknowns 并入
- `new-thing-understand` - 看懂一个新事物：多角度专业文章（导读、本质、机制、坐标、融会贯通）+ 检验检查点，分速览 / 标准 / 深入三档；6.38.0 新增
- `new-thing-leverage` - 萃取访谈后出纳入、融入方案，把新事物接进自己的系统；6.38.0 新增

### 2. devkit-spec

规范驱动开发工具集，支持完整的 Spec 工作流。

**Skills**:
- `spec-analyze` - 需求分析并生成 spec
- `spec-bugfix` - 缺陷修复流程
- `spec-tasks` - 将 spec 拆解为任务清单
- `spec-impl` - 按任务清单实施
- `spec-review` - 审查 spec 与实现一致性

### 3. devkit-omp (Oh My Pi)

CLI 工具集成，在 Claude Code/Codex 中调用 omp 实现编码、审查、搜索等任务。

**Skills**:
- `using-omp` - OMP 基础使用
- `omp-search` - 代码搜索
- `omp-review` - 代码审查
- `omp-subagent` - 子代理任务

### 4. devkit-discipline

AI 工作纪律注入 + 拦截：`UserPromptSubmit` 每轮注入主会话、`SubagentStart` 注入子代理、`PreToolUse` 硬拦截缺鉴权或实例超限的 `agent-browser` 启动、派发 `Agent` 的结构字段不合规、串行只读检索过线；`Stop` 挂 prompt 型回合末出处审查（4.7.0 起，sonnet 判定，结论说死却没出处、或标了未核实却当场能查（4.8.0 起），就打回补一次并要求完整重写）。附一个按需 skill `zh-disambiguate`（中文消歧审计，3.35.0 起），零命令，适合作为全局基线长期开启。（3.26.0 起「污染 cwd 的独立 `cd`」拆给下面第 14 个插件 `devkit-cd-blocker`。）

- 上下文纪律：精确读取、子代理优先、bash 输出限流、macOS 中文路径防漏检（NFC/NFD）
- 子代理协作：在飞≤16 动态上限、嵌套≤2 软约束、team 模式下 teammate 不能派下级、共享骨架文件
- 表达约束：不自造术语（8 类权威来源清单）、关键对象点名、引用自带信息、四要素待确认、行号引用、求真、简体中文
- 思维模式：写 md 前判受众 / 搬迁重命名验实体到位 / 阻塞面先判必经入口，按需触发（3.22.0 删掉了原先六条无事故支撑的通用思维法）
- Agent 工具派发：subagent_type × model 三档路由表（sonnet/opus/fable，**无 haiku 档**）、显式 model 指定、`Explore`/`Plan` 按 `agent_type` 跳过派发规范
- 外部写操作授权：dws 钉钉 CLI 默认只读，写操作须逐批出示清单获用户当次许可

### 5. devkit-portable-shell（跨平台 shell lint）

强制 AI 生成的 shell 脚本同时兼容 Linux 与 macOS。一个 `PostToolUse` hook（matcher `Write|Edit|MultiEdit`），零 skill、零命令。

- 触发时机：当 Write/Edit/MultiEdit 写出 shell 脚本（`.sh/.bash/.zsh/.ksh` 或含 shell shebang）时自动扫描
- 检测：GNU(Linux) 与 BSD(macOS) 之间 13 类不可移植写法——`sed -i` / `readlink -f` / `date -d` / `find -printf` / `grep -P` / `stat -c` / `declare -A` / `mapfile` / `${var^^}` / `mktemp` 无模板 / `realpath` / `echo -e` / `xargs -r`
- 机理：命中即通过 stderr + `exit 2` 把「违规点 + 可移植改法」回灌给 Claude 促其修正（文件已写入，不回滚）
- 关闭：`PORTABLE_SHELL_LINT=off`
- Codex 侧：hook 能被识别（见下方「Codex CLI」），但 Codex 写文件的工具名与 `Write|Edit|MultiEdit` 不同，lint 是否命中未实测

### 6. devkit-agent-browser（浏览器自动化最佳实践）

基于 [Vercel agent-browser](https://github.com/vercel-labs/agent-browser)（headless 浏览器自动化 CLI，Rust + CDP 直连 Chrome-for-Testing）的使用指令。**默认 headless 运行**，用四道机制替代"看到浏览器窗口"的监督。零 Skill，2 个 hook：SessionStart 注入使用规则（鉴权盘点、实例上限、安全参数），SessionEnd 清理残留实例；硬护栏由 `devkit-discipline` 的 `bash-guard` 承担（避免两插件抢同一道 Bash 闸）。

- **鉴权前置**：首次 open 目标站点前先盘点本机已有的 profile、`auth list`、凭据 CLI 与项目免登入口，全空才向用户索取账密/token/cookie 并注入（`--headers` / `--profile` / `--state` / `auth save`）；headless 下人类无法中途登录授权
- **实例上限 4**：全局最多 4 个并发实例（agent-browser 无内置并发上限，guard 查 `session list` 强制）
- **登录态复用**：持久化 `--profile`，跨会话不重登；推荐独立 AI Testing profile 防抢 SingletonLock
- **snapshot + 标注截图**：headless 下靠 `snapshot -i`（拿 `@eN` refs）+ `screenshot --annotate` 回看每步，不靠肉眼盯窗口
- **安全边界**：headless 必带 `--allowed-domains`（限域 + 禁 WebRTC）、`--content-boundaries`（防 prompt 注入）、`--max-output`（防上下文洪泛）

### 7. devkit-task-keeper（常驻 keeper 托管任务队列）

主会话只做「分类分派 + 需要人拍板时集中问一次」，debug 队列与杂务队列由常驻 keeper 子代理在独立上下文跑全流程。4 个 Skill（`tk-debug` / `tk-chore` / `tk-decisions` / `tk-worktree`）+ 2 个 Agent（debug-keeper / chore-keeper）+ 6 个 hook。

- **产物统一 `.keeper/`**：整树 gitignore，keeper 冷启动自动写入项目 `.gitignore` 并回读验证，工作区永远干净
- **自动归档**：done ≥10 条或最早 done 超 14 天即归档到 `archive/auto-<日期>/`，编号不回收
- **决策打包 HITL**：subagent 拿不到 AskUserQuestion，keeper 写 `.keeper/decisions/` 信箱、主会话攒批一次问完
- **外部工单适配器**：三层发现（项目配置 → skill 探测 → 如实报未回写），公司系统能力接线不进插件本体
- 源自 radnove-core（云学堂内部插件）debug-triage 体系的通用化搬迁，与 radnove-core ≤4.5.1 不可同装，详见插件 README

### 8. devkit-style-plain-talk（说人话输出风格）

可切换的输出风格插件：一个 SessionStart 注入 hook，要求 AI 一语中的、几句话讲明白、能表格就表格、不专业化/不掉书袋/不自造词（新词一律取自权威来源）。零 skill、零命令。

- 与 devkit-discipline（≥3.10.0）分工：纪律条款（拍板四要素 / 求真 / 简体中文）留在 devkit-discipline，行文风格归本插件
- 第 10 条承接拍板材料：四要素（起源 / 差距 / 影响范围 / 带行号的现场证据）在本风格下用完整段落承载，详尽优先于简短
- 切换方式：`/plugin` 里启停本插件即可换风格（原生 output style 机制已废弃，官方 explanatory 风格同为插件实现）

### 9. devkit-style-adhd（ADHD 友好输出风格）

复刻自 [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd)（MIT）的可切换风格插件：首行给可执行动作、多步骤编号、每轮重述进度、给具体时间估算、错误用陈述句。规则原文逐字保留在 `style/upstream-rules.md`。

- 与上游差异一：拉平成纯 SessionStart 注入，不保留「skill 手动触发 + `~/.claude/.i-have-adhd-always` 标记文件」双通道，开关只有 `/plugin` 一处
- 与上游差异二：追加 `style/project-overrides.md`，解决上游 Rule 9（列表封顶 5 条）与 devkit-discipline 拍板四要素的冲突——四要素约束的是信息不是形状，本风格用「推荐项在前 + 选项排序 + 每项一行代价」承载
- 注入约 8500 字符，低于 hook 输出上限（10000）

### 10. devkit-style-wenyan（文言极简输出风格）

取自 caveman 插件 `wenyan-ultra` 档位的可切换风格插件：以文言语法压缩对话回复，**字形一律简体**；代码、命令、报错、行号原样不动；安全告警与不可逆操作确认逐段退回白话。

- 与上游差异一：繁体改简体——上游例句 `新參照則重繪` 全繁，与 devkit-discipline 3.5「禁止繁体中文」正面冲突，本插件保留文言语法与虚词、字形逐句改简
- 与上游差异二：上游 `wenyan-ultra` 只有 1 行档位定义 + 2 个例句，这里补齐成 8 条压缩法 + 4 条禁忌（含**禁伪古**，防「回调」写成「反召之术」）+ 产出物边界（commit message、md 文档、子代理 prompt 一律白话）
- 唯一结构差异：**两层注入**——SessionStart 注规则全文（2912 字符），UserPromptSubmit 每轮注 102 字符短锚。文言与模型默认语体正面对抗，只放 SessionStart 会在长对话里漂回白话

### 11. devkit-insight（教学洞察附加件）

**不是风格，是附加件**：只加一条「何时给 ★ Insight 框」的规则，不规定句子长短和段落形态，因此可与 plain-talk / adhd 等任意风格插件**同时开启**。

- 与官方 explanatory-output-style 的区别：后者是一整套风格（含「可超出通常长度限制」的授权），跟简短类风格互斥；本插件把「给洞察」单独摘出来
- 触发条件比官方更严：要求本轮真做了非平凡技术判断，且门道是**本代码库特有**的。官方原文写的是 `always provide`，在问答轮次会塞出无意义的洞察框

### 12. devkit-session-auto-title（会话标题跟随话题）

补 Claude Code 内建自动命名的缺口：内建的 `ai-title` **只在第一条真人 prompt 时生成一次**，之后有两道短路挡着（已有标题就跳过 + resume 进程的闸门初值为 true），话题漂移后永不更新，且没有任何 settings key 能打开重算。本插件用 `UserPromptSubmit` hook 接管，第 2 轮起后台生成、之后每 10 轮重算。

- **异步不卡顿**：hook 只做回填/计数/决定三件不联网的事，生成在 detached 子进程里调 Haiku 4.5，标题慢一轮显示
- **防递归两道**：子进程带 `CLAUDE_AUTO_TITLE_CHILD` 环境变量 + 带时间戳的锁文件（孤儿锁按 mtime 自动失效）
- **显示位置与 `/rename` 完全一致**：输入框顶部边框徽章、终端标签页标题、`/status` 面板、`/resume` 列表
- 三个约束：会永久接管标题（内建从此不工作）、必须挂 `UserPromptSubmit`（挂 `SessionStart` 只改内存不落盘）、agent-team 模式下不生效
- 成本约 1e-4 美元/次，50 轮会话约 5-6 次

### 13. devkit-worktree-flow（主分支保护）

`main` / `master` 默认不直接落笔：`Write` / `Edit` / `MultiEdit` / `NotebookEdit` 与 `git commit`
无 Human 本轮授权时由 `PreToolUse` 拒绝。默认走「`EnterWorktree` 开临时分支 → 在里面改并提交 →
`git merge --no-ff` 合回 → `worktree remove` + `branch -d` 清理」，临时分支不 push remote。

- **可申请本轮直写**：首次撞闸后，主会话用固定 `AskUserQuestion` 卡片展示实际仓、分支、目标与
  影响；Human 选择“批准本轮”后，本轮所有 `main` / `master` 写入放行，下一条用户消息或回合结束
  自动恢复。子代理不能提问，须回主会话申请
- **不用 `permissionDecision: "ask"`**：本机 `bypassPermissions` 下该档实测不弹框而直接放行；
  改由 `PostToolUse(AskUserQuestion)` 精确读取结构化 `tool_response.answers`，自由文本、备注、AFK、
  未知结构皆 fail-closed
- **`WORKTREE_GUARD=off` 仍保留**：它是独立全局关闭开关，不是 Human 本轮授权，AI 不得自行启用
- **Bash 侧只认 `git commit`**：`sed -i`、重定向、heredoc 等仍属已知漏报，靠注入纪律约束
- **既有豁免不变**：非 git 目录、detached HEAD、配置的目录、合流进行中
- 两组回归覆盖守卫与授权状态：`main-branch-guard.test.js`、`round-approval.test.js`

### 14. devkit-cd-blocker（独立 cd 拦截）

顶层片段以裸 `cd` 开头、目标不是 no-op 时 `PreToolUse` **硬拦**，finding 里回灌可照抄的两个
改法（`(cd /abs/path && cmd)` 子 shell、`git -C <path> <cmd>`）。Bash 工具的 cwd 在多次调用
之间持久保留，中途一次 `cd /tmp` 会让后续所有相对路径操作失准。

- **为什么独立成插件**：1.0.0 从 `working-discipline` 3.25.0 拆出。这条约束会与写侧约束顶死
  ——从 worktree 会话改主仓常驻产物时，写侧要求先 `cd` 到主仓，而它给的两种改法在定义上都
  不改变会话 cwd。合并在一个 hook 里时想关掉 cd 就得连 `agent-browser` 四护栏一起关；拆出来
  之后按项目停用即可。代价是 `Bash` 变成两道闸，两类违规不再一次报清
- **放行**：子 shell、命令替换、字符串内的 `cd`、heredoc 正文、`&` 后台化片段、no-op cd
  （含符号链接等价与 APFS 大小写等价）
- **判据是文本形态匹配，不是"cwd 是否被污染"这个语义**：只拦得住裸 `cd` 开头一族，`pushd` /
  `source` / `eval 'cd'` 等 19 类真污染写法实测放行，按用户拍板不补，清单在插件 README
- 逃生阀 `CD_GUARD=off`（单次）；35 条回归用例两侧都覆盖：
  `node plugins/devkit-cd-blocker/tests/cd-guard.test.js`

### 15. devkit-readable-citations（自足引用）

把「见 X 文档 §5.2」这类引用改造成读者不点也读得懂的形态：编号后带**标题原文**（编号会漂、
标题可搜）、括注 **20 字提要**（当场判断值不值得点）、**写明引用关系**（前置条件 / 反例 /
详细版 / 相反做法）、被引结论只有一句时**直接内联**。纯注入，不拦截任何调用。

- **链接按落点分两轨**：对话正文用 `file:///绝对路径#行号`（iTerm2 cmd+click 直达编辑器）；
  落盘 md 用相对路径 + 标题锚点（文档 commit 后在别人机器与 GitLab 网页上仍可跳，绝对路径
  在那里是死链且不报错）
- **双挂 `UserPromptSubmit` + `SubagentStart`**：落盘文档大量由子代理写，而
  `UserPromptSubmit` 只触达主会话，只挂它会漏掉产出文档的主力且毫无报错
- **与 `devkit-clickable-paths` 互补不重叠**：那个管「提到文件时的路径」且明文排除落盘 md，
  这个管「引用 md 文档的章节」
- 逃生阀 `READABLE_CITATIONS=off`；7 条回归用例：
  `node plugins/devkit-readable-citations/hooks/tests/readable-citations.test.js`

### 16. devkit-complexity-first（复杂度优先）

动手新增之前先证明必要性的按需决策 skill：按「必要性 → 仓库已有代码/抽象/配置 → 标准库 → 平台原生 → 已有依赖 → 最小新增实现」的顺序穷尽复用路径，命中即停；全不成立才写最小新增，且安全、权限、错误处理、数据完整性、无障碍五类边界逐次保留。需求存在规格空白时要求澄清，不替用户定义业务行为。每次建议输出五项决策记录（方案比较、选择、放弃理由、不可删边界、验证）。1 个 Skill，零 hook、零命令——纯按需，不开就完全不在场。

### 17. devkit-excalidraw-diagram（Excalidraw 图解）

移植自 [coleam00/excalidraw-diagram-skill](https://github.com/coleam00/excalidraw-diagram-skill)：把概念、架构、流程画成可编辑的 `.excalidraw` 文件——按概念选扇出、汇聚、时间线等视觉模式，技术图嵌真实代码与数据片段——再用 Playwright 渲染成 PNG 回看、迭代修版。直接触发只在点名要 Excalidraw 或可编辑白板图时，泛泛的「画个图」先走 `devkit-tool:show-me`；show-me 6.32.0～6.42.x 画交互、流程、状态图时默认转调本插件；6.43.0 起默认改调 `devkit-svg-diagram`，只在点名 Excalidraw 或未装 svg-diagram 时才转调本插件。1.2.0 起可从 libraries.excalidraw.com 公共素材库搜索、下载图标并插进图里，素材存本机，不随插件分发；1.3.0 起附一份带出处的作图准则（准确、排版、配色、字体、箭头），色板换成 Excalidraw 取色器自带的颜色。1.4.0 起风格从手绘、干净两种扩到四种（加圆体、等宽），并附 69 张各类技术图的参考图库，画指定类型的图时先查对应样例；1.5.0 起默认风格由手绘改为圆体；1.6.0 起改已有的图时在原文件上定点修改、重渲染到原路径；1.7.0 起加「柔和色块」风格；1.8.0 起默认风格改为「Mac 扁平」（等宽字体 + 柔和色块 + 卡片柔和投影，「柔和色块」并入它），除新野兽派外各风格统一用 Mac 色板，加「新野兽派」风格，参考图库改为可直接编辑的 SVG。依赖 `uv`，首次需下载一次 Chromium。1 个 Skill，零 hook。上游未附 LICENSE，版权归原作者，不在本仓 MIT 范围内；相对上游的改动与安装步骤见插件 README。

### 18. devkit-svg-diagram（SVG 图解，默认出图）

AI 写一份简短的 JSON 描述（分层区块、卡片、连线、图例），脚本按固定主题排版并渲染成 SVG，再转出 PNG；排版、配色、圆角、阴影都由主题决定，同一套文档里的图风格一致，也比手写 SVG 省 token。支持九种布局：分层架构图、流程 / 状态图（网格布局，带菱形判断）、时序图、组织架构树、泳道、甘特、ER、四象限，以及没有预制布局时兜底的自由坐标模式（配色仍走主题）；渲染时检查连线穿过卡片、标签重叠、缺图例，转 PNG 时用浏览器实测文字是否溢出卡片。七套主题：Mac 扁平（默认，柔和色块 + 等宽字体 + 卡片底边淡投影）、新野兽派、瑞士 / 包豪斯、伪等轴测、手绘速写笔记（手绘线条与箭头、Excalidraw 同款手写字体）、黑白清线、深色扁平；用户点名其他风格时查风格目录映射到最接近的主题；圆角、阴影、箭头、连线标签的画法照搬 Excalidraw 导出的 SVG。SVG 里嵌着原始 JSON，可提取出来改完重渲。devkit-tool 6.43.0 起 `show-me`、`tech-doc` 等默认调本插件出图，点名 Excalidraw 时才走 devkit-excalidraw-diagram。渲染只需 Python 标准库；转 PNG 依赖 `uv`，首次需下载一次 Chromium；字体（OFL，约 2 MB）随插件内置，转 PNG 时按用到的字嵌进 SVG。1 个 Skill，零 hook。

### 19. devkit-doc-org（文档组织规范）

给开发与设计项目里越堆越多的文档定一套统一的放法与起名法：一事一目录、九种文档角色、`NN-` / `YYYYMMDD-` 命名、索引登记、单文件 2 万 / 3.5 万字符上限、过时与收尾处置，git 仓、本地目录、在线文档平台通用。会话开头注入一份短规则，管新建文档放哪、怎么起名；skill `doc-org` 管已有目录迁移（先出迁移表、确认后执行）、一事目录收尾、合规检查，附只读检查脚本 `doc_check.py`。1 个 Skill，1 个 SessionStart hook。详见插件 README。

## 安装

### Claude Code

#### 添加此市场

```bash
/plugin marketplace add ibootz/claude-devkit-marketplace
```

#### 安装插件

添加市场后，可以安装市场中的任意插件：

```bash
# 工具技能集
/plugin install devkit-tool@claude-devkit-marketplace

# 规范驱动开发
/plugin install devkit-spec@claude-devkit-marketplace

# OMP 工具集成
/plugin install devkit-omp@claude-devkit-marketplace

# AI 工作纪律（推荐全局开启）
/plugin install devkit-discipline@claude-devkit-marketplace

# 跨平台 shell lint（生成脚本兼容 Linux 与 macOS）
/plugin install devkit-portable-shell@claude-devkit-marketplace

# 常驻 keeper 托管 debug/杂务队列
/plugin install devkit-task-keeper@claude-devkit-marketplace

# 说人话输出风格（可切换）
/plugin install devkit-style-plain-talk@claude-devkit-marketplace

# ADHD 友好输出风格（可切换，三个风格插件只开一个）
/plugin install devkit-style-adhd@claude-devkit-marketplace

# 文言极简输出风格（可切换，三个风格插件只开一个）
/plugin install devkit-style-wenyan@claude-devkit-marketplace

# 教学洞察附加件（可与任意风格叠加）
/plugin install devkit-insight@claude-devkit-marketplace

# 会话标题自动跟随话题
/plugin install devkit-session-auto-title@claude-devkit-marketplace

# 主分支保护（默认走 worktree，Human 可批准本轮直写）
/plugin install devkit-worktree-flow@claude-devkit-marketplace

# 复杂度优先（按需决策：先复用再新增）
/plugin install devkit-complexity-first@claude-devkit-marketplace

# Excalidraw 图解（生成可编辑 .excalidraw 图并渲染自检）
/plugin install devkit-excalidraw-diagram@claude-devkit-marketplace

# SVG 图解（默认出图：JSON 描述按固定主题渲染 SVG + PNG）
/plugin install devkit-svg-diagram@claude-devkit-marketplace

# 文档组织规范（新建文档放哪、怎么起名；迁移、收尾与检查）
/plugin install devkit-doc-org@claude-devkit-marketplace
```

### Codex CLI

#### 添加此市场

```bash
codex plugin marketplace add ibootz/claude-devkit-marketplace
```

#### 安装插件

```bash
codex plugin add <插件名>@claude-devkit-marketplace
# 例：codex plugin add devkit-tool@claude-devkit-marketplace
```

也可以在 Codex CLI 里输入 `/plugins` 打开插件目录，切到 claude-devkit-marketplace 标签后选装。

#### 首次使用：在 `/hooks` 里审核信任

带 hook 的插件装好后，hook 默认处于未信任状态、不会执行。启动 Codex 后输入 `/hooks`，逐条审核并信任；
插件升级后 hook 定义有变动的，要再审核一次。

#### Codex 下与 Claude Code 的差异

- **hook 从哪里读**：每个插件的 `hooks/hooks.json`。插件清单（`.claude-plugin/plugin.json`、`.codex-plugin/plugin.json`）里不写 hooks。
- **不加载插件的 `agents/`**：Codex 不支持插件子代理，`SubagentStart` 的 matcher 按 Codex 自己的 agent 类型匹配，插件 agent 名不会命中。
- **没有确认弹框**：Codex 的 `PreToolUse` 只认 `deny` / `allow`。`devkit-task-keeper` 里原本弹框确认的那道闸（对 DBG worktree 强制删除）在 Codex 下改为直接拦截，用户在当轮同意后，AI 在命令最前面加 `DEVKIT_CONFIRMED=1 ` 重跑即放行。
- 各 hook 的 matcher（如 `Write|Edit`、`AskUserQuestion`）在 Codex 下能否命中，取决于 Codex 的工具名，大部分未实测。

#### 旧安装脚本 `install-codex.js`（不再推荐）

`node scripts/install-codex.js` 是 `codex plugin add` 能加载插件 hook 之前的变通办法：把 skills、hooks、agents 复制到 `.codex/`、`.agents/skills/`（`--scope=user` 时是用户主目录下的同名目录）。
**不要和 `codex plugin add` 同时用**——两边都会注册同一批 hook，每条执行两次。已经用脚本装过的，先卸载再改用 `codex plugin add`：

```bash
node scripts/uninstall-codex.js --all          # 卸载脚本装的全部内容
node scripts/uninstall-codex.js --all --dry-run  # 先预览要删什么
```

### 版本一致性检查

同一个插件的版本号登记在**四处**，改了插件却漏改其中某处是本仓库反复发生的遗漏：`plugins/<dir>/.claude-plugin/plugin.json`（真相源）、`plugins/<dir>/.codex-plugin/plugin.json`（Codex 侧插件声明，只有发布到 Codex 的插件有）、`.claude-plugin/marketplace.json`（Claude Code 市场清单）、`.agents/plugins/marketplace.json`（Codex 市场清单）。真实案例：`working-discipline` 连续两次 bump（1.8.0 / 1.9.0）都只改了 `plugin.json`，两份市场清单一直卡在 1.7.1；`omp` 升到 2.3.0 后 Codex 清单仍是 2.2.0。后果是用户按市场清单看到的版本号与描述都是过期的。

**第 2 路（`.codex-plugin/plugin.json`）是 2026-08-04 才补进检查范围的**，补之前脚本对它没有任何分支。审计结果：22 个插件里 8 个在这一路上漂移，且每个插件的 `.codex-plugin/plugin.json` 都**只有创建那一次提交**——`devkit-tool` 的 `.claude-plugin` 侧已迭代五次以上到 6.5.0，`.codex-plugin` 侧原地停在 6.0.0。这条通道上从来没有会响的警报，所以漂移是必然而非疏忽。**防护的覆盖面小于问题面时，它给出的「全部通过」是假的。**

```bash
# 检查（有问题 exit 1）
node scripts/check-versions.js

# 把四处 version 对齐 plugin.json（真相源）
node scripts/check-versions.js --fix

# 只输出问题行，通过时不打表（pre-commit hook 用的就是这个）
node scripts/check-versions.js --quiet
```

**已挂 pre-commit 强制执行**（`.githooks/pre-commit`）：提交涉及 `plugins/` 或任一份市场清单时自动跑一次校验，不一致就拦下并给出修复命令。靠 `core.hooksPath` 生效，而 `git config` 不随仓库同步，**clone 之后要各自设一次**：

```bash
git config core.hooksPath .githooks
```

确有正当理由要带着不一致提交（例如拆成两次提交）：`git commit --no-verify`。改 README、改 `.claude/rules/`、改 `scripts/` 自身不触发这道校验（判据是暂存文件的路径前缀）。

**为什么必须挂成 hook**：这个脚本和上面这段说明早就存在，下方「添加新插件」第 5 步也写着「跑一下」，但那 8 处漂移证明靠文档提醒的实际执行率是零。防护要生效，必须挂在会响的时机点上。

检查项包括版本四方不一致、市场清单漏登记、清单里有条目但 `plugins/` 下无对应目录（幽灵条目）。远程源插件（`source` 为 `{"source":"github",...}` 或 `{"source":"url",...}` 等非本地路径对象）自动豁免——它们没有本地 `plugin.json`，且 `install-codex.js` 只从本地 `plugins/<name>/` 目录安装，所以不登记到 Codex 清单是有意设计而非遗漏。本市场目前唯一的远程源插件是 `devkit-impeccable`（`source` 为 `{"source":"url",...}`，指向 pbakaus/impeccable 仓库根）；`mattpocock-skills` 已于 2026-08-01 移除，豁免逻辑保留。

`--fix` **只对齐 `version` 字段，不动 `description`**：描述该写什么需要人工判断，机器对齐只会把陈旧描述固化下来，修完仍需自行确认市场清单里的描述是否同步。

## 关键 Skills 快速参考

- `/spec-analyze` - 需求分析并生成 `spec.md`
- `/spec-tasks` - 将 `spec.md` 拆解为任务清单
- `/spec-impl` - 按任务清单实施改动
- `/spec-review` - 审查规范或实现一致性
- `/diagnose` - 系统化诊断问题
- `/tdd` - 测试驱动开发

详细参数与流程见各插件目录下的 `SKILL.md`。

## 市场结构

```
claude-devkit-marketplace/
├── .claude-plugin/
│   └── marketplace.json       # 市场配置文件
├── .agents/plugins/
│   └── marketplace.json       # Codex 市场配置文件（codex plugin marketplace add 读这一份）
├── plugins/
│   ├── devkit-tool/
│   ├── devkit-spec/
│   ├── devkit-omp/
│   ├── devkit-discipline/
│   ├── devkit-portable-shell/
│   ├── devkit-agent-browser/
│   ├── devkit-task-keeper/
│   ├── devkit-style-plain-talk/
│   ├── devkit-style-adhd/
│   ├── devkit-style-wenyan/
│   ├── devkit-insight/
│   ├── devkit-session-auto-title/
│   ├── devkit-clickable-paths/
│   ├── devkit-worktree-flow/
│   ├── devkit-cd-blocker/
│   ├── devkit-readable-citations/
│   ├── devkit-complexity-first/
│   ├── devkit-plugin-eval/
│   ├── devkit-excalidraw-diagram/
│   ├── devkit-svg-diagram/
│   └── devkit-doc-org/
├── .githooks/
│   └── pre-commit             # 提交前强制跑版本四方校验（需 git config core.hooksPath .githooks）
├── scripts/
│   ├── install-codex.js       # 旧的 Codex 安装脚本（不再推荐，见「Codex CLI」）
│   ├── uninstall-codex.js     # 卸载旧脚本装进 Codex 的内容
│   └── check-versions.js      # 版本四方一致性检查
├── README.md
└── AGENTS.md
```

## 开发

### 添加新插件

1. 在 `plugins/` 目录下创建新的插件目录
2. 按照插件规范创建必要的配置文件
   - 对于普通插件：`.claude-plugin/plugin.json`、`skills/`、`commands/` 等
   - 有 hook 的：写在 `hooks/hooks.json`（`{"description": "...", "hooks": {...}}`），不要内联进 `plugin.json`
   - 对于 MCP 插件：`.mcp.json`（或 `.claude-plugin/plugin.json` + `.mcp.json`）
3. 在 `.claude-plugin/marketplace.json` 中添加插件条目（Claude Code 市场清单）
4. **同时**在 `.agents/plugins/marketplace.json` 中添加对应条目（Codex 市场清单，`scripts/install-codex.js` 读的是这一份）——只有远程源插件（`source` 为非本地路径对象，如 `{"source":"github",...}` / `{"source":"url",...}`）可以不登记，因为 `install-codex.js` 只从本地 `plugins/<name>/` 目录安装
5. 若该插件也发布到 Codex，建 `plugins/<名>/.codex-plugin/plugin.json`（不写 hooks 字段，Codex 按默认路径读 `hooks/hooks.json`），**版本号与 `.claude-plugin` 侧保持一致**
6. 跑 `node scripts/check-versions.js` 确认四处版本登记一致（漏改是本仓库反复出现的遗漏，见下方「版本一致性检查」）。设过 `git config core.hooksPath .githooks` 的话，提交时会自动跑这一步并在不一致时拦下

### 本地测试

```bash
# 测试 devkit-tool
claude --plugin-dir ./plugins/devkit-tool

# 测试其他插件
claude --plugin-dir ./plugins/<plugin-name>
```

## 要求

- Claude Code CLI
- Git（建议安装，用于仓库协作、差异审查与可选的 worktree 隔离修复）

## 许可证

MIT

## 作者

zhangq
