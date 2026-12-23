// clickable-paths.js — UserPromptSubmit + SubagentStart 双挂 hook（devkit-readable）
//
// 每轮注入一段输出格式规约，管两件事：
//   1. 对话正文提到本机文件时用 markdown 链接给路径，让当前宿主把它渲染成可点击的东西，
//      点一下直接跳编辑器的对应行（原 devkit-clickable-paths）；
//   2. 引用别处文档的章节时让引用自足——带标题原文、提要、引用关系（原 devkit-readable-citations）。
// 两段共用一套宿主探测与一份「落盘 md」规则，所以合成一段注入，不再互相指路。
//
// 【为什么是注入而不是拦截】
// 「这段文字里提到的是不是一个本机文件路径」需要理解语义——同一个 `foo/bar.js`
// 可能是真实文件、也可能出现在报错原文、他人仓库的引用、或纯举例里。判据必须靠猜，
// 按 .claude/rules/project/hook-restraint.md 的分级只能落在强度 2（注入提醒），做成
// PreToolUse 的 deny 会制造「写对了却过不去」。本 hook 不阻止任何操作。
//
// 【为什么双挂（1.3.0 补）】
// `UserPromptSubmit` 只触达主会话——它的语义是「用户在交互界面提交了一次 prompt」，
// 子代理由 Agent/Task 工具编程派发任务字符串，不存在这个动作。1.2.0 及之前只挂了它，
// 于是**子代理回执里的文件路径从来不可点**：hook 正常执行、正常输出、退出码 0，
// 只是那段文本永远不出现在子代理的上下文里，没有任何报错。同型事故在本仓有实测记录
// （codegraph 引导注入主会话 20 次、而真正做检索的子代理 23 份 transcript 里零调用），
// 判据见 .claude/rules/project/hook-restraint.md 的「注入类 hook 的事件落点」一节。
//
// 双挂的硬要求：输出的 hookSpecificOutput.hookEventName **必须与入参 hook_event_name
// 一致**，写死任一个都会让另一路静默失效——不报错、不告警，与「压根没挂」外观相同。
// 回声前过白名单，不把 payload 里的任意字符串原样回声出去。
//
// 【为什么 1.4.0 要收紧措辞】
// 1.3.0 及之前的注入把「不套链接」的替代形态写成了 inline code，而 inline code 恰好就是
// 模型提到文件名时的默认写法——替代形态比目标形态更容易触达，加上「拿不准就按不存在处理」
// 这条兜底，等于给了一条随时可走的退路。实测一整轮输出里 `gates.g3` / `decisions.md` /
// `contracts.md` / `tasks.md` 全部写成了 inline code，四要素的「现场证据」段则写成裸
// `path:行号`（那是 devkit-discipline 3.3 的字面形态，模型满足了它就以为交付完了），
// 通篇零链接。1.4.0 三处改动针对这三个成因：把三种失败形态点名写出来、把「只写文件名」
// 与「表格/列表/现场证据/转述回执」显式圈进适用面、把 3.3 与 devkit-readable-citations 的
// 关系写成「链接同时满足两边」而不是留给模型自己权衡。
//
// 【为什么 1.8.0 再收一次：示范本身在教坏写法】
// 1.4.0 把三种漏套形态点名写出来，但**正例自己就是坏的**——注入里给的模板是把整条链接
// 用反引号包成 inline code，周围几条 bullet 又清一色是 inline code。模型照抄这个示范，
// 产出的是被反引号包住的整条链接：markdown 只生成 code span、**不生成 link 节点**，
// Claude Code 拿不到 URL、不发 OSC 8，终端上就是一段灰底文字——看着像链接、点不动，
// 且不报错，比「压根没写链接」更难发现。前三种漏套管的是「路径被写成了 inline code」，
// 这第四种不同：链接已经写对，只是外面多套了一层反引号，整条一起失效。
//
// 1.8.0 三处改动：正例换成可逐字照抄的裸链接、把「整条链接外面再套一层反引号」立为第四种
// 漏套并写清后果、把注入里所有尖括号占位符删掉（尖括号是非法 URL 字符，模板本身就在示范
// 失效形态）。这三条各有一条回归用例钉着。
//
// 【为什么 1.9.0 改成按宿主切形态】
// 2026-09-19 在四个宿主里逐一实测同一批链接，结果**两两无交集，不存在通吃的形态**：
//
//   iTerm2（macOS）           只认 file: 加 `#行号`（Semantic History）
//   Windows Terminal          只认 vscode://file/ 加 `:行号`
//   VS Code 内置终端          绝对路径两种 scheme 都能点
//   VS Code 侧边栏 webview    绝对路径一条都不通，只认相对 workspace 根的路径
//
// 1.8.0 及之前对所有宿主写死 file: 一种，于是在 Windows 的三个宿主里注入的全是
// **渲染成蓝色可点的样子、点下去没反应**的链接——不报错、不告警，与上面第四种漏套
// 同一类失效，只是成因在宿主而不在写法。1.9.0 起先探宿主再选形态，判据见 detectHost()。
//
// 【为什么 2.3.0 加 Codex 分支】
// 同一份插件也装进 Codex，而 Codex 的点击机制与 Claude Code 正相反（2026-11-10 读 openai/codex
// main 源码取得）：系统提示 `codex-rs/protocol/src/prompts/base_instructions/default.md`
// 明令「Use inline code to make file paths clickable」「Do not use URIs like file://,
// vscode://, or https://」「Do not provide range of lines」；TUI 的
// `codex-rs/tui/src/markdown_render.rs` 把本地文件 markdown 链接渲染成「标签 (路径)」纯文本，
// 只给 http/https 发 OSC 8。于是 Claude 侧这套「整条裸露的 file:// 链接、不准套反引号」在
// Codex 里恰好教成点不动的形态。Codex 下改注入 inline code 规则：仓内写相对仓库根的路径、
// 仓外写绝对路径、`:行号`（用户 2026-11-10 拍板）。落盘 md 那一轨不跟宿主变，照旧。
// 宿主判据见 isCodex()；Claude 侧四个宿主的输出逐字不变，由 tests/golden-claude 钉住。
//
// 【为什么 2.5.0 点名相对 href】
// 2026-11-26 实测一条回复的改动清单全写成 `[README.md](domains/…/README.md)`：模型刚写完那份 md，
// 汇报时把文档里落盘那一轨的相对链接原样照抄。终端照样画下划线、悬停显示 URL，点了打不开。
// 注入里只给了正例，没点名这个来路；同日 devkit-discipline 4.33.0 在回合末机械打回相对 href。
// 只进 file-absolute / vscode-absolute 两支：workspace-relative（webview）里相对路径正是规定形态。
//
// 【机制依赖（都已实测）】
//   1. Claude Code 的 markdown 渲染器对 `file:` scheme 有专用处理：解析成绝对路径、
//      **保留 `#片段`**、显示文本取方括号标签；终端支持超链接时发 OSC 8 序列。
//      实测 CC 2.1.220 + iTerm2 3.6.11 渲染为带下划线的可点击短文本（2026-08-04）。
//   2. iTerm2 3.4+ 对 `file` scheme 且带 `#` 片段的 OSC 8 链接**套用 Semantic History
//      规则**打开（官方 escape codes 文档明文）。所以那一支的行号必须写在 `#` 后面。
//   3. Semantic History 的 Run command 需指向 CLI 的**绝对路径**——GUI 应用继承的是
//      launchd 环境，`launchctl getenv PATH` 可能为空。配置见 README。
//   4. VS Code 的 markdown 预览拒渲染 `file:` 链接（2026-08-24 查 VS Code 侧
//      `extensions/markdown-language-features/dist/extension.js`）：markdown-it 默认
//      `validateLink` 的黑名单正则是 `/^(vbscript|javascript|file|data):/`（只放行
//      `data:image`），VS Code 的覆盖额外放行的只有 `vscode:` 与 `vscode-insiders:`
//      ——**没有 file**。判为非法时 markdown-it 不生成 link_open，整条原样输出成纯文本，
//      看起来像「md 写坏了」。1.6.0 起落盘 md 因此改走 vscode://file/ 加 `:行号`；
//      devkit-readable 1.0.0 起再改为相对路径（理由见下方「为什么合成一段」）。
//   5. Windows 侧 `file:` 带行号必挂（2026-09-19 实测）：Windows Terminal 把 `file:` URL
//      交给 `ShellExecute`，后者当纯文件路径处理，既不解析 `#行号` 也不解析 `:行号`，
//      于是去找一个名叫 `X.md#1` / `X.md:1` 的文件——不存在（`:` 在 Windows 文件名里
//      本就非法），点了没反应也不报错。`#行号` 能跳行是 iTerm2 独有的能力，不是 `file:`
//      scheme 的通用语义。
//
// 【为什么 devkit-readable 1.0.0 把两个插件合成一段、落盘统一写相对路径】
// 合并前两段注入各自带一份宿主探测（逐字相同、靠注释约定「改一处要两处一起改」），
// 而落盘 md 的规则互相矛盾：本段要求提到文件写 `vscode://file/绝对路径:行号`，章节引用那段
// 要求相对路径 + 标题锚点，devkit-doc-layout 又要求「多人共享的存放地里链接写相对路径、
// 正文不写本机绝对路径」，它的检查脚本带 `--shared` 时把本机绝对路径判为不通过。
// 用户 2026-12-10 拍板（plugin-slim 决定记录 Q21、Q26）：合进一个插件，落盘 md 一律写
// 相对这份 md 的路径——提到文件某一行写 `#L行号`（GitLab 与 doc-layout 检查都认，后者不查
// 行号锚点），引用 md 章节写标题锚点。对话正文那一轨照旧按宿主切形态。
// 同时删掉了 1.5.0 起为 task-keeper 队列编号（DBG-/CHR-）现算链接前缀的那一段：
// task-keeper 插件已删（决定记录 Q16b）。
//
// 【示范一律是裸链接】
// 原章节引用那段的示范是被反引号包住的整条链接——正是上面 1.8.0 那条第四种漏套。合并后
// 统一成裸链接，由 tests/clickable-paths.test.js 的「全文没有被反引号包起来的链接模板」钉住。
//
// Trigger: UserPromptSubmit（主会话） + SubagentStart（每个子代理）
// Output:  additionalContext → 注入到对应代理的上下文
// Opt-out: 环境变量 CLICKABLE_PATHS=off（或 0 / false）去掉文件链接那几段；
//          READABLE_CITATIONS=off（或 0 / false）去掉章节引用那几段；两个都关时不注入。
//          两个变量名沿用合并前两个插件的开关，用户 shell 配置里已有的设置照样生效。
// Host:    Codex（PLUGIN_ROOT 非空或入参含 turn_id）走 buildCodexGuidance()，其余走 buildGuidance()

'use strict'

const fs = require('fs')

// 只回声这两个事件名。payload 里出现别的值时直接静默退出，
// 避免把任意字符串原样回声进 hookSpecificOutput。
const ALLOWED_EVENTS = new Set(['UserPromptSubmit', 'SubagentStart'])

// Codex 判据：环境变量 PLUGIN_ROOT 非空，或 hook 入参含 turn_id。Claude Code 的 hook 环境
// 只设 CLAUDE_PLUGIN_ROOT、入参没有 turn_id；Codex 两样都给（它也设 CLAUDE_PLUGIN_ROOT，
// 所以不能拿那个判）。不用 CODEX_* 前缀判——用户环境里本就可能有 CODEX_TIMEOUT 之类。
function isCodex(env, payload) {
  return Boolean(env.PLUGIN_ROOT) || Boolean(payload && Object.prototype.hasOwnProperty.call(payload, 'turn_id'))
}

// 宿主环境探测。判据全部取自 Claude Code 与终端**自己注入**的环境变量，
// 2026-09-20 在四个宿主里逐一实采得到，对照表见 docs/history/clickable-paths.md 的「宿主判别表」。
//
// 顺序从最特异到最泛，**不可调换**：VS Code 内置终端同时带 `VSCODE_*` 与
// `CLAUDE_CODE_ENTRYPOINT=cli`，只有先判 webview 才不会把两者混为一谈。
//
// 四个信号各自的来源：
//   CLAUDE_CODE_ENTRYPOINT=claude-vscode  扩展启动 CLI 时写入，webview 独有且充分
//   TERM_PROGRAM=vscode / VSCODE_INJECTION=1  VS Code 给内置终端注入的 shell 集成标记
//   WT_SESSION                            Windows Terminal 给每个 tab 的会话 GUID
//
// 三个都不命中时落到 'generic'：cmd.exe / conhost、远程 SSH、CI，以及未来 Claude Code
// 改了变量名的情况。generic 不是「未知所以不给链接」，而是「用在最多宿主里验证过的那种」，
// 见 pickInlineForm()。
function detectHost(env, payload) {
  if (isCodex(env, payload)) return 'codex'
  if (env.CLAUDE_CODE_ENTRYPOINT === 'claude-vscode') return 'vscode-webview'
  if (env.TERM_PROGRAM === 'vscode' || env.VSCODE_INJECTION === '1') return 'vscode-terminal'
  if (env.WT_SESSION) return 'windows-terminal'
  return 'generic'
}

// 宿主 + 平台 → 对话正文那一轨用哪种形态。
//
// 【Windows 侧首选与兜底都是 vscode:】
// 它是 Windows 三个终端宿主里唯一能**跳到行**的形态（机制依赖第 5 条解释了 `file:`
// 为什么在这里必挂）。代价要算进来：vscode://file/ 硬依赖本机装了 VS Code 并注册了
// 协议处理器，没装的机器上这个形态必然失效——而 `file:` 至少还能把文件打开。用户
// 2026-09-20 拍板接受这个代价，判据是本机与目标用户都装了 VS Code。
//
// 【非 Windows 保留 file:】
// `file:` 加 `#行号` 能跳行是 iTerm2 Semantic History 的能力，2026-08-04 在 iTerm2
// 实测可用，**同一次实测里 vscode: 走不通**。把它一并切成 vscode: 会拿一个已验证可用的
// 配置去换一个没验证过的。2026-11-24 在 iTerm2 3.7.7 复测：目录的 vscode: 链接能点，
// 所以 2.4.0 只把目录切过去（规则在 inlineSpec 的 file-absolute 那支），文件仍走 file:。
function pickInlineForm(host, platform) {
  if (host === 'codex') return 'codex-inline'
  if (host === 'vscode-webview') return 'workspace-relative'
  return platform === 'win32' ? 'vscode-absolute' : 'file-absolute'
}

const RELATIVE_HREF_NOTE = (head) =>
  '- **圆括号里以 `' + head + '` 开头**。写成相对路径（`](docs/README.md)`、`](01-xx.md)`）' +
  '终端照样画下划线、点了打不开。汇报刚写完的 md 时最容易犯——文档里的相对链接属于落盘那一轨，' +
  '照抄进回复前换成绝对路径。devkit-discipline 的回合末核对会按当前目录解析并打回。'

// 2.3.0：只进终端两种形态。Claude Code 终端不渲染引用式（2.1.346 / 2.1.350 / 2.1.356 抓屏实测），
// webview 没测过，不对它下断言。
const INLINE_ONLY_NOTE =
  '- **每一处都写行内式**：方括号后紧跟圆括号和完整链接，同一个链接出现几次就写几次，网址再长也照写。' +
  '引用式（正文里方括号接方括号、另起一行给标签配网址）终端不渲染，标记和网址会原样露在屏幕上、点不动。'

// 每种形态自带它在注入文本里的措辞。四支共享的规则（四种漏套、判据、适用面、落盘 md、
// 章节引用四件事）不在这里，见 buildGuidance() / buildCodexGuidance()——同一条规矩只写一处。
//
// 这里的每一段文字都不许出现尖括号：尖括号是非法 URL 字符，照抄即坏链（1.8.0 的判据）。
function inlineSpec(form) {
  if (form === 'workspace-relative') {
    return {
      sample: '[decisions.md:130](docs/decisions.md#130)',
      citeSample: '[SKILL.md · §5.2 模型档位](skills/working-discipline/SKILL.md#128)（三档模型分别什么时候用）',
      shape:
        '方括号里写 `文件名:行号`，圆括号里写**相对 workspace 根**的路径，' +
        '接 `#`，再接行号',
      rules: [
        '- 行号写在 `#` 后面（写成 `#L130` 也能点，`L` 带不带都行），' +
          '整个文件没有具体行号时把 `#` 连同行号一起省掉。',
        '- href 用**相对 workspace 根**的路径，不带 scheme、不带前导斜杠，' +
          '形如 `docs/decisions.md#130`。这个宿主里绝对路径一条都点不开，' +
          '`file:` 与 `vscode:` 一起失效，所以只用相对路径。' +
          '落盘 md 的相对路径从那份 md 所在目录算起，与这里的起点不同。',
      ],
    }
  }

  if (form === 'vscode-absolute') {
    return {
      sample: '[decisions.md:130](vscode://file/C:/abs/path/decisions.md:130)',
      citeSample: '[SKILL.md · §5.2 模型档位](vscode://file/C:/abs/path/SKILL.md:128)（三档模型分别什么时候用）',
      shape:
        '方括号里写 `文件名:行号`，圆括号里写 `vscode://file/`，' +
        '接绝对路径，再接 `:`，最后接行号',
      rules: [
        '- 行号写在 `:` 后面（可再跟一个 `:` 与列号），没有具体行号写 `:1`。',
        '- href 用绝对路径，盘符照写、分隔符一律正斜杠。' +
          '**这个宿主里 `file:` 带行号点不动**——它被交给 `ShellExecute`，' +
          '后者把 `#1` 或 `:1` 当成文件名的一部分去找，找不到也不报错。',
        RELATIVE_HREF_NOTE('vscode://file/'),
        INLINE_ONLY_NOTE,
      ],
    }
  }

  // file-absolute：非 Windows 的默认，走 iTerm2 的 Semantic History。
  return {
    sample: '[decisions.md:130](file:///abs/path/decisions.md#130)',
    citeSample: '[SKILL.md · §5.2 模型档位](file:///abs/path/SKILL.md#128)（三档模型分别什么时候用）',
    shape:
      '方括号里写 `文件名:行号`，圆括号里写 `file://`，' +
      '接以斜杠开头的绝对路径（合起来三条斜杠），再接 `#`，最后接行号',
    rules: [
      '- 行号写在 `#` 后面，没有具体行号写 `#1`。' +
        '例外：给人看渲染效果的 md（如 mermaid 图示文件）整条不带 `#`——带了 iTerm2 会按 ' +
        'Semantic History 交给编辑器跳行，不带才交给系统默认 md 应用（如 Typora）渲染打开。',
      '- href 用绝对路径：`file://` 后紧跟以斜杠开头的路径，合起来三条斜杠。',
      RELATIVE_HREF_NOTE('file:///'),
      INLINE_ONLY_NOTE,
      '- **链接指向目录时换 scheme**：写成 [hooks/](vscode://file/abs/path/hooks/)——' +
        '圆括号里写 `vscode://file/`，接绝对路径，以斜杠结尾，不带行号；方括号里写目录名加斜杠。' +
        '点开由 VS Code 打开这个目录。目录写成 `file:` 而漏了 `#` 时，' +
        'iTerm2 交给 Finder，只打开到上一层目录。',
    ],
  }
}

// ── 各宿主共用的段落 ──────────────────────────────────────────────

const TITLE = '# 文件链接与章节引用（devkit-readable）'

// 章节引用四件事。对话正文那一轨的示范按宿主给（citeLine），其余逐字共用。
function citationSection(citeLine) {
  return [
    '## 引用别处的章节要自足',
    '',
    '**自足** = 读者不点链接也读得懂这句在说什么。引用其它文档的章节时按序做四件事：',
    '',
    '1. **结论只有一句就内联**——把那句原文抄进正文，引用退为溯源标注。让读者不必跳转，' +
      '是这四条里最省他事的一条。',
    '2. **带标题原文**——写「§5.2 模型档位」而不是「§5.2」。编号一插节就漂移且静默失效，' +
      '标题原文全文可搜，链接失效时仍找得回来。',
    '3. **括注 20 字提要**——用一句话说这一节讲什么，供读者判断值不值得点进去。',
    '4. **写明引用关系**——它是前置条件、反例、详细版、还是相反的做法？' +
      '必读的内联进正文，延伸阅读的才给链接。',
    '',
    citeLine,
    '同一份文档内部的自引用直接写标题、不必给链接。',
  ]
}

// 落盘 md 那一轨：各宿主逐字相同，不跟宿主变。
function persistedSection(withFiles, withCitations) {
  const lines = [
    '## 落盘 md：链接一律写相对路径',
    '',
    '写进文件的 md 里，链接一律写**相对这份 md 所在目录**的路径，整条同样裸露，**不跟宿主变**：',
    '',
  ]
  if (withFiles) {
    lines.push(
      '- 提到文件的某一行：[decisions.md:11](../docs/decisions.md#L11)——行号写成 `#L` 加行号，' +
        '没有具体行号时省掉 `#L` 那一截。')
  }
  if (withCitations) {
    lines.push(
      '- 引用 md 文档的章节：[working-discipline · §5.2 模型档位](../working-discipline/SKILL.md#52-模型档位)' +
        '（三档模型分别什么时候用）——`#` 后接标题锚点。')
  }
  lines.push(
    '- 相对路径够不着的本机文件（另一个仓库、家目录下的笔记）写成 inline code 路径，不套链接：别人的机器上本来就没有它。',
    '',
    '理由：文档 commit 之后会被别人、别的机器、GitLab 网页读到，本机绝对路径在那些地方是死链，' +
      '而死链不报错；VS Code 的 markdown 预览还把 `file:` 判为非法链接、整条原样吐成纯文本。')
  if (withCitations) {
    lines.push(
      '',
      '**锚点由标题原文算出**，三步：转小写 → 删去标点 → 空格转 `-`。两个坑：' +
        '中文标点（`、`「」（））**直接消失且不留分隔符**，' +
        '`## 五、Agent 工具派发子代理` 的锚点是 `#五agent-工具派发子代理`（「五」与「agent」直接粘连，' +
        '唯一那个 `-` 来自原文里真实存在的空格）；' +
        '链接标签里的 `§5.2` 这类前缀**不进锚点**，锚点只认标题原文。')
  }
  return lines
}

const VERBATIM_LINE =
  '以下场合路径与引用按原样写，不套本规约：代码块与命令行内部、commit message、代码与注释、' +
  '派给子代理的 prompt、提交给外部系统的内容（工单/评论/消息）、不在本机的路径' +
  '（他人仓库、报错原文、纯举例）。'

// ── Claude Code 宿主 ────────────────────────────────────────────

function buildGuidance(spec, opts) {
  const lines = [TITLE]

  if (opts.files) {
    lines.push(
      '',
      '## 对话正文：提到本机文件就给链接',
      '',
      '对话正文每提到一个本机文件，就给一个链接：' + spec.sample + '。' +
        '**方括号、圆括号、整条链接都直接裸露在正文里，外面不套反引号**；' +
        spec.shape + '。',
      '',
      '**四种漏套，命中任一种都等于没给链接**：只写文件名（`decisions.md`）、写成裸 ' +
        '`path/to/file.ext:130`、把路径包成 inline code、**把整条链接外面再套一层反引号**。' +
        '第四种最像「已经写好了」，实际最坏——反引号一包就成了 code span，markdown 不再' +
        '产生 link 节点，终端拿不到 URL、不发 OSC 8，点不动。' +
        'inline code 只留给落点还没定的新文件。',
      '',
      ...spec.rules,
      '- 标签默认写 `文件名:行号`；同名文件多处出现、或需表明模块归属时换成' +
        '相对仓库根路径加行号。',
      '- 一句话提到三个文件就给三个链接。表格单元格、列表项、四要素的「现场证据」段、' +
        '转述子代理回执的那几行，都是对话正文，照套。',
      '',
      '判据：你 Read/Edit/Grep/ls 见过、或工具结果里出现过的文件 = 存在，套链接。' +
        '拿不准存在性时先 `ls` 或 `Grep` 确认再写，确认不到才退回 inline code' +
        '——不编造绝对路径。',
      '',
      '与 devkit-discipline 3.3 四要素的关系：它要的 `path/to/file.ext:行号` 由链接标签与行号' +
        '一并承载，套成链接同时满足两边；写成裸路径只满足它、漏了本条。',
    )
  }

  if (opts.citations) {
    lines.push(
      '',
      ...citationSection(
        '对话正文里引用章节时，链接形态与本机文件链接相同，标签写「文件名 · 标题原文」，' +
          '链接后紧跟括注提要：' + spec.citeSample + '。'),
    )
  }

  lines.push('', ...persistedSection(opts.files, opts.citations), '', VERBATIM_LINE)
  return lines.join('\n')
}

// ── Codex 宿主 ──────────────────────────────────────────────────
//
// 与 buildGuidance() 分开写而不是往里塞分支：Claude 那份的骨架（四种漏套、「不套反引号」）
// 在 Codex 下全部反过来，共用骨架只会让两边互相拉扯。共享的只有章节引用四件事与落盘 md 那一轨。
function buildCodexGuidance(opts) {
  const lines = [TITLE + ' · Codex']

  if (opts.files) {
    lines.push(
      '',
      '## 对话正文：本机文件路径写成 inline code',
      '',
      '对话正文每提到一个本机文件，就把路径单独写成一段 inline code：`src/app.ts:42`。' +
        'Codex 只把 inline code 里的路径渲染成可点击；markdown 链接在 Codex 里显示成' +
        '「标签 (路径)」纯文本，点不动。',
      '',
      '- 仓内文件写**相对仓库根**的路径，如 `plugins/x/hooks/guard.js:42`；仓外文件写以斜杠开头的' +
        '绝对路径，如 `/Users/me/notes/todo.md:3`。',
      '- 行号跟在 `:` 后面（可再跟 `:列号`），只写一个起始行，不写行号范围；整个文件没有具体行号时' +
        '只写路径。',
      '- 一段 inline code 只放一条路径，路径前不加 `file://`、`vscode://`、`https://` 这类 URI 前缀，' +
        '外面不包 markdown 链接。',
      '- 一句话提到三个文件就写三段。表格单元格、列表项、四要素的「现场证据」段、' +
        '转述子代理回执的那几行，都是对话正文，照写。',
      '',
      '判据：你读过、搜过、列过目录、或工具结果里出现过的文件 = 存在，照上面写。' +
        '拿不准存在性时先 `ls` 确认；确认不到就只写文件名，不编造路径。',
      '',
      '与 devkit-discipline 3.3 四要素的关系：它要的 `path/to/file.ext:行号` 正是这个形态，' +
        '写一次同时满足两边。',
    )
  }

  if (opts.citations) {
    lines.push(
      '',
      ...citationSection(
        '对话正文里引用章节时，路径照上面写成 inline code，章节标题原文与提要写在 inline code 外面：' +
          '`skills/working-discipline/SKILL.md:128`（§5.2 模型档位：三档模型分别什么时候用）。'),
    )
  }

  lines.push('', ...persistedSection(opts.files, opts.citations), '', VERBATIM_LINE)
  return lines.join('\n')
}

function readStdin() {
  try {
    return fs.readFileSync(0, 'utf8')
  } catch {
    return ''
  }
}

function isOff(v) {
  const flag = (v || '').toLowerCase()
  return flag === 'off' || flag === '0' || flag === 'false'
}

function main() {
  const opts = {
    files: !isOff(process.env.CLICKABLE_PATHS),
    citations: !isOff(process.env.READABLE_CITATIONS),
  }
  if (!opts.files && !opts.citations) process.exit(0)

  let payload = {}
  try {
    payload = JSON.parse(readStdin()) || {}
  } catch {
    payload = {}
  }
  const event = payload.hook_event_name || ''

  if (!ALLOWED_EVENTS.has(event)) {
    process.exit(0)
  }

  const form = pickInlineForm(detectHost(process.env, payload), process.platform)
  const prompt = form === 'codex-inline'
    ? buildCodexGuidance(opts)
    : buildGuidance(inlineSpec(form), opts)

  const output = {
    hookSpecificOutput: {
      hookEventName: event,
      additionalContext: prompt,
    },
  }

  process.stdout.write(JSON.stringify(output) + '\n')
  process.exit(0)
}

main()
