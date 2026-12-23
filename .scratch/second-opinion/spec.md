# devkit-second-opinion：旁审插件

Status: 已实现 0.1.0（2026-12-01），Codex 宿主侧待实测

术语以仓根 `CONTEXT.md` 的「旁审」一节为准：旁审、主模型、宿主、旁审方、旁审模式、上下文隔离、中立陈述。

## 已拍板（2026-12-01，用户「全部按照建议」+ 两条改写）

| # | 决定 | 依据 |
|---|---|---|
| D1 | 用户原话「调用codex arg omp等第三方cli 工具」里的 arg 指 `agy`（本机 `command -v arg` 无输出、`type arg` 报 `arg not found`） | 第 1 轮 Q1 |
| D2 | 插件名 `devkit-second-opinion`，中文概念名「旁审」 | 第 1 轮 Q2 |
| D3 | 只做 skill，由用户的话触发，不加 hook | 第 1 轮 Q3 |
| D4 | 四个旁审模式：审议 / 决策 / 挑刺 / 并行分析，各一份提示词模板与输出格式；另允许自由指令 | 第 1 轮 Q5 |
| D5 | 旁审方一律只读：可读仓库，不可写文件 | 第 1 轮 Q6 |
| D6 | 旁审方后台运行，多家并发，跑完叫醒主模型；结果落盘 | 第 1 轮 Q7 |
| D7 | 意见回来后主模型逐条表态采纳 / 不采纳并给理由，附旁审原文链接；不得不说明就丢弃某条 | 第 1 轮 Q8 |
| D8 | 只管用户主动发起；不改 devkit-discipline 的回合末自动事实审查（它也调 agy，代码各一份） | 第 1 轮 Q10 |
| D9 | 双宿主，只请宿主以外的 CLI：Claude Code 下 codex / agy / omp；Codex 下 agy / claude / omp。用户原话「codex里面的插件应该是相反的，支持 agy cc omp」 | 第 1 轮 Q9（用户改写） |
| D10 | 上下文按模式区分（用户原话「并行分析类的应该要保证完全的上下文隔离，避免影响他们的独立性。有些结论审议/挑刺类的则需要给足上下文」），见下表 | 第 1 轮 Q4（用户改写）+ 第 2 轮 Q1、Q3 |
| D11 | 隔离类模式的中立陈述由主模型按模板写（问题 / 约束 / 已知事实 / 仓库路径四栏），脚本扫倾向词（如「我认为」「推荐」「应该」）命中即打回 | 第 2 轮 Q2；**第 4 轮 Q2 改**：词表去掉「应该」，现行词表：我认为、我建议、推荐、倾向、更好、显然、最佳、首选、结论是 |
| D12 | Codex 宿主下先实测能否定位当前会话记录；定位不到时，审议与挑刺退回主模型写的详细简报，旁审结果标注「上下文为主模型转述」 | 第 2 轮 Q4 |
| D13 | 审议 / 挑刺的对话记录：最近 5 轮问答，用户原话与助手最终回复全文保留，工具调用只留一行摘要，总预算约 40000 字符，超了从最早一轮丢 | 第 3 轮 Q1 |
| D14 | （已被 D27 覆盖）并行分析用户没点名时，请宿主以外的三家全部 | 第 3 轮 Q2 |
| D15 | （已被 D27 覆盖）审议 / 挑刺 / 决策用户没点名时默认只请一家：Claude Code 下 agy，Codex 下 claude；点名了按点名，可多家 | 第 3 轮 Q3 |
| D16 | 旁审原文存系统临时目录，按会话与时间分子目录；不写进用户仓库 | 第 3 轮 Q4 |
| D17 | 某家未装 / 超时 / 报错：该家写「没答出来：原因」附报错原文，其余照常交付；全部失败才整体报错；不自动补位；单家默认超时 300 秒 | 第 3 轮 Q5 |
| D18 | 自由指令默认给足上下文（同审议）；用户说「独立」「盲审」时改隔离 | 第 3 轮 Q6 |
| D19 | （已被 D25 覆盖）模型沿用各家 CLI 自己的配置；思考等级默认 high（用户原话「思考登记默认开到high，各家应该都支持这个等级」）；两项都可按家用环境变量覆盖 | 第 3 轮 Q7（用户改写） |
| D20 | Codex 宿主下能否后台运行并叫醒主模型，实现时实测；不行再回来问是否改前台等待 | 第 3 轮 Q8 |
| D21 | 四模式固定逐条输出格式（审议 [同意/有保留/反对]、挑刺 [严重/一般/轻微]、决策 选择/置信度/理由/改选条件、并行分析 结论/依据/不确定处），每条带依据 path:行号 或「未查证」；自由指令沿用审议输入 | 第 4 轮 Q1 |
| D22 | 中立陈述倾向词表去掉「应该」（覆盖 D11 的举例） | 第 4 轮 Q2 |
| D23 | 主模型表态：每家一张表（# / 意见摘要 / 表态 采纳·部分采纳·不采纳 / 理由），表头附原文链接；没答出来的单列；采纳致结论改变时写更正块；决策模式加一行各家选择与主模型推荐对照 | 第 4 轮 Q3 |
| D24 | 各家默认不弹权限（用户原话「各家默认开启 bypass permission，避免出现权限问题」），但能硬只读的保持硬只读：claude `--permission-mode bypassPermissions` + 读工具白名单；omp 读工具白名单；codex 保留 `-s read-only`（exec 本就不弹审批）；agy `--dangerously-skip-permissions`，只靠提示词约束（软只读，skill 里写明） | 第 4 轮 Q4（用户新增） |
| D25 | 默认模型与思考等级（**覆盖 D19**）：codex `gpt-6.2-astra` + `max`；agy `gemini-4-neon-xhigh`，不传 `--effort`；omp 沿用自己的配置（本机 `kimi-k3.1-pro`）+ `--thinking max`；claude 模型沿用配置 + `--effort max`。仍可按家用环境变量覆盖。用户原话「默认都选择旗舰模型 比如 gpt-6.2-astra agy 调用 neon 思考等级默认 最高级」 | 2026-12-02 Q1-a |
| D26 | Claude Code 宿主下每家派一个子代理（`Explore` + `sonnet`，名字 `sonnet-second-opinion-<cli>`）前台跑单家 `run`，子代理只回退出码与 `<cli>.md` 路径，主模型亲自读原文；覆盖 D6 在 Claude Code 下的「一个后台 Bash」写法。用户原话「希望使用subagent的明确方式呈现 而不是通过异步执行的方式」 | 2026-12-02 Q2-b |
| D27 | 用户没点名时任何模式都请宿主以外的全部三家；点了名只请点名的（可只点一家）。**覆盖 D14、D15**。起因：2026-12-04 一次自由指令只请了 agy、且 agy 超时，整轮无意见。用户原话「我希望默认改成三家并行，除非我特别点名某一个」 | 2026-12-04 用户拍板 |
| D28 | 默认思考等级由 max 改为 xhigh，各家默认用旗舰模型（**覆盖 D25 的等级与 claude 模型**）：codex `gpt-6.2-astra` + `xhigh`；agy `gemini-4-neon-xhigh`（等级在模型名里，不传 `--effort`）；claude `--model fable`（2026-12-11 实测解析到 `claude-fable-5-2`）+ `--effort xhigh`；omp 仍沿用自己的配置（本机 `kimi-k3.1-pro`）+ `--thinking max`（该模型无 xhigh 档，用户 2026-12-11 拍板「omp 默认max 按照xhigh来」，即 max 当作 xhigh 档）。用户原话「思考强度默认调整成xhigh，模型都使用旗舰模型」 | 2026-12-11 用户拍板 |
| D29 | 旁审方缺运行时证据（日志、服务状态、配置中心、数据库）时，由主模型取证喂给它：首轮材料写入已查到的证据（命令或入口 · 查询时刻 · 输出摘录）；提示词要求旁审方单列 `[缺证据]` 行；主模型补查写 `evidence.md`，续接首轮会话复核一轮。**不给旁审方开 shell 与联网**（维持 D5、D24）：开了会把凭据与线上访问交给第三方模型，宿主的安全确认 hook 对第三方 CLI 不生效。起因：用户问「只在 cc 中安装的工具是否应通知给第三方 agent」；读码确认对话截取丢弃 tool_result、claude/omp 无 shell | 2026-12-12 用户选 a（jev 同选 a，置信度 0.97） |
| D30 | 续接用的会话写进各家 CLI 默认存储，工作目录仍为用户仓库（接受 claude 旁审会话出现在该仓 `claude --resume` 列表里）：codex 去 `--ephemeral` 加 `--json`、claude 去 `--no-session-persistence` 加 `--session-id`、omp 去 `--no-session` 加 `--session-id`、agy 改 `--output-format json`。未选：claude/omp 会话改放运行目录（a）、不续接而重开会话（c） | 2026-12-12 用户选 b（jev 选 a，置信度 0.31） |
| D31 | codex 默认模型改为 `gpt-6.3-astra`（**覆盖 D28 的 codex 模型**，等级仍 `xhigh`）；模型名继续写死在脚本里、换代时手动改常量并发版，不改成跟随各 CLI 自己的配置。未选：codex、agy 不传模型名而跟随 CLI 配置（a，本机 `~/.codex/config.toml` 为 `gpt-6.2-sol`，会降档）、只靠环境变量覆盖（c）。2026-12-13 实测 `codex debug models` 列出该模型「Our most capable and intuitive model.」，`-m gpt-6.3-astra` + `xhigh` 7 秒答出 | 2026-12-13 用户选 b（jev 选 a，置信度 0.91） |
| D32 | 默认请哪几家、顺序、模型、思考等级移到用户配置 `~/.config/devkit/reviewers.json`，与 devkit-tool 的网页外审共用；没有文件时用内置默认，写错时报错退出（**覆盖 D27 的「全部三家」为「配置里启用的全部」，覆盖 D31 的「换代时改常量并发版」**）。点名的不受启用名单限制。未选：每个插件一个环境变量（b）、直接删掉 agy（c）。重开条件：要接入 codex、agy、omp、claude 以外的 CLI | 2026-12-23 用户选 a（agy 订阅过期；jev 调用失败，无意见） |

### 各模式给旁审方的上下文（D10）

| 模式 | 对话记录原文（脚本截取，不经主模型改写） | 主模型的问题焦点 | 主模型的结论 / 推荐 | 其它旁审方输出 |
|---|---|---|---|---|
| 审议 | 给 | 给 | 给 | 不给 |
| 挑刺 | 给 | 给 | 给 | 不给 |
| 决策 | 不给 | 写成中立陈述：选项 + 约束 + 事实 | 不给（主模型事后对照呈现） | 不给 |
| 并行分析 | 不给 | 写成中立陈述 | 不给 | 不给 |

## 已核实事实（2026-12-01，三个只读子代理回执，转述，未复核的已标）

### 各旁审方的非交互只读调用

| CLI | 版本 | 调用写法（已实测能跑通的） | 只读手段 | 实测 |
|---|---|---|---|---|
| agy | 1.5.21 | `agy --mode plan --model gemini-4-neon --effort low --output-format text --print-timeout 100s --print=<全文>` | `--mode plan`；提示词必须写成 `--print=`，不走 stdin | 成功，2 秒 |
| omp | 19.4.0 | `omp -p --no-session --tools read,find,grep --thinking low "<提示词>"` | 无只读开关；靠 `--tools` 白名单（本机 approvalMode=yolo，必须加白名单） | 成功，9 秒 |
| claude | 2.1.332 | `claude -p --permission-mode plan --tools Read,Grep,Glob --no-session-persistence --effort low --output-format text "<提示词>"` | `--permission-mode plan` + `--tools` 白名单 | 成功，9 秒 |
| codex | 0.172.0 | `codex exec -s read-only [-m 模型] [-c model_reasoning_effort=…] -`（提示词走 stdin；用参数传时也会等 stdin，spawn 须关 stdin） | `-s read-only` 沙箱 | **失败**：本机中转 `http://127.0.0.1:3000/v1/responses` 报 `401 Unauthorized: Invalid token`，写法本身无误 |

未实测：agy `--mode plan` 能否读 `--add-dir` 内的仓库文件（devkit-discipline 注释称 plan 模式读 add-dir 外文件会被拒、回复变空串，因此它改用 `--dangerously-skip-permissions`，那不是只读）；各家白名单 / plan 模式能否真正拦住写操作；>100KB 长提示词。

### Codex 宿主定位当前会话记录

- hook 输入 JSON 含 `transcript_path`（可为 null）与 `session_id`——据 codex 二进制内嵌 schema。
- 会话文件名 `rollout-<本地时间>-<UUID>.jsonl`，UUID 即会话 id；按 `find ~/.codex/sessions -name "rollout-*-<id>.jsonl"` 定位（日期目录是创建日，跨天须全目录搜）。
- skill 里模型执行的 shell 可能有 `CODEX_THREAD_ID`——仅据二进制字符串推断，**未在真实 Codex 会话里确认**。
- 「取最近修改的 rollout」在多会话并行时会取错，只在单活跃会话时可接受，否则报错不猜。

### 仓内现有截取口径（devkit-discipline `hooks/stop-audit.js`）

读尾 8MB；本轮用户提问截 1500 字，工具调用与结果各截 300 字，助手中间文字丢弃，本轮预算 12000 字符；前 3 轮各取用户提问 600 字、助手最后回复 800 字；超时 300 秒；某路失败写「没答出来：原因」，其余照常交付。叫醒靠 Stop hook 的 `asyncRewake` + 退出码 2，属 hook 机制，skill 用不上；skill 在 Claude Code 下改用 `run_in_background`。

## 待定（第 3 轮及以后）

- 四个模式的提示词模板与输出格式（第 4 轮样例待确认）
- 中立陈述倾向词表（第 4 轮样例待确认）
- 主模型逐条表态格式（第 4 轮样例待确认）
- 实现时实测：agy `--mode plan` 能否读仓库；`CODEX_THREAD_ID` 是否存在；Codex 后台叫醒；各家 high 等级的参数写法（codex 用 `-c model_reasoning_effort="high"`，agy / claude 用 `--effort high`，omp 用 `--thinking high`，均仅据 --help）

## Comments

- 2026-12-01 实现时实测改动（覆盖上表「已核实事实」里的调用写法）：
  - omp 白名单由 `read,find,grep` 改为 `read,grep,glob`：`find` 要 judge 模型，本机 `-p` 报 `Built-in tool unavailable in this session: find`。
  - agy 默认模型拒收 `--effort`（报 `--effort is not supported for the current model`）；脚本遇此报错去掉 `--effort` 重跑一次，结果里注明。agy 模型名自带等级（`agy models` 列出 `gemini-4-neon-high` 等）。
  - codex 本次实测能答（28 秒），先前的 401 已不复现。
  - agy 未加 `--mode plan`（D24 只要求 `--dangerously-skip-permissions`），软只读靠提示词 + 调用前后 `git status` 比对告警。
  - 按审查意见加固：omp 加 `--no-tools`（不加载 MCP / 扩展），claude 加 `--strict-mcp-config`（不加载 MCP）。加固后 claude 61.5 秒、omp 47.2 秒均答出且依据带 path:行号（Codex 宿主模拟，`--host codex`）。
  - agy 的 `--effort` 去掉重跑已走通，但重跑撞 `RESOURCE_EXHAUSTED (code 429): Individual quota reached`（配额 2 小时后重置），agy 读仓库与长提示词 argv 仍未实测。
  - 旁审在后台跑时主模型自己改文件也会触发 git status 警告，README 已写明。
  - 自测（omp 挑刺 build_transcript，165.7 秒）两条：总长没算轮次说明行 → 已采纳，预留 80 字符并加断言；单轮超预算砍中间是 D13 未规定的降级 → 部分采纳，保留砍中间并在原文处标「中间超预算截断」，算作 D13 的补充。
- 2026-12-02 模型与呈现方式（D25、D26）实测：
  - codex `-m gpt-6.2-astra -c model_reasoning_effort="max"` 能答（3 秒）；`codex debug models` 里该模型描述为「Our most capable model for complex coding and professional work.」，等级 low…max 与 ultra，ultra 为「Maximum reasoning with automatic task delegation」，不用。
  - agy `--model gemini-4-neon-xhigh` 能答（8 秒）；再加 `--effort max` 报 `conflicts with --effort=max`。
  - omp：`newapi/gpt-6.2-astra` 报 `Model not found`；`newapi/gpt-6-astra` 中转报 `503 No available channel for model gpt-6-astra`，故沿用 omp 自己的配置。
  - claude `-p --effort max` 能答（15 秒）。
  - 并发子代理各跑一次 `run --cli X`：`prompt.md` 原子替换；只请一家时不写 `summary.md`，git status 警告改写进 `<cli>.md`。
  - 端到端实测（并行分析，三个 Explore + sonnet 子代理各跑一家）：codex 34.7 秒、agy 38.0 秒、omp 27.0 秒，均退出码 0 且结论一致；未写 summary.md，git status 无变化。每个子代理实耗约 5 万 token（主要是子代理自身的系统提示与工具定义，只调用 1 次 Bash）。
- 2026-12-11 单家默认超时由 300 秒改为 1800 秒（30 分钟），**覆盖 D17 的「单家默认超时 300 秒」**。用户原话「优化超时设置，增加到30分钟」。随之改：Claude Code 子代理 prompt 的 Bash timeout 600000 → 1900000（1800 秒 + 脚本 15 秒余量 + 启动开销）；Codex 宿主前台命令超时 400 → 1900 秒以上；falsify.md 去掉 `--timeout 900` 与 960000 的特例（默认已更长）。插件升 0.5.0。devkit-discipline 回合末事实审查的 300 秒不在本次范围（D8）。
- 2026-12-11 D28 实测（每家一句「只回复两个字：收到」）：codex `gpt-6.2-astra` + `xhigh`、claude `fable` + `xhigh`（modelUsage 为 `claude-fable-5-2`）、agy `gemini-4-neon-xhigh`、omp 默认配置 + `--thinking xhigh`、omp `newapi/kimi-k3.1-pro` + `--thinking xhigh` 均退出码 0 并答出。`omp models` 列 kimi-k3.1-pro 思考档为 low,high,max，xhigh 实际落到哪档未核实。omp 不钉死模型名：它经中转路由多家模型，模型名带本机中转前缀，钉死在别人机器上可能不存在。
- 2026-12-12 D29、D30 实现（插件 0.6.0）。续接实测（已实测，每家两轮，第二轮问第一轮让记的数字，全部答对）：claude `--session-id <uuid>` → `--resume <uuid>`，续接后仍写同一个会话文件（`~/.claude/projects/<工作目录键>/` 下只有一个 jsonl，含 2 条用户消息）；omp 两轮同一个 `--session-id`；codex 首轮 `--json` 的 `thread.started` 事件给 `thread_id`，`codex exec resume <id>` 续接，resume 子命令无 `-s` 但日志 `sandbox: read-only`、`touch` 失败；agy `--output-format json` 返回 `conversation_id`，`--conversation <id>` 续接，第 2 轮 input_tokens 26747 vs 第 1 轮 13215（历史整段重发）。新增子命令 `followup`，结果写 `<cli>.round<N>.md`，会话记在 `sessions/<cli>.json`（每家一个文件，避免并发子代理互相覆盖）。单测 29 条通过（假 CLI，未调真模型）。未实测：真实旁审中旁审方是否按格式列 `[缺证据]`；agy json 模式在报错时的输出形态。
