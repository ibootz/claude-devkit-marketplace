# devkit 插件组件 10-29～12-10 实际触发与效果统计（用于决定删哪些插件）

**编制说明**
- 日期：2026-12-10。
- 窗口：2026-10-29 09:00:02Z（本机 17:00，紧接上次审计抽取时刻 16:52 之后）～2026-12-10 02:01:51Z。
- 数据：`~/.claude/projects/*/*.jsonl` 顶层会话。窗口内修改过的会话文件 741 个，去掉无头会话（`entrypoint=sdk-cli`）和窗口内没有任何提问或工具调用的，剩 **591 个会话、5355 次真实用户提问、72619 次主会话工具调用**（其中派发子代理 1760 次）。
- 全部是脚本统计，没有调模型。正则会漏同义说法的地方，在「口径与可疑点」一节逐条写明。
- 读者假定：懂开发，没看过这些插件。上次审计指 `.scratch/plugin-effect-audit/report.md`（2026-10-29，1055 个会话、80 天，统计窗口比这次长一倍，对比时只能看比例，不能直接比次数）。

**一句话结论**：拦截类 hook 与 stop-audit 各路的打回后行为都有可测的变化；write-guard、codegraph-hint 已经近乎不再触发。devkit-tool 里 9 个用户发起型 skill 在 42 天里没有被调用（bucket-audit、cascade-push、codegraph-index、diagram-types、discover-unknowns、new-thing-leverage、new-thing-understand、restore-subscription、session-review-import），其中措辞扫描命中 0 到 3 次、都是在讨论该 skill，没有一次是「要用」却没加载。ultraverify 的关键词注入 8 次，全是在谈论该插件、没有一次是要求证伪，所以 0 次调用不能算漏调。

**怎么读**
- 想看每个组件的数字：读「一、总表」。
- 想看上次留下的四个复查项：读「二、11-12 复查四项」。
- 想看没出现的插件是否装着：读「三、未启用插件的装载情况」。
- 数字能不能信：读「四、口径与可疑点」。

---

## 一、总表

作用方式：**skill**（模型或用户调用）、**注入**（hook 往上下文塞文字）、**拦截**（hook 直接拒绝工具调用）、**副作用**（hook 事后提醒或回合末打回）。
「同回合做了下游动作」指调用后、下一次真实提问之前，出现了与该 skill 目的相关的命令或写文件，**只说明动作发生，不说明做对了**。

### devkit-cd-blocker

| 组件 | 作用方式 | 触发次数 | 效果指标 | 与 10-29 对比 |
|---|---|---|---|---|
| cd-guard | 拦截 | 1126 次（407 个会话） | 拦后下一步改写成不以 cd 开头 1034/1126（91.8%）；换参数仍 cd 35、原样重发 12 | 1416 次、85.5%（改写率升） |

### devkit-discipline

| 组件 | 作用方式 | 触发次数 | 效果指标 | 与 10-29 对比 |
|---|---|---|---|---|
| agent-dispatch 字段校验 | 拦截 | 92 次（31 个会话） | 改字段后再派 86/92（93.5%） | 41 次、88% |
| agent-dispatch 自动补 name | 注入 | 177 次 | 补名提示后同会话再派发自带 name 411/544（75.6%）；提示前 1115/1216（91.7%）。指标无信息量，见第四节 | 无可比 |
| bash-guard（agent-browser 护栏） | 拦截 | 33 次 | 改写后再发 33/33（100%） | 25 次、100% |
| write-guard 源码行数 | 副作用 | 10 次（9 个会话） | 提醒后 5 次调用内再改同一文件 6/10；写了别的新文件 4/10，其中同目录同扩展名（拆分迹象上限）3/10 | 189 次；拆分迹象 4/189（2.1%） |
| write-guard CLAUDE.md 行数 | 副作用 | 0 次 | 无可测效果指标（没触发） | 上次合并在 write-guard 总数里，未单列 |
| write-guard mermaid | 副作用 | 0 次 | 写 md 且含 mermaid 的机会 12 次，见第四节 | 4.16.0 新增，无可比 |
| stop-audit 出处审查 | 副作用 | 打回 404 次（175 个会话）：无据定论 244、能查没查 160（按路段内匹配；analyze.py 按整条反馈全文匹配得 152／252，两口径总数都是 404，未判哪个更准） | 打回后又调了工具 383/404（94.8%），含只读检索 379/404（93.8%）；同回合又被同一路打回 42 次 | 25 次打回、88.0%（上次窗口只有 3 天） |
| stop-audit 链接审查 | 副作用 | 690 次（153 个会话），11-23 起 | 重写后可点链接增加或未链接路径减少 672/687（97.8%）；同回合再被打回 94 | 新增 |
| stop-audit 卡点审查 | 副作用 | 1050 次（188 个会话），11-23 起 | 重写后「AI 理解／未找到出处／「」」括注数增加 976/1048（93.1%）；同回合再被打回 297 | 新增 |
| stop-audit 释义审查 | 副作用 | 953 次（205 个会话），11-23 起 | 同上口径 856/951（90.0%）；同回合再被打回 206 | 新增 |
| stop-audit 裸值审查 | 副作用 | 177 次（44 个会话），12-04 起 | 打回后有新回复文字 177/177；又调工具 157/177（88.7%）；无可测的「改对了」指标；同回合再被打回 25 | 新增 |
| 链接核对（term-links，机械） | 副作用 | 433 次（121 个会话） | 重写后可点链接增加或未链接路径减少 414/431（96.1%） | 新增 |
| 词条核对 wiki-check（机械） | 副作用 | 12 次（9 个会话） | 打回后有新回复文字 12/12，又调工具 12/12；无可测「改对了」指标 | 新增 |
| GitLab 链接核对（机械） | 副作用 | 8 次 | 重写后链接改善 8/8 | 新增 |
| stop-fact-audit 后台事实审查 | 副作用 | 叫醒 341 次：发现问题 153、失败 87、超时 101（11-23～12-10） | 发现问题后下一条回复以「更正」开头 121/153（79.1%），叫醒后又调了工具 128/153（83.7%）。按模型：gemini-4-neon 发现 128、失败 68、超时 21（11-24～12-03）；claude-sonnet-5-5 发现 7、失败 10、超时 2（12-04～12-10） | 新增 |
| 会话级与每轮纪律注入（含派发账本） | 注入 | 每轮要点 12383 次、会话级 2237 次、账本 11634 次 | 无可测效果指标（无对照期）。基线：一条消息并发 ≥2 个工具调用 14.3%（上次 14.9%）；派发显式给 model 96.6%（上次 99.2%） | 基线持平 |
| compact-agent-status | 注入 | 1487 次（156 个会话） | 无可测效果指标（要读语义） | 153 次 |
| zh-disambiguate | skill | Skill 工具 0、斜杠 0、子代理 1；清单带说明的会话 400/545 | 时机代理：写入 ≥800 字的 .md 1234 次（不分中英，上限）；用户措辞命中 0 | 0 次，同 |

### devkit-tool

| 组件 | 作用方式 | 触发次数（Skill 工具＋用户斜杠＋子代理） | 效果指标 | 与 10-29 对比 |
|---|---|---|---|---|
| show-me | skill | 40＋0＋3 | 同回合写出 svg/html/png/md 或跑渲染 23/40（57.5%） | 12＋2（10-13 起，17 天） |
| tech-doc | skill | 53＋4＋16 | 同回合写出 md/html 或跑 html_pack 47/57（82.5%） | 7＋0（10-24 上架、仅 5 天），上次归「证据不足」 |
| tech-doc-lite | skill | 4＋1＋0 | 同回合写出 html 或跑 deck.py 5/5 | 上次不在清单，新增 |
| diagram-types | skill | 0 | 无可测效果指标（0 调用）；措辞命中 0 | 新增 |
| new-thing-understand | skill | 0 | 无可测效果指标；措辞命中 2，都是讨论该 skill 本身 | 新增 |
| new-thing-leverage | skill | 0 | 同上，命中 2 | 新增 |
| discover-unknowns | skill（现已可由 AI 调用） | 0 | 无可测效果指标；命中 1，是讨论改成 AI 可调 | 0 次 |
| marketplace-cache-sync | skill | 12＋22＋0 | 同回合跑 claude plugin／marketplace 命令 32/34（94.1%） | 30＋34（80 天），上次判有效 |
| commit-push | skill | 33＋8＋0 | 同回合出现 git push 28/41（68.3%）；其余多半是在 worktree 里只提交不推（skill 设计如此，未逐条核对） | 41＋23（80 天） |
| claude-session-launch | skill | 9＋17＋0 | 同回合跑 `claude … --bg／-n` 或 osascript 17/26（65.4%）；其余 9 次是读历史、起会话用了别的写法（正则未覆盖，见第四节） | 8＋10；措辞命中回合 19→12，其中同回合加载 18→6 |
| cascade-pull | skill | 9＋13＋0 | 同回合跑 git pull／submodule 16/22（72.7%） | 3＋52（80 天） |
| cascade-push | skill | 0 | 无可测效果指标；措辞命中 0 | 上次措辞 9 次、加载 8 次，本窗口用户没再提 |
| orphan-process-cleaner | skill | 1＋0＋0（10-30，改造后首次） | 同回合跑 ps／lsof 1/1 | 0 次 |
| restore-subscription | skill | 0 | 无可测效果指标；措辞命中 0 | 0 次，同 |
| session-review-import | skill | 0 | 无可测效果指标；措辞命中 0 | 新增 |
| bucket-audit | skill | 0 | 无可测效果指标；措辞命中 0 | 上次 3 次措辞、3 次加载，本窗口 0 |
| codegraph-index | skill | 0 | 无可测效果指标；措辞命中 2，都是文字里提到「知识图谱」，不是要建图 | 0 次，同 |
| codegraph-hint | 注入 | 16 次（2 个会话） | 主会话 codegraph 子命令调用 0 次 | 682 回合、0 次使用，误触发 81% |
| 会话级跨会话通信注入 | 注入 | 2160 次 | 首次 SendMessage 前已调 ListAgents 24/71（33.8%） | 45.8%／48.0% |
| worktree-cwd-recovery | 副作用 | 92 次 git worktree remove | 之后 3 次 Bash 内 cwd 丢失类报错 7/92（7.6%）；改写命令在记录里看不到，无直接指标 | 3/161（1.9%） |

### 其余已启用插件

| 插件 | 组件 | 作用方式 | 触发次数 | 效果指标 | 与 10-29 对比 |
|---|---|---|---|---|---|
| devkit-svg-diagram | svg-diagram | skill | 18＋0＋5 | 同回合跑 render／to_png／outline 11/18（61.1%）；渲染脚本被直接调用却同会话没加载 skill 的 Bash 调用 102/177 | 新增（11-23 起，窗口 17 天） |
| devkit-excalidraw-diagram（已禁用） | excalidraw-diagram | skill | 9＋0＋13；清单带说明的最后一天 11-25 | 同回合写 .excalidraw 3/9（33.3%） | 上次 10-24 新上架，无数据 |
| devkit-ultraverify | ultraverify | skill＋关键词注入 | Skill 0；关键词注入 8 次（6 个会话） | 注入后同回合调了 skill 0/8，派发子代理 0/8。8 次注入对应 7 个不同提问（12-03 同一提问注入两次），读原文：全部是在谈论该插件（问触发时机、问它是不是 stop hook 里那个、粘贴含该词的统计），没有一次是要求证伪，其中 1 次是本次审计的父会话粘贴 | 新增，无可比 |
| devkit-second-opinion | second-opinion | skill | 2＋1＋0（12-04～12-09，12-01 上架） | 同回合跑 second_opinion.py 3/3；脚本被直接跑却没加载 skill 的 Bash 38/47 | 新增 |
| devkit-doc-org（现 devkit-doc-layout） | doc-org | skill | 1＋2＋0（按旧名 `devkit-doc-org:doc-org`；新名 doc-layout 0 次） | 同回合下游动作未单列；Bash 里 doc_check.py 共 59 次，全部发生在没加载 skill 的会话 | 新增（12-08 上架，仅 2 天） |
| devkit-doc-layout（原 doc-org） | 会话级注入 | 注入 | 84 次（31 个会话） | 无可测效果指标（要读语义判落点是否合规） | 新增 |
| devkit-insight | 会话级注入 | 注入 | 2140 次 | 出框回合 331/5355（6.2%）；有 Write／Edit 的回合 173/1024（16.9%）；纯问答回合 0/586（0.0%）。按周 1.0%→4.4%→4.5%→14.1%→8.7%→8.6%→5.9% | 17.0%；27.0%；纯问答 1.1% |
| devkit-clickable-paths | 每轮注入 | 注入 | 8232 次 | 可点链接占路径提及 40593/46258（87.8%）；但 11-23 前 63.2%、11-23 起 93.2%，首稿（不含被 Stop 打回后的重写）61.0%→86.8%，见第四节 | 68.6%（对应注入版本 v18） |
| devkit-agent-browser | 会话级注入 | 注入 | 1787 次（465 个会话） | 有注入的会话用了 agent-browser 命令 39/465（8.4%）；有注入且 open 过的 25 个会话里，首次 open 前先跑 `skills get core` 17/25（68.0%）；子代理里另有 650 条 | 5/7（71.4%） |
| devkit-portable-shell | 会话级注入＋lint 提醒 | 注入／副作用 | 注入 1772 次；lint 提醒 4 次 | lint 提醒后再改同一文件 0/4，写别的文件 2/4；写 .sh 占 Write 6.5%，无对照，无可测效果指标 | 2.1%～2.5%，无对照 |
| devkit-readable-citations | 每轮注入 | 注入 | 8231 次 | 本次没复算「§数字紧跟标题」。可比的另一项：写 md 时指向 md 的链接带 #锚点 44/1156（3.8%）；回复文字里 177/433（40.9%）；裸「§数字」写 md 162 次、回复 188 次 | 紧跟标题 63.0%／81.0%；带锚点 7.3%／4.2% |
| devkit-complexity-first（已禁用） | complexity-first | skill | 0；清单带说明的会话 4/545（最后 10-30） | 见第二节 | 0 次 |

**已删除组件仍有注入记录**：token-saver（插件已删，`.claude-plugin/marketplace.json` 的 renames 里值为 null）、probe-throttle（提交「删除串行检索计数闸 probe-throttle」，454964f）在窗口内仍各有 75 次、392 次注入，覆盖 8 个、5 个会话。推断：这些会话仍加载着已删除组件的旧缓存（未核实）。它们不计入上表。

---

## 二、11-12 复查四项

1. **codegraph-hint 提示后是否真用 codegraph**：主会话里没有。窗口内注入 16 次，只落在 2 个会话；**主会话 codegraph 子命令调用 0 次**。
   - 10-29 那个会话的 9 次注入发生在 09:02Z～09:35Z（本机 17:02～17:35），早于修判据的提交「按插件效果审计删改低效组件」（2a86a4c，本机 23:18＝15:18Z）；它们来自 `/Users/zhangq/Workspace/xx/domain/sp`（上次审计里写作多仓父目录，是否为 git 仓本次未核实）。
   - 11-19～11-20 的会话（7 次）在 `xxstar-ai-spsd-work`，该仓 `.gitignore` 第 110 行有 `.codegraph/`，当时大概率真建过图，现在目录已不存在（未核实当时有 `codegraph.db`）。
   - **子代理里有真实使用**：窗口内子代理共 4 条 `codegraph callers …` 命令（另 3 条只是命令正文里提到该词），全部在 10-29，在 `xxstar-ai-aatd-work`、`xxstar-ai-spbk-work` 等仓里，写法是 `(cd $R && codegraph callers <符号> | head)`，其中一条前面先 `ls -d $R/.codegraph` 查了图谱目录。输出是否命中、当时图谱是否存在，本次没读，未核实。此后 11-19～12-10 再没有任何 codegraph 命令（主会话与子代理均 0）。
   - **结论**：主会话看，提示后没有跟进（0）；整体看，使用只出现在 10-29 一天的子代理里，之后为零。是否删取决于你还要不要这项能力；若保留 codegraph-hint，现行判据下 11-19／11-20 的 7 次提示发生在有 `.codegraph/` 忽略行的仓里，提示后仍 0 次跟进，但样本只有 1 个仓。
2. **write-guard 提醒后拆分率**：提醒从 189 次降到 10 次，每个（会话，文件）只提醒一次，达到改造目的。拆分迹象最多 3/10（30%，上限口径，n 太小）；上次 2.1%。n=10 不足以下结论。
3. **complexity-first 与 zh-disambiguate「时机出现时调了没有」**：
   - complexity-first：已被禁用，清单里带说明的会话只有 4/545（最后 10-30），**被调的机会极小**。时机代理：本会话没碰过的源码文件被 Write 153 次、涉及 76 个回合、46 个会话，另有 15 条 npm／pip install；调用 0。
   - zh-disambiguate：在清单里带说明 400/545 个会话，Skill 调用 0。时机代理：写入 ≥800 字的 .md 1234 次（不分中英文，上限）；用户措辞命中 0。
   - **两个都是「时机出现了、调用 0」**，但时机代理口径很宽，不能直接当「应该调却没调」的次数。
4. **codegraph-index 去留**：Skill 0、斜杠 0、用户措辞命中 0（2 次命中是文字里提到「知识图谱」）、codegraph CLI 主会话 0 次。与 codegraph-hint 合起来看，10-29 之后没有任何使用（10-29 当天只有子代理里 4 条 `codegraph callers`）。数据不支持保留，它是用户发起型，取决于你还要不要这项能力。

---

## 三、未启用插件的装载情况

查了 `~/.claude/plugins/installed_plugins.json`、`~/.claude/settings.json`、`~/.claude/settings.local.json`，以及 116 个候选项目目录（installed_plugins 里的 projectPath、`~/.claude.json` 的 projects、窗口内会话的起始 cwd）里能读到的 81 个 settings 文件（含用户级 2 个）。`/Library/Application Support/ClaudeCode/` 不存在，无托管配置。

| 插件 | installed_plugins.json | 任何 scope 的 enabledPlugins | 缓存目录 |
|---|---|---|---|
| devkit-omp | 无 | 无 | 无 |
| devkit-task-keeper | 无 | 无 | 无 |
| devkit-style-plain-talk | 无 | 无 | 无 |
| devkit-style-adhd | 无 | 无 | 无 |
| devkit-style-wenyan | 无 | 无 | 无 |
| devkit-session-auto-title | 无 | 无 | 无 |
| devkit-worktree-flow | 无 | 无 | 无 |
| devkit-plugin-eval | 无 | 无 | 无 |

另有一个不在你给的清单里：`devkit-discover-unknowns`。市场清单的 `renames` 里它的值是 null（已移除），仓里 `plugins/devkit-discover-unknowns/` 只剩一个空的 `skills/` 目录、没有被 git 跟踪的文件（只是磁盘残留），本机没装。上表 devkit-tool 里的 discover-unknowns skill 是 devkit-tool 自带的那个。

**这八个在本机任何 scope 都没装、没启用**（缓存目录 `~/.claude/plugins/cache/claude-devkit-marketplace/` 里也没有）。会话清单与注入里也没有它们的痕迹。

其它几条：
- `devkit-ultraverify` 另有一条 local 装载：`/Users/zhangq/Workspace/xx/sdlc/tech-support-work`，版本 0.4.0，该目录 `settings.local.json` 里为启用。
- 该目录 `settings.local.json` 里把 agent-browser、excalidraw-diagram、portable-shell 设为 false。
- `devkit-complexity-first`、`devkit-excalidraw-diagram` 在用户级为 false，装载为 user scope。
- `devkit-doc-org` 已在提交「插件 devkit-doc-org 改名 devkit-doc-layout」（0cd0371，2026-12-10）改名为 `devkit-doc-layout`；本机缓存里仍是旧名 `devkit-doc-org`，所以统计里 Skill 调用按旧名 `devkit-doc-org:doc-org` 计。

---

## 四、口径与可疑点

1. **会话重复已去重**：fork／resume 的会话文件会原样带着祖先会话的历史行，按记录 `uuid` 全局去重，丢弃 17925 行。去重前工具调用 75627、Skill 调用 840；去重后 72619、约 740，**不去重 Skill 次数会虚高约 14%（840 对 740）**。
2. **窗口起点不是整天**：10-29 09:00Z 以后的事件才算。
3. **stop-audit「判定次数」12003 不能当回合数**：它数的是 `stop_hook_summary` 里出现 stop-audit 的次数，含打回后再次 Stop、后台叫醒后的 Stop，约为提问数的 2.2 倍。打回率不要拿它做分母。
4. **stop-audit 各路是一条反馈里多路并存**：一条 Stop 反馈消息可以同时含「出处／链接／卡点／释义」多路标题，各路次数相加大于反馈消息数（1894 条）。「重写后……增加」的判据：链接路看文字块里可点链接数是否增加或未链接路径数是否减少；卡点／释义路看「AI 理解」「未找到出处」「「」」括注总数是否增加。只说明按要求动了，不说明挂对了链接。
5. **clickable-paths 87.8% 不能全归功于注入**：
   - 11-23 前 63.2%，起 93.2%，11-23 正好是链接审查／链接核对两路上线日，且这些文字块里大量是被打回后的重写（11-23 起的路径提及 37850 条里，首稿只有 9651 条）。
   - 剔除重写后的首稿，11-23 前 61.0%、起 86.8%：首稿也升了，但无法区分是上线后同会话里看到过打回，还是注入文案本身。
   - 无注入回合也有 84.2%（对照组很宽），归因不清。
6. **后台事实审查三种落点去重**：叫醒在记录里有 user 消息、queued_command 附件、queue-operation 入队三种形态，按「会话＋被审回复开头引文」去重，优先 user>queued>入队；去重前 680 条、去重后 341 条。「失败」里包含部分「审查输出既没有 PASS 也没有问题行」，里面可能夹着真实发现，没拆。「更正开头」只检查下一条回复前 300 字有无「更正」二字。
7. **write-guard mermaid「机会 12、提醒 0」不是漏报**：我的机会代理只认「本会话没调过 show-me」，而脚本放行条件是调过 show-me／svg-diagram／excalidraw 任一，且放行 skills／references／.claude 目录下的 md，所以 12 与 0 不矛盾。
8. **子代理里 codegraph 7 条的拆分**：正则要求 `codegraph <子命令>` 前是行首、`;&|(` 或空白，7 条里 4 条是真执行（`codegraph callers`），3 条是写进文档或 heredoc 的文字。拆分靠人工读 120 字上下文，不是脚本判的。
9. **主会话 codegraph 字样 6 条**：全部来自本仓里写效果审计脚本的会话（会话号 aba6509d，命令里的路径含 plugin-effect-audit，推断为上次审计的会话）里写脚本时的文字，不是使用，已用严格口径（`codegraph <子命令>` 紧跟命令起始）核对为 0。
10. **措辞扫描精度低**：`phrase_scan2.py` 的正则是我自拟的，会漏同义说法；命中也常常是在**讨论**该 skill（如 commit-push「提交推送到远端了吗」，tech-doc「新建的 tech-doc-lite 可能很少被自动用」），所以只当「用户有没有提过需求」的粗标尺，不能当漏调次数。
11. **「同回合下游动作」是粗代理**：cascade-pull 用了 git pull 或 submodule 才算；commit-push 在 worktree 里只提交不推也是正常行为，68.3% 里的 31.7% 没逐条核对。
12. **斜杠计数**只数了顶层用户消息里的 `<command-name>`；`isMeta` 里的斜杠为 0。子代理里的 Skill 调用单列，没并入主会话数。
13. **~/.claude.json 的 skillUsage 是累计值**，没有窗口，只作旁证，未用于表中数字。
14. **insight 出框率 17.0%→6.2%**：周度 1.0%～14.1% 波动很大，按脚本口径（回合内出现 `★ Insight`）统计，我没有找到原因，也没做因果判断。
15. **agent-dispatch 自动补名后 name 率 75.6% 低于补名前 91.7%** 是选择偏差：被补名的会话本来就是不带 name 的会话，不能当「提示没效果」。
16. **不在统计范围**：子代理内部的 hook 注入与拦截、radnove 公司插件、未读语义的效果（改写后更不更准确）。

---

## 附：脚本与产物

目录：[usage/](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/)

| 文件 | 作用 |
|---|---|
| [`extract.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/extract.py) | 抽取会话事件流，窗口、去重、新指纹都在这里 |
| [`analyze.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/analyze.py) | 复制上次脚本，第 1～16 节口径不变，输出 `results.txt` / `results.json` |
| [`analyze2.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/analyze2.py) | 本次补充：全部 skill 调用与下游动作、stop-audit 各路、后台事实审查、write-guard、insight 周趋势、doc-org、ultraverify、agent-browser，输出 `results2.txt` / `results2.json` |
| [`sub_skills.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/sub_skills.py) | 子代理里的 Skill 调用，输出 `sub_skills.json` |
| [`phrase_scan2.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/phrase_scan2.py) | 用户措辞扫描，输出 `phrase_scan2.txt` / `.json` |
| [`installs_scan.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/installs_scan.py)、[`installs_scan2.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/installs_scan2.py) | 装载情况（前者按插件逐个，后者对 8 个未启用插件扫全部候选项目目录），输出 `installs.json`、`installs2.json` |
| [`scan_heads.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/scan_heads.py)、[`scan_stopfb.py`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/scan_stopfb.py) | 探查注入指纹与 Stop 反馈标题 |
| [`events.jsonl`](vscode://file/Users/zhangq/Workspace/mine/claude-devkit-marketplace/.scratch/plugin-slim/records/usage/events.jsonl) | 本次抽取（约 65MB，旧目录里的 10-29 版本没动） |

重跑：在该目录依次执行 `python3 -I extract.py && python3 -I analyze.py && python3 -I sub_skills.py && python3 -I analyze2.py && python3 -I phrase_scan2.py && python3 -I installs_scan.py && python3 -I installs_scan2.py`。

未存档的一次性核对：doc-org 按旧名的调用数（Skill 1、斜杠 2）、ultraverify 注入当轮的提问原文，是在命令行里临时读 `events.jsonl` 与会话原文得到的。
