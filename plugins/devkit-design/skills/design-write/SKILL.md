---
name: design-write
description: 推进设计空间里的一个设计单元：按九步选下一步与方法，选骨架写正文，断言标〔事实〕〔假设〕〔判断〕并挂 [[ID]]，登记事实、假设、需求、契约，拆分合并单元，补需求覆盖。
when_to_use: 用户说「推进这个单元」「写方案正文」「补需求覆盖」「拆一下这个单元」或 check 报断言缺引用时用。要不要问负责人、登记拍板走 design-decide；审视预演走 design-review。
---

# 写方案

一次推进一个单元。九步是推荐顺序，不是关卡：缺什么证据就回到哪一步；唯一的硬闸在交接（design-handoff）。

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

### 1. 定单元与下一步

1. 选单元：`dd list --type unit`；负责人没点名时，取 `dd brief` 零阻塞单元（只含可推进的，间接被卡与等待上游单元另有两栏）里的第一个并说明理由。九步第 5 步分块之前，整个议题是一个单元：还没有单元就 `dd new unit --title <议题> --owner <负责人>`，回执里的 `body` 是正文路径 `design/<ID>-<标题>.md`；以后改单元标题用 `dd set <UN-ID> title=…`，正文文件与指向它的链接由脚本跟着改名（空间外引用它的目录加 `--also <目录>`）。
2. `dd show <UN-ID>`：看它承接的需求、依赖的事实与假设、阻塞它的对象。
3. 读 [nine-steps.md 第 1 节](../../references/nine-steps.md#1-九步与回环第四五轮问32)，按「手里缺什么证据」判下一步（不按上次停在第几步判）。

完成判据：在回复里写出当前单元缺的证据（按 nine-steps.md 第 1 节「判法：现在走哪一步」的四种情形之一，或「无缺口」）以及据此进入九步第几步。

### 2. 选方法（要负责人点头）

需要方法时读 [nine-steps.md 第 2 节](../../references/nine-steps.md#2-方法清单何时推荐哪一种第四五轮问31第二三轮)，推荐一种并用一句话说明它补哪个缺口、要几轮。负责人点头才跑；没有缺口就直接写，不推荐方法。九步第 8 步压力测试交给 design-review；全自动档里只读的多角色审视、多模型作答不等点头，由 design-review 按档位开跑。

完成判据：推荐的方法对应一个具体缺口，并已得到负责人点头；或写明了「无缺口，直接写」。

### 3. 骨架与正文

1. 新正文先按 [nine-steps.md 第 3 节](../../references/nine-steps.md#3-方案骨架精简档与完整档第四五轮问35)选精简档或完整档，骨架按单元选。
2. 写正文前读 [assertions.md](../../references/assertions.md) 第 1～3 节：
   - 第 1 节：每句断言以〔事实〕〔假设〕〔判断〕开头；〔事实〕必挂 `[[FA-…]]`，〔假设〕必挂 `[[AS-…]]`。
   - 第 2 节：`[[ID]]` 挂支撑它的最小集合；依赖拍板挂 `[[DC-…]]`，只提「还没定」挂 `[[IS-…]]`；源码坐标只写进 `fact.coordinate`。
   - 第 3 节：每条事实写齐坐标、核实方式、印证程度、核实日期。
   - 〔假设〕里带数字（容量、耗时、次数）就是估算：挂的 `[[ID]]` 里要有验证项，即写了 `verify_by` 的假设，或 `kind=预演` / `spike` 的过程记录。
3. 被引用的对象先建或后建都行（正文断链只由 `check` 报，不拦写命令）：

   ```bash
   dd new fact --title <一句话> --owner <负责人> --set upstream=<US-ID> --set coordinate=<仓库@版本:路径:行号> \
     --set verify_method=<读码|实测|书面文档> --set confidence=<单一来源|多个来源相互印证|与其他来源冲突> \
     --set maturity=<已实现|实现中|书面约定|蓝图|明确不支持|未表态> --set verified_at=<日期> --set snapshot=<SN-ID> \
     [--set snapshot_file=<快照目录里的相对路径>]   # 可选：事实出自快照里某个文件时写，新快照里它没变就不报过时
   dd new assumption --title <一句话> --owner <负责人> --set condition=<错了结论会怎样> --set blocking=<true|false> \
     [--set verify_by=<怎么验证>]   # 正文里这条假设带数字（估算）时必写
   dd link <UN-ID> relies_on <FA-ID>     # 依赖事实
   dd link <UN-ID> assumes <AS-ID>       # 依赖假设
   dd link <UN-ID> decided_by <DC-ID>    # 内容由拍板定
   ```

   成熟度怎么认见 [space-and-upstream.md 第 4 节](../../references/space-and-upstream.md#4-成熟度六级怎么认问27问58)；「没找到」记 `未表态`，上游文档写明而实现看不到的记 `书面约定`。
4. 正文非空后，单元可以 `dd move <UN-ID> 收敛中`（正文为空会被拒绝）。
5. 冒出「这里其实不知道」的问题：转 design-decide 分级登记，不在正文里自行拍定。

完成判据：本轮写的每句〔事实〕〔假设〕都挂了存在的 `[[ID]]`；每条新事实四项齐全。

### 4. 拆分与合并（九步第 5 步）

- 拆分：每块 `dd new unit --title <新块> --owner <负责人> --set split_from=<原UN-ID>`。
- 单元之间有先后依赖时：`dd link <依赖方UN-ID> depends_on <被依赖UN-ID>`，依赖方要等被依赖方可交接才能交接；写成环会被拒（`DEPENDS_CYCLE`）。要给原单元开子单元：`dd new unit --title <子议题> --owner <负责人> --set parent=<原UN-ID>`，再 `dd link <原UN-ID> depends_on <子UN-ID>`，子单元到可交接后原单元的间接被卡自动解除；何时开子单元（四条判据）与子单元结论怎么流回父单元，见 design-guide 与 [guide-and-autonomy.md 第 4 节](../../references/guide-and-autonomy.md#4-开子单元回流存量迁移)。
- 合并：新建合并后的单元，再 `dd supersede <新UN-ID> <被合并UN-ID> [<被合并UN-ID> ...]`：一条命令写好取代引用并把被合并单元转作废。被合并单元已交接时先 `dd move <UN-ID> 收敛中 --note "<原因>"`。
- 原单元上的依据、假设、拍板、错位逐条用 `link` / `unlink` 迁到新单元，或重新判定；不留悬空引用。拆分后原单元不再使用时 `dd move <原UN-ID> 作废 --note "已拆为……"`；合并时 `supersede` 已经作废了原单元，待迁的引用看 `dd show <原UN-ID>`：「它引用的」在新单元上重建，「引用它的」改指新单元（`stale` 只能查到后一半）。
- 跨单元的接口、事件、共用对象登记成契约：`dd new contract --title <契约名> --owner <负责人> --set scope=单元间 --set level=<红线|可协商>`，再 `dd link <CT-ID> binds <UN-ID>`（每个受约束单元一条）。
- 拆合依据落一条过程记录（`kind=讨论`）。

完成判据：新单元都能追到原单元；原单元的每条引用都有去处。

### 5. 回头校对需求（九步第 7 步）

1. 上游新增的需求条目：`dd new requirement --title <一句话> --owner <负责人> --set upstream=<US-ID> --set coordinate=<出处>`；单元承接它：`dd link <UN-ID> covers <RQ-ID>`；上游撤回的：`dd set <RQ-ID> withdrawn=true`。
2. `dd coverage`：列出没人承接的需求、已撤回仍被承接的需求、没有 `covers` 的单元。每条缺口请负责人三选一：指定已有单元、新增单元、确认本期不做（nine-steps.md 第 1 节「第 7 步缺口的去处」）。确认本期不做的，记进当轮过程记录，收尾时进结转清单。

完成判据：`coverage` 列出的每条缺口都有三选一的去处。

### 6. 校验

1. `dd check`：断言缺引用、断链按 assertions.md 第 1～3 节处理；`BODY_NAME_OUTDATED` 跑 `dd rename-bodies --dry-run` 给负责人看清单后执行。标为事实却挂不出 `fact` 的，改标〔假设〕并 `new assumption`，不凭空造事实。警告 `ESTIMATE_UNVERIFIED` 给估算补验证项或改标〔事实〕；`SUPERSEDED_ALIVE` 按提示跑 `supersede`；`SNAPSHOT_FILE_MISSING` 按快照里的实际路径改 `snapshot_file`。
2. `dd stale --json`：本单元相关的 `ORPHAN`（没有 `covers` 的单元）、`BASIS_INVALID` 当轮处理或写明留到哪一步。

完成判据：`check` 退出码 0；回复里列出本轮新建与改动的对象（「标题(ID)」）和建议的下一步。
