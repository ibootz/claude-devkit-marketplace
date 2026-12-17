---
name: design-handoff
description: 把设计单元交给实施方并处理回流：跑交接门禁，补判契约冲突与重大评审发现，写有条件交接三项、留给实施期清单与边界契约，生成新一版交接包；实施方报回问题时先分诊。
when_to_use: 用户说「这个单元能交接了吗」「出交接包」「实施方报回一个问题」「出新一版交接包」时用。单元还在探索中走 design-write；上游变动的重核走 design-resume。
---

# 交接与回流

只有 `方案交接` 型空间能出交接包。交接包是通用 md，不绑定某个 spec 插件；插件不投递、不要求签收、不跟踪实施进度。

## 共同约定

- 命令：下文 `dd` 是 `python3 "<本 skill 目录>/../../scripts/dd.py"` 的简写，`<本 skill 目录>` 是本 SKILL.md 所在目录；执行前先拼上它的绝对路径再展开，不按当前工作目录解析。不在空间目录里时，在子命令前加 `--space <空间根>`；要解析回执时加 `--json`，按 `result` 与 `errors[].code` 分支。
- 参数以 `dd <子命令> --help` 为准；`set` 只收 `字段=值`、`--unset` 与 `--also`（改单元标题时连带改写链接的空间外目录：空间字段 `link_roots` 登记的自动并入，`--also` 只临时追加），理由写在 `move --note`。
- `set` 对 JSON 值的字段（`clock`、`authority`、`parties` 等）整体覆盖：只改其中一项时，先 `dd show <ID>` 读原值，合并后整体写回。
- 改数据只经 `dd`：`data/`、`views/`、`space.json` 不手改。`design/` 正文用编辑工具改（Claude Code 的 Write / Edit，Codex 的 apply_patch）。`records/`、`handoffs/`、`snapshots/` 只用编辑工具与 `dd` 写，不用 `sed -i`、重定向、`cp`、`mv`，也不在 shell 里调 `apply_patch`：Bash 改写不经 hook 拦截。
- 过程记录：先 `dd new record --title <标题> --owner <负责人> --set kind=<类别>`，再按回执里的 `body` 路径用编辑工具一次写完正文（Claude Code 用 Write 新建，Codex 用 apply_patch 的 Add File）。文件非空后 hook 拒绝改写。
- 补充或更正一条已落盘的过程记录：`dd new record` 新建一条，再 `dd link <新记录ID> amends <原记录ID>`；原记录结论因此失效时，`dd move <原记录ID> 部分失效 --note "<新记录ID> 更正了……"`（全部失效用 `作废`）。
- hook：`DEVKIT_DESIGN_GUARD=off` 关闭两道闸；装上或升级插件后要重启会话，hook 才生效。
- 向负责人提问之前，先过 [decision-filter.md](../../references/decision-filter.md)。

## 交接

出交接包是外部单向门第 1 条：任何自主档位都要负责人同意才跑 `dd handoff`；全自动档把它记为停点，由 design-guide 攒齐后一并汇报。

### 1. 跑门禁

1. `dd stale --json`：本单元相关的 `BASIS_OUTDATED`、`STATE_CONFLICT` 先处理（过时事实走 design-resume 重核）。
2. `dd coverage`：本单元承接的需求没有缺口。
3. `dd gate <UN-ID> --json`：退出码恒为 0，按 `result.verdict` 分支——`无条件`、`有条件`、`不能交接`；`result.conditions` 是六条逐条结果（`no`、`result`、`reasons`、`data`），`result.extra` 是四项附加检查（`key` 为 `status` 单元状态、`blockers` 其余阻塞、`depends_on` 依赖的单元已可交接或同包交出、`provisional` 依据里没有 AI 暂定拍板），`result.pending_human` 列出还要人判的条件号（2、4 里没有适用项的标 `无适用项`，已有人判记录的取记录结论，都不在列），判断用的数据在 `conditions` 对应条目的 `data` 里。
4. `warnings` 里有 `MENTION_ONLY`（单元正文 `[[ID]]` 提到、但没有结构化关系连到的事实，不计入成熟度判档）：逐条列给负责人，问这条事实是不是本单元的依赖。是依赖就 `dd link <UN-ID> relies_on <FA-ID>` 后重跑 `gate`（它的成熟度随即计入，可能改判）；只是背景就忽略，在交接回复里说明已确认。AI 不自行认定背景而略过。见 [handoff-and-backflow.md](../../references/handoff-and-backflow.md)「脚本已经判的部分」。
5. `不能交接`：把不满足的条目逐条列给负责人，回到对应 skill 处理：需求缺口走 design-write「5. 回头校对需求」；阻塞型假设未处置走 design-decide「3. 吸收答复」里的假设流转；到期时钟项走 design-resume「5. 到期项与重开条件」；依赖 `蓝图`、`明确不支持`、`未表态` 的能力，换兜底、暂缓或登记错位（design-decide「4. 错位、诉求、绕行、对外稿」）；条件 6 的原因里只有 `COND_MISSING`、`COND_INCOMPLETE`（`data.tier` 仍为 `有条件`）的，不回别的 skill，按下面第 2 步第 3 节补三项后重跑 `gate`；条件 2、4 是人判 `不满足` 的，按第 2 步对应节处理后改写 `gate_judgments`；附加项 `depends_on` 不满足的，先推进被依赖的单元到可交接，或把它与本单元放进同一个交接包（`dd handoff` 一次列出）；附加项 `provisional` 不满足的，把依据里的 AI 暂定拍板逐条请负责人确认或推翻（design-decide「3. 吸收答复」）。其余情况本节到此为止。

完成判据：拿到 `verdict`；`不能交接` 时每条原因都已列给负责人。

### 2. 补判第 2、4 条，写交接内容

读 [handoff-and-backflow.md](../../references/handoff-and-backflow.md) 第 1～4 节：

- 第 1 节（门禁第 2 条）：对条件 2 的 `data` 给出的已收敛兄弟单元与契约，逐条比对接口与事件约定、调用时序、「明确不做」与对方前提。只写在正文里的跨单元约定先 `dd new contract` 补登记、`dd link <CT-ID> binds <UN-ID>`，再比对。有冲突即不能交接，冲突按 design-decide 分级。
- 第 2 节（门禁第 4 条）：对未处置的拍板级事项看实质处置；状态是已处置、实质没处置的按未处置算，告诉负责人是哪一条。
- 第 2、4 条判完、负责人认可后写回：`dd set <UN-ID> gate_judgments='{"2":{"result":"<满足|不满足>","by":"<判定人>","note":"<理由>"},"4":{…}}'`（`at` 自动补；只写有适用项的条；整体覆盖，改一条先 `dd show` 合并）。重跑 `gate`，`pending_human` 为空、没有 `JUDGMENT_OUTDATED` 才算判完；交接包会写明判定人、时刻与理由。
- 第 3 节（依赖里有 `实现中` 或 `书面约定` 时）：用 `dd set <UN-ID> conditions='[{"fact":"<FA-ID>","limit":"<使用限制>","recheck_at":"<YYYY-MM-DD>","fallback":"<失败退路>"}]'` 给每个 `实现中`、`书面约定` 的依赖写一条结构化三项，`gate` 会查齐（缺条目 `COND_MISSING`、缺项 `COND_INCOMPLETE` 都判不能交接）。整体覆盖：追加一条先 `dd show` 读出原数组再合并写回。最早的 `recheck_at` 由脚本并进单元 `clock.deadline`，不用手挂。
- 第 4 节：`dd list --type issue` 里 `grade` 为留给实施期的事项，每条在 `default_value` 写清自决边界；边界契约写 `examples`（JSON 数组，一正一反），只写到方案层。

完成判据：第 2、4 条的判断能指到具体契约或事项，并已写进 `gate_judgments`；有条件交接的每个 `实现中`、`书面约定` 依赖在 `conditions` 里三项齐全，重跑 `gate` 结论为 `有条件`；每条留给实施期的事项都有边界。

### 3. 出交接包

1. 状态为收敛中的单元先 `dd move <UN-ID> 可交接`（`move` 不跑门禁，门禁在 `handoff` 里强制重跑）。已交接的单元（换基线、随新版包带上）不 `move`，直接列进下一条命令：状态机没有「已交接 → 可交接」，`handoff` 本身接受被取代版里仍已交接的单元。
2. 生成：

   ```bash
   dd handoff <UN-ID> [<UN-ID> ...]          # 有多条交接链时加 --supersedes <HO-ID>，另起一条链用 --supersedes none
   ```

   被取代那一版里仍为已交接的单元必须一并带上（否则报 `HANDOFF_DROPS_UNIT`）；任一单元门禁不过整体拒绝（`GATE_FAILED`），不写任何文件。
3. 交接包 md 落在 `handoffs/<HO-ID>.md`，生成后冻结，不改它。要改交接内容就改单元数据或正文，再出新一版。
4. 回复负责人：交接包「标题(ID)」与 md 路径、各单元档位、差异摘要、回执里「人判：」一行（与交接包里条件 2、4 的写法一致）；正文引用的过程记录只在交接包附录列来源索引，不内联全文，实施方要看全文需回设计空间；新版包按 [handoff-and-backflow.md 第 6 节](../../references/handoff-and-backflow.md#6-新一版交接包问42)补一段「对实施方意味着什么」。交接包由负责人发给实施方。

完成判据：`handoff` 回执成功；单元已到已交接并写了 `handoff_tier`。

## 回流

### 4. 分诊

实施方报回问题时先分诊，不直接改设计。先问清针对的是哪一版交接包（`HO-ID` 或版本号）。

按 [handoff-and-backflow.md 第 5 节](../../references/handoff-and-backflow.md#5-回流分诊问41问49问42)判五个去向之一：

- 要改设计：`dd move <UN-ID> 收敛中 --note "回流：<问题>，针对 <HO-ID>"`；现行包待更换写进本次回流记录。
- 新增阻塞错位：`dd new mismatch …`，`dd link <MM-ID> blocks <UN-ID>`，单元退回收敛中（同上）。
- 实施期自决：答复「按边界自行决定」，不改设计。
- 澄清：指出位置；写法易误读的，登记一条默认项，下一版包改写法。
- 上游变动：判是否补全或兼容升级，转 [recheck.md 第 2 节](../../references/recheck.md#2-补全与兼容升级可直接刷新基线问4201-5-第-6-条)，其余按 design-resume「3. 重核并给结论」给四类结论。

只有前两种退回单元。每次回流落一条过程记录（`kind=回流`），写明针对哪一版、去向、原因类别（「上游真的变了」或「本组漏问了」）。

完成判据：回流记录写齐版本、去向、原因类别；只有两种去向退回了单元。

### 5. 新一版交接包

单元退回后重新过门禁、上游补全或兼容升级只换基线、单元拆分合并时，回到第 1 步重走，`handoff` 自动写取代链与差异摘要。只改错别字这类不影响实施的改动，不出新版。

完成判据：新版包取代了旧版（视图 `handoffs.md` 的「现行状态」列显示旧版已被取代）。
