---
name: design-decide
description: 设计空间的决策与台账：冒出的问题按决策三问分级，拍板级分批带推荐提问；吸收答复，登记拍板、关键假设、错位、对外诉求、临时绕行；起草对外对齐稿与重大改向提案稿。
when_to_use: 冒出问题要不要问负责人、负责人答复了一批题、要登记拍板或假设、要确认或推翻 AI 暂定拍板、上游与期望对不上、要给产品或平台起草对齐稿时用。只是写正文走 design-write。
---

# 决策与台账

裁决口径按空间的自主档位（`dd brief --json` 的 `result.autonomy`）：引导档、推进档只分级、登记、起草，不裁决；全自动档只落「AI 暂定」拍板，裁定权仍归负责人，由他事后确认或推翻（[decision-filter.md 第 7 节](../../references/decision-filter.md#7-按档位的裁决口径08-24)）。任何档位都不向外发送，不裁决来源冲突。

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

### 1. 分级

对每个冒出的问题，新建事项之前先过 [decision-filter.md](../../references/decision-filter.md) 第 1、2 节：三问全「是」为拍板级；否则选默认项、有意不定、留给实施期之一。第 3 问「卡后续」用 `dd impact <ID>` 或单元的阻塞关系确认，不凭印象。

```bash
dd new issue --title <问题> --owner <负责人> --set grade=拍板级                       # 进待答
dd new issue --title <问题> --owner <负责人> --set grade=默认项 --set default_value=<取值>
dd new issue --title <问题> --owner <负责人> --set grade=有意不定 --set awaiting=<等什么信号、谁来定>
dd new issue --title <问题> --owner <负责人> --set grade=留给实施期 --set default_value=<实施方自决边界>
dd link <IS-ID> blocks <UN-ID>      # 卡住某个单元时：待答的拍板级事项与未处置的错位都要挂，否则 check 报 BLOCKER_UNANCHORED
dd link <IS-ID> about <任意ID>      # 一般关联
```

卡点卡的是一个单元时挂 `blocks`；一个单元要等另一个单元先交接时，在两个单元之间写 `dd link <依赖方UN-ID> depends_on <被依赖UN-ID>`，依赖方因此被间接卡住，不必再给依赖方单独挂 `blocks`。

留给实施期的自决边界写进 `default_value`：事项没有专门的边界字段，交接包 md 会把这个字段以「默认：…」列在该事项后面。

未分级的新事项判为拍板级，或已登记的事项升为拍板级（默认项被推翻、有意不定等到了信号）：`dd move <IS-ID> 待答 --set grade=拍板级`。

完成判据：每个问题都能对三问逐一说出「是 / 否」及理由，并已按分级登记。

### 2. 提问

每轮提问按 [decision-filter.md 第 3 节](../../references/decision-filter.md#3-每批提问分批带推荐预算第四五轮问3401-5-第-5-条)：

- 一批只放互不依赖的拍板级问题；共用同一约束的放同一批，并写明关系。
- 每题带推荐答案与一句理由。
- 每批不超过 5 题，超出的留在待答，进工作队列（`dd list --type issue --status 待答`）。
- 本轮按默认推进的事项在回复末尾一次列出，每项一行写取值与理由，注明可推翻。
- 推进档：每题的推荐取一份强模型建议，来源按 decision-filter 第 7 节的三级退路如实写在题面。
- 全自动档：拍板级事项不问，按第 7 节先判材料够不够、不够在空间内补（没核实的数字与现状登记关键假设，要上游答复的起草错位或诉求但不发送），够了取建议、落 AI 暂定、处置事项，攒到 design-guide 停下时一并汇报；补材料上限用完仍不够就记为停点（design-guide 接着推进不受它影响的题），停下时列出缺哪些材料、找谁要。

完成判据：本批题数不超预算；每题有推荐（推进档带建议来源）；默认项已一次列出；全自动档每条 AI 暂定的 `advice` 三项齐全、它回答的事项已处置。

### 3. 吸收答复

负责人答复后，按 [decision-filter.md](../../references/decision-filter.md) 第 4～6 节逐题吸收：

1. `dd move <IS-ID> 已答待吸收`。
2. 按答复建或改目标对象：
   - 拍板：`dd new decision --title <结论> --owner <负责人> --status <已定|部分已定|已下放> --set decider=<拍板人> --set content=<决定内容> --set basis=<事实ID>`（多个用逗号分隔；`basis` 只能指向上游事实、拍板、过程记录，依据只有本轮答复时，先落第 4 条的过程记录，再 `dd set <DC-ID> basis=<PR-ID>`），再 `dd link <IS-ID> about <DC-ID>`。下放写 `delegate`（JSON：给谁、范围、时点）；部分已定的待定部分拆成新的拍板级事项；口头结论同样先登记成拍板才能进正式设计。
   - 修正旧拍板：`dd link <新DC-ID> corrects <旧DC-ID>`，再 `dd move <旧DC-ID> 被修正 --note "<新DC-ID>"`。
   - 关键假设：`dd new assumption … --set condition=<错了会怎样> --set blocking=<true|false>`。
   - 改设计：改 `design/` 正文（写法走 design-write「3. 骨架与正文」）。
   - 假设有了结论（实测、上游答复、负责人确认）：`dd move <AS-ID> <已证实|已推翻|条件失效> --note "<依据>"`。推翻或条件失效时先 `dd impact <AS-ID>` 列出受影响的拍板、单元与交接包交负责人；依赖它的单元退回收敛中，波及两个以上单元或任一已交接单元时走本 skill 第 4 步的重大改向。
   - AI 暂定的确认：`dd confirm <DC-ID> --decider <负责人>`（转已定，`decider` 改为负责人；`move … 已定` 会被拒）。推翻：新拍板 `corrects` 它再 `move <暂定DC-ID> 被修正`，或 `move <暂定DC-ID> 已撤题 --note <原因>`；被它处置过的事项（已处置是终态，拉不回待答）与依赖它的单元按 decision-filter 第 7 节「推翻后，被它处置过的事项怎么办」处理：另起事项 `about` 原事项、重新挂 `blocks`、改挂 `decided_by`。
   - 撤题：问题本身不再成立时，事项按写理由关闭结案；要留拍板记录的，`dd new decision --title <原问题> --owner <负责人> --status 已撤题 --set content=<撤题原因>`。已定的拍板不能 `move` 到已撤题（状态机没有这条边），要推翻它就新建拍板 `corrects` 它。
3. 结案一次写入状态与出口：`dd move <IS-ID> 已处置 --set exit=<转拍板|转关键假设|转错位|改设计|写理由关闭>`。
4. 落一条过程记录（`kind=讨论`），回链当轮题面：题号、选项、适用范围；负责人简答「都按建议」时同样回链。

完成判据：每条已答事项都到了已处置并有 `exit`；简答都回链了题面。

### 4. 错位、诉求、绕行、对外稿

这一类转 [mismatch-and-requests.md](../../references/mismatch-and-requests.md)，按节执行：

- 错位：`dd new mismatch --title <对不上的一处> --owner <负责人>`，阻塞单元时 `dd link <MM-ID> blocks <UN-ID>`。分歧标注写 `parties`（JSON）、`interim`、`owed`（全部确认后写 `owed='[]'`），见 decision-filter.md 第 5 节。解决路径按 mismatch-and-requests.md 第 1 节，依上游 `relation` 推荐首选，负责人选定。
- 对外诉求：登记前按第 3 节跨空间查重；新建 `dd new request --title <要什么> --owner <负责人> --set target=<对方>`，关联错位用 `dd link <RE-ID> about <MM-ID>`。答复回来写 `sent`、`reply`、`outcome`，落进设计后 `dd set <RE-ID> landed=true`。
- 临时绕行：按第 2 节先用 `dd list --type contract` 核对红线，再 `dd new workaround … --set breaks=… --set risk_owner=<人> --set exit_condition=… --set return_to=… --set clock='{"deadline":"<日期>"}'`，五项缺一不算可用。
- 对外对齐稿：按第 4 节裁剪清单逐条过；对方叫法缺对照时先 `dd new term --title <概念> --owner <负责人> --set ours=… --set product=… --set platform=…`。草稿交负责人发送。
- 重大改向：一次改判经 `dd impact` 波及两个以上单元或任一已交接单元时，按第 5 节先 `dd new record … --set kind=提案` 写提案稿；拍板前不改正式设计，拍板后一次落进正文，并 `dd link <PR-ID> absorbed_into <DC-ID>`。

完成判据：每条错位有首选路径且负责人已选；每条绕行五项齐全并核过红线；每条新诉求查过重；对外稿没有内部编号与快照原文。

### 5. 校验

`dd check` 退出码 0；`dd stale --json` 里因本轮修正、作废引起的 `BASIS_INVALID` 逐条列给负责人，说明要改哪些正文。`check` 不查依据，拍板缺 `basis` 只在 `stale` 里报 `ORPHAN`（「正式结论没有任何 basis」）：本轮新建的拍板命中时当轮补上，`dd set <DC-ID> basis=<事实ID 或 PR-ID>`（整体覆盖，已有值先 `dd show` 读出合并），补完重跑 `stale` 直到本轮拍板不再出现；旧拍板的 `ORPHAN` 列给负责人，不擅自补依据。

完成判据：回复里列出本轮登记与流转的对象（「标题(ID)」）和仍在待答的事项数。
