# devkit-design skill 与 reference 清单

编制：2026-12-13。前置：[01-插件规格](01-插件规格.md)（七项能力、§4 脚本与判断的分界）、[02-数据与脚本规格](02-数据与脚本规格.md)（命令行子命令）、[06-人读文档与文件名](06-人读文档与文件名.md)（人读文档与正文改名，0.9.0）。
本稿是规格阶段的最后一份：定插件目录、各 skill 各管什么、各调哪些子命令，以及判断类规则拆成哪几份 reference。全部取值为「默认」，可推翻；本稿没有拍板级事项。0.14.0 起加第八个 skill `design-guide`（引导入口，07 §21 Q3-a、08 §24）、第 11 份 reference `guide-and-autonomy.md` 与第三个 hook `guide-entry.js`。

**一句话**：七个 skill 与 01 第 3 节的七项能力一一对应，第八个 `design-guide` 是编排它们的引导入口；每个 skill 只写「何时用、按什么顺序调哪些子命令、哪一步要读哪份 reference」；判断规则集中在 11 份 reference 里，多个 skill 共用。

---

## 1. 插件目录（默认）

```text
plugins/devkit-design/
├── .claude-plugin/plugin.json
├── skills/
│   ├── design-guide/SKILL.md      # 引导入口：算前沿、按自主档位推进（0.14.0）
│   ├── design-init/SKILL.md       # A 立项与上游登记
│   ├── design-resume/SKILL.md     # B 冷启动与重核
│   ├── design-write/SKILL.md      # C 写方案
│   ├── design-decide/SKILL.md     # D 决策与台账
│   ├── design-review/SKILL.md     # E 审视与预演
│   ├── design-handoff/SKILL.md    # F 交接与回流
│   └── design-close/SKILL.md      # G 收尾与迁移
├── references/                    # 判断类规则，见第 3 节
├── scripts/
│   ├── dd.py                      # 02 第 5 节的命令行入口
│   └── dd/                        # 各子命令的实现，只用 Python 标准库
├── hooks/
│   ├── hooks.json
│   ├── guard-records.js           # 过程记录正文保护
│   ├── guard-snapshot.js          # 快照脱敏扫描
│   └── guide-entry.js             # 会话首条消息在空间内时提示进入 design-guide（UserPromptSubmit，0.14.0）
└── tests/                         # 脚本与 hook 的离线回归用例
```

- 命令行入口暂名 `dd.py`（design data）。
- hook 用 node 调起的 JS，脚本用 Python，均按 devkit-portable-shell 的跨平台约定。
- 每个 skill 的 description 加 when_to_use 合计不超过 400 字符（本仓 CLAUDE.md 硬约束）。

---

## 2. 八个 skill

| skill | 能力 | 何时触发（description 的触发短语方向） | 调用的子命令 | 读的 reference |
|---|---|---|---|---|
| `design-guide` | 编排 A～G | 会话开始进入设计空间；话含糊、推翻、改向、切错、冒出堵点、要先论证、不知道下一步、要换档 | `brief`、`board --format json`、`list`、`check`、`show`、`set`（只改 `autonomy`，负责人当轮要求时） | 引导入口：前沿、档位与停下点；决策三问与提问预算（第 7 节按档位的裁决口径） |
| `design-init` | A | 开始一项新的接入设计；登记一个新上游；拉第一份快照 | `init`、`new upstream`、`snapshot add`、`scan`、`render` | 空间类型与上游关系 |
| `design-resume` | B | 「上游更新了」「现在什么状态」；会话开始由 design-guide 转来出冷启动摘要（第 8 层取前沿第一题） | `brief`、`snapshot diff`、`stale`、`clock`、`impact`、`move` | 重核与影响判定；引导入口（第 3 节前沿排序） |
| `design-write` | C | 推进某个单元；写方案正文；补需求覆盖 | `new unit`、`set`（改标题连带正文改名）、`link`、`coverage`、`check`、`show` | 九步写法与方法清单；断言与引用写法 |
| `design-decide` | D | 冒出问题要不要问用户；登记拍板、假设、错位、对外诉求；起草对齐稿 | `new issue/decision/assumption/mismatch/request/workaround`、`move`、`set`、`impact`、`confirm`（AI 暂定转已定，0.13.0） | 决策三问与提问预算；错位与对外诉求 |
| `design-review` | E | 多角色审视、多模型作答、预演或 spike：引导、推进档用户同意后；全自动档只读的多角色审视、多模型作答 AI 按缺口自己跑，预演、spike 仍要同意（0.14.1，08 §27；0.15.0 不限次数，08 §28） | `new record`、`link`、`move` | 审视与预演护栏 |
| `design-handoff` | F | 单元要交给实施；实施方报回问题 | `gate`、`handoff`、`stale`、`coverage`、`move` | 交接门禁与回流分诊 |
| `design-close` | G | 设计空间结束；迁入旧材料；重组或迁出；写给人读的文档 | `close-check`、`health`、`export`、`migrate`、`rename-bodies`、`doc-pack`、`doc-check`、`stale` | 收尾、迁移与保真；人读文档 |

**共同写法**（每个 SKILL.md 都遵守）
- 正文只写流程：先跑哪个子命令、看它输出的哪一栏、遇到什么情况读哪份 reference。判断规则不复述，链到 reference。
- 改数据一律经 `dd.py`，不直接编辑 `data/` 下的 JSON，也不手改 `views/`。
- 要用户拍板的事项，先过「决策三问」reference；不是拍板级的按默认推进，写进事项台账。
- 多模型作答复用 devkit-second-opinion 插件；没装时按「审视与预演护栏」里的缺席处理（问65）。

---

## 3. reference 清单

01 第 4 节「写进 reference（判断类）」列的十项，按使用它的 skill 归并成 9 份；0.9.0 加第 10 份 `human-doc.md`；0.14.0 加第 11 份 `guide-and-autonomy.md`。

| reference | 内容 | 来源 | 读它的 skill |
|---|---|---|---|
| `space-and-upstream.md` 空间类型与上游关系 | 三类空间各自的收尾条件；上游三种关系的判法；权威顺序与成熟度六级；快照脱敏的人工确认 | 问39、问48、问54、问58、问67 | init、resume |
| `nine-steps.md` 九步写法与方法清单 | 九步推荐顺序与回环；方法清单（共识稿 17 个名称）各自何时推荐；方案骨架精简与完整两档 | 第四五轮 | write |
| `assertions.md` 断言与引用写法 | 〔事实〕〔假设〕〔判断〕的判法；`[[ID]]` 怎么挂；上游事实的印证程度 | 第四五轮、问58、02 第 8 节 Q2 | write、review |
| `decision-filter.md` 决策三问与提问预算 | 三问的判法与正反例；四个去向（拍板级、默认项、有意不定、留给实施期）；每批预算与工作队列；分歧标注与答复吸收；按档位的裁决口径（强模型建议三级退路、AI 暂定的落法、`confirm` 确认、推翻路径与被处置事项的处理，0.14.0；全自动档先判材料够不够、在空间内补材料与上限，0.14.1；补不到记为停点，0.15.0） | 问55、问69～72；08 §24 | decide、guide，及所有要提问的 skill |
| `mismatch-and-requests.md` 错位与对外诉求 | 错位按关系类型推荐解决路径；对外对齐稿与重大改向提案稿的裁剪规则 | 问57、问60 | decide |
| `recheck.md` 重核与影响判定 | 四类重核结论的判法；补全与兼容升级的判定与证据要求；冷启动摘要分层 | 问42、问49、问50、问51 | resume |
| `review-and-rehearsal.md` 审视与预演护栏 | 开跑前要不要点头（按档位，0.14.1）；多角色审视的角色挑选；预演前四项确认与副作用台账；spike 边界；多模型缺席的处理 | 问62、问65；08 §27 | review |
| `handoff-and-backflow.md` 交接门禁与回流分诊 | 门禁六条里需要判断的第 2、4 条；有条件交接的写法；回流分诊各去向的判法 | 问41、问43、问49、问63 | handoff |
| `close-and-migrate.md` 收尾、迁移与保真 | 收尾四种去向与结转清单；迁入、重组、迁出的保真核对清单 | 问37、问54、问61 | close |
| `guide-and-autonomy.md` 引导入口：前沿、档位与停下点 | 三档各自 AI 做什么、在哪停；外部单向门 6 条与全自动档的三种人确认点、只读审视（0.14.1）；前沿取数与四类排序、全自动档碰到停点时跳过受影响的题接着推进（0.15.0）；开子单元判据、回流、存量迁移（`BLOCKER_UNANCHORED` 逐条起草挂接或 `unanchored_reason`）；停下时的汇报格式 | 07 §21 Q3-a；08 §24 Q5-a～Q7-a、§27 Q1-c/Q2-b、§28 | guide、resume（第 8 层）、write（子单元） |
| `human-doc.md` 人读文档 | tech-doc 可用性前置；素材包、调用参数与写作要求（正文与附录、篇幅、导航、迁入元信息、强弱用语）、工作目录打包与核对、外审、复制与盖章、落后处理 | 2026-12-15 Q2-b、Q3-a；2026-12-16 P1～P6 | close（resume、write 转来） |

**reference 的写法**（写给 AI 读）
- 每份开头写「什么时候读」与「什么时候不用读」。
- 每条判断规则配一个典型例子和一个边界例子，例子优先取表现差距评估接入 NovaBuddy 的真实场景。
- 能交给脚本判的不写进 reference；写进去的只留脚本判不了的部分，并注明对应的子命令。

---

## 4. 实现顺序（默认）

按依赖从底往上做，每一步做完都能单独验证。

1. `dd.py` 的数据层：通用字段、16 类对象的结构校验、状态机、ID 生成、`new` / `set` / `move` / `link` / `check`。
2. 分析与视图：`impact`、`stale`、`coverage`、`clock`、`brief`、`render`。
3. 上游与交接：`snapshot`、`scan`、`gate`、`handoff`、`close-check`、`health`、`export`、`migrate`。
4. 两个 hook（0.14.0 加第三个 `guide-entry.js`：UserPromptSubmit，按宿主分流，Claude 侧注入行由 `tests/golden/` 快照钉住）。
5. 9 份 reference（0.9.0 加 `human-doc.md`，共 10 份）。
6. 7 个 SKILL.md，最后写，因为它们只编排前面几层（0.14.0 加 `design-guide`，共 8 个）。
7. 在表现差距评估接入 NovaBuddy 上走一次「立项 → 交接」，即 [README](README.md) 写的结束条件。

动手第 1 步前，按本仓 CLAUDE.md 先读 `writing-for-agents` 与 `skill-creator`；第 5、6 步写完各跑一次 description 长度检查。
