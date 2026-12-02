# devkit-second-opinion

**旁审**：主模型把当前对话或一个问题交给宿主以外的 CLI，请它只读作答，再把意见带回本对话逐条表态。
**宿主**指当前在跑的 Claude Code 或 Codex。旁审方不会是宿主自己：Claude Code 下请 `codex` `agy` `omp`，Codex 下请 `agy` `claude` `omp`。

术语定义以仓库根目录 `CONTEXT.md` 的「旁审」一节为准。

## 怎么用

用自然语言说即可，例如：

- 「让 agy 看看这个方案」
- 「找 codex 和 omp 挑挑刺」
- 「这两个方案让别的模型帮着拍板」
- 「几家并行分析一下这个 bug 的根因」

也可以直接调 `/devkit-second-opinion:second-opinion`。

## 五种模式

| 模式 | 用户的说法 | 旁审方拿到什么 | 没点名时请谁 |
|---|---|---|---|
| 审议 | 审一下、看看对不对 | 最近 5 轮对话原文 + 焦点 + 主模型结论 | 一家：Claude Code 下 agy，Codex 下 claude |
| 挑刺 | 挑刺、找毛病 | 同审议 | 同审议 |
| 决策 | 帮着拍板、选哪个 | 只有中立陈述：问题、约束、已知事实、仓库路径、选项 | 同审议 |
| 并行分析 | 几家各自分析 | 只有中立陈述 | 宿主以外的三家全部 |
| 自由指令 | 其它具体要求 | 同审议；说「独立」「盲审」时只给中立陈述 | 同审议 |

**为什么决策和并行分析不给对话**：旁审方看了主模型的推理，容易顺着它走，独立性就没了。
这两种模式只给主模型写的中立陈述，脚本会扫倾向词（我认为、我建议、推荐、倾向、更好、显然、最佳、首选、结论是），命中就打回重写。

旁审方之间互相看不到对方的输出。

## 一次旁审怎么走

1. `prepare`：脚本在系统临时目录下建运行目录，按模式写好待填的输入骨架。
2. 主模型填输入：焦点和结论，或中立陈述。
3. `run`：脚本校验输入、拼提示词，调旁审方，每家结果写成 `<cli>.md`。Claude Code 下每家派一个子代理并发跑，界面上能逐家看到进度，全部回来后主模型再读原文；Codex 下前台一次跑完。
4. 主模型读原文，每家一张表逐条表态：采纳、部分采纳或不采纳，附理由与原文链接。没答出来的单列一行并写原因。

某家没装、超时（默认 300 秒）或报错时，那家记「没答出来：原因」并附报错原文，其余照常交付；全部失败才整体报错。不会自动换别家补位。

## 前置条件

- Python 3（脚本依次试 `python3`、`python`、`py -3`）。
- 至少装了一家旁审方 CLI，并已登录可用：`codex`、`agy`、`omp`、`claude`。
- 对话记录：Claude Code 下按环境变量 `CLAUDE_CODE_SESSION_ID` 找 `~/.claude/projects/*/<id>.jsonl`；Codex 下按 `CODEX_THREAD_ID` 找 `~/.codex/sessions/**/rollout-*-<id>.jsonl`。找不到时，审议类改用主模型写的转述，结果标「上下文为主模型转述」。

## 只读手段与权限

各家都按不弹权限确认的方式运行，能硬限制只读的用硬限制：

| 旁审方 | 调用方式 | 只读 |
|---|---|---|
| codex | `codex exec -s read-only --ephemeral -o <文件> -`，提示词走 stdin | 硬只读：沙箱 |
| claude | `claude -p --permission-mode bypassPermissions --tools Read,Grep,Glob --strict-mcp-config` | 硬只读：内置工具白名单，且不加载任何 MCP server |
| omp | `omp -p --no-session --no-tools --tools read,grep,glob` | 硬只读：`--no-tools` 让它只加载白名单里的内置工具，不加载 MCP、扩展与自定义工具 |
| agy | `agy --dangerously-skip-permissions --add-dir <仓库> --print=<提示词>` | **软只读**：只靠提示词约束 |

**agy 是软只读**。脚本在调用前后各取一次 `git status --porcelain`，有变化时在 `<cli>.md` 与汇总里警告，但不回滚，也不能确定是谁改的——旁审在跑时主模型自己改文件、或同时在跑的另一家旁审方写了文件，都会触发这条警告。

claude 与 omp 的白名单只限制工具，插件 hook 等其它加载项未逐一核实。

## 环境变量

| 变量 | 作用 | 默认 |
|---|---|---|
| `SECOND_OPINION_<CLI>_MODEL` | 指定某家的模型，如 `SECOND_OPINION_AGY_MODEL=gemini-4-neon-high` | codex `gpt-6.2-astra`，agy `gemini-4-neon-xhigh`；omp、claude 不传，用各家 CLI 自己的配置 |
| `SECOND_OPINION_<CLI>_EFFORT` | 指定某家的思考等级 | `max`（codex 写成 `-c model_reasoning_effort="max"`，omp `--thinking max`，claude `--effort max`）；agy 不传，见下 |
| `SECOND_OPINION_TIMEOUT` | 单家超时秒数 | `300` |

`<CLI>` 取 `CODEX`、`AGY`、`OMP`、`CLAUDE`。

agy 的模型把思考等级写在模型名里（`agy models` 列出 `gemini-4-neon-xhigh`「Gemini 4 Neon (XHigh)」等），默认模型已是 neon 最高档，所以默认不传 `--effort`（2026-12-02 实测：同时传会报 `conflicts with --effort=max`）。只有设了 `SECOND_OPINION_AGY_EFFORT` 才传；被拒时脚本去掉 `--effort` 重跑一次，并在结果里注明。

codex 另有 `ultra` 档（模型表原文「Maximum reasoning with automatic task delegation」），多出的是自动派子任务，旁审不用，默认停在 `max`。

## 结果放在哪

`<系统临时目录>/second-opinion/<会话 id>/<时间>-<模式>/`，不写进用户仓库：

| 文件 | 内容 |
|---|---|
| `meta.json` | 模式、宿主、会话 id、仓库目录、对话记录路径 |
| 输入文件 | `focus.md` `conclusion.md` `statement.md` `instruction.md` `format.md` `brief.md`，按模式取用 |
| `prompt.md` | 实际发给旁审方的提示词全文 |
| `<cli>.md` | 每家的原文，或「没答出来：原因」与报错原文 |
| `summary.md` | 各家状态汇总；只有一次 `run` 请了多家时才写（Claude Code 下每家一个子代理各跑一次，不写，git status 警告写进各家的 `<cli>.md`） |

## 已知限制

- **Codex 宿主下未实测**：后台运行后能否叫醒会话、`CODEX_THREAD_ID` 是否存在，都还没在真实 Codex 会话里验证。SKILL.md 让 Codex 下前台运行。
- 只管用户主动发起的旁审。devkit-discipline 回合末的自动事实审查是另一套，两者不共用代码。
- Windows 未实测。
- 除 codex 外，提示词按命令行参数传入。对话记录预算按字符计（约 40000），中文按 UTF-8 约 120KB：macOS 实测可用，Linux 单个参数上限约 128KB、Windows 整条命令约 32K 字符，可能超限。
- Claude Code 下每家一个子代理，2026-12-02 实测每个子代理约耗 5 万 token（子代理自身的系统提示与工具定义，只跑 1 次 Bash），换来界面上逐家可见的进度。
- 默认模型按本机 2026-12-02 的可用列表定。中转或 CLI 换了模型名，用 `SECOND_OPINION_<CLI>_MODEL` 覆盖。
- omp 本机配置的中转未登记 `gpt-6.2-astra`（报 `Model not found`），`gpt-6-astra` 中转无可用通道（503），所以 omp 沿用自己的配置。

## 组件

| 路径 | 作用 |
|---|---|
| `skills/second-opinion/SKILL.md` | 五步流程与表态格式 |
| `skills/second-opinion/scripts/second_opinion.py` | `prepare` / `check` / `run` 三个子命令 |
| `skills/second-opinion/templates/` | 四种模式的任务与输出格式、输入骨架 |
| `skills/second-opinion/tests/` | 单测，`unit-tests.json` 登记 |
