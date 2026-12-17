---
name: design-guide
description: 设计空间的引导入口：每轮读看板算前沿（现在就能问的题），按自主档位（引导/推进/全自动）问人或自己推进，转对应 skill 落盘再重算；判开子单元与回流，起草漏挂卡点的挂接。
when_to_use: 会话开始进入设计空间，或用户的话含糊、要推翻、要改向、发现单元切错、冒出堵点、要先论证、不知道下一步、要换档时先用它。还没有空间走 design-init。
---

# 引导入口

每一轮：读档位与数据 → 算前沿 → 按档位问人或自己推进 → 转对应 skill 落盘 → 重算。本 skill 只编排，落盘的写法都在被转去的 skill 里；判断规则在 [guide-and-autonomy.md](../../references/guide-and-autonomy.md)。

## 共同约定

- 命令：下文 `dd` 是 `python3 "<本 skill 目录>/../../scripts/dd.py"` 的简写，`<本 skill 目录>` 是本 SKILL.md 所在目录；执行前先拼上它的绝对路径再展开，不按当前工作目录解析。不在空间目录里时，在子命令前加 `--space <空间根>`；要解析回执时加 `--json`，按 `result` 与 `errors[].code` 分支。
- 参数以 `dd <子命令> --help` 为准；`set` 只收 `字段=值`、`--unset` 与 `--also`（改单元标题时连带改写链接的空间外目录：空间字段 `link_roots` 登记的自动并入，`--also` 只临时追加），理由写在 `move --note`。
- `set` 对 JSON 值的字段（`clock`、`authority`、`parties` 等）整体覆盖：只改其中一项时，先 `dd show <ID>` 读原值，合并后整体写回。
- 改数据只经 `dd`：`data/`、`views/`、`space.json` 不手改。`design/` 正文用编辑工具改（Claude Code 的 Write / Edit，Codex 的 apply_patch）。`records/`、`handoffs/`、`snapshots/` 只用编辑工具与 `dd` 写，不用 `sed -i`、重定向、`cp`、`mv`，也不在 shell 里调 `apply_patch`：Bash 改写不经 hook 拦截。
- 过程记录：先 `dd new record --title <标题> --owner <负责人> --set kind=<类别>`，再按回执里的 `body` 路径用编辑工具一次写完正文（Claude Code 用 Write 新建，Codex 用 apply_patch 的 Add File）。文件非空后 hook 拒绝改写。
- 补充或更正一条已落盘的过程记录：`dd new record` 新建一条，再 `dd link <新记录ID> amends <原记录ID>`；原记录结论因此失效时，`dd move <原记录ID> 部分失效 --note "<新记录ID> 更正了……"`（全部失效用 `作废`）。
- hook：`DEVKIT_DESIGN_GUARD=off` 关闭两道闸；`DEVKIT_DESIGN_GUIDE=off` 关闭会话首条消息的引导提示；装上或升级插件后要重启会话，hook 才生效。
- 向负责人提问之前，先过 [decision-filter.md](../../references/decision-filter.md)。

## 步骤

### 1. 读档位与取数

1. `dd check --json`：有错误先报给负责人并按报错修好。`BLOCKER_UNANCHORED` 留给第 2 步排进前沿。
2. `dd brief --json`：`result.autonomy` 是档位，每轮重读。另取 `dd board --format json` 与 `dd list --type issue --status 待答 --json`。
3. 还没有单元：转 design-resume「1. 取数」第 2 条处理，本轮到此。
4. 会话第一轮：先按 design-resume「4. 出分层摘要」出冷启动摘要，第 8 层取本 skill 第 2 步算出的前沿；负责人说上游更新了，先走 design-resume 第 1～3 步。
5. 会话第一轮且空间没设档位（`dd show <SP-ID> --json` 的 `result.object` 里没有 `autonomy`）：在本轮回复末尾问一次「要不要换档」，列三档各一句，推荐保持引导。负责人答保持，`dd set <SP-ID> autonomy=引导`，以后不再问；答换某档就 `set` 成那一档；不答按引导走，下次会话再问。

档位只按负责人当轮的话改，AI 不自己改。

完成判据：`check` 无错误；拿到档位与三份 json。

### 2. 算前沿

按 [guide-and-autonomy.md 第 3 节](../../references/guide-and-autonomy.md#3-前沿取数与排序) 排四类：待答的拍板级事项（按卡住的单元数）→ 命中子单元判据的堵点 → 可推进单元的下一步 → 到期的时钟项。没挂卡点的待答事项排第 1 类末尾、附挂接起草；未挂卡点的错位插在第 1、2 类之间；档位不是全自动时留着的 AI 暂定进第 1 类。

用户这句话先归类，再落进前沿：

| 用户说的 | 落到哪 |
|---|---|
| 含糊、不知道下一步 | 复述理解，问前沿第一题 |
| 推翻一条人定的拍板 | 外部单向门第 4 条：确认后走 design-decide「3. 吸收答复」的修正旧拍板 |
| 推翻一条 AI 暂定 | decision-filter 第 7 节「负责人推翻」 |
| 改向 | `dd impact` 波及两个以上单元或任一已交接单元时，走 design-decide「4. 错位、诉求、绕行、对外稿」的重大改向 |
| 单元切错了 | design-write「4. 拆分与合并」；要作废单元的，命中单向门第 6 条 |
| 冒出堵点、要先论证 | 按 guide-and-autonomy.md 第 4 节的子单元判据判开子单元，还是登记事项就地处理 |

完成判据：前沿按四类排好，每项写成「标题(ID)」加一句为什么排在这里；前沿为空时已重跑 `check`、`stale` 确认。

### 3. 按档位行动

按 [guide-and-autonomy.md 第 1、2 节](../../references/guide-and-autonomy.md#1-三档谁推进在哪停拍板级怎么办)：

- 引导：本轮只问前沿第一题，带推荐与一句理由，措辞让负责人答「是」就等于接受推荐。
- 推进：连续做前沿里不碰停下点的项（写正文、登记事实与假设、调研）；碰到停下点就停，把攒到的拍板级问题带强模型建议成批问，每批不超过 5 题。
- 全自动：连续推进；拍板级事项按 [decision-filter.md 第 7 节](../../references/decision-filter.md#7-按档位的裁决口径08-24) 先判材料够不够、不够在空间内补，够了取强模型建议、落 AI 暂定、处置事项；只读的多角色审视、多模型作答按缺口自己判断要不要跑。停点是外部单向门与三种人确认点：预演或 spike、拍板级材料补不到、存量迁移（reference 第 2 节末尾；三档都把全部 `BLOCKER_UNANCHORED` 合成一个停点，列全清单、起草只给首批 5 条，清单与首批先拍板级事项后错位、同类 `created` 早的先）。碰到停点不收工：记下它，跳过受它影响的题，接着推进前沿里其余的题，重算时已记下的停点不再尝试；前沿里没有不受停点影响的题时才停下，一次报出全部停点。停点怎么记、受影响的题怎么算，见 [guide-and-autonomy.md 第 3 节](../../references/guide-and-autonomy.md#3-前沿取数与排序)「全自动档碰到停点」。

强模型建议按 decision-filter 第 7 节的三级退路取，来源如实记。

完成判据：本轮的问题数合档位（引导 1 题、推进不超过 5 题、全自动只问攒下的停点）；全自动档每条 AI 暂定落下前材料满足 decision-filter 第 7 节三条，`advice` 三项齐全。

### 4. 转对应 skill 落盘

| 前沿项或答复 | 转去 |
|---|---|
| 拍板级事项、登记拍板与假设、错位、对外诉求、AI 暂定的确认与推翻 | design-decide |
| 写正文、登记事实、拆合单元、开子单元、补需求覆盖 | design-write |
| 多角色审视、多模型作答、预演、spike | design-review（引导、推进档要负责人先点头；全自动档只读的多角色审视、多模型作答自己跑；预演、spike 任何档位都要点头） |
| 出交接包、实施方回流 | design-handoff（出包是单向门第 1 条） |
| 到期时钟项、上游变动重核 | design-resume「5. 到期项与重开条件」「3. 重核并给结论」 |

开子单元、回流（子单元可交接后父单元自动解除间接被卡；过程记录 `absorbed_into` 父单元后列出父单元正文要改的段落）、存量迁移（`BLOCKER_UNANCHORED` 三档统一合成一个停点：列全清单，首批 5 条起草「卡哪个单元 / 写 `unanchored_reason`」，负责人确认后才 `link` 或 `set`；一批不超过 5 条，序同上）按 [guide-and-autonomy.md 第 4 节](../../references/guide-and-autonomy.md#4-开子单元回流存量迁移)。

完成判据：本轮每条答复都已经被转去的 skill 落盘（以 `dd` 回执为准），或写明留到下一轮的原因。

### 5. 重算、停下与结束

1. 落盘后回到第 1 步重算前沿。
2. 停下时按 [guide-and-autonomy.md 第 5 节](../../references/guide-and-autonomy.md#5-停下时的汇报格式) 的格式汇报；全自动档一次列出本段全部停点，每个停点一节写停在哪类、停点对象、缺什么、找谁；再写做了什么（含自己跑的审视）、补了哪些材料、落了哪些 AI 暂定、改了哪些正式设计、下一个单向门。
3. 前沿为空且负责人确认已经对齐，才算结束；负责人没确认，不结束。

完成判据：每次停下都指得出停下点、第几条单向门或哪一种人确认点；全自动档停下时前沿里已没有不受停点影响的题；结束时有负责人「已对齐」的确认。
