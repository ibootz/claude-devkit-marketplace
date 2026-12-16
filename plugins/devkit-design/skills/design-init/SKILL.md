---
name: design-init
description: 为一项接入设计立设计空间并登记上游：定空间类型、目标、答案使用者与投入上限；登记上游的关系类型、按主题的权威顺序与成熟度规则；拉第一份上游快照，命中密钥交人确认。
when_to_use: 用户说「开始一项新的接入设计」「立个设计空间」「登记一个新上游」「给新上游拉第一份快照」时用。已有空间继续推进、上游出了新版要拉快照走 design-resume。
---

# 立项与上游登记

本 skill 建设计空间、登记上游、落第一份快照。判断规则在 reference 里，本文只写顺序和每一步读哪一节。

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

### 1. 判断要不要立项

从当前目录向上找 `space.json`（`dd list --type upstream` 能跑通即在空间里）。

- 已在空间里、用户只是加上游：跳到第 3 步。
- 上层目录已是设计空间：`init` 会拒绝，先问负责人是否就用那个空间。
- 空间目录放在项目仓库哪一处、叫什么，按 devkit-doc-layout 的一事目录规范定；没装那个插件时问负责人。

完成判据：明确了「新立项」或「沿用已有空间 `<空间根>`」之一。

### 2. 立项

1. 空白立项时，第一个问题问负责人「这个空间帮谁做哪个决定」。
2. 读 [space-and-upstream.md 第 1 节](../../references/space-and-upstream.md#1-空间选哪一类问54)，按「交出去的是什么、交给谁」推荐 `kind`；读第 5 节，推荐 `budget`（会话轮数或日历时间，或「不设」）。
3. 把类型、目标、答案使用者、投入上限作为一批问题交负责人确认，每项带推荐值（批次写法见 decision-filter.md 第 3 节）。
4. 执行：

   ```bash
   dd init <空间目录> --title <一句话标题> --owner <负责人> --kind <方案交接|调研预演|讨论对齐> \
     --set goal=<目标> --set answer_user=<答案使用者> --set budget=<投入上限>
   ```

   `--title`、`--owner`、`--kind` 三项必填，缺任一项只打印 usage、不立项。带齐必填参数的完整例子（值换成负责人确认过的）：

   ```bash
   dd init design-space --title "订单服务接入消息平台" --owner 张三 --kind 调研预演 \
     --set goal="消息平台能否承接订单状态推送；拿到源码出处与一次实测即算够" --set answer_user=张三 --set budget="5 轮会话"
   ```

完成判据：`space.json` 已生成；`kind` 已选；`调研预演`、`讨论对齐` 两类的 `goal` 写明了要回答的问题与「什么证据算够」，`answer_user` 写明了人；`budget` 已写，或写了「不设」。

### 3. 登记每个上游

读 [space-and-upstream.md](../../references/space-and-upstream.md) 第 2～4 节，按其判法定三样，再登记：

- 第 2 节：两问定 `relation`（`照单全收` / `隔离层` / `供需`）。
- 第 3 节：`authority` 按主题写来源先后，JSON 对象，如 `{"平台现状":["源码","插件文档"]}`；某类来源在某主题不作依据时写进说明。
- 第 4 节：`maturity_rules` 写能对着来源机械套用的识别规则，数组。

```bash
dd new upstream --title <上游名> --owner <负责人> --set relation=<关系类型> \
  --set authority='<JSON>' --set maturity_rules='["规则1","规则2"]' --set location=<仓库或地址>
```

完成判据：每个上游都有 `relation`，并能用第 2 节两问说出理由；`authority` 覆盖本空间会用到的主题；`maturity_rules` 每条都能机械套用：各取一条已知能力套一遍，得出的级别与人工判断一致。

### 4. 拉第一份快照

上游材料先放到本机一个目录（clone、导出均可，不在空间目录里），再落快照。往 `snapshots/` 落上游材料一律优先用 `snapshot add`：它先扫描后复制，失败时不留半份。

```bash
dd snapshot add <US-ID> <本地源路径> --version <commit 短 hash、tag 或日期>
```

只能写空间内、不能把源材料整份复制出来时（如只许摘录几段），把摘记从标准输入导入，不要先写进 `snapshots/` 再补登记：

```bash
dd snapshot add <US-ID> --stdin --name <文件名.md> --version <版本> <<'EOF'
<摘记正文：每段注明出处 路径:行号>
EOF
```

`--stdin` 同样先扫后落盘，命中走下一条同样的确认口径；内容落成快照目录里的单个文件。不要用 `dd new snapshot` 手工登记快照：没有经过扫描、目录也可能不存在，`check` 会报 `SNAPSHOT_UNVERIFIED`（待核验）。

- 回执报 `SCAN_HIT`（快照未落盘）：读 [space-and-upstream.md 第 6 节](../../references/space-and-upstream.md#6-快照脱敏的人工确认问67)，把命中项逐条（文件、行号、规则名）列给负责人。确认敏感的，在源材料里换成占位符（如 `<SET_ME>`）后重跑；负责人确认全部是误报的，重跑并加 `--confirm-clean --by <确认人>`，确认人随之记进快照的 `scan`；`scan` 没有原因字段，误报原因落一条过程记录（`kind=脱敏确认`），正文写 `[[<快照ID>]]`。AI 不自行判误报放行。
- 回执提示有按二进制跳过的文件：列给负责人过目，它们没被扫描。
- 记下回执里的快照 ID，之后 `snapshot diff` 用。

完成判据：每个上游至少有一份快照；每处扫描命中都有负责人的处置（替换或确认误报）。

### 5. 收口

1. 跑 `dd check`，退出码 0。
2. 跑 `dd render`（写命令已自动渲染，这一步确认 `views/` 最新）。
3. 空间外已有文档要链到单元正文（如仓库里的登记表、上手指南）时，问负责人后登记 `dd set <SP-ID> 'link_roots=["<相对空间根的目录>"]'`：改单元标题时这些目录里的链接自动跟着改；只登记引用所在的那一层（如 `..`），不登记仓库根。
4. 立项中改过类型或追加投入的，落一条过程记录写明原因（`kind=讨论`）。已有空间中途改类型（如调研预演转方案交接，见 space-and-upstream.md 第 1 节边界例子）也在这里做：`dd set <SP-ID> kind=<新类型>`，再落同样一条记录。
5. 回复负责人：空间根、类型、上游清单（`标题(ID)`）、快照清单；下一步建议走 design-write 推进第一个单元，或 design-decide 登记已冒出的事项。

完成判据：`check` 无错误；回复里每个对象都写成「标题(ID)」。
