# devkit 市场里除 discipline、tool 以外的插件，哪些过时、冗余、有错

**编制说明**
- 日期：2026-12-10。
  - 审计开始时的基线提交是 `e24b109`。
  - 审计途中，并行会话提交了 `0cd0371`，把 `devkit-doc-org` 改名为 `devkit-doc-layout`。下文一律用新名；doc-layout 的单测、版本校验与命名空间检查都在 `0cd0371` 上重跑过。
- 范围：20 个本地插件，另加远程源 `devkit-impeccable` 的清单条目。
  - `devkit-discipline` 与 `devkit-tool` 不审，只作为重叠对象标出它们的文件位置。
  - 插件调用的外部 CLI 本身没有追。
- 路径写法：本仓是公开仓，所以只写相对路径加行号，不写本机绝对路径。这里遵从 doc-layout 的规则，它与 clickable-paths 的规则冲突，见第 4 节第 1 条。
  - 表格与清单里的路径，相对于该行或该条点名的插件目录 `plugins/<插件名>/`；以 `devkit-` 开头的路径和仓库级文件（`CLAUDE.md`、`Agents.md`、`.claude/rules/…`）相对于仓库根。
- 读到的深度：
  - 每个插件的 hooks.json、plugin.json、README 读过。
  - 全部注入文件读过，并用模拟 stdin 实跑 hook 量出了注入字数。
  - task-keeper 的 9 个 `.sh` 壳读了全文。
  - 其余文件只看了文件头、目录或做了定向 grep，清单见第 6 节。因此本文判「保留」的组件，不代表里面的逻辑逐行审过。
- 断言强度：
  - **已证实**：本次亲手跑工具得到的结果。
  - **推断**：写明了依据。
  - **待复核**：要等并行的 `sonnet-native-overlap-check`（查与原生能力的重叠）和 `sonnet-usage-stats-rerun`（重跑使用统计）出结论。

**一句话**：单测 18 条全过，版本四方一致。
本次查到 7 处错误，证据确凿：文档与实现不符、引用了已经变掉的东西、违反仓库规约。另有 2 处只能判为推断。
冗余集中在三处：链接格式类的每轮注入、worktree 流程、画图工具。
过时候选有四个插件：complexity-first、excalidraw-diagram、omp、task-keeper。前两个已被用户禁用；后两个本机没装，用户级设置里也没启用。

**怎么读**

| 想知道 | 读哪节 |
|---|---|
| 每个组件的判定 | 1 |
| 证据确凿、可以直接修的错，以及只能推断的错 | 2 |
| 单测原文 | 3 |
| 插件之间说同一件事的地方、删插件时的依赖 | 4 |
| 先动哪 5 项 | 5 |
| 哪些文件没读全 | 6 |

---

## 1. 逐组件判定表

成本口径：
- 「SS」= SessionStart，会话开始时和每次 compact 后各注入一次；
- 「UPS」= UserPromptSubmit，每轮注入一次；
- 「SA」= SubagentStart，每派一个子代理注入一次；
- 「清单」= skill 的 description 加 when_to_use，常驻在技能清单里的字数。

字数用 Python `len()` 计。

| 插件 | 组件 | 作用方式 | 注入字数 / 每次成本 | 判定 | 依据（path:行号 + 摘录） | 建议动作 |
|---|---|---|---|---|---|---|
| agent-browser | `context/session-start.md` + `hooks/session-start.js` | 注入 | SS 1327 | 可压缩 | `context/session-start.md:8`「活动实例 ≥4 先 `close`」，与 `devkit-discipline/hooks/working-discipline.js:853` 及 bash-guard 重复 | 删第 8 行，这道护栏交给 bash-guard |
| agent-browser | `hooks/session-end-cleanup.js` | 副作用 | 会话结束时同步执行 | 错误 | 见 E1 | 修文档，或改成只关本会话的实例 |
| agent-browser | `references/profile-persistence.md` | 按需读 | 0 | 保留 | — | — |
| portable-shell | `context/session-start.md` | 注入 | SS 837 | 保留 | 推断：写的是专门知识，如 `WindowsApps\python3` 是零字节桩，模型不装插件时不知道 | — |
| portable-shell | `hooks/portable-shell-lint.js` | 拦截（PostToolUse，用 exit 2 把问题回灌给模型） | 只在写 shell 文件时触发 | 保留 | 已证实：13 条规则，与 README 的表一致 | — |
| omp | `hooks/orchestrator-protocol-init.js`、`orchestrator-protocol-remind.js` | 注入 | 默认 0；设 `OMP_PROTOCOL_ENABLED=1` 后 SS 947 + UPS 200 | 冗余 | 协议里的五要素与 `devkit-discipline/hooks/working-discipline.js:816` 的派发 prompt 四段重复 | 跟插件一起处置 |
| omp | `skills/ompi` | skill | 清单 223 | 过时（推断，待复核） | 用户级没启用；只剩「调 omp CLI」这一个用途，而 `devkit-second-opinion/skills/second-opinion/SKILL.md:23` 已能调 omp 作旁审方 | 删，或只在 second-opinion 里保留 omp 通道 |
| omp | `agents/omp-task.md`、`omp-explore.md`、`omp-plan.md` | agent | 3 条描述常驻 agent 清单 | 过时（推断，另有误路由风险） | `agents/omp-task.md:3`「PROACTIVELY 使用 omp-cli 执行通用编码任务……触发词：实现功能、编写代码」；它们不受 `OMP_PROTOCOL_ENABLED` 开关控制 | 跟插件一起处置 |
| omp | `README.md`、`.codex/agents/*.toml` | 文档 | 0 | 错误 | 见 E2 | 修，或随插件删除 |
| task-keeper | `hooks/session-start-keeper-routing.sh` | 注入 | 未启用 202（临时空目录实测），已启用 802（本仓实测） | 错误 | 见 E6。README:58 写 195 / 795，与实测各差 7 字，可能是计数口径不同，不算错误 | 随插件处置 |
| task-keeper | `user-prompt-submit-keeper-routing.sh`、`-debug-queue.sh`、`-chore-queue.sh` | 注入 + 副作用（每轮重算 `index.md`） | UPS 500 + 374 + 228，约 1100（本仓实测） | 可压缩 | 实跑时它重写了两份入库的 `index.md`，已还原，见 E8 | 随插件处置 |
| task-keeper | `pre-tool-use-debug-worktree-push.sh`、`-destroy.sh`、`pre-tool-use-debug-evidence.sh` | 拦截（deny / ask） | 只在命中时 | 保留（若留插件） | destroy 守卫用的是 `ask`；worktree-flow 的 `README.md:25` 说 bypass 模式下 `ask` 不弹框，两边口径不一，待核实 | — |
| task-keeper | `pre-tool-use-keeper-instance.sh`、`subagent-start-debug-keeper.sh` | 副作用；注入只对 debug-keeper | 0～1 行 | 保留（若留插件） | 本仓队列里的 DBG-009「被守卫拒绝的派发仍写入 keeper 实例注册表」仍 open（转述 issue，未复核） | — |
| task-keeper | 5 个 skill、5 个 agent、`scripts/keeper_cli.py` | skill / agent | 5 条清单合计 1750 字 | 过时（推断，待复核） | 三条迹象：本机插件缓存里没有它；本仓自己的队列有 6 条 open，最近一条报于 2026-09-19，3 个 fixer worktree 留着没清；`index.md` 自 10-13 改名后没被重算过 | 下架或冻结；动手前先处理第 4 节列的依赖 |
| task-keeper | 全部 9 个 hook | 规约 | — | 错误 | 见 E7 | 若保留，改成 JS 壳 |
| style-plain-talk | `style/plain-talk.md` | 注入（文风） | SS 559 | 错误（文档）+ 冗余（正文） | 文档问题见 E5；正文第 5～7、9 条与 discipline 3.1～3.3 重复 | 修文档，删重复条款 |
| style-adhd | `style/upstream-rules.md` + `project-overrides.md` | 注入（文风） | SS **8091**，全仓单次注入最大 | 可压缩 | 用户级没启用 | 若保留，先压短上游的英文规则 |
| style-wenyan | `hooks/session-start.js` + `user-prompt-submit.js` | 注入（文风） | SS 3250 + UPS 194 | 保留（个人偏好） | 用户级没启用 | — |
| insight | `style/insight.md` | 注入（文风） | SS 400 | 保留 | 10-29 效果审计：17.0% 的回合出了洞察框，纯问答回合只有 1.1%（转述） | — |
| session-auto-title | `hooks/user-prompt-submit.js` + `generate-title.js` | 副作用（后台起 `claude -p` 改会话标题） | 每轮不注入；每 10 轮起一个子会话 | 错误 + 过时（待复核） | 见 E4；`README.md:7` 的依据是 CC 2.1.220，本机已是 2.1.340 | 补隔离参数；再复核原生是否已会自动改标题 |
| clickable-paths | `hooks/clickable-paths.js` | 注入 | UPS 2380 + SA 2380 | 可压缩 | 有效：可点击链接占比 57.1% → 68.6%（转述）。与 `devkit-discipline/hooks/term-links.js:198`、`stop-audit.js:255` 管同一件事 | 与 readable-citations 合并 |
| clickable-paths | `hooks/hyperlink-check.js` | 注入（只在 Windows 上触发） | 本机 0 | 保留 | — | — |
| clickable-paths | `README.md`（614 行）、`.codex-plugin/plugin.json` | 文档 | 0 | 可压缩 | 关于 Codex 侧 description 见 E9 | 把版本史移出 description |
| worktree-flow | `hooks/worktree-flow-inject.js` | 注入 | SS / UPS / SA 各 2391 | 错误 + 冗余 | 见 E3；注入里的四步流程与 `devkit-tool/skills/commit-push/SKILL.md:38`「worktree：只提交，合回主分支，不推远端」重复 | 修引用；本机没装，考虑下架 |
| worktree-flow | `hooks/guards/main-branch-guard.js`、`hooks/approval-question-guard.js`、`hooks/round-approval-state.js` | 拦截 + 副作用 | 只在命中时 | 保留（若留插件） | DBG-006「批准本轮后授权未落盘，写入仍被拦截」自 2026-08-20 起 open（转述，没核对是否已修） | 先核对 DBG-006 |
| worktree-flow | `skills/worktree-flow`、`skills/worktree-boundary` | skill | 清单 338 + 367 | 冗余 | `worktree-boundary/SKILL.md:96` 也引用了过期条款（E3） | 跟插件一起处置 |
| cd-blocker | `hooks/guards/cd-guard.js` | 拦截 | 命中时约 330 字（实测） | 保留 | 10-29 效果审计：拦下 1416 次，85.5% 拦下后改写了命令（转述） | — |
| readable-citations | `hooks/readable-citations.js` | 注入 | UPS 1242 + SA 1242 | 冗余 | 第 1 条「结论只有一句就内联」，与 discipline 3.2「引用自带信息」、plain-talk 第 7 条说的是同一件事；Codex 侧 description 见 E9 | 并入 clickable-paths 并压缩 |
| complexity-first | `skills/complexity-first` | skill | 清单 282 | 过时（推断：基线已满足） | 用户已禁用；10-29 效果审计记 0 次调用；约定的 11-12 复查日已过 | 删 |
| plugin-eval | `skills/run-eval`、`skills/handle-pending`、`scripts/` | skill + CLI | 清单 268 + 204 | 保留（开发工具） | 本机没有 `devkit-plugin-eval-*` 数据目录；用例目录最后一次提交在 2026-10-16。从源码跑时会显式传 `--data-dir`，所以使用频率只能推断 | 等用量统计 |
| excalidraw-diagram | `skills/excalidraw-diagram`（SKILL.md 664 行，gallery 约 10M） | skill | 清单 369 | 冗余 | 用户已禁用。svg-diagram 已是默认画图工具，自带 sketchnote 手绘主题；gallery 的选图作用与 `devkit-tool/skills/diagram-types` 重叠 | 删；同步改指路，见第 4 节 |
| svg-diagram | `skills/svg-diagram` | skill | 清单 354 | 保留 | 文档配图的默认工具 | — |
| ultraverify | `hooks/keyword-trigger.js` | 注入 | 只在提示含 ultraverify 时注入 201 | 保留 | 没命中就不注入，零成本 | — |
| ultraverify | `skills/ultraverify` + `references/` | skill | 清单 263 | 保留 | 与 `devkit-discipline/hooks/stop-fact-audit.js` 分工清楚：一个由用户主动发起证伪，一个在回合末自动审查 | — |
| second-opinion | `skills/second-opinion` | skill | 清单 235 | 保留 | — | — |
| doc-layout | `context/session-start.md` + skill | 注入 + skill | SS 1178 + 清单 278 | 保留 | `context/session-start.md:10` 与 clickable-paths 冲突，见第 4 节 | 两边规则二选一 |
| impeccable | 清单条目（url 源） | skill（远程） | 未知 | 保留（版本待核实） | `source` 只有 url，没锁 ref 或 sha；`version: "4.8.0"` 是手写的。上游版本没能查，`gh api` 联网失败 | 联网后核对上游版本 |
| （残留） | `plugins/devkit-discover-unknowns/skills/` | 空目录 | 0 | 过时 | git 未跟踪，目录里没有文件 | `rm -r` |

---

## 2. 错误清单

### 2.1 已证实（7 处）

**E1 agent-browser：文档说只清本会话的实例，实现关掉全部实例。**
- 文档：`hooks/hooks.json:2`「SessionEnd 清理本会话起的浏览器实例」；`README.md:28`「会话结束清理本会话起的实例」。
- 实现：`hooks/session-end-cleanup.js:109` `runQuiet('agent-browser', ['close', '--all'])`，紧上方 `:107` 的注释写「关掉所有活动实例（cross-session orphans 唯一手段）」。
- 后果（推断）：多个会话并行时，任一会话退出都会关掉其它会话正在用的浏览器。

**E2 omp：README 与实现不符，写死的模型名已过期。**
- `README.md:49` 写 skill 名是 `omp`，实际目录名与 `name` 字段都是 `ompi`。
- `README.md:122`、`:125` 写的是 `claude-sonnet-4-6`、`claude-opus-4-6`，当前一代已是 5.x。
- 版本史写到 `README.md:148` 的 2.3.0 为止，插件已是 3.2.0。
- 另有一处只算表述歧义：`skills/ompi/SKILL.md:27` 说 omp-task「全权限（含 Edit）」，`agents/omp-task.md:4` 的工具列表 `tools: [Bash, Read, Grep]` 里没有 Edit。这不算错误，因为 `agents/omp-task.md:20` 写明「始终通过 `omp -p` 调用编码任务，不要自己直接 write/edit 文件」，「全权限」指的是 omp CLI 那一侧。

**E3 worktree-flow：引用的用户级 CLAUDE.md 条款已经不存在。**
- `hooks/worktree-flow-inject.js:59-60`「用户级 \`CLAUDE.md\` 第 4 条闭集第 1 项「已经真撞上守卫」」。
- `skills/worktree-boundary/SKILL.md:96`「用户级 `CLAUDE.md` 第 4 条「没有阻断，就不许把命令抄给用户敲」列了一个闭集」。
- `README.md:161`「用户级 `CLAUDE.md` 第 4 条「没有阻断，就不许把命令抄给用户敲」的闭集第 1 项」。
- 现状（已 grep 核对）：用户级 CLAUDE.md 第 4 节现在是「分支合并」，全文找不到「闭集」，也找不到「已经真撞上守卫」。
- 另外，一个公开插件在每轮注入里引用某个人的私有配置，换一台机器就失效。

**E4 session-auto-title：后台子会话没有隔离用户装的插件。**
- 实现：`hooks/generate-title.js:57-59` 调用 `claude -p <prompt> --model <模型>`，只把 cwd 换成了临时目录，没加 `--setting-sources project`。
- 对照：`devkit-discipline/hooks/stop-audit.js:52-55` 加了这个参数、换了临时 cwd，并记录了「2026-10-28 用 --debug-file 实测：这样起的判定会话不跑任何 hook……也没有用户级 CLAUDE.md 的内容」。
- 这条实测同时推翻了 `generate-title.js:10` 的说法：「用户级 ~/.claude/CLAUDE.md 仍会加载（没有开关能关掉它）」。
- 后果（推断）：每次生成标题，都会把用户启用的全部 SessionStart、SessionEnd hook 跑一遍，其中包括 E1 的 `close --all`。
- 另有一处写死的模型名：`hooks/lib/shared.js:30` 写的是 `claude-haiku-4-5-20251001`。

**E5 style-plain-talk：说原生 output style 已废弃，与本机版本不符。**
- `README.md:7`「原生 output style 功能已废弃」；`hooks/session-start.js:7` 同句。
- 本机 CC 2.1.340 的二进制里有三处字串，说明这个功能还在：插件目录名 `output-styles/`、清单字段 `outputStyles`、提示语「Output styles are configured via `/config`」。
- 三个文风插件能否改用原生 output style，只是推断，待复核。insight 要和别的文风叠加，只能继续走注入。

**E6 task-keeper：SessionStart hook 的头注释过期。**
- `hooks/session-start-keeper-routing.sh:3`「SessionStart hook（主会话三岔口路由注入）」。
- 同插件的 `hooks/user-prompt-submit-keeper-routing.sh` 头注释写着：三岔口已在 2026-08-01 挪到 UserPromptSubmit。`README.md:58` 也写 SessionStart「纯注入**静态参考**」。

**E7 task-keeper：9 个 hook 全是 bash 脚本，违反仓库规约。**
- `hooks/hooks.json:10` `"command": "bash ${CLAUDE_PLUGIN_ROOT}/hooks/session-start-keeper-routing.sh"`，其余 8 条同形。
- 违反的两条：
  - `CLAUDE.md:42-43`「hook 脚本按 `devkit-portable-shell` 约定写成 node 调起的 JS」；
  - `devkit-portable-shell/context/session-start.md:5`「不写 `.sh` / `.bash`。由配置文件调起的（`hooks.json` 的 `command`……）」。
- task-keeper 的 README 里没有平台声明，也没有写豁免理由。

### 2.2 推断（2 处）

**E8 task-keeper：插件改名时，把写进用户仓的一句正文也改了。**
- `hooks/lib/queue_files.py:475` 现在生成的正文是 `派生视图**，由 devkit-task-keeper`，而已入库的 `.keeper/_main/debug/index.md`、`.keeper/_main/chore/index.md` 写的是「由 task-keeper」。这处改动来自 2026-10-13 的改名提交 `8ea2db2`。
- 已证实：实跑一次 hook 就让两个文件出现差异，已用 `git checkout` 还原。
- 只能算推断的原因：`.claude/rules/project/plugin-naming.md` 的保留清单只列了 frontmatter 里的 `generated_by="task-keeper hook"`，没列这句正文。

**E9 clickable-paths、readable-citations：Codex 侧的 description 漂移。**
- `devkit-clickable-paths/.codex-plugin/plugin.json:4` 的 description 有 347 字，内容是一段停在 1.7.0 的版本史，例如「1.3.0 双挂子代理；1.4.0 收紧措辞……」，而插件已是 2.5.0。
- `devkit-readable-citations/.codex-plugin/plugin.json:4` 的 description 有 200 字。
- 规则依据：`.claude/rules/project/plugin-description-length.md` 要求 description 不写设计依据和历史事故这类内容。
- 只能算推断的原因：该规则的上限表没有明列 Codex 侧，超长本身是否违规不确定。

---

## 3. 单测结果原文摘要

入口：`node scripts/run-unit-tests.js <插件目录…>`。共 11 个插件、18 条用例，全部通过，原文如下：

```
[unit-tests] devkit-omp：✓ tests[0] node hooks/tests/codex-host.test.js（0.2s）
[unit-tests] devkit-task-keeper：✓ tests[0] bash hooks/tests/run-tests.sh（32.3s）
[unit-tests] devkit-style-wenyan：✓ tests[0] …wenyan-output-style.test.js（0.4s） ✓ tests[1] …codex-host.test.js（0.1s）
[unit-tests] devkit-clickable-paths：✓ tests[0..2]（0.6s / 0.4s / 0.3s）
[unit-tests] devkit-worktree-flow：✓ tests[0..2]（3.1s / 2.3s / 0.7s）
[unit-tests] devkit-cd-blocker：✓ tests[0] node tests/cd-guard.test.js（0.6s）
[unit-tests] devkit-readable-citations：✓ tests[0..1]（0.3s / 0.3s）
[unit-tests] devkit-plugin-eval：✓ tests[0] python3 -m unittest discover -s tests（49.9s）
[unit-tests] devkit-ultraverify：✓ tests[0] node hooks/tests/codex-host.test.js（0.2s）
[unit-tests] devkit-second-opinion：✓ tests[0] python3 -m unittest discover …（1.8s）
[unit-tests] devkit-doc-layout：✓ tests[0] python3 tests/doc_check.test.py（0.9s） ✓ tests[1] node tests/session-start.test.js（0.1s）
EXIT=0
```

- doc-layout 一行是改名后重跑的结果；改名前以 devkit-doc-org 的名字跑过一次，同样全过。
- `node scripts/check-versions.js` 输出「✓ 23 个插件的版本登记四方一致，命名均符合 devkit-<xxx>」。
- 没有单测声明的 9 个插件：agent-browser、portable-shell、style-plain-talk、style-adhd、insight、session-auto-title、complexity-first、excalidraw-diagram、svg-diagram。其中 portable-shell 的 lint 和 session-auto-title 有判定逻辑，却没有测试。
- description 长度：
  - 范围内 16 个 skill 的「description + when_to_use」都 ≤400；
  - 两份市场清单的 description 都 ≤80；
  - Claude 侧 plugin.json 的 description 都 ≤120。

---

## 4. 跨插件重叠，以及删插件时的依赖

### 4.1 重叠

1. **链接格式：三个插件加 discipline 都在管，而且有一处互相矛盾。**
   - clickable-paths 要求落盘 md 写 `vscode://file/绝对路径:行号`。
   - doc-layout 的 `context/session-start.md:10` 要求「多人共享的存放地里，链接写相对路径，正文不写本机绝对路径」；它的检查脚本带 `--shared` 时，会把 `file:///` 和本机绝对路径判为不通过（`skills/doc-layout/references/checks.md:37`）。
   - readable-citations 的 `hooks/readable-citations.js:30` 写明「落盘 md 那一轨……永远是相对路径 + 标题锚点」。
   - 这三个插件用户都启用了。discipline 那边还有 `devkit-discipline/hooks/term-links.js:198`、`stop-audit.js:255` 在回合末核对链接。
2. **引用要自足**：readable-citations 的第 1 条、discipline 3.2「引用自带信息」、plain-talk 的第 7 条，说的是同一件事。
3. **四要素与名词来源**：plain-talk 的第 5、9 条和 adhd 的 `style/project-overrides.md`，复述了 discipline 3.1 与 3.3。
4. **worktree 四步**：worktree-flow 的注入和两个 skill，与 `devkit-tool/skills/commit-push/SKILL.md:38` 那一节重复。隔离那道闸是 harness 自带的，不是插件提供的（worktree-flow `README.md:144` 那一行：「`isolated in the worktree` | worktree 会话隔离（harness 工具层，非本插件）」）。
5. **submodule 供给**：task-keeper 的 `tk-worktree`，与 `devkit-tool/skills/cascade-pull`、`devkit-tool/skills/cascade-push` 重叠，与公司侧的一个子模块插件（不在本仓）也重叠。
6. **agent-browser 的护栏**：`context/session-start.md:7-8` 与 `devkit-discipline/hooks/guards/bash-guard.js:44-48` 重叠。
   - 两边对公开页的处理还不一致（推断，未实跑）：注入写「公开页面……跳过」鉴权盘点，bash-guard 却在缺 `--profile` / `--state` / `--headers` / `--restore` 时就拦。
7. **画图**：excalidraw 的 gallery，与 `devkit-tool/skills/diagram-types`、svg-diagram 的布局能力重叠；`devkit-tool/skills/show-me/SKILL.md:76-80` 已把默认工具定为 svg-diagram。
8. **派发协议**：omp 的 `skills/ompi/SKILL.md` 里「派发 prompt 必备要素」一节，与 `devkit-discipline/hooks/working-discipline.js:816` 的 prompt 四段重复。
9. **多模型复核**：omp 和 second-opinion 都能调 omp CLI。second-opinion 的「决策」模式与用户全局要求的 jev 咨询功能相近，但用户点名用哪一个时不冲突。
10. **结论核实**：ultraverify 管用户主动发起的证伪，`devkit-discipline/hooks/stop-fact-audit.js` 管回合末的自动审查。两者分工清楚，不算冗余。

### 4.2 删插件时会断的依赖

- `Agents.md:39` 把 `plugins/devkit-task-keeper/hooks/lib/debug_worktree_destroy_guard.py` 当作「Codex 下 ask 改 deny」的参照实现。删 task-keeper 前，要把这段实现迁走或改写这条规约。
- 公司侧有一个工单回写插件（不在本仓），实现了 task-keeper 的 external-tracker 契约。
- `devkit-tool/skills/show-me/SKILL.md:80` 指向 `devkit-excalidraw-diagram:excalidraw-diagram`。
- 删插件时要在 `.claude-plugin/marketplace.json` 的 `renames` 里追加一条 `"旧名": null`。
- 范围外附带发现，改名后的残留引用：`devkit-tool/README.md:45` 仍写 `devkit-doc-org:doc-org`；`devkit-tool/README.md:219` 仍写已删除的 `devkit-tool:handoff-to`。

---

## 5. 最该先动的 5 项（建议，未经拍板）

1. **合并 clickable-paths 与 readable-citations，并定下落盘链接用哪一种写法。**
   - 这两个插件都已启用，是成本最高的常驻注入：每轮和每个子代理各约 3600 字。
   - 推断合并后能省一半以上。
   - 第 4 节第 1 条的冲突让 AI 写落盘 md 时左右为难；在公开仓里写了绝对路径，还会被 doc-layout 判为不通过。
2. **修 agent-browser 的 SessionEnd（E1），同时给 session-auto-title 补 `--setting-sources project`（E4）。**
   - 这两处都是会真实误伤的副作用。
   - E1 已证实，而且出在用户启用的插件里。
   - 一旦有人启用 auto-title，每 10 轮就会触发一次 E1。
3. **删掉用户已禁用的 complexity-first、excalidraw-diagram，以及空目录 `devkit-discover-unknowns`。**
   - 用户已经用禁用表了态；complexity-first 约定的复查日已过；excalidraw 一个插件就占 11M。
   - 删除时按 4.2 节同步处理 `renames` 与指路。
4. **修 worktree-flow 的过期引用（E3），或者直接下架这个插件。**
   - 一旦启用，它在三个事件上各注入 2391 字，而且引用了一个已经不存在的私人条款。
   - 它的流程与 commit-push 重复，本机也没装。
5. **决定 task-keeper 与 omp 的去留。**
   - 这两个是体量最大的未使用插件（推断，待用量统计复核）：task-keeper 的 README 有 586 行、`queue.md` 有 1447 行；omp 的三个 PROACTIVELY agent 有误路由风险。
   - 若下架，先处理 4.2 节列的依赖。task-keeper 若保留，要修 E6、E7、E8。

---

## 6. 没读全的文件与没追的边界

- 只看了目录或文件头，再做定向 grep：
  - task-keeper：
    - `hooks/lib/*.py`，13 个文件共 3891 行；9 个 `.sh` 只是调用它们的壳；
    - 5 个 tk-* skill；
    - `agents/debug-keeper.md`、`agents/chore-keeper.md`；
    - `skills/tk-debug/references/queue.md`。
  - worktree-flow：两个 skill，以及 `hooks/guards/main-branch-guard.js`、`hooks/approval-question-guard.js`、`hooks/round-approval-state.js`。
  - wenyan：两个 hook。注入字数是实测的。
  - clickable-paths：两个 hook（注入字数是实测的），以及 README。
  - ultraverify：`references/contract.md`、`references/prompts.md`。
  - excalidraw：SKILL.md。
- 插件调用的外部 CLI（agent-browser、omp、codex、agy）没有实跑。
- impeccable 的上游版本没能查，联网失败。
- 与原生能力的重叠、各插件的真实使用率，本文只做了推断，以并行子代理的结论为准。
- DBG-006、DBG-009 是否已在后续版本修掉，没有核对。
