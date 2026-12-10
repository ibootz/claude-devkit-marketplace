# devkit-doc-layout

**一句话**：给开发与设计项目里越堆越多的文档定一套统一的放法与起名法，并附一个只读检查脚本，判断一个目录合不合规。

适用于 git 仓、本地目录和在线文档平台文件夹；单人、多人协作，人读、agent 读都用同一套规则。

1.0.0 起由 `devkit-doc-org` 改名而来（`org` 容易读成「组织 / 机构」），skill 也从 `doc-org` 改名为 `doc-layout`，调用名变成 `devkit-doc-layout:doc-layout`。已装旧名的用户由市场清单的 `renames` 自动迁到新名。

---

## 它做什么

插件有两部分：

| 部分 | 什么时候起作用 | 做什么 |
|---|---|---|
| 会话开头注入的短规则 | 每次会话开始（含自动压缩后） | 告诉 agent 新建文档时放哪、怎么起名，拿不准时调下面的 skill。全文在 [`context/session-start.md`](context/session-start.md) |
| skill `doc-layout` | 用户要整理、迁移、收尾或检查目录时 | 按规范全文判每个文档的角色与位置，出迁移表、按表执行、跑检查脚本验收 |

短规则只管**放哪、怎么起名**。文档用 md 还是单文件 HTML、正文怎么写，归 `devkit-tool` 的文档交付格式规则与 `tech-doc` skill。

---

## 规范的骨架

规范全文在 [`skills/doc-layout/references/`](skills/doc-layout/references/)，按主题分六个文件。核心是四件事：

1. **一事一目录**：一项工作的目标能用一句话写出来，就给它开一个目录，目录索引的开头写目标与结束条件。按人、按团队分的目录只当容器。
2. **九种文档角色**：现行文档、约定、台账、决定记录、词表、记录、快照、派生物、索引。每个文档归一种，角色决定它叫什么、放哪、能不能改。详见 [`roles-naming.md`](skills/doc-layout/references/roles-naming.md)。
3. **命名**：现行文档 `NN-<主题>`（两位编号，按创建先后，删了不复用）；记录与快照 `YYYYMMDD-<主题>`；词表 `GLOSSARY.md`；索引 `README.md`，读者含 agent 时顶层与各子目录另有按需加载的 `INDEX.md`，顶层放 `AGENTS.md` 与 `CLAUDE.md` 写先读 INDEX、各类结论的准本、改完查什么，`records/` 里另放一对说明记录效力低于现行文档；简报、HTML 版这类派生物放在源文件旁，叫 `<源主干>.<种类词>.<扩展名>`（如 `03-方案.slides.html`），只派生一份且扩展名与源不同时省掉种类词。记录进 `records/`，快照进 `snapshots/`，图进 `figures/`。
4. **体量上限**：单个 md 或 HTML 超过 2 万字符提醒拆，超过 3.5 万字符必须拆。这条线来自 agent 读文件工具一次能读全的实测上限，详见 [`size.md`](skills/doc-layout/references/size.md)。

另有过时与收尾怎么处置、结论只写一处、一份文档一个职责（小而精，不写大而全的汇总）、每次改动查断链与事实冲突、工具规定布局时听谁等规则，每条都写了「适用」与「条件不满足时怎么办」。

---

## 安装

```
/plugin install devkit-doc-layout@claude-devkit-marketplace
```

Codex 用 `codex plugin add devkit-doc-layout@claude-devkit-marketplace` 安装，装好后在 `/hooks` 里审核信任注入短规则的 hook。检查脚本只依赖 Python 3 标准库；hook 依赖 `node`。

---

## 用法

直接用自然语言说，例如：

- 「把这个目录按规范整理一下」：skill 先出迁移表（每个文件的角色、新路径、动作），等你确认后再执行，最后跑检查脚本验收。
- 「这个目录的事做完了，收个尾」：结论回写进现行文档、处理指向它的链接、删除目录并在上层索引登记去向；删除前会先列给你确认。
- 「检查一下这个目录的文档组织」：跑脚本，逐条说明问题与改法。

他人维护的目录只出报告，不改。

### 单独跑检查脚本

```bash
python3 plugins/devkit-doc-layout/skills/doc-layout/scripts/doc_check.py <目录> [--unit <一事目录>]... [--shared]
```

Windows 把 `python3` 换成 `python` 或 `py -3`。

- 不加 `--unit` 时只跑通用检查：体量、死链与 md 锚点、按节号引用、派生物是否落后于源。
- `--unit` 点名的目录另查命名、子目录、索引登记、状态取值。
- `--shared` 用于多人共享的存放地，本机绝对路径判不通过。
- 输出每行一条：`FAIL`（判不通过，退出码 1）/ `WARN`（提醒）/ `UNSURE`（脚本判不出角色，交人确认）。

全部选项、每条规则查什么、已知的漏判与误报，见 [`checks.md`](skills/doc-layout/references/checks.md)。

---

## 关闭

在 `/plugin` 里停用本插件即可，短规则与 skill 一起停。本插件没有单独的环境变量开关。

---

## 已知局限

- 在线文档平台没有 grep，检查要先用平台 CLI 把文件夹导出成本地 Markdown 再跑脚本，步骤见 [`checks.md`](skills/doc-layout/references/checks.md) 的「在线文档平台」。
- 脚本判不了角色归类、一事目录边界、决定记录有没有被改过，这些留给人抽查。
- 「两段式登记报出之后」这条规则还没有真实条目验证过（未实测）。
- 短规则与 skill 的自动触发率未做评测（未实测）。
- 短规则只挂在 SessionStart。子代理（如派出去写文档的子代理）不一定收到这段注入，可能照旧随意命名；没有挂 SubagentStart（未实测）。

---

## 测试

```bash
python3 plugins/devkit-doc-layout/tests/doc_check.test.py
node plugins/devkit-doc-layout/tests/session-start.test.js
```

`doc_check.test.py` 在临时目录里为每条机器可查的规则造一份必须报出的样例和一个必须全过的目录，最后拿脚本查本插件自己，要求零 FAIL、零 WARN。
