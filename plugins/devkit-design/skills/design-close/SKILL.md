---
name: design-close
description: 结束设计空间与迁移：跑收尾检查，逐项定去向并写结转清单，冻结契约，呈现健康度量；调 tech-doc 写给人读的单文件 HTML；迁入旧材料、重组正文、导出普通 md 时按保真清单核对。
when_to_use: 用户说「这个设计空间收尾」「结项」「出一份给人读的文档」「把旧方案迁进来」「重组整份旧文档」「导出给别人看」，或 check 报 DOC_STALE 时用。迁入时还没有空间先走 design-init；设计推进中的单元拆合走 design-write。
---

# 收尾与迁移

收尾的结论分三档：可收尾 / 需人确认 / 不可收尾。非交接型空间的「答案被采纳」只能由立项时写明的答案使用者认定，AI 不代为认定。

## 共同约定

- 命令：下文 `dd` 是 `python3 "<本 skill 目录>/../../scripts/dd.py"` 的简写，`<本 skill 目录>` 是本 SKILL.md 所在目录；执行前先拼上它的绝对路径再展开，不按当前工作目录解析。不在空间目录里时，在子命令前加 `--space <空间根>`；要解析回执时加 `--json`，按 `result` 与 `errors[].code` 分支。
- 参数以 `dd <子命令> --help` 为准；`set` 只收 `字段=值`、`--unset` 与 `--also`（改单元标题时连带改写链接的空间外目录：空间字段 `link_roots` 登记的自动并入，`--also` 只临时追加），理由写在 `move --note`。
- `set` 对 JSON 值的字段（`clock`、`authority`、`parties` 等）整体覆盖：只改其中一项时，先 `dd show <ID>` 读原值，合并后整体写回。
- 改数据只经 `dd`：`data/`、`views/`、`space.json` 不手改。`design/` 正文用编辑工具改（Claude Code 的 Write / Edit，Codex 的 apply_patch）。`records/`、`handoffs/`、`snapshots/` 只用编辑工具与 `dd` 写，不用 `sed -i`、重定向、`cp`、`mv`，也不在 shell 里调 `apply_patch`：Bash 改写不经 hook 拦截。
- 过程记录：先 `dd new record --title <标题> --owner <负责人> --set kind=<类别>`，再按回执里的 `body` 路径用编辑工具一次写完正文（Claude Code 用 Write 新建，Codex 用 apply_patch 的 Add File）。文件非空后 hook 拒绝改写。
- 补充或更正一条已落盘的过程记录：`dd new record` 新建一条，再 `dd link <新记录ID> amends <原记录ID>`；原记录结论因此失效时，`dd move <原记录ID> 部分失效 --note "<新记录ID> 更正了……"`（全部失效用 `作废`）。
- hook：`DEVKIT_DESIGN_GUARD=off` 关闭两道闸；装上或升级插件后要重启会话，hook 才生效。
- 向负责人提问之前，先过 [decision-filter.md](../../references/decision-filter.md)。

## 收尾

### 1. 检查

1. `dd check`：有错误先修。
2. `dd close-check --json`：退出码恒为 0，按 `result.verdict` 分支；`result.conditions` 是逐项结果，`result.carryover` 是结转候选（暂缓单元、未关闭的错位与诉求、未处置事项、未验证假设、仍在的临时绕行、已到期时钟）。`warnings` 里的 `PROVISIONAL_AT_CLOSE`（`result.provisional` 同列）是仍为 AI 暂定的拍板：不改结论档位，但收尾前逐条请负责人确认或推翻（design-decide「3. 吸收答复」），不带着暂定拍板收尾。
3. `dd stale --json`：收尾前仍有的过时、失效、断链、孤儿、状态矛盾一并列出。
4. `dd clock`：已到期项按 [recheck.md 第 4 节](../../references/recheck.md#4-到期项与重开条件失效问50问56问71)请负责人四选一。

完成判据：拿到 `verdict`、`conditions`、`carryover`；到期项都有负责人的选择；`PROVISIONAL_AT_CLOSE` 每条都已确认或推翻。

### 2. 逐项定去向

读 [close-and-migrate.md](../../references/close-and-migrate.md) 第 1～5 节，对 `close-check` 每条未满足项、`carryover` 每一项定去向：

- 第 1 节：交接型以 `close-check` 为准；非交接型请 `answer_user` 认定采纳，认定后落一条过程记录（`kind=采纳`）写明谁、哪天、采纳了哪个答案、依据哪些证据。他还没表态就不收尾。
- 第 2 节：部分失效的过程记录四选一——已吸收（`dd link <PR-ID> absorbed_into <ID>`，再 `dd move <PR-ID> 已吸收`）、作废（`dd move <PR-ID> 作废 --note …`）、随空间转交（状态不动，进结转清单）、已归档留证（`dd move <PR-ID> 已归档留证`）。
- 第 3 节：结转清单落一条过程记录（`kind=结转清单`），每条写目的地、接收方（人）、关联原对象 `[[ID]]`、恢复条件（可观察的信号）；另写一条「收尾后再有实施回流由哪个空间承接」。暂缓单元必须转出或作废，不带着暂缓状态收尾。
- 第 4 节：随交接包交出的边界契约 `dd set <CT-ID> frozen=true`；快照留档不删；清理过程记录前用 `dd show <PR-ID>` 确认没有对象再引用它。
- 第 5 节：`dd health` 出数，每项附一句「对下一期意味着什么」；不按人排名。

完成判据：`close-check` 每条未满足项都有去向；每条部分失效记录选了四种去向之一；结转清单每条四样齐全；没有暂缓状态的单元。

### 3. 复查并收口

1. 再跑 `dd close-check --json`：`verdict` 为 `可收尾`，或为 `需人确认` 且每个人判项都有负责人的确认（写进结转清单或采纳记录）。
2. `dd check` 退出码 0；`dd render`。
3. 按第 5 节生成人读文档。
4. 回复负责人：结论档位、结转清单记录「标题(ID)」、健康度量摘要、人读文档路径。

完成判据：`verdict` 满足上一条之一；人读文档 `dd doc-check` 退出码 0（tech-doc 不可用时写明未生成及原因）；回复里每个对象写成「标题(ID)」。

## 迁移

### 4. 迁入、重组、迁出

按 [close-and-migrate.md 第 6 节](../../references/close-and-migrate.md#6-迁入重组迁出的保真核对清单问61)的保真清单执行：

- 迁入旧材料（6.1）：逐条保留原话、出处、限定语；结论按 assertions.md 第 1 节重新标强度；口头结论先 `dd new decision` 登记；上游原文按 design-init「4. 拉第一份快照」用 `dd snapshot add` 落快照，不手工复制进 `snapshots/`。判断不了的标「待确认」。
- 拆分、合并、删除、重组（6.2）：动手前列原内容清单（每节、每条结论、每个未决项一行）；重组后派一个没参与重组的子代理（或另开会话）按五样核对；核对通过后才删被拆的文件。单元的拆合按 design-write「4. 拆分与合并」登记取代关系。
- 迁出（6.3）：`dd export <空间外的空目录>`（重导上一次的结果加 `--overwrite`），再抽查三处：视图链接能打开、`[[ID]]` 能对应到导出的条目、不装插件也能从总览读懂目标与结论。
- 单元正文改用「编号-标题」文件名：空间外有文档链到单元正文的，先问用户登记 `dd set <SP-ID> 'link_roots=["<相对空间根的目录>"]'`（如 `..`，不登记仓库根）；再 `dd rename-bodies --dry-run` 先看改名与链接清单（回执的「跳过目录」列出不存在的目录与其中别的设计空间），用户确认后去掉 `--dry-run` 执行；回执里的残留旧文件名（`records/`、`handoffs/`、行内代码）逐条告诉用户，不手改冻结的文件。
- 数据格式升级：`dd migrate --dry-run` 先看要迁的文件，确认后去掉 `--dry-run` 执行。

完成判据：每次迁入或重组都有原内容清单与独立核对结果；迁出抽查三处都通过；`dd check` 退出码 0。

## 人读文档

### 5. 生成或重写

用户要一份给人读的完整文档、收尾第 3 步、或 `dd check` 报 `DOC_STALE` 而用户要更新时，按 [human-doc.md](../../references/human-doc.md) 第 1～7 节执行：确认 `devkit-tool:tech-doc` 可用（不可用就报告并停下）→ `dd doc-pack <空间外工作目录>/pack` → 调 tech-doc 在工作目录写、合篇，正文由 AI 写，附录区加 `data-dd-appendix`（附录表格可用脚本从 `objects.json` 生成）→ `pack --source <素材包>/review-source.md` 0 警告 → `dd doc-check <工作目录里的 html>` 直到全文与正文都 0 缺失 → 外审（`--source` 同上；导读文档按「无需拍板」处理「拍板论证默认可见」）→ 复制到空间根 `<空间标题>.html` → `dd doc-check --stamp --pack <素材包目录>`。

完成判据：`dd doc-check` 退出码 0、指纹一致；回复里写文件路径、全文覆盖、正文覆盖、外审结论与 `review.md` 路径。
