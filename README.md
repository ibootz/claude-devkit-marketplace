# Claude DevKit Marketplace

Claude Code / Codex 插件市场，提供精选的开发工具集与生产力插件。

## 概述

本市场包含 **13 个插件**（以 Claude Code 市场清单为准；Codex 清单 12 个，远程源插件 `devkit-impeccable` 不登记），覆盖工具技能、AI 工作纪律、可读输出与画图、多模型旁审、输出风格、文档组织、插件评测等场景。下面的编号清单有 12 节，对应本仓 `plugins/` 下的 12 个插件；`devkit-impeccable` 是外部源，只登记在市场清单里。

原 `devkit-git`、`devkit-dev`、`devkit-issue` 已从市场移除，不再作为独立插件提供；规范驱动开发插件 `devkit-spec` 于 2026-12-10 移除。

2026-12-10 精简（拍板记录在 `.scratch/plugin-slim/decisions.md`）：
- **删除**：`devkit-omp`、`devkit-task-keeper`、`devkit-worktree-flow`、`devkit-agent-browser`、`devkit-complexity-first`。
- **并入 `devkit-second-opinion`**：`devkit-ultraverify`，成为它的证伪模式。
- **并入新插件 `devkit-readable`**：`devkit-clickable-paths`、`devkit-readable-citations`、`devkit-insight`、`devkit-svg-diagram`、`devkit-excalidraw-diagram`，以及 `devkit-tool` 的 `show-me`、`diagram-types` 两个技能。
- 旧插件名都登记在 `.claude-plugin/marketplace.json` 的 `renames` 里：并入的跳转到新插件，删除的记 `null`。

## 可用插件

### 1. devkit-tool

工具技能集（原 `devkit-core`），覆盖会话起法与交接、提交推送、submodule 同步、技术文档与简报、新事物认知、术语重写，以及 Claude Code 自身运维辅助工具。13 个技能。

**Skills**:
- `commit-push` - 提交推送一步做完：先 rebase 再推；在 worktree 里只提交、合回主分支并清理临时分支
- `claude-session-launch` - 再起一个 Claude Code 会话干活，或把本会话上下文交接给新会话（后台 `claude --bg` 或 iTerm2 新 tab）
- `restore-subscription` - 把因第三方 API 中转或本地模型配置回不到订阅鉴权的会话切回订阅，保住对话历史
- `bucket-audit` - 统计报告里「占用大头」的分类桶，在据它做裁剪或优化决策前先实证核实桶名的定性
- `codegraph-index` - codegraph 代码知识图谱建图决策与使用
- `orphan-process-cleaner` - 查找并清理 Claude Code 拉起的后台进程（逃逸 / 长驻两类，macOS 与 Linux）
- `marketplace-cache-sync` - 插件市场拉取 + 全部已安装插件缓存刷新（含未启用）
- `cascade-pull` - 带 submodule 的仓库同步拉取（只处理直接声明的一层，不递归）
- `cascade-push` - 嵌套 submodule 由内向外逐层提交推送（递归全嵌套树）
- `tech-doc` - 写给人读的文档与简报：动笔前先问前置问题（读者、用途、格式、阅读时间等），再按答案出 md、单文件互动式网页或 HTML 幻灯片简报。网页默认生成技术文档站（[外壳与组件库](plugins/devkit-tool/skills/tech-doc/references/web.md)：搜索、左栏导航、本页目录、批注），点名「精修」时增加首页插画和专用交互图
- `new-thing-understand` - 看懂一个新事物：多角度专业文章（导读、本质、机制、坐标、融会贯通）+ 检验检查点，分速览 / 标准 / 深入三档；6.38.0 新增
- `new-thing-leverage` - 萃取访谈后出纳入、融入方案，把新事物接进自己的系统；6.38.0 新增
- `reframe` - 把大白话描述换成行内术语：教 8～12 个术语、借相邻领域说法、用新术语重写原描述；只能手动 `/devkit-tool:reframe`，移植自 pstack；8.10.0 新增

2026-12-10 删除了 `discover-unknowns` 与 `session-review-import`；`show-me`、`diagram-types` 移到 `devkit-readable`（见第 7 节）。

### 2. devkit-discipline

AI 工作纪律注入 + 拦截：`UserPromptSubmit` 每轮注入主会话、`SubagentStart` 注入子代理；唯一一道硬拦是 `PreToolUse` 拦派发 `Agent` 时结构字段（`name` / `description` / `model`）不合规；`PostToolUse` 对超长源码与超长 `CLAUDE.md` 给一次事后提醒；`Stop` 挂 prompt 型回合末出处审查（4.7.0 起，sonnet 判定，结论说死却没出处、或标了未核实却当场能查（4.8.0 起），就打回补一次并要求完整重写）。附一个按需 skill `zh-disambiguate`（中文消歧审计，3.35.0 起），零命令，适合作为全局基线长期开启。（3.26.0 起「污染 cwd 的独立 `cd`」拆给下面第 9 个插件 `devkit-cd-blocker`。）

- 上下文纪律：精确读取、子代理优先、bash 输出限流、macOS 中文路径防漏检（NFC/NFD）
- 子代理协作：在飞≤16 动态上限、嵌套≤2 软约束、team 模式下 teammate 不能派下级、共享骨架文件
- 表达约束：不自造术语（8 类权威来源清单）、关键对象点名、引用自带信息、四要素待确认、行号引用、求真、简体中文
- 思维模式：写 md 前判受众 / 搬迁重命名验实体到位 / 阻塞面先判必经入口，按需触发（3.22.0 删掉了原先六条无事故支撑的通用思维法）
- Agent 工具派发：subagent_type × model 三档路由表（sonnet/opus/fable，**无 haiku 档**）、显式 model 指定、`Explore`/`Plan` 按 `agent_type` 跳过派发规范
- 外部写操作授权：dws 钉钉 CLI 默认只读，写操作须逐批出示清单获用户当次许可

### 3. devkit-portable-shell（跨平台 shell lint）

强制 AI 生成的 shell 脚本同时兼容 Linux 与 macOS。一个 `PostToolUse` hook（matcher `Write|Edit|MultiEdit`），零 skill、零命令。

- 触发时机：当 Write/Edit/MultiEdit 写出 shell 脚本（`.sh/.bash/.zsh/.ksh` 或含 shell shebang）时自动扫描
- 检测：GNU(Linux) 与 BSD(macOS) 之间 13 类不可移植写法——`sed -i` / `readlink -f` / `date -d` / `find -printf` / `grep -P` / `stat -c` / `declare -A` / `mapfile` / `${var^^}` / `mktemp` 无模板 / `realpath` / `echo -e` / `xargs -r`
- 机理：命中即通过 stderr + `exit 2` 把「违规点 + 可移植改法」回灌给 Claude 促其修正（文件已写入，不回滚）
- 关闭：`PORTABLE_SHELL_LINT=off`
- Codex 侧：hook 能被识别（见下方「Codex CLI」），但 Codex 写文件的工具名与 `Write|Edit|MultiEdit` 不同，lint 是否命中未实测

### 4. devkit-style-plain-talk（说人话输出风格）

可切换的输出风格插件：一个 SessionStart 注入 hook，要求 AI 一语中的、几句话讲明白、能表格就表格、不专业化/不掉书袋/不自造词（新词一律取自权威来源）。零 skill、零命令。

- 与 devkit-discipline（≥3.10.0）分工：纪律条款（拍板四要素 / 求真 / 简体中文）留在 devkit-discipline，行文风格归本插件
- 第 10 条承接拍板材料：四要素（起源 / 差距 / 影响范围 / 带行号的现场证据）在本风格下用完整段落承载，详尽优先于简短
- 切换方式：`/plugin` 里启停本插件即可换风格（原生 output style 机制已废弃，官方 explanatory 风格同为插件实现）

### 5. devkit-style-adhd（ADHD 友好输出风格）

复刻自 [ayghri/i-have-adhd](https://github.com/ayghri/i-have-adhd)（MIT）的可切换风格插件：首行给可执行动作、多步骤编号、每轮重述进度、给具体时间估算、错误用陈述句。规则原文逐字保留在 `style/upstream-rules.md`。

- 与上游差异一：拉平成纯 SessionStart 注入，不保留「skill 手动触发 + `~/.claude/.i-have-adhd-always` 标记文件」双通道，开关只有 `/plugin` 一处
- 与上游差异二：追加 `style/project-overrides.md`，解决上游 Rule 9（列表封顶 5 条）与 devkit-discipline 拍板四要素的冲突——四要素约束的是信息不是形状，本风格用「推荐项在前 + 选项排序 + 每项一行代价」承载
- 注入约 8500 字符，低于 hook 输出上限（10000）

### 6. devkit-style-wenyan（文言极简输出风格）

取自 caveman 插件 `wenyan-ultra` 档位的可切换风格插件：以文言语法压缩对话回复，**字形一律简体**；代码、命令、报错、行号原样不动；安全告警与不可逆操作确认逐段退回白话。

- 与上游差异一：繁体改简体——上游例句 `新參照則重繪` 全繁，与 devkit-discipline 3.5「禁止繁体中文」正面冲突，本插件保留文言语法与虚词、字形逐句改简
- 与上游差异二：上游 `wenyan-ultra` 只有 1 行档位定义 + 2 个例句，这里补齐成 8 条压缩法 + 4 条禁忌（含**禁伪古**，防「回调」写成「反召之术」）+ 产出物边界（commit message、md 文档、子代理 prompt 一律白话）
- 唯一结构差异：**两层注入**——SessionStart 注规则全文（2912 字符），UserPromptSubmit 每轮注 102 字符短锚。文言与模型默认语体正面对抗，只放 SessionStart 会在长对话里漂回白话

### 7. devkit-readable（可读输出与画图）

让 AI 的输出更容易读：提到的文件点得动、引用别处章节不用跳转也读得懂、该画图时画对图型。2026-12-10 由 `devkit-clickable-paths`、`devkit-readable-citations`、`devkit-insight`、`devkit-svg-diagram`、`devkit-excalidraw-diagram` 五个插件，加上 `devkit-tool` 的 `show-me`、`diagram-types` 两个技能合并而来。4 个 Skill，4 个 hook 脚本。

- **文件链接与章节引用**（每轮与每个子代理启动时注入）：对话正文里提到本机文件就写成可点击链接，链接形态按宿主自动选；引用别处章节要带标题原文、20 字提要与引用关系；落盘 md 一律写相对路径。开关 `CLICKABLE_PATHS=off`、`READABLE_CITATIONS=off`
- **洞察框**（会话开始时注入）：本轮真做了非平凡技术判断、且门道是本代码库特有的，多给一个 ★ Insight 框；不规定句长与段落形态，可与任意文风插件同开。开关 `DEVKIT_INSIGHT=0`
- **四个画图技能**：`show-me` 挑最小够用的视图并定落点；`diagram-types` 从数百种图型里挑最贴切的一种；`svg-diagram` 是默认出图工具（支持九种布局，按页面令牌把 JSON 描述渲染成 SVG 或 PNG）；`excalidraw-diagram` 在点名 Excalidraw 或要可拖拽白板时出 `.excalidraw` 图
- **画图闸**：调 `svg-diagram` / `excalidraw-diagram` 前，本会话没调过 `diagram-types`、且 `args` 不以「图型已定：」开头时拦下。开关 `DEVKIT_DIAGRAM_GATE=off`
- `skills/excalidraw-diagram` 移植自上游 MIT 项目；各部分合并前的设计记录在插件的 `docs/history/`。开关、依赖与安装步骤见 [插件 README](plugins/devkit-readable/README.md)

### 8. devkit-session-auto-title（会话标题跟随话题）

补 Claude Code 内建自动命名的缺口：内建的 `ai-title` **只在第一条真人 prompt 时生成一次**，之后有两道短路挡着（已有标题就跳过 + resume 进程的闸门初值为 true），话题漂移后永不更新，且没有任何 settings key 能打开重算。本插件用 `UserPromptSubmit` hook 接管，第 2 轮起后台生成、之后每 10 轮重算。

- **异步不卡顿**：hook 只做回填/计数/决定三件不联网的事，生成在 detached 子进程里调 Haiku 4.5，标题慢一轮显示
- **防递归两道**：子进程带 `CLAUDE_AUTO_TITLE_CHILD` 环境变量 + 带时间戳的锁文件（孤儿锁按 mtime 自动失效）
- **显示位置与 `/rename` 完全一致**：输入框顶部边框徽章、终端标签页标题、`/status` 面板、`/resume` 列表
- 三个约束：会永久接管标题（内建从此不工作）、必须挂 `UserPromptSubmit`（挂 `SessionStart` 只改内存不落盘）、agent-team 模式下不生效
- 成本约 1e-4 美元/次，50 轮会话约 5-6 次

### 9. devkit-cd-blocker（独立 cd 拦截）

顶层片段以裸 `cd` 开头、目标不是 no-op 时 `PreToolUse` **硬拦**，finding 里回灌可照抄的两个
改法（`(cd /abs/path && cmd)` 子 shell、`git -C <path> <cmd>`）。Bash 工具的 cwd 在多次调用
之间持久保留，中途一次 `cd /tmp` 会让后续所有相对路径操作失准。

- **为什么独立成插件**：1.0.0 从 `working-discipline` 3.25.0 拆出。这条约束会与写侧约束顶死
  ——从 worktree 会话改主仓常驻产物时，写侧要求先 `cd` 到主仓，而它给的两种改法在定义上都
  不改变会话 cwd。合并在一个 hook 里时想关掉 cd 就得连当时的 `agent-browser` 护栏一起关；拆出来
  之后按项目停用即可。代价是 `Bash` 变成两道闸，两类违规不再一次报清
- **放行**：子 shell、命令替换、字符串内的 `cd`、heredoc 正文、`&` 后台化片段、no-op cd
  （含符号链接等价与 APFS 大小写等价）
- **判据是文本形态匹配，不是"cwd 是否被污染"这个语义**：只拦得住裸 `cd` 开头一族，`pushd` /
  `source` / `eval 'cd'` 等 19 类真污染写法实测放行，按用户拍板不补，清单在插件 README
- 逃生阀 `CD_GUARD=off`（单次）；35 条回归用例两侧都覆盖：
  `node plugins/devkit-cd-blocker/tests/cd-guard.test.js`

### 10. devkit-second-opinion（旁审与证伪）

**旁审**：把当前对话或一个问题交给宿主以外的 CLI 只读作答，再把意见带回本对话逐条表态。Claude Code 下请 `codex` / `agy` / `omp`，Codex 下请 `agy` / `claude` / `omp`；各家并发、原文落盘、互相看不到对方的输出。按用户的说法分审议、挑刺、决策、并行分析、自由指令五种模式；决策与并行分析只给中立陈述，不给对话，以免旁审方顺着主模型的推理走。

**证伪模式**（2026-12-10 由 `devkit-ultraverify` 并入）：一个结论交出去之前，拆成关键断言，改写成不带答案的「盲问」，交给看不到原稿证据的证伪者从源头独立推一遍；推出来不一样就改稿，两轮还证不实就交给人拍板。证伪者默认是宿主自己派的同模型子代理，也可指定 agy 或 codex。1 个 Skill，零 hook。详见 [插件 README](plugins/devkit-second-opinion/README.md)。

### 11. devkit-plugin-eval（插件评测）

用官方 `claude plugin eval` 跑离线对照：装与不装、这一版与上一版各差多少；另读本机会话记录统计插件实际的触发与拦截，发版前判这一版能不能发，待审页由人裁定。2 个 Skill（`run-eval`、`handle-pending`），零 hook。详见 [插件 README](plugins/devkit-plugin-eval/README.md)。

### 12. devkit-doc-layout（文档组织规范）

给开发与设计项目里越堆越多的文档定一套统一的放法与起名法：一事一目录、九种文档角色、`NN-` / `YYYYMMDD-` 命名、索引登记、单文件 2 万 / 3.5 万字符上限、过时与收尾处置，git 仓、本地目录、在线文档平台通用。会话开头注入一份短规则，管新建文档放哪、怎么起名；skill `doc-layout` 管已有目录迁移（先出迁移表、确认后执行）、一事目录收尾、合规检查，附只读检查脚本 `doc_check.py`。1 个 Skill，1 个 SessionStart hook。详见插件 README。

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

# AI 工作纪律（推荐全局开启）
/plugin install devkit-discipline@claude-devkit-marketplace

# 跨平台 shell lint（生成脚本兼容 Linux 与 macOS）
/plugin install devkit-portable-shell@claude-devkit-marketplace

# 说人话输出风格（可切换）
/plugin install devkit-style-plain-talk@claude-devkit-marketplace

# ADHD 友好输出风格（可切换，三个风格插件只开一个）
/plugin install devkit-style-adhd@claude-devkit-marketplace

# 文言极简输出风格（可切换，三个风格插件只开一个）
/plugin install devkit-style-wenyan@claude-devkit-marketplace

# 可读输出与画图（可点击路径、自足引用、洞察框、四个画图技能）
/plugin install devkit-readable@claude-devkit-marketplace

# 会话标题自动跟随话题
/plugin install devkit-session-auto-title@claude-devkit-marketplace

# 独立 cd 拦截
/plugin install devkit-cd-blocker@claude-devkit-marketplace

# 旁审与证伪（请别的 CLI 审议、挑刺、决策；证伪模式独立复核结论）
/plugin install devkit-second-opinion@claude-devkit-marketplace

# 插件评测
/plugin install devkit-plugin-eval@claude-devkit-marketplace

# 文档组织规范（新建文档放哪、怎么起名；迁移、收尾与检查）
/plugin install devkit-doc-layout@claude-devkit-marketplace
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
- **没有确认弹框**：Codex 的 `PreToolUse` 只认 `deny` / `allow`，Claude Code 下弹框确认（`ask`）的闸在 Codex 下只能改成直接拦截或放行。
- 各 hook 的 matcher（如 `Write|Edit`、`Agent`、`Skill`）在 Codex 下能否命中，取决于 Codex 的工具名，大部分未实测。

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
│   ├── devkit-discipline/
│   ├── devkit-portable-shell/
│   ├── devkit-style-plain-talk/
│   ├── devkit-style-adhd/
│   ├── devkit-style-wenyan/
│   ├── devkit-readable/
│   ├── devkit-session-auto-title/
│   ├── devkit-cd-blocker/
│   ├── devkit-second-opinion/
│   ├── devkit-plugin-eval/
│   └── devkit-doc-layout/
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
