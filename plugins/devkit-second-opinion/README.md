# devkit-second-opinion

**旁审**：主模型把当前对话或一个问题交给宿主以外的 CLI，请它只读作答，再把意见带回本对话逐条表态。
**宿主**指当前在跑的 Claude Code 或 Codex。旁审方不会是宿主自己。已适配 `codex` `agy` `omp` `claude` 四家，默认请哪几家由[配置](#配置)决定。

**证伪模式**：一个结论交出去之前，把它拆成关键断言，改写成不带答案的「盲问」，交给看不到原稿证据的证伪者从源头独立推一遍；推出来不一样就改稿，两轮还证不实就交给人拍板。证伪者默认是宿主自己派的同模型子代理，也可以指定宿主以外的某家 CLI。

术语定义以仓库根目录 `GLOSSARY.md` 的「旁审」一节为准。

## 怎么用

用自然语言说即可，例如：

- 「让 omp 看看这个方案」
- 「找 codex 和 omp 挑挑刺」
- 「这两个方案让别的模型帮着拍板」
- 「几家并行分析一下这个 bug 的根因」
- 「这个结论证伪一下再给我」「独立复核这个结论」，或在提示里写 `ultraverify`（走证伪模式）

也可以直接调 `/devkit-second-opinion:second-opinion`。

## 五种模式

| 模式 | 用户的说法 | 旁审方拿到什么 | 没点名时请谁 |
|---|---|---|---|
| 审议 | 审一下、看看对不对 | 最近 5 轮对话原文 + 焦点 + 主模型结论 | 配置里启用的、宿主以外的全部 |
| 挑刺 | 挑刺、找毛病 | 同审议 | 同审议 |
| 决策 | 帮着拍板、选哪个 | 只有中立陈述：问题、约束、已知事实、仓库路径、选项 | 同审议 |
| 并行分析 | 几家各自分析 | 只有中立陈述 | 同审议 |
| 自由指令 | 其它具体要求 | 同审议；说「独立」「盲审」时只给中立陈述 | 同审议 |

点了名就只请点名的那几家，点一家就只请一家；没在配置里启用的也可以点名。

**为什么决策和并行分析不给对话**：旁审方看了主模型的推理，容易顺着它走，独立性就没了。
这两种模式只给主模型写的中立陈述，脚本会扫倾向词（我认为、我建议、推荐、倾向、更好、显然、最佳、首选、结论是），命中就打回重写。

旁审方之间互相看不到对方的输出。

## 证伪模式

**它解决什么**：普通审查核对的是起草者给的出处，审查者看到的证据和起草者一样多，也就跟着起草者在同一层停下。
实例：起草者读到 Service 层，判断「重新发起会删掉全部评估关系」；审查者打开同一段 Service 代码，对得上，放行。真正执行的 SQL 里还有一个 `relation_type != 1` 条件，自评其实不删。两个人都没读到那一层。

**什么时候走**：用户说「证伪一下」「独立复核这个结论」「从头核一遍再给我」或写 `ultraverify`；或者 AI 要交付删除覆盖类、全称否定类、缺陷还是设计、修复是否已上线这类说错代价大的结论。

**流程**（全文在 `skills/second-opinion/references/falsify.md`）：

1. 把原稿拆成断言，挑出高风险的，一轮最多 5 条；
2. 改写成盲问，不带答案、不带原稿出处；
3. 派证伪者独立作答，答案要带出处，答不出写卡点。默认是同模型子代理；用户点名或调用方指定某家 CLI 时，走本插件的 `free --blind` 通道，失败就回落到子代理；
4. 逐条比对，判绿、红、疑红、灰。与原稿冲突的先亲读证伪者的出处再判，读不完记疑红并按红处理；灰的改成条件式；
5. 全部处理完就停止；新加了高风险断言就再跑一轮；跑满 2 轮仍有红就升级给人拍板。

每一轮的盲问、作答、判定都留在运行目录 `${CLAUDE_JOB_DIR:-$TMPDIR}/second-opinion-falsify/<时间>/` 里。
证伪不替代审查：审查查「出处对不对得上」，证伪查「不看出处能不能推出同一个结论」，两者叠加。别的 skill 要接入时，照 `falsify.md` 的「从另一个 skill 接进来」一节写。

## 一次旁审怎么走

1. `prepare`：脚本在系统临时目录下建运行目录，按模式写好待填的输入骨架。
2. 主模型填输入：焦点和结论，或中立陈述。
3. `run`：脚本校验输入、拼提示词，调旁审方，每家结果写成 `<cli>.md`。Claude Code 下每家派一个子代理并发跑，界面上能逐家看到进度，全部回来后主模型再读原文；Codex 下前台一次跑完。
4. 主模型读原文。旁审方列了「[缺证据]」（要靠日志、服务状态、配置中心、数据库这类运行时证据才判得准的地方）时，主模型用宿主自己的工具只读补查，写进 `evidence.md`，再用 `followup` 续接那几家的首轮会话复核，结果写成 `<cli>.round2.md`。默认补一轮。
5. 主模型每家一张表逐条表态：采纳、部分采纳或不采纳，附理由与原文链接。没答出来的单列一行并写原因。

**为什么要主模型补查**：旁审方只能读仓库文件，宿主里装的内部查询工具它们用不上，脚本截取的对话记录也只带工具调用的命令、不带输出。给旁审方开 shell 和联网能让它们自己查，但会把凭据和线上访问交给第三方模型，宿主里拦高风险命令的 hook 对它们也不生效，所以不开。

某家没装、超时（默认 1800 秒，即 30 分钟）或报错时，那家记「没答出来：原因」并附报错原文，其余照常交付；全部失败才整体报错。报错像登录失效、订阅过期或模型不可用时，原因里会写明怎么处理：重新登录、换模型，或去哪份配置里停用它。不会自动换别家补位。

## 前置条件

- Python 3（脚本依次试 `python3`、`python`、`py -3`）。
- 至少装了一家旁审方 CLI，并已登录可用：`codex`、`agy`、`omp`、`claude`。
- 对话记录：Claude Code 下按环境变量 `CLAUDE_CODE_SESSION_ID` 找 `~/.claude/projects/*/<id>.jsonl`；Codex 下按 `CODEX_THREAD_ID` 找 `~/.codex/sessions/**/rollout-*-<id>.jsonl`。找不到时，审议类改用主模型写的转述，结果标「上下文为主模型转述」。

## 只读手段与权限

各家都按不弹权限确认的方式运行，能硬限制只读的用硬限制：

| 旁审方 | 调用方式 | 只读 |
|---|---|---|
| codex | `codex exec -s read-only --json -o <文件> -`，提示词走 stdin；续接 `codex exec resume <id> -o <文件> -` | 硬只读：沙箱。`resume` 没有 `-s` 参数，沿用首轮的 read-only（2026-12-12 实测：日志 `sandbox: read-only`，写文件失败） |
| claude | `claude -p --permission-mode bypassPermissions --tools Read,Grep,Glob --strict-mcp-config --session-id <uuid>`；续接把 `--session-id` 换成 `--resume` | 硬只读：内置工具白名单，且不加载任何 MCP server |
| omp | `omp -p --session-id <uuid> --no-tools --tools read,grep,glob`；续接用同一个 `--session-id` | 硬只读：`--no-tools` 让它只加载白名单里的内置工具，不加载 MCP、扩展与自定义工具 |
| agy | `agy --dangerously-skip-permissions --add-dir <仓库> --output-format json --print=<提示词>`；续接加 `--conversation <id>` | **软只读**：只靠提示词约束 |

**agy 是软只读**。脚本在调用前后各取一次 `git status --porcelain`，有变化时在 `<cli>.md` 与汇总里警告，但不回滚，也不能确定是谁改的——旁审在跑时主模型自己改文件、或同时在跑的另一家旁审方写了文件，都会触发这条警告。

claude 与 omp 的白名单只限制工具，插件 hook 等其它加载项未逐一核实。

## 配置

`~/.config/devkit/reviewers.json` 决定默认请哪几家外部 AI、用什么模型。**订阅到期、换一家、换模型都只改这一份**，不用改插件；devkit-tool 的网页外审读同一份。

```json
{
  "reviewers": ["codex", "omp", "claude"],
  "models": { "codex": "gpt-6.3-astra" },
  "efforts": { "codex": "xhigh" }
}
```

| 键 | 作用 | 省略时 |
|---|---|---|
| `reviewers` | 启用名单，只能取 `codex` `agy` `omp` `claude`。旁审并发请名单里宿主以外的全部；网页外审按顺序逐家试，前一家失败才用下一家 | 四家全启用，顺序 codex、agy、omp、claude |
| `models` | 每家用的模型 | codex `gpt-6.3-astra`，agy `gemini-4-neon-xhigh`，claude `fable`（别名，解析到当前最新的 Fable）；omp 用它自己的配置 |
| `efforts` | 每家的思考等级 | 旁审见下节的默认值；网页外审不传，用各家自己的默认 |

- 文件不存在时全用默认值。写错（JSON 不合法、键名或 CLI 名不认识）时脚本退出码 2 并指出错处，不会悄悄退回默认。
- 改完下一次运行就生效，不用重启会话。环境变量 `DEVKIT_REVIEWERS_CONFIG` 可以指定别的路径。
- 接入这四家以外的 CLI 仍要改插件：各家的参数、输出格式和续接方式都不同，要写适配代码。

## 环境变量

只想临时改一次、或只改旁审不改网页外审时用。优先级：环境变量 > 配置文件 > 内置默认。


| 变量 | 作用 | 默认 |
|---|---|---|
| `SECOND_OPINION_<CLI>_MODEL` | 指定某家的模型，如 `SECOND_OPINION_AGY_MODEL=gemini-4-neon-high` | 取配置文件 |
| `SECOND_OPINION_<CLI>_EFFORT` | 指定某家的思考等级 | 取配置文件；也没写时为 `xhigh`（codex 写成 `-c model_reasoning_effort="xhigh"`，claude `--effort xhigh`）；omp 为 `--thinking max`（它的默认模型没有 xhigh 档，max 当作 xhigh 用）；agy 不传，见下 |
| `SECOND_OPINION_TIMEOUT` | 单家超时秒数 | `1800` |

`<CLI>` 取 `CODEX`、`AGY`、`OMP`、`CLAUDE`。

agy 的模型把思考等级写在模型名里（`agy models` 列出 `gemini-4-neon-xhigh`「Gemini 4 Neon (XHigh)」等），默认模型已是 neon 的 xhigh 档，所以默认不传 `--effort`（2026-12-02 实测：同时传会报 `conflicts with --effort=max`）。只有设了 `SECOND_OPINION_AGY_EFFORT` 或配置里的 `efforts.agy` 才传；被拒时脚本去掉 `--effort` 重跑一次，并在结果里注明。

codex 另有 `ultra` 档（模型表原文「Maximum reasoning with automatic task delegation」），多出的是自动派子任务，旁审不用；默认取 `xhigh`，要更高设 `SECOND_OPINION_CODEX_EFFORT=max`。

## 结果放在哪

`<系统临时目录>/second-opinion/<会话 id>/<时间>-<模式>/`，不写进用户仓库：

| 文件 | 内容 |
|---|---|
| `meta.json` | 模式、宿主、会话 id、仓库目录、对话记录路径 |
| 输入文件 | `focus.md` `conclusion.md` `statement.md` `instruction.md` `format.md` `brief.md`，按模式取用 |
| `prompt.md` | 实际发给旁审方的提示词全文 |
| `<cli>.md` | 每家的原文，或「没答出来：原因」与报错原文 |
| `summary.md` | 各家状态汇总；只有一次 `run` 请了多家时才写（Claude Code 下每家一个子代理各跑一次，不写，git status 警告写进各家的 `<cli>.md`） |
| `sessions/<cli>.json` | 答出来的那家的会话 id 与已跑轮次，`followup` 据此续接 |
| `evidence.md` | 主模型补查的运行时证据，`followup` 发给旁审方 |
| `<cli>.round<N>.md`、`<cli>.round<N>.prompt.md` | 续接第 N 轮的原文与提示词；一次 `followup` 请了多家时另写 `summary.followup.md` |

## 已知限制

- **Codex 宿主下未实测**：后台运行后能否叫醒会话、`CODEX_THREAD_ID` 是否存在，都还没在真实 Codex 会话里验证。SKILL.md 让 Codex 下前台运行。
- 旁审只管用户主动发起的；证伪模式可以由 AI 在交付高代价结论前自行走。devkit-discipline 回合末的自动事实审查是另一套，与两者都不共用代码。
- Windows 未实测。
- **旁审会话留在各家 CLI 的默认会话存储里**（为了能续接，0.6.0 起不再加 `--ephemeral` / `--no-session-persistence` / `--no-session`）：claude 的旁审会话会出现在你在该仓库的 `claude --resume` 列表里，codex、omp、agy 的会话列表里也会多出来。用户 2026-12-12 拍板接受，按需用各家自己的会话管理命令清理。
- 续接时历史整段重发：2026-12-12 实测 agy 第 2 轮输入 token 26747，是第 1 轮 13215 的约 2 倍。续接省的是旁审方重读仓库和重新推理，不是 token。
- 除 codex 外，提示词按命令行参数传入。对话记录预算按字符计（约 40000），中文按 UTF-8 约 120KB：macOS 实测可用，Linux 单个参数上限约 128KB、Windows 整条命令约 32K 字符，可能超限。
- Claude Code 下每家一个子代理，2026-12-02 实测每个子代理约耗 5 万 token（子代理自身的系统提示与工具定义，只跑 1 次 Bash），换来界面上逐家可见的进度。
- 默认模型按本机可用列表定（codex 为 2026-12-13，其余为 2026-12-11）。中转或 CLI 换了模型名，在配置的 `models` 里改。
- omp 本机配置的中转未登记 `gpt-6.2-astra`（报 `Model not found`），`gpt-6-astra` 中转无可用通道（503），所以 omp 沿用自己的配置（本机为 `kimi-k3.1-pro`）。`omp models` 里该模型的思考档只列 low、high、max，没有 xhigh，所以 omp 默认传 `--thinking max`。

## 组件

| 路径 | 作用 |
|---|---|
| `skills/second-opinion/SKILL.md` | 旁审的五步流程与表态格式；证伪模式的入口 |
| `skills/second-opinion/references/falsify.md` | 证伪模式的流程、调用方契约、证伪者与审查者的派发模板，只在走证伪模式时读 |
| `skills/second-opinion/scripts/second_opinion.py` | `prepare` / `check` / `run` / `followup` 四个子命令 |
| `skills/second-opinion/scripts/reviewers_config.py` | 读用户配置；与 devkit-tool 的 `tech-doc` 下那份逐字一致，改一份要同步另一份 |
| `skills/second-opinion/templates/` | 四种模式的任务与输出格式、输入骨架 |
| `skills/second-opinion/tests/` | 单测，`unit-tests.json` 登记 |

## 版本变更

### 0.7.0

用户 2026-12-23 拍板（spec D32）：默认请哪几家、顺序与模型移到用户配置 `~/.config/devkit/reviewers.json`，与 devkit-tool 的网页外审共用。

- 没有配置文件时：Claude Code 下默认名单不变；Codex 下仍是 agy、omp、claude 三家，只是顺序变了。
- 证伪者可以指定任意一家已适配的 CLI，原来只有 agy 和 codex。
- 某家登录失效、订阅过期或模型不可用时，结果里直接写明怎么处理。

### 0.6.0

用户 2026-12-12 拍板（spec D29、D30）：

- 提示词要求旁审方把「要靠运行时证据才判得准」的地方单列成 `[缺证据]` 行；SKILL.md 第 3 步要求主模型把已查到的运行时证据写进材料，第 5 步先补查缺证据、续接复核，再表态。
- 新增 `followup` 子命令：续接首轮会话，把 `evidence.md` 发给旁审方复核，结果写 `<cli>.round<N>.md`，首轮结果不覆盖。
- 各家改为保留会话：codex 去掉 `--ephemeral`、加 `--json` 取会话 id；claude 去掉 `--no-session-persistence`、用 `--session-id`；omp 去掉 `--no-session`、用 `--session-id`；agy 改 `--output-format json` 取 `conversation_id`。

### 0.4.0

用户 2026-12-10 拍板：`devkit-ultraverify` 插件并入本插件，成为 second-opinion 技能的证伪模式，`devkit-ultraverify` 插件删除。

- 新增 `skills/second-opinion/references/falsify.md`：合并了原 ultraverify 的五步流程、调用方契约（`contract.md`）和派发模板（`prompts.md`）。调用方接口不变（`input.md` 各项、「停止 / 升级」结论），接入时加载的 skill 从 `devkit-ultraverify:ultraverify` 改为 `devkit-second-opinion:second-opinion` 的证伪模式。
- 证伪者路由从「子代理或 agy」放宽为「子代理（默认）、agy 或 codex」，外部 CLI 走本插件的 `free --blind`，并明确要写 `instruction.md`、用 `--cwd` 指向源头仓库。
- 运行目录从 `ultraverify/` 改为 `second-opinion-falsify/`。
- 原插件的关键词 hook（提示里写 `ultraverify` 就注入）不迁移：子代理通知里出现这个词时会误触发。`ultraverify` 改为写进 skill 的触发短语。
- SKILL.md 的 description 与 when_to_use 加入证伪触发短语，删去「同模型子代理独立复核走 ultraverify」。
