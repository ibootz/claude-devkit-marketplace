---
name: design-resume
description: 设计空间的冷启动与只读重核：出分层摘要，比对新旧上游快照，重核过时事实并给受影响单元四类结论，到期时钟项请负责人四选一。
when_to_use: 用户说「现在什么状态」「上游更新了」「重核一下」「哪些到期了」时用；会话开始先进 design-guide，由它转来出冷启动摘要。还没有空间走 design-init；实施方报回问题走 design-handoff。
---

# 冷启动与重核

只读重核可以自动跑，不用等负责人点头；改单元状态、刷新基线、处置到期项要负责人确认。

## 共同约定

- 命令：下文 `dd` 是 `python3 "<本 skill 目录>/../../scripts/dd.py"` 的简写，`<本 skill 目录>` 是本 SKILL.md 所在目录；执行前先拼上它的绝对路径再展开，不按当前工作目录解析。不在空间目录里时，在子命令前加 `--space <空间根>`；要解析回执时加 `--json`，按 `result` 与 `errors[].code` 分支。
- 参数以 `dd <子命令> --help` 为准；`set` 只收 `字段=值`、`--unset` 与 `--also`（改单元标题时连带改写链接的空间外目录：空间字段 `link_roots` 登记的自动并入，`--also` 只临时追加），理由写在 `move --note`。
- `set` 对 JSON 值的字段（`clock`、`authority`、`parties` 等）整体覆盖：只改其中一项时，先 `dd show <ID>` 读原值，合并后整体写回。
- 改数据只经 `dd`：`data/`、`views/`、`space.json` 不手改。`design/` 正文用编辑工具改（Claude Code 的 Write / Edit，Codex 的 apply_patch）。`records/`、`handoffs/`、`snapshots/` 只用编辑工具与 `dd` 写，不用 `sed -i`、重定向、`cp`、`mv`，也不在 shell 里调 `apply_patch`：Bash 改写不经 hook 拦截。
- 过程记录：先 `dd new record --title <标题> --owner <负责人> --set kind=<类别>`，再按回执里的 `body` 路径用编辑工具一次写完正文（Claude Code 用 Write 新建，Codex 用 apply_patch 的 Add File）。文件非空后 hook 拒绝改写。
- 补充或更正一条已落盘的过程记录：`dd new record` 新建一条，再 `dd link <新记录ID> amends <原记录ID>`；原记录结论因此失效时，`dd move <原记录ID> 部分失效 --note "<新记录ID> 更正了……"`（全部失效用 `作废`）。
- hook：`DEVKIT_DESIGN_GUARD=off` 关闭两道闸；装上或升级插件后要重启会话，hook 才生效。
- 向负责人提问之前，先过 [decision-filter.md](../../references/decision-filter.md)。

## 步骤

### 1. 取数

1. `dd check`：有错误先报给负责人并按报错修好，再往下走（`brief` 等只读命令在坏数据上照常跑，但 `warnings` 里会有 `DATA_INVALID`）。警告里有 `DOC_STALE`（空间根的人读文档落后于数据）或 `BODY_NAME_OUTDATED`（单元正文文件名与标题不符）时，写进摘要的建议下一步：前者转 design-close「5. 生成或重写」，后者跑 `dd rename-bodies --dry-run` 给负责人看清单。`LINK_ROOT_MISSING`（`link_roots` 登记的空间外目录不存在）照原文转告负责人，问目录搬到哪后用 `dd set <SP-ID> link_roots=…` 改。
2. `dd list --type unit`：没有单元时不出摘要，看 `space.json` 的 `goal`。`goal` 已写（刚立项）：转 design-write「1. 定单元与下一步」建第一个单元，本 skill 到此结束。`goal` 为空：先问「这个空间帮谁做哪个决定」，按 [space-and-upstream.md 第 1 节](../../references/space-and-upstream.md#1-空间选哪一类问54)补齐后再转 design-write。
3. `dd brief --json`：到期、失效假设、零阻塞单元、高杠杆卡点、最近变化、过时与错误计数。`brief` 的快照比对栏目前恒为空，比对用下一步的 `snapshot diff`。
4. 负责人说上游更新了：先让他给出新材料的本机路径，`dd snapshot add <US-ID> <本地源路径> --version <版本>` 落新快照（命中密钥的处置同 design-init「4. 拉第一份快照」，交人确认）；只是口头说了变动、没有材料时，记进本次重核的过程记录，相关单元按证据不足处理。

完成判据：`check` 无错误；拿到 `brief` 回执。

### 2. 比对快照、找过时依据

1. 对每个有新快照的上游：`dd snapshot diff <新快照ID>`（与同一上游上一份比）；只有一份快照时报 `NO_BASE`，跳过。要比任意两份时给两个 ID，旧的在前。
2. 改名候选：负责人确认的，`dd new term --title <新词> --owner <负责人> --set renamed_from=<旧词>` 记下。
3. `dd stale --json`：看 `result.counts` 与各条明细。`BASIS_OUTDATED`（依据过时）是本轮重核对象；`result.unchanged` 里的事实所依据的文件没变，不重核，`dd set <FA-ID> snapshot=<新快照ID>` 跟上即可（`verified_at` 不改）；`BASIS_INVALID`、`BROKEN_LINK`、`ORPHAN`、`STATE_CONFLICT` 列进摘要第 4、5 层。

完成判据：每个上游的变化都有 diff 结果或注明「无新快照」；拿到 `stale` 计数。

### 3. 重核并给结论

只重核 `stale` 报出的过时事实，不重读全部单元正文。

1. 隔离层上游先查边界契约（[recheck.md 第 1 节](../../references/recheck.md#1-四类重核结论问49)「隔离层捷径」）。契约没被打破时，依赖它的单元直接判仍成立，相关过时事实不逐条核实：照下面「仍成立」一样把 `snapshot`、`verified_at` 改到新快照，并在本轮重核记录里写明「按隔离层捷径判定」与所依据的契约 `[[CT-…]]`。
2. 对每条过时事实对着新快照核实；对每个依赖它的单元（`dd impact <FA-ID>` 列出），按 recheck.md 第 1 节给四类结论之一：仍成立 / 阻塞已解除 / 需改判 / 证据不足。
3. 判断这次变动是不是补全或兼容升级，按 [recheck.md 第 2 节](../../references/recheck.md#2-补全与兼容升级可直接刷新基线问4201-5-第-6-条)，依据写进摘要第 3 层。
4. 来源之间冲突（文档与源码说法不一）：转 [space-and-upstream.md 第 3 节](../../references/space-and-upstream.md#3-按主题的权威顺序问48)，用权威顺序形成临时判断，冲突本身登记（走 design-decide）。
5. 结论落数据，先向负责人列出结论与依据，确认后执行：
   - 仍成立、补全、兼容升级：`dd set <FA-ID> snapshot=<新快照ID> verified_at=<带时区时刻>`。
   - 需改判：先 `dd impact <FA-ID>`。改判波及两个以上单元或任一已交接单元时，转 design-decide「4. 错位、诉求、绕行、对外稿」的重大改向，先写提案稿、拍板前不改正式设计；只波及一个未交接单元时 `dd move <UN-ID> 收敛中 --note "<哪条事实变了>"`。
   - 证据不足：在单元 `clock` 里写 `trigger`「待查：缺……」（原有 `clock` 先读出来合并，保住 `deadline`、`on_expire`），不刷新基线，状态不动。
   - 阻塞已解除：只提示单元可前进；负责人确认后再处置阻塞源（走 design-decide）。
   - 已交接单元的基线要换：转 design-handoff 出新一版交接包。
6. 本轮重核落一条过程记录（`kind=重核`），列出每条事实、每个单元的结论与依据。

完成判据：`stale` 报出的每条过时事实都已重核、按隔离层捷径判定（记录写明契约），或标了待查；每个受影响单元都有四类结论之一；需改判的已 `move` 并带 `--note`，或已转提案稿。

### 4. 出分层摘要

按 [recheck.md 第 3 节](../../references/recheck.md#3-冷启动摘要分层问51)的八层顺序呈现：目标与边界 → 单元状态 → 上次以来的变化 → 到期与阻塞 → 失效假设 → 零阻塞单元 → 高杠杆卡点 → 建议的下一步。第 8 层取前沿：按 [guide-and-autonomy.md 第 3 节](../../references/guide-and-autonomy.md#3-前沿取数与排序)排出前沿，首选写前沿第一题，备选写第二、三题（最多两个），各写一句为什么排在后面；前沿为空时写「前沿为空，请确认是否已对齐」。

- 按负责人过滤时，阻塞本人单元的他人到期项另起一栏列出，不过滤掉。
- 投入超过 `space.budget` 时，在摘要末尾列四个选项，见 [space-and-upstream.md 第 5 节](../../references/space-and-upstream.md#5-投入上限问64)。负责人选定后落数据：缩小范围——把不做的部分写进单元边界，需求按 design-write「5. 回头校对需求」定去向；追加投入——`dd set <SP-ID> budget=<新上限>`，原因写进当轮过程记录；暂缓——`dd move <UN-ID> 暂缓 --set clock='{"deadline":"<日期>"}'`；作废——`dd move <UN-ID> 作废 --note "<原因>"`。
- 对象一律写「标题(ID)」。
- 摘要以 `dd` 数据为准（`brief`、`list`、`stale`、`clock` 与对象当前字段）。过程记录正文里的「下一步」只作历史参考；它与 `dd` 数据或更晚的记录冲突时，按后者写，并在摘要里指出冲突的记录「标题(ID)」与现状，见 [recheck.md 第 3 节](../../references/recheck.md#3-冷启动摘要分层问51)。

完成判据：八层齐全；没有漏掉阻塞本人的他人到期项；第 8 层的首选就是按 guide-and-autonomy.md 第 3 节排出的前沿第一题，能指到当前 `dd` 数据，不是照搬旧记录里的计划。

### 5. 到期项与重开条件

`brief` 的到期栏（或 `dd clock`）列出的已到期项，按 [recheck.md 第 4 节](../../references/recheck.md#4-到期项与重开条件失效问50问56问71)逐项请负责人四选一：续期、启用退路、恢复收敛、作废，每项带推荐；落数据的写法照该节表格。拍板的 `reopen_when` 所等的事已取消时，一并提示负责人改写、撤掉或转拍板级事项。

完成判据：每个到期项都有负责人的选择且已落数据；重开条件失效的拍板都已提示。
