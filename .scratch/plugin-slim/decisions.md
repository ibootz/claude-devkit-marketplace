# 精简拍板记录

## 第一轮：精简规则（2026-12-10 用户拍板）

用户原话：「Q5-不能默认删 其他全部同意」。

| 题 | 拍板 | 适用范围 |
|---|---|---|
| Q1 三类问题怎么定义 | 按草稿定义，已写入 `GLOSSARY.md` 的「过时」「冗余」「错误」 | 本次全部审计结论 |
| Q2 删一个插件要多强的证据 | a：会话统计加审计判断即可删，删错用 `git revert` 恢复；不要求先跑 plugin-eval 对照 | 全部删除项 |
| Q3 范围 | a：分两批。第一批删、合并整个插件和技能；第二批逐条压缩注入文本 | 本次精简 |
| Q4 去留按谁的使用判 | 只按用户本人的使用；外部用户靠 `renames` 表的 null 条目兜底 | 全部去留判断 |
| Q5 本机没启用的插件 | **不默认删**（用户否决推荐项「默认删」）。每个插件单独问、单独拍板 | 8 个未安装插件：omp、task-keeper、style-plain-talk、style-adhd、style-wenyan、session-auto-title、worktree-flow、plugin-eval |
| Q6 Codex 兼容 | 这轮不动，以后单独再议 | `.codex-plugin/`、`.agents/plugins/marketplace.json` |

残余不确定：使用统计只覆盖本机会话；使用统计子代理报告 116 个候选项目目录里有 35 个的 settings 读不到（转述，未复核），未安装结论以 `~/.claude/plugins/installed_plugins.json` 为准。

重开条件：用户改主意，或第二批发现某条注入其实属于纪律而非风格。

## 第二轮：第一批插件与技能去留（2026-12-10 用户答复）

用户原话（逐字）：

```text
Q7-这个洞察和claude-code原生的洞察插件有何区别，如果没有是不是直接使用原生即可
8-不删
9-不删，另外这个中文消歧义插件和 stop hook中的并行复查功能 是不是有冲突，或者是不是可以在stop里面进行检查的时候引用这个功能
10-不删，但是要反思为何从未被引用并执行，强化这部分内容，或者强制ai在调用show-me的时候触发
11-删除吧
12-思考目前有无其他skill插件中提供了类似的功能，或者这个功能是否可以合并入其他skill中
13-你负责论证是否有必要
14-保留
15-删
16-删
17-保留 但是不安装，目前我的cc中是有的就是默认大模型的默认风格吧
18-保留
19-删
20-保留
21-合并
22-  bash-guard.js  和   devkit-agent-browser 都删了
23-全修
24-session-review-import直接清理掉 claude-session-launch保留在当前插件，但是修复里面的写死本机路径；marketplace-cache-sync 去掉 升级 「第六步：升级 dws CLI 的流程；其他按照建议搬迁或者修复
25-全清

注意：上面的所有修复/清理都要考虑受影响的地方也要跟着处理，不要出现死链/丢失/错误等附带伤害
```

| 题 | 对象 | 拍板 | 状态 |
|---|---|---|---|
| Q7 | devkit-insight | 用户追问与官方 explanatory-output-style 的区别 | 待答复后拍板 |
| Q8 | codegraph-hint、codegraph-index | 不删（用户否决推荐项「删」） | 定 |
| Q9 | zh-disambiguate | 不删（用户否决推荐项「删」）；追问与 Stop 并行审查是否冲突、能否接入 | 不删已定；接入待拍板 |
| Q10 | diagram-types | 不删（用户否决推荐项「删」）；要求查明从未被调用的原因并强化，或在画图时强制触发 | 不删已定；强化方案待拍板 |
| Q11 | discover-unknowns | 删 | 定 |
| Q12 | devkit-ultraverify | 用户要求先查有无同类功能、能否并入别的 skill | 待拍板 |
| Q13 | devkit-complexity-first | 用户要求 AI 论证有无必要 | 待拍板 |
| Q14 | devkit-excalidraw-diagram | 保留（用户否决推荐项「删」），show-me 的 Excalidraw 路由随之保留 | 定 |
| Q15 | devkit-omp | 删 | 定 |
| Q16 | devkit-task-keeper | 删，依赖它的地方同步处理 | 定；radnove 侧处置细节待拍板 |
| Q17 | 三个文风插件 | 保留、不安装（用户否决推荐项「全删」）；用户本机用默认风格 | 定 |
| Q18 | devkit-session-auto-title | 保留（用户否决推荐项「删」） | 定；其 `--setting-sources` 缺陷并入 Q23 修 |
| Q19 | devkit-worktree-flow | 删 | 定 |
| Q20 | devkit-plugin-eval | 保留 | 定 |
| Q21 | readable-citations 并入 clickable-paths | 合并，落盘统一写相对路径 | 定 |
| Q22 | bash-guard.js 与 devkit-agent-browser | 两个都删（用户否决推荐项「把 bash-guard 搬进 agent-browser」） | 定 |
| Q23 | 已核实的错误 | 全修（第 2 条随 Q22 删除失效） | 定 |
| Q24 | 隐私与公司专用内容 | session-review-import 直接删；claude-session-launch 留在 devkit-tool、修掉写死的本机路径；marketplace-cache-sync 删掉第六步 dws 升级；gitlab-dash.js 按建议迁到 radnove | 定 |
| Q25 | 残留 | 全清 | 定 |

附加约束（用户当轮明令）：每项删除、合并、修复都要同步处理受影响的地方，不留死链、不丢内容、不引入新错误。

## 第三轮：待定题拍板（2026-12-10 用户答复）

用户原话：

```
Q9-c
Q10-a
另外：（引用了 Q10 的四条调用统计）
这些为了使ai输出更易读的skill和插件尝试全部挪到同一个插件里面，控制整个marketplace里面插件的数量
其他都按照建议来
```

| 题 | 拍板 |
|---|---|
| Q7 | 保留 devkit-insight，不换官方 explanatory-output-style（按建议） |
| Q9 | c：Stop 审查不加中文消歧一路，3.11 仍靠注入规则加按需技能（用户否决推荐项 a） |
| Q10 | a：调 svg-diagram / excalidraw 前加 PreToolUse 闸，要求先调 diagram-types，args 以「图型已定：」开头可放行；show-me 第 19 行挪进 SVG 小节 |
| Q12 | a：ultraverify 并入 devkit-second-opinion 作证伪模式，删插件与关键词 hook，renames 指向 devkit-second-opinion |
| Q13 | 删 devkit-complexity-first，renames 记 null |
| Q16a | a：debug-ones-writeback 改成独立技能，去掉对 task-keeper 契约的依赖 |
| Q16b | a：只为 task-keeper 服务的功能一起删 |
| 新增 Q26 | 为使 AI 输出更易读的技能与插件尝试合并进同一个插件，控制插件总数；范围待本轮拍板 |
| 新增 Q27 | 用户当轮追加：radnove-sdlc 插件也删（它在 hooks.json、sdlc_routing.py、sdlc_writer_guard.py、测试、README、技能正文多处引用 task-keeper）；之后再分析 radnove 市场里还有哪些插件要清理 |

## 第四轮：Q26 拍板（2026-12-10 用户答复「Q26-a」）

| 题 | 决定 |
|---|---|
| Q26 | a：devkit-clickable-paths、devkit-readable-citations（Q21 合并一并落在这里）、devkit-insight、devkit-svg-diagram、devkit-excalidraw-diagram 五个插件，加上 devkit-tool 的 show-me、diagram-types 两个技能，合成新插件 `devkit-readable`（1.0.0）；洞察框补环境变量开关；三个文风插件保持独立。renames 五个旧名指向 devkit-readable。未选：b（文风也并入）、c（只合画图）、d（只做 Q21）。Q10 画图闸随新插件落地。残余不确定：多个旧名指向同一新名且启用状态不同时的 enabledPlugins 迁移行为，动手前实测。 |

Q26 残余不确定已实测（2026-12-10，Claude Code 2.1.340，隔离 CLAUDE_CONFIG_DIR 黑盒实测，未读源码）：renames 迁移只搬 enabledPlugins 里值为 true 的旧键（删旧键、写新名 true），false 的旧键原样留下；多个旧名指向同一新名时任一为 true 新名即 true，与顺序无关；新名已有键时不覆盖；rename 为 null 只删键、不卸载。迁移发生在 marketplace update 之后第一次 CLI 启动。据此五个旧名全部写 `"旧名": "devkit-readable"`，停用的 excalidraw 写进去也无害。新名缓存是否自动落盘未验证。

本机落地（2026-12-10）：marketplace update 之后的 `claude plugin` 子命令没有触发 renames 迁移，devkit-readable 未自动安装。改为手动 `plugin install --scope user devkit-readable`，并卸载 8 个已删除或已合并的旧插件（user 8 条，另有 devkit-ultraverify 的 local 1 条）。

## 第五轮：radnove 精简（2026-12-10 用户答复「Q33-保留，其他按照推荐」）

| 题 | 决定 |
|---|---|
| Q28 | a：删 radnove 仓 `scripts/migrate_queue_to_files.py`（v2 单文件 issues.yaml 迁 v3 的一次性脚本，全仓无引用） |
| Q29 | a：撤掉 radnove-core 每轮注入的第 2 条红线（submodule gitlink 确认），规则只留在技能里；hook 测试同步改 |
| Q30 | a：submodule-gitlink-update 的通用规则并入 devkit-tool:cascade-pull，公司专用绕法留 radnove-core 作 reference；触发短语不丢 |
| Q31 | a：mq-alarm-owner 并入 radnove-ops:ops-mq，同时修过期的凭据说明；renames 补一条 |
| Q32 | a：审计查出的事实错误全修（dws 指向不存在的官方技能、注入段数、仓根 README 技能数、ops-prod 登录说明、preflight 正则误判、诊断技能边界），各插件升补丁版本 |
| Q33 | 保留 radnove-jenkins、radnove-iteration、radnove-release，不删 |

## 第六轮：第五轮收尾（2026-12-10 用户答复「Q35-b / Q36-删除radnove中所有与dws相关的插件和指令，我本地全局已经安装了最新的钉钉skill」）

| 题 | 决定 |
|---|---|
| Q31 补记 | 原定「renames 补一条」未做：renames 只表达插件改名，表达不了技能换插件；去向改写在 radnove-ops README |
| Q34 | a（用户答「a」）：补回 mq-alarm-owner 并入 ops-mq 时丢的触发短语，阈值类短语压短；radnove-ops 0.8.2（radnove 仓 683fac1） |
| Q35 | b：故障分诊脚本 `sources.py` 撞 1005 时自动 `cred login ops-prod`（timeout=90）的行为保留 |
| Q36 | 用户改为：删除 radnove 中与 dws 相关的技能与指令（radnove-core:dws 技能、dws 写操作守卫 hook 全套、注入文本里的 dws 规则）；仍以 dws CLI 为工具的技能保留，指向改到官方 dingtalk-* skill。原 Q36 的 a/b 选项作废 |
| Q36 修订 | 用户 2026-12-10 看到「删闸后群发、删文档不再强制弹窗」的提醒后答「那不能删除，要想办法把这部分还原回来」：钉钉写操作确认闸（pre-tool-use-dws-write.sh 一套）还原并补认官方新写法，radnove-core 7.1.0；dws 技能与两节会话注入仍删除 |
| Q37 | 用户 2026-12-10 答「6 处偏保守的归类改吧」。6 处中实为偏保守的 3 处已放宽（radnove-core 7.1.1，ed9cc4b）：aitable +app-get/+app-page-list 按只读放行；带 --dry-run 的 dws 调用不弹框；sheet delete-sheet/delete-dimension 回到 7.1.0 前放行。另 3 处（自己视角操作、add-emoji/set-pin-msg、多维表附件与批量改按建表人判）本来就是放行方向，维持不动 |
