# devkit-clickable-paths — 文件路径写成可点击链接

> **历史文档**：这是插件 `devkit-clickable-paths` 并入 `devkit-readable` 1.0.0（2026-12-10）前的 README，原样保留作设计记录。现行行为、开关与命名以 [`devkit-readable` 的 README](../../README.md) 为准；文中的旧插件名、旧 skill 命名空间（如 `devkit-tool:show-me`）与落盘写 `vscode://` 链接等旧规则均已失效。

Claude Code 输出的文件路径默认只是一段普通文本，看到了也得自己复制、切窗口、粘贴、翻行号。
这个插件每轮注入一段极短的输出格式规约，让 AI 把路径写成 markdown 链接——界面里只显示
`文件名:行号` 一小段带下划线的文本，**点一下直接跳到 VS Code 的对应行**。

GUI 版 Claude 与 VS Code 插件里本来就有这个体验，本插件把它补回 CLI。

**能点的形态各宿主不一样，而且两两无交集。** 1.9.0 起 hook 先探宿主再选形态，不再写死
一种——写死的那一种在别的宿主里会**渲染成蓝色可点的样子、点下去没反应**，不报错，是最难
发现的一类失效。五宿主实测见下面的兼容性矩阵。

## 效果

AI 输出一行 markdown，形态跟着当前宿主走：

```
[agent-dispatch.js:414](vscode://file/C:/repo/plugins/x/hooks/agent-dispatch.js:414)    # Windows 各终端
[agent-dispatch.js:414](file:///Users/you/repo/plugins/x/hooks/agent-dispatch.js#414)   # iTerm2 / macOS
[agent-dispatch.js:414](plugins/x/hooks/agent-dispatch.js#414)                          # VS Code 侧边栏扩展
```

界面里渲染成一个可点击的 `agent-dispatch.js:414`（蓝色带下划线），完整路径藏在链接里不占屏。

## 三段机制：`file:` 那一支（都已实测，2026-08-04 · CC 2.1.220 + iTerm2 3.6.11）

| 环节 | 行为 |
|------|------|
| Claude Code 渲染器 | markdown link 对 `file:` scheme 有专用处理：解析成绝对路径、**保留 `#片段`**、显示文本取方括号标签；终端支持超链接时发 OSC 8 序列，不支持则退化成 `标签 (file:///…)` 纯文本 |
| iTerm2 3.4+ | OSC 8 链接若为 `file` scheme **且带 `#` 片段**，套用 Semantic History 规则打开（官方 escape codes 文档明文）。所以行号必须写在 `#` 后面 |
| Semantic History | 把点击动作交给你配的命令，`\1` = 文件名、`\2` = 行号 |

## 安装后必须配这一步（只对 macOS / iTerm2 那一支）

> Windows 各宿主不需要这一节：那里走的是 `vscode://file/`，由 Windows 协议处理器直接呼起
> VS Code 并定位行号，没有 Semantic History 这一环。

iTerm2 → Preferences（⌘,）→ **Profiles** → 选中你在用的 profile → **Advanced** →
下拉找到 **Semantic History** → 选 `Run command...` → 填：

```
/opt/homebrew/bin/code --goto "\1:\2"
```

**必须写 `code` 的绝对路径。** iTerm2 执行这条命令不经登录 shell，继承的是 launchd 环境，
`launchctl getenv PATH` 常常是空的——填成 `code --goto "\1:\2"` 会**静默失败**。
`code` 的实际位置用 `which code` 查（Homebrew 装的通常是 `/opt/homebrew/bin/code`，
Intel 机器或官方安装脚本可能是 `/usr/local/bin/code`）。

**排查失败**：iTerm2 会往 `~/Library/Preferences/com.googlecode.iterm2.plist` 写一条
`NoSyncSemanticHistoryCommandFailed_<完整命令>` = true 的 key，里面是 `\1`/`\2` 替换后的
真实命令，grep 它比猜快得多。

用别的编辑器就换命令，例如：

```
/usr/local/bin/subl "\1:\2"                      # Sublime Text
/opt/homebrew/bin/idea --line "\2" "\1"          # IntelliJ IDEA
```

## 注入了什么

约 1843 字符（450 → 730 → 930 → 1440 → 1533 → 1843，历次扩容多出来的全是判据与示范；探测到 `.keeper/`
的项目再 +约 380，那两行是从磁盘现算的真实队列前缀），要点九条（2.4.0 加第 9 条）：

1. 形态是**裸链接、且跟当前宿主走**——Windows 各终端注入
   [decisions.md:130](vscode://file/C:/abs/path/decisions.md:130)，iTerm2 注入
   [decisions.md:130](file:///abs/path/decisions.md#130)，VS Code 侧边栏扩展注入
   [decisions.md:130](docs/decisions.md#130)（见「按宿主自适应」一节）。三支都一样：
   **方括号、圆括号、整条链接都直接落在正文里，外面不套反引号**；
2. **四种漏套形态点名写出来**：只写文件名（`decisions.md`）、写成裸 `path/to/file.ext:130`、
   把路径包成 inline code、**把整条链接外面再套一层反引号**（1.8.0 加，见下面
   「1.8.0 第四种漏套」一节）；
3. 行号的位置跟着 scheme 走：`file:` 写在 `#` 后（iTerm2 只认这个位置），`vscode:` 写在 `:` 后，
   相对路径写在 `#` 后。**没有具体行号时补 `#1` / `:1`**；
4. href 的形状跟着宿主走：两支绝对路径要求完整绝对路径，webview 那支要求相对 workspace 根；
5. **适用面显式圈定**：表格单元格、列表项、四要素的「现场证据」段、转述子代理回执的那几行，
   都算对话正文；
6. 不适用场景：代码块与命令行内部、commit message、代码与注释、派给子代理的
   prompt、提交给外部系统的内容、不在本机的路径（他人仓库 / 报错原文 / 纯举例）；
7. **队列编号 `DBG-NNN` / `CHR-NNN` 同样算文件**（1.5.0 加），并要求链接后紧跟括号写
   ≤20 字问题简述——见下一节。
8. **落盘 md 换 scheme 且恒定不变**（1.6.0 定形态，1.9.0 明确它不参与宿主映射）：写进文件的
   md 里提到本机文件时写 [decisions.md:11](vscode://file/abs/path/decisions.md:11)，
   行号在 `:` 后而非 `#` 后。三个宿主下这一行都一样——文件 commit 后会被别人、别的机器、
   GitLab 网页读到，跟着本机宿主变只会在别处变成死链。理由见下面「为什么落盘 md 不能用 `file:`」。
9. **目录链接走 `vscode:`**（2.4.0 加，只在非 Windows 那一支）：写成
   [hooks/](vscode://file/abs/path/hooks/)，以斜杠结尾、不带行号。见「2.4.0 目录链接走 `vscode:`」一节。

**为什么第 3 条要补 `#1` / `:1`**：无片段时 iTerm2 的 `\2` 会替换成空串，命令变成
`code --goto "/abs/path:"`，是否可用取决于编辑器对尾随冒号的容忍度。一律带片段就不必
依赖这个未定行为。

## 1.5.0 把 task-keeper 的队列编号也算作文件

`DBG-140` / `CHR-014` 在对话里被反复提到，但**通篇零链接**——与 1.4.0 那次实测同一个病，
成因不同：规约的判据是「提到一个本机**文件**」，而编号在 AI 眼里是一条 issue 的**标识符**，
不是文件，规约看着根本不适用。所以 1.5.0 在判据里直接写死「编号是队列条目的别名，说到编号
就是说到那条条目文件」，堵掉这层语义落差。

链接目标按队列分，两个文件名**不可互换**：

| 编号 | 条目文件 |
|---|---|
| `DBG-NNN` | `.keeper/<交付id>/debug/DBG-NNN/issue.md` |
| `CHR-NNN` | `.keeper/<交付id>/chore/CHR-NNN/item.md` |

`<交付id>` 是 hook 无法用模板表达的那一段——写死占位符会产出 `<` `>`，那是非法 URL 字符，
链接会**静默失效**（渲染成普通文本，看不出坏）。所以 hook 改为**从磁盘现探**：从 `cwd` 向上
最多 8 层找 `.keeper/`，把实际存在的 debug / chore 目录各铺一行完整样例进注入，AI 逐字照抄
形状即可。没有 `.keeper/` 的项目不铺这一段，注入回到原来的六条。

编号后要紧跟 ≤20 字问题简述（`[DBG-140](…/DBG-140/issue.md)（导出接口 500）`），因为编号
本身零语义，只看编号无法判断值不值得点进去。1.9.0 起这一段现探出来的前缀也跟宿主走：
webview 下给相对路径，其余给对应 scheme 的绝对路径。

## 1.4.0 为什么要收紧措辞（一次通篇零链接的实测）

2026-08-18 的一轮真实输出里，`gates.g3` / `decisions.md` / `contracts.md` / `tasks.md` /
`_index.md` **全部写成了 inline code**，四要素的「现场证据」段写成裸
`sdlc/deliveries/…/decisions.md:130`，通篇零链接——规约在场、每轮注入、退出码 0，
只是没被执行。三个成因各自对应 1.4.0 的一处改动：

| 成因 | 1.3.0 的写法 | 1.4.0 的改法 |
|---|---|---|
| **替代形态比目标形态更容易触达** | 「不套链接就改用 inline code」——而 inline code 恰好是模型提到文件名时的默认写法，等于给了一条随时可走的退路；「拿不准按不存在处理」进一步把它变成安全默认 | 把三种漏套形态**点名**写出来，并把 inline code 收窄成「只留给落点还没定的新文件」；拿不准时改成**先 `ls` / `Grep` 确认再写** |
| **只写文件名不像「路径」** | 规约通篇说「路径」，而 `decisions.md` 这种裸文件名读起来不是路径，规约看着不适用 | 首句改成「每提到一个本机文件」，并把 `decisions.md` 作为反例直接写进去 |
| **裸 `path:行号` 已被别的规约要求** | 没提 `working-discipline` 3.3 与 `readable-citations`，而那两份每轮注入的正文里就摆着 `path/to/file.ext:行号` 的模板——模型满足了 3.3 就以为交付完了 | 写明「3.3 要的信息由链接标签与 `#行号` 一并承载，套成链接同时满足两边；写成裸路径只满足它们、漏了本条」 |

判据都落在**文本形态**上（哪三种形态算漏、哪四类场合算对话正文），不留「视情况」这类无判准
表述——这是注入类 hook 唯一能提高遵循度的地方，它没有拦截能力，写不清就等于没写。

## 1.8.0 第四种漏套：示范自己就该是裸链接

1.4.0 点名了三种漏套，但**注入里的正例本身是坏的**。字面原文长这样：

```text
`[<文件名>:<行号>](file:///<绝对路径>#<行号>)`
```

整条链接被反引号包成 inline code，而紧随其后的几条 bullet 又清一色是 inline code。
模型照抄这个示范，输出里就出现「链接已经写对、外面多套一层反引号」的形态：markdown
解析器只生成 code span、**不生成 link 节点**，Claude Code 拿不到 URL、不发 OSC 8，
iTerm2 上就是一段灰底文字——看着像链接、点不动，且不报错。

与前三种的区别：前三种是「路径被写成了 inline code」，这一种是**链接本身写对了**，
只是外面那层反引号把整条废掉。它比前三种都隐蔽——写的人和读的人都看得出「这里有一条
链接」，没人会觉得它坏了。

1.8.0 三处改动：

| # | 改前 | 改后 |
|---|---|---|
| 正例 | 上面那个反引号包整条的模板 | [decisions.md:130](file:///abs/path/decisions.md#130)（裸链接，可逐字照抄） |
| 漏套清单 | 三种 | 四种；第四种连同后果（code span / link 节点 / OSC 8）一起写 |
| 占位符 | `[<文件名>:<行号>]`、`vscode://file/<绝对路径>:<行号>`、`archive/<批次>/`、`:<列号>` | 全删，注入正文里一个 `<` `>` 都不留 |

删占位符的理由与 `keeperQueues()` 同源：`<` `>` 是非法 URL 字符，「留占位符给人替换」的
模板自身就在示范一个照抄即坏的形态。注入里的每个字符都应当能被逐字抄进输出。

## 已存在 vs 尚未创建（1.1.0 补的判据）

**只对确认存在的文件套链接。** 判据取 AI 自己的状态，不需要猜语义：

| 情形 | 怎么写 |
|------|--------|
| Read / Edit / Grep / `ls` 见过，或工具结果里出现过 | 套链接 |
| 正在提议新建、落点还没定 | 裸 inline code，如 `plugins/foo/bar.js` |
| 同一轮里 `Write` 已建好，之后再提它 | 按已存在处理，套链接 |
| 拿不准 | 先 `ls` / `Grep` 确认存在性再写；确认不到才退回 inline code，不编造绝对路径 |

三个理由，第二个最要紧：

1. 点开一个不存在的路径，VS Code 会开一个**空白未保存 buffer**——不报错，但会让人怀疑
   整套机制不可靠，比"不可点击"更糟。
2. **为凑格式而编造绝对路径**是信息失真。目录结构还没定就被迫写出一个看似确定的路径，
   比路径不可点击的代价大得多。规约明确要求：落点待定就如实写待定。
3. 反向失效：若不给这条判据，AI 可能因拿不准存在性而索性都不套，已有文件也点不动。

1.0.0 的不适用清单里只有一条「不存在于本机的路径」，举的三个例子（他人仓库 / 报错原文 /
纯举例）都不含「打算新建」这种情形，AI 大概率不会归类进去——1.1.0 把它单列成独立判据。

## 与 devkit-discipline 3.3 四要素的关系

那条要求「引用类与方法一律带 `path/to/file.ext:行号`」，目的是让人不打开文件就能判断。
本插件的形态**满足它且更强**：完整绝对路径在 href 里、点开即到。标签默认只写
`<文件名>:<行号>` 保持简短，同名文件在一轮里出现多处时才换成相对仓库根的路径。

## 主会话与子代理都注入（1.3.0 补的）

1.2.0 及之前只挂 `UserPromptSubmit`，于是**子代理回执里的文件路径从来不可点**。

原因是 `UserPromptSubmit` 只触达主会话——它的语义是「用户在交互界面提交了一次 prompt」，
而子代理由 `Agent` / `Task` 工具编程派发任务字符串，不存在这个动作。这类落点错误**没有
任何报错**：hook 正常执行、正常输出、退出码 0，只是那段文本永远不出现在子代理的上下文里。
本仓有同型实测记录（codegraph 引导注入主会话 20 次，而真正做检索的子代理 23 份 transcript
里零调用），判据见 `.claude/rules/project/hook-restraint.md` 的「注入类 hook 的事件落点」一节。

1.3.0 起双挂 `UserPromptSubmit` + `SubagentStart`，共用同一个脚本，输出的
`hookSpecificOutput.hookEventName` **按入参回声**——写死任一个会让另一路静默失效。

回归用例：

```bash
node plugins/devkit-clickable-paths/hooks/tests/clickable-paths.test.js
```

23 条：前 8 条覆盖两个事件各自的回声正确性、落盘 md 那一轨在场、两路注入内容一致、
白名单外事件不回声、关闭开关、空 stdin、畸形 JSON；中间 10 条守注入正文的判据不被日后精简
掉——1.4.0 三条（四种漏套形态点名、四类适用场合、与 `devkit-discipline` 3.3 的关系）、
1.5.0 三条（队列编号圈进适用面、有 / 无 `.keeper/` 各自的注入分支）、1.7.0 一条（Windows
反斜杠归一化）、1.8.0 三条（示范本身是裸链接且全文不出现反引号紧跟方括号、第四种漏套与后果
在场、注入正文不含尖括号占位符）；末 5 条是 1.9.0 的宿主自适应——webview 切相对路径、
webview 下队列前缀也跟着切、webview 判据优先于内置终端（顺序不可调换）、三个终端宿主共用
同一形态、认不出宿主时兜底到本平台的绝对形态。

**用例自己先把四个探测变量从 env 里删掉再 spawn。** 不删的话，跑测试那台机器自己的宿主会
渗进子进程：在 VS Code 内置终端里跑，`TERM_PROGRAM=vscode` 会让「默认形态」那几条实际验的
是内置终端分支，换个终端跑结论就变——测试本身成了不可复现的。

## 为什么落盘 md 不能用 `file:`（1.6.0 加）

VS Code 的 markdown 预览**拒绝渲染 `file:` 链接**——不是点不动，是整条 `[标签](file:///abs#43)`
原样吐成纯文本，看起来像 md 写坏了。

证据在 VS Code 侧 `extensions/markdown-language-features/dist/extension.js`（2026-08-24 查）：

```js
// markdown-it 默认 validateLink 的黑名单，只放行 data:image
/^(vbscript|javascript|file|data):/

// VS Code 的覆盖：额外放行的只有 vscode: 与 vscode-insiders:，没有 file
validateLink = r => 默认(r) || startsWith('vscode:') || startsWith('vscode-insiders:')
                 || /^data:image\/.*?/.test(r)
```

判为非法时 markdown-it 不生成 `link_open`，于是原样输出文本。所以落盘 md 走
`vscode://file/<绝对路径>:<行号>`：`vscode:` 在白名单里，且 `:行号[:列号]` 是 VS Code
URL handler 的定位语法。

两轨的差别记这一句：**`file:` 的行号写在 `#` 后（iTerm2 的 Semantic History 只认这个位置），
`vscode:` 的行号写在 `:` 后。**

### 四种形态的实测结果（2026-08-25，VS Code 内置 md 预览 ⌘⇧V）

| 形态 | 渲染 | 点击 |
|---|---|---|
| `[X](file:///abs/X.js#136)` | **不渲染**，整条原样成纯文本 | — |
| `[X](vscode://file/abs/X.js:136)` | 渲染成链接 | **跳到第 136 行** |
| `[X](vscode://file/abs/X.js:136:5)` | 渲染成链接 | **跳到第 136 行第 5 列** |
| `[X](/abs/X.js#L136)`（裸绝对路径） | 渲染成链接 | **打不开**，见下 |

**裸绝对路径这条路封死。** VS Code 把 `/` 开头的链接当成「相对 workspace 根」，于是把
workspace 根与那条绝对路径**首尾相接**——实测点击后它去找的是
`/Users/me/Workspace/xx/cc-analyze/Users/me/Workspace/mine/repo/plugins/…/x.js`
（前一段是当时打开的 workspace 根），报文件不存在。所以绝对路径在落盘 md 里**只能**带
`vscode://file/` 前缀，不能裸写。

## Windows Terminal 实测（2026-09-19 · Windows 11 + Windows Terminal）

对话正文那一轨在 Windows 上的结论跟 iTerm2 **完全相反**：`file:` 带行号全挂，`vscode:` 反而能点。

前置：Windows Terminal 设置里「自动检测 URL 并使其可单击」（`experimental.detectURLs`）为开。

| 形态 | 渲染成链接 | 点击能打开 |
|---|---|---|
| `[X](file:///C:/abs/X.md#1)` | 是（蓝色带下划线） | **否** |
| `[X](file:///C:/abs/X.md:1)` | 是 | **否** |
| `[X](file:///C:/abs/X.md)`（无行号） | 是 | 是 |
| 裸 `file:///C:/abs/X.md`（无行号） | 是（靠 detectURLs） | 是 |
| 裸 `file:///C:/abs/X.md#1` | **否，连下划线都没有** | 否 |
| `[X](vscode://file/C:/abs/X.md:1)` | 是 | **是，且跳到第 1 行** |
| `[X](https://…)` 与裸 https | 是 | 是 |
| 裸 `C:\abs\X.md` / `C:\abs\X.md:1` / `C:/abs/X.md` | 否 | 否 |

### 根因：链接生成没问题，是打开那一步失败

1. **OSC 8 通路本身正常。** 带 `#1` 和 `:1` 的 `file:` 链接都被渲染成了蓝色带下划线——
   超链接转义序列发出去了，终端也认了、也上色了。失败发生在下一步。
2. **失败在「终端把 URL 交给系统打开」。** Windows Terminal 把 `file:` URL 交给
   `ShellExecute`，后者当纯文件路径处理，既不解析 `#行号` 也不解析 `:行号`，于是去找一个名叫
   `X.md#1` / `X.md:1` 的文件——不存在（而且 `:` 在 Windows 文件名里本就非法）。
   点了没反应，也不报错。
3. **`file:` 的 `#行号` 能跳行是 iTerm2 Semantic History 独有的能力**，不是 `file:` scheme
   的通用语义。Windows 侧没有对应机制，所以这个形态在 Windows 上注定只能是个打不开的链接。

裸 URL 那两条走的是另一条路（`detectURLs` 文本探测，与 OSC 8 无关）：探测器对带 `#` 的
`file:` URL 压根没匹配上，连下划线都不给。裸 Windows 路径没有 scheme，探测器同样不认。

### 这条推翻了「已知走不通的路」的第一条

README 原先写着「`vscode://file/` 只对对话正文这一轨走不通，Claude Code 只对 `file:` 包
OSC 8（anthropics/claude-code#42519）」。**该断言在 2026-09-19 的 Windows Terminal 上不成立**：
`vscode:` 链接被正常包成了 OSC 8（终端里只显示标签、URL 藏起来了），点击能打开并跳到指定行。

原因未追到底，两个候选：#42519 已修复；或该形态本就随 Claude Code 版本 / 平台而异。
**iTerm2 上也已不成立**（2026-11-24 · CC 2.1.330 + iTerm2 3.7.7 实测）：指向目录的
`vscode://file/<绝对路径>/` 被包成 OSC 8，点击由 VS Code 打开该目录。这次只测了目录、不带行号；
文件加 `:行号` 在 iTerm2 上能否跳行仍未测，见「2.4.0 目录链接走 `vscode:`」一节。

## Claude Code for VSCode 扩展实测（2026-09-19 · Windows 11 + VS Code 侧边栏扩展）

第三个环境，结论与前两个都不一样：**两种绝对路径 scheme 全部点不开，只有「相对
workspace 根」的路径能点。**

> **先区分两个 VS Code 环境，别混。** 本节说的是 **VS Code 侧边栏里的 Claude Code 扩展**
> （extension 自带的对话面板）。「VS Code 内置终端里跑 CLI」是另一个环境，仍未测，
> 见下面矩阵里那一行。

| 形态 | 点击能打开 |
|---|---|
| `[README.md](README.md)`（相对路径，无行号） | **是** |
| `[CLAUDE.md:42](CLAUDE.md#L42)`（相对 + `#L行号`） | **是** |
| `[CLAUDE.md:42-51](CLAUDE.md#L42-L51)`（相对 + 行号区间） | **是** |
| `[hooks/hooks.json:1](hooks/hooks.json#L1)`（相对，带子目录） | **是** |
| `[skills/tech-support/](skills/tech-support/)`（文件夹） | **是** |
| `[CLAUDE.md:42](CLAUDE.md#42)`（相对 + `#行号`，**不带 `L`**） | **是** |
| `[X](file:///C:/abs/X.md#42)` | 否 |
| `[X](vscode://file/C:/abs/X.md:42)` | 否 |
| 裸 `path/to/X.md:42` | 否 |
| 反引号包成 inline code | 否 |

两条可直接拿去用的结论：

1. **`#L` 里的 `L` 不是必需的**——带与不带都能点，第 2 条与第 6 条同样通过。
2. **绝对路径在这里一条都不通**，`file:` 与 `vscode:` 一起失效。这与 Windows Terminal
   恰好相反（那里 `vscode:` 是唯一能跳行的形态）。

### 扩展自己注入了一段与本插件冲突的提示词

VS Code 扩展在 system prompt 里注入了一节 `VSCode Extension Context`，原文：

```
## Code References in Text
IMPORTANT: When referencing files or code locations, use markdown link syntax to make them clickable:
- For files: [filename.ts](src/filename.ts)
- For specific lines: [filename.ts:42](src/filename.ts#L42)
- For a range of lines: [filename.ts:42-51](src/filename.ts#L42-L51)
- For folders: [src/utils/](src/utils/)
Unless explicitly asked for by the user, DO NOT USE backticks ` or HTML tags like code for file references
The URL links should be relative paths from the root of the user's workspace.
```

**这与本插件的「对话正文」轨直接冲突**：本插件要 `file:///` 绝对路径，扩展要相对路径，
而在扩展环境里只有后者点得开。两份提示词同时在场时模型每轮只能选一种，**选错的那一半
不报错**——链接照样渲染成蓝色可点的样子，点下去没反应而已。

**1.9.0 的处置：与扩展对齐，不再二选一。** hook 探到 webview 之后注入的就是相对 workspace
根的形态，与扩展那段提示词要的东西一致——两份提示词不再打架，而对齐过去的这一种恰好是那里
唯一点得开的。`export CLICKABLE_PATHS=off` 仍然可用，但不再是必需的规避手段。

选「对齐」而不是「整段让路」，是因为本插件还带着扩展那段没有的约定：队列编号算文件、
≤20 字问题简述、四类适用场合、与 `devkit-discipline` 3.3 的关系。整段不注入会把这些一并丢掉。

## VS Code 内置终端实测（2026-09-19 · Windows 11 + VS Code 1.138.0）

第四个环境。它与侧边栏 webview 是**两个不同的宿主**，结论也不同：这里两种绝对 scheme 都能点。

> ⚠️ **2026-10-25 补前提：下表只在终端带 `WT_SESSION` 或 `FORCE_HYPERLINK` 时成立。**
> Claude Code 2.1.310 的 Windows 版在 VS Code 内置终端里默认**不发 OSC 8**，链接退化成
> 「标签 (vscode://file/…)」纯文本，一折行就点不动。成因与配法见「2.1.0 启动时检查终端超链接」。
> 这次实测能点，推断是 VS Code 从 Windows Terminal 里用 `code .` 启动、继承了 `WT_SESSION`（未核实）。

| 形态 | 点击能打开 |
|---|---|
| `[X](file:///C:/abs/X.md#42)` | **是** |
| `[X](file:///C:/abs/X.md:42)` | **是** |
| `[X](vscode://file/C:/abs/X.md:42)` | **是** |
| 裸 `file:///C:/abs/X.md`（无行号） | **是** |
| 相对路径 + `#L42` | 否 |

## cmd.exe / conhost 实测（2026-09-19 · Windows 11）

| 形态 | 点击能打开 |
|---|---|
| 裸 `file:///C:/abs/X.md`（无行号） | **是** |
| `file:` 带 `#行号` 或 `:行号` | 否 |
| `[X](vscode://file/C:/abs/X.md:42)` | **是，且跳到第 42 行** |
| 裸 Windows 路径 `C:\abs\X.md` | 否 |

与 Windows Terminal 同因：两者都把 URL 交给 `ShellExecute`，`file:` 的行号一律解析不了。

> **这一格的环境变量是推断的，不是实采。** 采集时在原生 cmd.exe 里跑命令得到
> `'env' is not recognized` 与 `'Get-ChildItem' is not recognized`（cmd 既没有 `env`，
> 也不认 PowerShell cmdlet，得用 `set`），那次没拿到数据。判别表里 cmd 那一行是按排除法
> 推出来的——三个信号都不命中时落到 `generic`，而 `generic` 用的就是 Windows 侧那套形态，
> 所以**即使这条推断是错的，注入的形态仍然是对的**。

## 宿主判别表（2026-09-20 实采）

`detectHost()` 的全部判据。顺序从最特异到最泛，**不可调换**：VS Code 内置终端同时带
`VSCODE_*` 与 `CLAUDE_CODE_ENTRYPOINT=cli`，先判 webview 才不会把两者混为一谈。

| 宿主 | `CLAUDE_CODE_ENTRYPOINT` | `WT_SESSION` | `TERM_PROGRAM` | VS Code 痕迹 |
|---|---|---|---|---|
| 侧边栏 webview | `claude-vscode` | — | — | `VSCODE_PID`、`VSCODE_CRASH_REPORTER_PROCESS_TYPE=extensionHost` |
| VS Code 内置终端 | `cli` | — | `vscode` | `VSCODE_INJECTION=1`、`VSCODE_GIT_*` ×4 |
| Windows Terminal | `cli` | 有 | — | — |
| cmd / conhost（推断） | `cli` | — | — | — |

两条用得上的细节：

- `CLAUDE_CODE_ENTRYPOINT=claude-vscode` 是扩展启动 CLI 时自己写进去的，**webview 独有且
  充分**，可作一等判据。
- `AI_AGENT=claude-code_<版本>_agent` 在 webview 与内置终端里**都**出现，不能用来区分两者。

## 按宿主自适应（1.9.0）

| 宿主 | 对话正文那一轨 | 落盘 md 那一轨 |
|---|---|---|
| 侧边栏 webview | 相对 workspace 根 + `#行号` | `vscode://file/<绝对路径>:<行号>` |
| Windows 各终端（含兜底） | `vscode://file/<绝对路径>:<行号>` | 同左 |
| 非 Windows（iTerm2 等） | `file:///<绝对路径>#<行号>`；目录 `vscode://file/<绝对路径>/`（2.4.0） | `vscode://file/<绝对路径>:<行号>` |

三条设计判据，都是 2026-09-20 拍板的：

1. **Windows 侧首选与兜底都是 `vscode:`。** 它是 Windows 三个终端宿主里唯一能**跳到行**的
   形态。代价一并接受：`vscode://file/` 硬依赖本机装了 VS Code 并注册了协议处理器，没装的
   机器上必然失效，而 `file:` 至少还能把文件打开。
2. **非 Windows 保留 `file:`。** `file:` + `#行号` 能跳行是 iTerm2 Semantic History 的能力，
   2026-08-04 实测可用，**同一次实测里 `vscode:` 走不通**。一并切过去等于拿一个
   已验证可用的配置去换一个没验证过的。2026-11-24 起 iTerm2 上 `vscode:` 已能点，但只测了目录，
   所以 2.4.0 只把目录切过去，见「2.4.0 目录链接走 `vscode:`」一节。
3. **落盘那一轨不参与宿主映射。** 文件 commit 后会被别人、别的机器、GitLab 网页读到，
   跟着本机宿主变只会在别处变成死链——而死链不报错，点了没反应而已。

**认不出宿主时兜底到本平台的绝对形态，而不是不给链接。** 新终端、远程 SSH、CI，以及未来
Claude Code 改了变量名，都会落到 `generic` 这一支。

### 跨宿主兼容性矩阵

| 环境 | `file:` + `#行号` | `file:` 无行号 | `vscode://file/` + `:行号` | 相对路径 + `#行号` |
|---|---|---|---|---|
| iTerm2 3.6.11 / 3.7.7（macOS） | ✓ 能跳行 | ✓ | 能点（2026-11-24 测目录）；文件跳行待测 | 待测 |
| Windows Terminal（Win11） | ✗ | ✓ 但落不到行 | ✓ 能跳行 | 待测 |
| **VS Code 内置终端（Win11）**¹ | **✓ 能跳行** | **✓** | **✓ 能跳行** | **✗** |
| **cmd.exe / conhost（Win11）** | **✗** | **✓ 但落不到行** | **✓ 能跳行** | **✗** |
| **Claude Code for VSCode 扩展（Win11）** | **✗** | 待测 | **✗** | **✓ 能跳行** |
| macOS Terminal.app | 待测 | 待测 | 待测 | 待测 |
| VS Code md 预览（落盘轨） | ✗ 整条不渲染 | ✗ 整条不渲染 | ✓ 能跳行 | 待测 |

¹ 前提是终端带 `WT_SESSION` 或 `FORCE_HYPERLINK`，否则 Claude Code 不发 OSC 8、整行都退化成纯文本，
见「2.1.0 启动时检查终端超链接」。

**五个已测环境里不存在一种通吃的形态。** 最接近的是 `vscode://file/` + `:行号`——Windows
三个终端宿主与 VS Code md 预览全部能跳行，只在侧边栏 webview 失效
（iTerm2 2026-08-04 测时也失效，2026-11-24 复测目录链接已能点，文件跳行未测）。这既是 1.9.0 把它选作 Windows 侧首选与兜底的理由，也是它仍然必须按宿主切换的理由。

`vscode://file/` 有一个结构性劣势，选型时要算进去：**它硬依赖本机装了 VS Code 并注册了
协议处理器**。没装 VS Code 的机器上这个形态必然失效，而 `file:` 至少还能把文件打开。

### 1.10.0 看图用的 md 链接不带 `#`

`working-discipline` 3.34.0 起，讲方案、跨服务调用这类内容时把 mermaid 图写进一个 md 文件，
正文只给链接，让用户点开在 Typora 里看渲染后的图。这与本插件「没有具体行号写 `#1`」冲突：
iTerm2 对带 `#` 片段的 `file:` 链接套用 Semantic History（本机配的是 `code --goto`），会打开
VS Code 而不是 Typora；不带 `#` 才交给系统默认 md 应用。本机实查：`.md` 默认打开程序为
`Typora.app`，Semantic History 命令为 `/opt/homebrew/bin/code --goto "\1:\2"`。

所以 `file-absolute` 那一支的行号规则补了一句例外：给人看渲染效果的 md 整条不带 `#`。
只改这一支——另两支（VS Code 集成终端、Windows 终端）点链接本来就进编辑器，不存在这个分叉。

## 2.5.0 点名相对路径 href

2026-11-26 实测：一条回复的改动清单全写成 `[README.md](domains/…/README.md)`。模型刚写完那份 md，汇报时把文档里落盘那一轨的相对链接照抄进回复，终端照样画下划线、点了打不开。注入只给了正例，没点名这个来路。

`file-absolute` 与 `vscode-absolute` 两支各加一条：圆括号以 `file:///`（Windows 为 `vscode://file/`）开头，相对路径点不开，汇报刚写的 md 时最容易犯。`workspace-relative`（webview）不加，那里相对路径是规定形态；Codex 分支不变。

机械兜底在 `devkit-discipline` 4.33.0：回合末按当前目录解析相对 href 并打回。那一条不跟本插件的 `CLICKABLE_PATHS` 开关，关掉本插件注入的项目同样会被核对。

## 2.4.0 目录链接走 `vscode:`

**现象**：对话正文里指向目录的链接，点开后 Finder 只打开到上一层目录，不进入目录本身。
原注入只讲文件，没说目录怎么写，AI 写目录时常常不带 `#`。

**实测**（2026-11-24 · CC 2.1.330 + iTerm2 3.7.7，用户在 iTerm2 里逐条点击）：

| 目录链接形态 | 结果 |
|---|---|
| `vscode://file/<绝对路径>/` | 打开 VS Code |
| `file:///<绝对路径>/`（不带 `#`） | 打开 Finder |
| `file:///<绝对路径>/#1` | 打开 VS Code |

**取舍**：`file-absolute` 那一支补一条规则，目录写成 `vscode://file/<绝对路径>/`，以斜杠结尾、
不带行号。没选「目录也补 `#1`」，原因有两条：

1. `#1` 对目录没有意义。按「三段机制」一节，带 `#` 的 `file:` 链接交给 Semantic History，
   打开 VS Code 应是本机配的 `code --goto` 在起作用（推断，未单独验证）；
   用户把 Semantic History 配成别的编辑器时，结果跟着变。
2. `vscode:` 直接说明「用 VS Code 打开」，这正是用户要的结果，不依赖 iTerm2 的配置。

**文件不跟着切**：文件的 `vscode:` 加 `:行号` 在 iTerm2 上能否跳行，这次没测；
`file:` 加 `#行号` 已实测可用，不拿它去换没验证过的形态。

**作用范围**：规则写在 `file-absolute` 那一支，所以覆盖全部非 Windows 终端宿主（含 macOS 上的 VS Code 内置终端、Terminal.app），但只在 iTerm2 上实测过。
Windows 各终端本来就全走 `vscode:`，目录写 `:1` 的效果未测；侧边栏 webview 的相对路径目录链接 2026-09-19 已测能点。两支都没改。

## 2.1.0 启动时检查终端超链接

本插件只决定**链接写成什么形态**，**发不发 OSC 8 超链接**由 Claude Code 自己判定。后者不通过时，
链接显示成 `base.py:133 (vscode://file/C:/…/base.py:133)` 这种纯文本：能点全靠终端自己的 URL
文本探测，而 Claude Code 折行时插的是硬换行，长 URL 一折行就被截成两段，后半段点不动。

### 成因（Claude Code 2.1.310 Windows 版二进制，2026-10-25 查）

```js
if (e) return !(e.length>0 && parseInt(e,10)===0)   // e = FORCE_HYPERLINK
...
if ("WT_SESSION" in process.env) return !0;          // 只认 Windows Terminal
return !1;                                           // Windows 构建到这里就返回 false
if (l) { switch(l){ ... case "vscode": ... } }       // vscode 那条版本判断成了死代码
```

外层兜底只再认一张白名单（`ghostty` `Hyper` `kitty` `alacritty` `iTerm.app` `iTerm2`
`WarpTerminal`、JetBrains 终端、tmux ≥ 3.4），**没有 vscode**。所以 Windows 上：

| 终端 | 默认发 OSC 8 |
|---|---|
| Windows Terminal（带 `WT_SESSION`） | 是 |
| VS Code 内置终端 | **否** |
| 独立 cmd / PowerShell 窗口（conhost） | **否** |
| 以上任一 + `FORCE_HYPERLINK=1` | 是 |

### 检查做了什么

`hooks/hyperlink-check.js` 挂 `SessionStart`（matcher `startup|resume|clear`，compact 后不重复），
只在 Windows 的交互式 CLI 里、判定 Claude Code 不会发 OSC 8 时注入一段说明：让 AI 在第一条回复
末尾告诉用户，并问要不要代为配置。**hook 本身不写任何文件**，配置由 AI 在用户同意后改。

配到哪里：

| 终端 | 首选 | 备选 |
|---|---|---|
| VS Code 内置终端 | VS Code 用户设置 `terminal.integrated.env.windows` 加 `"FORCE_HYPERLINK": "1"`，只影响该终端 | `~/.claude/settings.json` 的 `env` 加同一项，所有终端生效 |
| cmd / conhost | `~/.claude/settings.json` 的 `env` 加 `"FORCE_HYPERLINK": "1"`（conhost 显示是否正常未实测） | 改用 Windows Terminal |

已设过 `FORCE_HYPERLINK`（值为 `0` 也算，视为用户明确关掉）时不提醒。
`~/.claude/settings.json` 的 `env` 改动会热加载进 Claude Code 进程，Bash 子进程当场读得到
（2026-10-25 实测）；渲染侧是否当场切换未测，稳妥起见重启 claude。

回归用例：

```bash
node plugins/devkit-clickable-paths/hooks/tests/hyperlink-check.test.js
```

13 条：VS Code 内置终端与 conhost 各自提醒且给对配法；`FORCE_HYPERLINK=1` / `=0`、
Windows Terminal、从 Windows Terminal 启动的 VS Code、JetBrains、侧边栏扩展、两个关闭开关、
别的事件名一律静默；空 stdin 按 `SessionStart` 处理；注入正文不含尖括号。判据只在 win32 上
命中，非 Windows 机器上「该提醒」那几条改为断言静默。

## 与 devkit-readable-citations 的分工

两个插件都在让引用可跳转，管的东西不重叠，同时装不冲突：

| | devkit-clickable-paths（本插件） | devkit-readable-citations |
|---|---|---|
| 管什么 | 提到**文件**时的路径 | 引用 **md 文档的章节** |
| 作用范围 | 对话正文与落盘 md 都管，两轨用不同 scheme | 对话正文与落盘 md 都管 |
| 形态 | 对话正文**跟宿主走**（见「按宿主自适应」）；落盘 md 恒为 `[文件名:行号](vscode://file/绝对路径:行号)` | 对话正文同左；落盘 md 走相对路径 + 标题锚点 |

判据：**引用的是一份 md 文档里的某一节** → 那个插件；**提到一个源码文件的某一行** →
本插件，锚点对 `.js` / `.py` 这类文件无效。

## 关闭

```bash
export CLICKABLE_PATHS=off                   # 或 0 / false，整个插件关掉
export CLICKABLE_PATHS_HYPERLINK_CHECK=off   # 只关启动时的超链接检查，链接注入照旧
```

两个开关也可以写进 `~/.claude/settings.json` 的 `env`。

纯注入类 hook，不拦截任何工具调用，失败模式只是「多占了约 1843 字符上下文预算」，
以及启动检查误判时会话开头多一句提醒。

## 已知走不通的路

- **`vscode://file/路径:行号` 自定义 scheme**：「走不通」这条断言**在已测的终端宿主上都已被推翻**（2026-11-24 iTerm2 也能点了；侧边栏 webview 不是终端，那里 `vscode:` 仍点不开），保留作历史。
  原断言是 Claude Code 只对 `file:` 做特殊处理、非 http/https/file 的 scheme 不会被包成
  OSC 8（anthropics/claude-code#42519），2026-08-04 在 iTerm2 上实测如此。
  > ⚠️ **2026-09-19 在 Windows 三个终端宿主上全部不成立**——那里 `vscode:` 被正常包成
  > OSC 8 且点击可跳行，1.9.0 已把它选作 Windows 侧的首选形态。iTerm2 上是否也已变化，
  > 2026-11-24 在 iTerm2 3.7.7 上复测：目录的 `vscode:` 链接能点，2.4.0 起目录改走它；
  > 文件仍走 `file:`，理由见「2.4.0 目录链接走 `vscode:`」一节。
- **VS Code 自带集成终端**：曾记为「这类链接在那里点不动」（microsoft/vscode#242371）。
  **2026-09-19 在 Windows 侧复测已不成立**——那里 `file:` 与 `vscode:` 两种绝对 scheme
  都能点且能跳行，见「VS Code 内置终端实测」一节。前提是终端带 `WT_SESSION` 或 `FORCE_HYPERLINK`，
  否则 Claude Code 根本不发 OSC 8，见「2.1.0 启动时检查终端超链接」。
  > **别把它与 VS Code 侧边栏的 Claude Code 扩展搞混**，那是另一个宿主、另一套结论：
  > 那里两种绝对路径**都**点不开，只有相对 workspace 根的路径能点。
  > 两者在 `detectHost()` 里由 `CLAUDE_CODE_ENTRYPOINT` 区分，判据顺序不可调换。
- **tmux 内**：社区报告 OSC 8 会失效，未实测。

## 渲染没生效怎么办

若看到的是 `文件名 (file:///…)` 或 `文件名 (vscode://file/…)` 这种纯文本，说明 Claude Code
的终端能力检测没通过，强制打开：

```bash
export FORCE_HYPERLINK=1
```

Windows 上 VS Code 内置终端与独立 cmd / PowerShell 窗口默认都不通过，2.1.0 起会话启动时会
自动检查并提醒，配法见「2.1.0 启动时检查终端超链接」。

## Windows 终端与跨平台适配（1.7.0）

- **Windows 盘符路径归一化**：Windows 下 `file://` 的规范路径是 `file:///C:/path/to/file.ext#1`
  （盘符转正斜杠、前置单个 `/`，合起来三条斜杠）。队列前缀那一段同样归一化，不留反斜杠。
- **1.7.0 仍对所有宿主写死 `file:`**，Windows 侧因此只能打开文件、落不到行：Windows Terminal
  把 URL 交给 `ShellExecute`，后者既不解析 `#行号` 也不解析 `:行号`。这个缺口由 1.9.0 的
  按宿主自适应补上，见上面那一节。

