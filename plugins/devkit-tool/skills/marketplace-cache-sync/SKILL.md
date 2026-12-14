---
name: marketplace-cache-sync
description: "拉取插件市场最新代码，刷新全部已安装插件（含 user 与 project/local scope、启用与未启用）的本地缓存，回收缓存占用；先探测，只动有变化的。仅适用于 Claude Code。"
when_to_use: "用户说「更新插件市场」「刷新插件缓存」「插件新版本 / skill 改了没生效」「marketplace update 太慢」「reload-plugins 够不够还是要重启」「project scope 的插件没跟着更新」「清理插件缓存 / cache 太大 / 历史版本能删吗」时使用。主动触发：本轮写过 `<marketplace 仓>/plugins/**` 并已推送，收尾时就刷。"
---

# Marketplace Cache Sync（插件市场与插件缓存刷新）

> **Codex 下不适用**：本 skill 刷的是 Claude Code 的插件市场与插件缓存（`claude plugin ...`、`/reload-plugins`），Codex 的插件缓存不归这套命令管。在 Codex 里改完插件，按 Codex 自己的插件安装 / 更新方式重新装一次。

本 skill 把"更新插件市场"这件事拆成两层动作依次执行，**先用本地/并发探测算出「哪几个真的需要动」，再只对那几个调 CLI**，并在核实每一层是否真的生效时避开已知的误判坑。

**验证基础**：本 skill 经过多次真实全量执行，覆盖两层模型（marketplace 源 vs 已安装插件缓存）、探测优先的执行顺序、project/local scope 按 (id, projectPath) 逐条刷新、缓存清理白名单差集算法。各结论数字与坑的完整复现证据（日期 / CLI 版本 / 秒数 / 复现过程）见 `references/verification-log.md`。

## 背景：两层状态，容易只做一半

Claude Code 的插件系统有两层独立状态，都在 `~/.claude/plugins/` 下：

1. **Marketplace（插件市场，"源"）**：`known_marketplaces.json` 登记每个市场的 git/github 源地址与 `installLocation`，实际内容克隆在 `marketplaces/<name>/`。`claude plugin marketplace update [name]` 拉取的是这一层——市场仓库本身的最新代码，相当于所有插件定义的"上游"。
2. **Installed plugin（已安装插件，"缓存"）**：`installed_plugins.json` 登记每个 `<plugin>@<marketplace>` 具体钉住的版本号/commit sha，实际内容缓存在 `cache/<marketplace>/<plugin>/<version>/`。`claude plugin update <plugin>@<marketplace>` 刷新的才是这一层——把某个已安装插件的缓存副本，从（已经更新过的）市场源里重新拉一份下来。

第 2 层内部还分**两种互相独立的安装范围（scope）**，`installed_plugins.json` 里同一个 `<plugin>@<marketplace>` id 下的 `plugins[id]` 是一个**数组**，每个元素各带一个 `scope` 字段（`user` / `project` / `local`）：`user` scope 是当前用户全局共用的一份钉版，跨项目共享；`project` / `local` scope 是**某一个具体项目目录**（`projectPath` 字段）单独钉住的版本，同一个 id 在不同项目目录下可以各自钉着不同版本号——例如 `sdlc@ai-sdlc` 在 12 个不同项目目录下横跨 `3.3.0`/`3.3.3`/`3.8.0`/`3.9.0`/`3.3.18` 五个版本互不影响。**enabled 状态也是按 (id, projectPath) 各自独立的**——同一个 id 在 A 项目可能启用、在 B 项目未启用，不是插件级的单一开关。所以**待刷清单必须按 (id, scope, projectPath) 逐条算**，按 id 去重会漏掉其余项目目录下那些各自钉版的记录。

**第 1 层更新了不代表第 2 层跟着更新**：市场仓库拉到最新 commit 后，已安装插件的缓存副本仍然钉在旧版本号/旧 commit，除非显式对每个已安装插件跑一次 `claude plugin update`。两层都做才算一次完整同步，只做第 1 层是最常见的"以为更新了其实没生效"的原因。

## 慢在哪：先读这段，否则会照旧全量刷一遍

两个结论直接决定执行顺序：

1. **每次 `claude plugin update` 都是 25 秒起步，与它是否真的有活干无关**——即使回执是 `already at the latest version`、对配置零改动，也照付这 25 秒。本机 113 条已启用记录全刷一遍 ≈ 47 分钟。所以优化的唯一有效方向是**减少调用次数**，不是并行（并行不安全，原因见第三步）。同类固定开销还覆盖 `claude plugin list --json`（≈ 23s）。
2. **跳过一次必然 no-op 的 update，与跑它完全等价**——前后 `diff <(jq -S . 快照) <(jq -S . installed_plugins.json)` 是 0 行，跳过不丢任何东西。这是本 skill 全部剪枝的合法性基础。

对照之下，探测手段本身几乎不花时间：

| 手段 | 耗时 | 替代什么 |
|---|---|---|
| 并发 `git ls-remote` 探测全部 17 个市场 | ≈ 4.5s | 替代不带参数的 `marketplace update` 全量串行 clone（≈ 14~16 分钟） |
| 并发取远端 manifest 探测全部 110 条 url 源记录（去重成 15 个远端仓） | ≈ 0.8s | 替代逐个 `plugin update` |

完整计时表（含 `claude --version` / `plugin update <不存在 id>` 等基线对照）见 `references/verification-log.md`「性能计时基准」。

### 插件源与判据：两类源按版本号，(c) 类按提交号

`marketplace.json` 里每个插件条目的 `source` 字段有两种形态，再加一条按提交号判断的判据，决定了「怎么判断它需不需要刷」：

- **(a) 市场仓内源**（`"source": "./plugins/<name>"`）：插件内容就在市场仓里。判据是**版本号**——**该插件目录自己的 `.claude-plugin/plugin.json` 的 `version`**（读不到才回落 marketplace.json 条目的 `version`）与 `installed_plugins.json` 里该记录的 `version` 比，相等即跳过。这正是 CLI 判 `already at the latest version` 的依据，纯本地读、毫秒级。**两处的优先级不能反**：条目上那个 `version` 只是兜底，实测存在条目写 `1.21.2`、插件目录写 `1.21.3`、记录也是 `1.21.3`、CLI 按后者判 no-op 的情形（2026-09-18 `fusion@aisdlc-fusion`）——按条目判就会把一条必然 no-op 的记录标成「版本号落后：1.21.3 -> 1.21.2」，白付 25 秒。
- **(b) url 独立仓源**（`"source": {"source": "url", "url": "http://…git", "ref": "master"}`）：**插件内容根本不在市场仓里**，在一个独立 git 仓中。判据**同样是版本号**，只是那个版本号住在**远端仓根的 `.claude-plugin/plugin.json`** 里——取一个 JSON 文件不需要 clone，一次 HTTP GET 即可（GitHub 走 raw、自建 GitLab 走 `api/v4/.../files/:path/raw`）。按 `(url, revision)` 去重后请求数从记录数塌缩到远端仓数，本机 110 条记录只有 15 个仓、并发合计 0.8 秒。
- **(c) 上游不升版本号的插件**（用 `--sha-check <regex>` 显式指定，通常是 url 源）：判据换成**提交号**——远端 ref HEAD 与记录的 `gitCommitSha` 比。版本号在这类插件上失效：上游改了内容却不升版本号，按 (a)(b) 判会永久 skip，而 CLI 的 update 同样按版本号判 no-op，缓存就永远停在旧内容上。命中且版本号未变、sha 变了的记录调用 CLI 必然白付 25 秒，探测器把它们写进 `/tmp/plugins_manual_sync.txt`，由 `sync-sha-plugins.py` 直接同步缓存目录。本机固定传 `--sha-check '^cctx-dev'`（2026-12-14 用户拍板：cctx 相关插件不看版本号，直接更新最新代码）。

**(b) 类正是最慢的那一类**：CLI 每次都要重新 clone 那个独立仓，实测一次 `plugin update` 期间峰值并发起 **4 个** `temp_git_*` 克隆，且会顺带 fetch 非目标市场——这同时解释了第五步要清的 `temp_git_*` 残留是怎么来的。

**两类源的判据其实是同一个：版本号。差别只在版本号从哪读。** 这一点容易判错，所以给出代码级依据——`claude plugin update` 判 `already at the latest version` 的条件（2.1.237 二进制的函数 `yJT`）是「`installed_plugins.json` 该记录的 `version` == CLI 从远端解析出的版本号」，解析优先级（`S1e`）依次是远端仓根 manifest 的 `version` → marketplace 条目的 `version` → `gitCommitSha` 前 12 位 → 字面量 `unknown`。

**`gitCommitSha` 从不参与那个相等判断，拿它当判据必然大面积误判。** 同一 id 的多条记录共享同一个 `version` 却带不同 sha（`cctx-dev-yxt-design-system` 14 条里有 3 个不同 sha、`version` 全是 `1.9.12`）。2026-08-20 实测后果：54 条被判「待刷」的 url 源记录，54 条回执全是 `already at the latest version`——误判率 100%，白付 22 分钟。详见 `references/verification-log.md`「url 源判据是 version 不是 sha」。

**这与 (c) 类按 sha 判断不冲突，两者回答的不是同一个问题**：sha 判「远端内容是否变了」，决定要不要手动同步缓存；版本号判「CLI 这次 update 会不会动手」，决定调 CLI 有没有意义。拿 sha 替代版本号去判「CLI 会不会 no-op」才是上面那个 100% 误判；拿版本号去判「内容有没有变」正是 (c) 要补的漏。

**反方向可以直接用**：记录的 `version` 是字面量 `unknown` 时 CLI 恒重装（回执 `refreshed from source`），这类一律列入待刷，剪掉它就是漏刷。

## 执行工作流

探测器脚本随本 skill 提供，两个阶段各跑一次（**顺序不能颠倒**，插件层的版本比对必须读到已更新的市场清单）：

```bash
# 从配置里取本插件缓存目录，避免把版本号写死在路径里
PROBE="$(jq -r '.plugins | to_entries[] | select(.key | startswith("devkit-tool@")) | .value[0].installPath' ~/.claude/plugins/installed_plugins.json | head -1)/skills/marketplace-cache-sync/scripts/probe-refresh.py"
ls -l "$PROBE"   # 必须存在再往下走

# 解释器逐个试，以真正跑通 --version 为准。只查 command -v 不够：Windows 的
# WindowsApps\python3 是 Microsoft Store 的零字节桩，查得到、跑不了，无输出即失败。
PY=""
for c in python3 python "py -3"; do
  if $c --version >/dev/null 2>&1; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "找不到可用的 Python 解释器"; exit 1; }
```

拿不到时改用 `$CLAUDE_PLUGIN_ROOT/skills/marketplace-cache-sync/scripts/probe-refresh.py`，或直接在 devkit-tool 的源仓里跑那份脚本——它只读 `~/.claude/plugins/` 下的配置，不依赖自己所在的位置。

**清单文件的路径与行尾，两个平台都要对得上。** 探测器自己解决平台差异，调用方只需知道三条：

- **路径**：macOS 写 `/tmp`；Windows 原生 Python 把 `/tmp` 解析成 `C:\tmp`，而 Git Bash 的 `/tmp` 是 `%TEMP%`，所以探测器在 Windows 上改写成 `%TEMP%`——两侧落到同一目录。脚本每次都会打印实际写入路径，以它为准。
- **行尾**：清单固定写 LF。Windows 上 `open(..., "w")` 默认把 `\n` 翻成 `\r\n`，`while IFS= read -r` 会把 `\r` 一起读进变量，传给 CLI 的名字末尾就多一个不可见字符，回执报 `Marketplace 'ai-sdlc ' not found`——看着像名字里有个空格，实为 CR。读清单前一律 `tr -d '\r'` 兜底（外部生成或历史遗留的清单同样可能带 CRLF）。
- **shell**：下面所有片段按 bash / zsh 写（进程替换 `<(...)`、`jq`、`tr` 均可用）。macOS 走系统 zsh，Windows 走 Git Bash。

### 第一步：探测哪些市场真有新提交，只更新那几个

```bash
"$PY" "$PROBE" --stage market      # 本机实测 4.5s
```

它对每个 `marketplaces/<name>/` 并发跑 `git ls-remote origin HEAD` 与本地 `rev-parse HEAD` 比对，把结果分成四类，并把需要更新的市场名写进 `/tmp/mkt_to_update.txt`：

| 判定 | 含义 | 处置 |
|---|---|---|
| `SAME` | 远端 HEAD == 本地 HEAD | **跳过**，`marketplace update` 必然无事可做 |
| `STALE` | 远端有新提交 | 列入待更新 |
| `NO_GIT` | 目录里没有 `.git`（如官方市场，只有 `.gcs-sha`，按内容哈希整体快照同步） | 无法探测，列入待更新，事后比对 `.gcs-sha` 是否变化 |
| `PROBE_FAIL` | ls-remote 失败（网络/凭证） | 保守列入待更新，别当成"已是最新" |

然后**只**更新命中的市场，一个一个来：

```bash
tr -d '\r' < /tmp/mkt_to_update.txt | while IFS= read -r mkt; do
  [ -z "$mkt" ] && continue
  echo "=== marketplace update $mkt ==="
  claude plugin marketplace update "$mkt" 2>&1
done
```

**只对命中的市场逐个跑 `claude plugin marketplace update "$mkt"`。** 不带参数的全量版会对所有市场串行 clone（≈ 14~16 分钟），而典型一轮探测下来 17 个市场里通常只有 1~2 个真有新提交——绝大多数时间花在重新 clone 已经最新的仓。

命中数量多（比如超过 5 个）时才需要 `run_in_background`，否则前台跑完更省事。

### 第二步：算出真正需要刷新的插件清单

```bash
"$PY" "$PROBE" --stage plugin --sha-check '^cctx-dev'   # 本机实测约 2s（含 587 条 url 源记录去重成 21 个仓）
```

输出写进 `/tmp/plugins_to_refresh.txt`，每行形如 `<id>|<scope>|<projectPath>`（user scope 的 projectPath 为空）；需手动同步的另写 `/tmp/plugins_manual_sync.txt`。它做五件事：

1. 遍历 `installed_plugins.json` 的**全部** `plugins[id][]` 数组元素——每个元素是一条独立的 (id, scope, projectPath) 记录，同一个 id 在不同项目目录可以各自钉着不同版本。
2. **默认不按 enabled 过滤**——未启用的安装记录也一起刷。禁用只是暂时关掉，缓存仍在；不刷的话，下次重新启用时加载的就是旧版。只想刷已启用的记录时加 `--enabled-only`（旧参数 `--include-disabled` 已是默认行为，仍可传，无副作用）。`--enabled-only` 判 enabled 时**不调 `claude plugin list --json`**（那条命令本机 23.2s），改为直读 `~/.claude/settings.json` 的 `enabledPlugins[<id>]`（user scope）与 `<projectPath>/.claude/settings.json` / `settings.local.json`（project/local scope）——直读值与 `plugin list` 的 `enabled` 字段一致（验证见 `references/verification-log.md`「`claude plugin list --json` 一条命令等 23 秒」）。
3. 按上面「两类插件源」的判据剪枝——两类都比版本号：(a) 市场仓内源读该插件目录自己的 `.claude-plugin/plugin.json`（纯本地，条目 `version` 仅兜底），(b) url 独立仓源按 `(url, revision)` 去重后并发取远端仓根 manifest 的 `version`（不 clone）。`source` 上钉了 `sha` 时 **sha 优先于 `ref`**——钉死在某个提交的源去探 `ref` 的 HEAD 是结构性必然误判。
4. 下列情况一律**列入待刷**，不做剪枝：`installPath` 指向的缓存目录不存在、市场源没声明版本号（判不了）、记录 `version` 是字面量 `unknown`（CLI 恒重装）、远端 manifest 取不到（超时 / 401 / DNS / 不是合法 JSON）。剪枝只在能确证"必然 no-op"时才生效。
   **只有一种「取不到」不算失败**：候选端点全部 404，即远端仓里压根没有 manifest。404 是个确定答案，此时 CLI 自己也会回落到 `gitCommitSha` 前 12 位，探测器跟着回落去比 sha（此时才轮到 `git ls-remote`）。本机 `cctx-dev-fecenter` / `cctx-dev-agent-cli` 正是这一类，它们的记录 `version` 就是 sha 前 12 位。
5. `--sha-check` 命中的记录改走 (c) 逐插件判定：版本号变了 → 进待刷清单（CLI 能刷）；版本号没变但 sha 变了 → 进 `/tmp/plugins_manual_sync.txt`（CLI 会 no-op，必须手动同步）。同一个 id 的多条记录共享一个 `installPath`，清单按 (id, installPath) 去重。

本机典型一轮（2026-08-20 判据修正后实测）：190 条已启用记录里 **186 条可跳过、4 条需刷**，光这一步就省下 186 × 25s ≈ **77 分钟**。修正前同一批数据判成 73 条需刷，其中 54 条是误判。

**这个剪枝不改变结果，也不修 CLI 自身的漏刷面。** 它做的只是"预测 CLI 会不会 no-op，会就别调"。若某插件的版本号没升但内容改了，CLI 自己也会说 `already at the latest version` 而不刷——那是 CLI 的行为，剪枝既不引入也不放大它。对这类插件，(c) 的 `--sha-check` 把它们挑出来手动同步。

### 第二步补充：手动同步 sha 变了的插件

`/tmp/plugins_manual_sync.txt` 非空时执行。清单每行 `<id>|<url>|<ref>|<远端sha>|<installPath>`，用同目录的 `sync-sha-plugins.py` 处理：

```bash
SYNC="$(dirname "$PROBE")/sync-sha-plugins.py"
"$PY" "$SYNC"            # dry-run：报告每个插件的差异（新增 / 修改 / 删除文件数）
"$PY" "$SYNC" --apply    # 备份后同步
```

它做四件事：fetch 远端 ref 到临时目录（仓内有 `.gitmodules` 时先初始化 submodule）→ 与 `installPath` 逐文件比内容 → `--apply` 时先把缓存目录打包到 `/tmp/cache-sync-backup/`，再以远端为准增删改 → 回读确认 0 差异。目标目录里的 `.in_use/`（进程标记）与 `.quality-lint-state.json`（运行时状态）始终保留。

**submodule 必须先初始化**：不初始化会把整个 submodule 目录显示成「缓存多出 N 个文件」，看起来像远端删了内容，同步时会被误删。本机 `cctx-dev-apaas` / `cctx-dev-dpaas` 的 `codifiedcontext/ontology` 都是 submodule，2026-12-14 首次扫描正是因此误判（初始化后 diff 为 0）。

同步不更新 `installed_plugins.json` 的 `gitCommitSha`，下次探测仍会把这条 sha 差列出来，重跑同步脚本显示「已最新」即止——无害，也不冒充 CLI 的记账。

### 第三步：串行刷新清单里的每条记录

一个循环同时覆盖 user 与 project/local 两种 scope——清单每行都自带 `scope` 与 `projectPath`，不需要分两轮：

```bash
cp ~/.claude/plugins/installed_plugins.json /tmp/ip_before.json   # 写后回读用的基线快照
total=$(wc -l < /tmp/plugins_to_refresh.txt | tr -d ' ')
echo "待刷新记录数: $total（预计 $((total * 25 / 60)) 分钟左右）"
tr -d '\r' < /tmp/plugins_to_refresh.txt | while IFS='|' read -r pid pscope ppath; do
  [ -z "$pid" ] && continue
  if [ "$pscope" = "user" ]; then
    echo "=== $pid [user] ==="
    claude plugin update --scope user "$pid" 2>&1
  else
    if [ ! -d "$ppath" ]; then
      echo "跳过（项目目录已不存在）: $pid @ $ppath"
      continue
    fi
    echo "=== $pid [$pscope] @ $ppath ==="
    (cd "$ppath" && claude plugin update --scope "$pscope" "$pid") 2>&1
  fi
done
```

**必须用 `while IFS= read -r` 逐行读，不要写 `for p in $plugins`。** Claude Code 的 Bash 工具在 macOS 上走 zsh，而 zsh 默认**不对未加引号的变量做单词分割**（bash 会）——`for p in $plugins` 会把整个多行字符串当成**一个** token 传给 CLI，报 `Plugin "<第一个插件名>" not found` 后整个循环失败。落地成临时文件再逐行读，不依赖任何 shell 的分词行为。

**`--scope` 必须显式传。** `claude plugin update` 的 scope 默认值是 `user`（见 `--help`：`-s, --scope <scope>  Installation scope: user, project, local, managed (default: user)`）。某个 id 若从来没有 `user` scope 记录、只在项目目录下装过，不带 `--scope` 跑就会 `exit=1` 报 `Plugin "<name>" is not installed at scope user`，而循环不检查退出码，这类失败会和成功回执一起滚屏而过——**看起来流程正常跑完了，实际上那个插件从未被刷新**。判定式（本机曾命中 8 个 id）：`jq -r '.plugins | to_entries[] | select(.value | map(.scope) | index("user") | not) | .key' ~/.claude/plugins/installed_plugins.json`。上面的清单驱动写法从源头绕开了这个坑——每条记录的 scope 都来自 `installed_plugins.json` 本身。完整复现见 `references/verification-log.md`「project/local scope 专项坑的复现」。

**project/local scope 靠 cwd 隐式定位目标项目，不接受任何显式路径参数；且 cwd 不匹配时不报错，而是打印看似成功的回执、对配置零改动**（前后 `diff <(jq -S . 快照) <(jq -S . installed_plugins.json)` 是 0 行差异）。所以必须 `cd` 进该条记录**自己的** `projectPath`；用子 shell `(cd "$ppath" && ...)` 而不是裸 `cd`，避免污染后续 Bash 调用的 cwd。目录缺失（项目已删但配置残留）不算错误，跳过并报告即可。完整复现见 `references/verification-log.md`「project/local scope 专项坑的复现」。

**循环变量禁止命名为 `path`（以及 `fpath` / `cdpath` / `manpath` / `fignore` / `mailpath` / `module_path`）。** zsh 用 `typeset -T PATH path` 把这些小写名与同名大写环境变量**双向绑定**——写 `path` 就是写 `PATH`，第一次迭代后循环体内 `jq` / `sort` / `wc` / `comm` / `du` 全部 `command not found`，且故障表象像"jq 没装好"，极易误判。本步与第五步的核验循环都要读 `installPath`，是最容易踩的位置——统一用带语义前缀的名字（`ipath` / `_p` / `orphan_dir`）。判据：**任何出现在 shell 片段里的小写变量名，若其大写形式是常见环境变量，就换名。** PATH 只在该次 Bash 调用的子 shell 内被破坏，不影响后续调用。完整机制与最小复现见 `references/verification-log.md`「zsh `path` 绑定导致循环体内 `command not found`」。

**必须串行执行，不能并发派发**：`claude plugin update` 会读改写共享的单个文件 `~/.claude/plugins/installed_plugins.json`，多个进程同时跑存在写竞态——后写完的会覆盖先写完的那条记录，可能导致某些插件的刷新结果丢失。用 `flock` 包住每个调用也换不来加速：一次 update 的 25 秒里网络检查与配置写入是同一个不可分割的进程，锁会让所有调用在锁处排队，等价于串行。

**所以加速只能靠前两步减少调用次数，不能靠这一步并行。** 这也是为什么探测阶段值得花那 8.5 秒。

（`claude plugin update` 没有 `--all`/批量参数，一次只能指定一个 `<plugin>@<marketplace>`，只能像上面这样自己拼循环。）

剩余记录数乘 25 秒就是这一步的预计耗时；超过 2 分钟（即 5 条以上）时用 `run_in_background` 起后台任务，不要按固定秒数轮询等待。

刷完做一次**写后回读**核验，不要只信回执文字：

```bash
diff <(jq -S . /tmp/ip_before.json) <(jq -S . ~/.claude/plugins/installed_plugins.json) | head -40
```

每条真被刷新的记录应能看到 `version` / `gitCommitSha` / `lastUpdated` 的变化。清单里某条记录在 diff 中完全没出现，说明它那次 update 是假成功（最常见成因是 project scope 的 cwd 没进对，见下），要单独复查。

### 第三步补充：project scope 版本落后很多时也直接刷，事后逐条报告

探测输出里若出现同一个 id 在多个项目目录下**版本号落后好几个大版本**（典型实例：`sdlc@ai-sdlc` 在 12 个项目目录下横跨 `3.3.x` 到 `3.7.x`，市场源已到 `3.12.2`），**照常全部刷新，不停下来询问**。

同一 id 的 project/local 记录与 user 记录版本不同时，探测器在理由后追加「user scope 为 X，该项目内实际加载的是本条 Y」：在那个项目目录里启动的会话加载的是项目级这份，全局刷得再新也不生效。最常见的成因是只跑了不带 `--scope` 的 `claude plugin update <id>`（默认只刷 user scope），实测 `tech-support@tech-support-plugin` 全局 `0.130.2`、工作仓项目级停在 `0.81.0`，在工作仓里排查时看到的一直是旧版行为。

这类落后有两种成因：**确实漏刷**（项目很久没打开过）与**有意钉版**（项目依赖旧版行为）。从配置里区分不出这两者；按用户约定，默认当漏刷处理、一律拉平。代价是有意钉版的项目下次启动时加载的 skill / hook 行为会变，所以刷完必须在报告里**逐条列出跨大版本升级的记录**（id、`projectPath`、旧版本 -> 新版本），让用户能事后发现被顶掉的钉版并自行回退。

**唯一例外**：用户在当轮明确指定某些项目保持旧版时，先从 `/tmp/plugins_to_refresh.txt` 里删掉对应行再跑循环。

### 第四步：告知如何让新版本生效（`/reload-plugins` 通常够用，但有一类注入不会追补）

刷新缓存**不会**热更新到正在运行的会话里：`claude plugin update` 的输出会提示 `Restart to apply changes.`，刷新完什么都不做等于白刷。必须显式告知用户这一点，不要让用户误以为当前会话已经在用新版本。

但**"必须完整重启"是过强的说法**，`/reload-plugins` 这个内置命令通常就够：它重载插件清单、skill、agent 与 hook（回执形如 `Reloaded: 25 plugins · 4 skills · 11 agents · 17 hooks`），**包括本次刷新新增的 hook 挂载点**。实测刷新后跑完 reload，下一轮的 `UserPromptSubmit` 注入内容就已是新版（具体案例见 `references/verification-log.md`「/reload-plugins 与生命周期挂载点」），无需退出会话。

**唯一不会追补的是会话生命周期类事件的注入**，`SessionStart` 是典型：它只在 `startup` / `resume` / `clear` / `compact` 时触发，`/reload-plugins` **不会重放**它。后果是——如果新版本把内容下沉到了 `SessionStart`（而旧版本没有这个挂载点），reload 之后会进入一个**割裂状态**：每轮注入已经是新版的"指针 + 增量"，但它所引用的那份静态主体在本会话**从未注入过**，主体里的判据实际不在上下文里。同一现象也适用于 `SessionEnd` / `PreCompact` 等生命周期钩子。

所以按新版本改动了什么来给结论：

| 本次刷新改动了什么 | 让它生效的最小动作 |
|---|---|
| 只改 skill / agent / command 文本，或改已有 hook 的脚本逻辑 | `/reload-plugins` 即可 |
| 新增或改动 `PreToolUse` / `PostToolUse` / `UserPromptSubmit` 挂载点 | `/reload-plugins` 即可（实测新挂载点会生效） |
| 新增或改动 `SessionStart` / `SessionEnd` / `PreCompact` 挂载点 | **必须重启会话**（或等一次 auto-compact 触发 `SessionStart:compact` 把它补上），否则该份注入在本会话缺失 |

**怎么判断新版本是否含生命周期挂载点——三处都查，漏一处会误判"无需重启"。** Claude Code 插件登记 hook 的形态有三种，彼此独立，一个插件只命中其中一种也算含挂载点：

1. **字段式**：`.claude-plugin/plugin.json` 的 `hooks` 字段里以 `hooks.SessionStart` / `hooks.PreCompact` 等 key 声明。
2. **hooks.json 式**：`plugin.json` 里**没有** `hooks` 字段，事件绑定登记在 `hooks/hooks.json` 的 `.hooks` 下，事件名就是 key；脚本文件名与事件无关（如 `devkit-discipline` 的 `SessionStart` 跑 `hooks/working-discipline.js`、`PreCompact` 也登记在这里）。只读 `plugin.json` 或只看脚本文件名都会判成"无 SessionStart"。
3. **文件名式**：`hooks/` 目录下的脚本文件名直接对应生命周期事件（`hooks/session-start.sh` / `hooks/pre-compact.sh` 等），`plugin.json` 里同样没有 `hooks` 字段。

文件名式踩过的具体插件版本见 `references/verification-log.md`「hook 定义方式双检测」。

检测命令（对某插件的 installPath 三处都查，变量名避开 `path` 等 zsh 绑定名）：

```bash
ipath=<插件 installPath>
cfg="$ipath/.claude-plugin/plugin.json"; [ ! -f "$cfg" ] && cfg="$ipath/plugin.json"
jq -r '.hooks // {} | keys[]' "$cfg" 2>/dev/null | grep -iE 'SessionStart|SessionEnd|PreCompact'                  # ① 字段式
jq -r '.hooks // {} | keys[]' "$ipath/hooks/hooks.json" 2>/dev/null | grep -iE 'SessionStart|SessionEnd|PreCompact' # ② hooks.json 式
ls "$ipath/hooks/" 2>/dev/null | grep -iE 'session-start|session-end|pre-compact'                                  # ③ 文件名式
# 三条任一命中 → 该插件含生命周期挂载点 → 涉及其改动时必须重启会话
```

核实方式不要只看 reload 回执的数量，**看行为**：下一轮里 hook 注入的文本是否已经是新版内容（例如长度、章节结构变了），这才证明加载的是新代码。

### 第五步：清理缓存，回收磁盘占用

**执行顺序是硬约束：必须在第三步刷新完成之后才能清理，不能先清后刷。** 第三步会写入新版本目录，并让旧版本从"被引用"变成"未被引用"——先清理等于按刷新前的旧白名单判断，会把刚要用的版本算成垃圾，同时漏掉真正该删的旧版本。

清理对象分**两类**，判定方式完全不同，不要合并成一条命令处理。

#### (a) `temp_git_*` 临时克隆残留——优先清，收益最大且判定最简单

`cache/` 下会出现形如 `temp_git_<13 位毫秒时间戳>_<6 位随机后缀>` 的顶层目录（例如 `temp_git_1784510740316_ohwupx`），是插件安装/更新过程中的临时 git 克隆，正常流程结束后本应自行删除，实测会大量残留。

**成因已实测查明**：一次 `claude plugin update` 期间会**并发**起多个这样的克隆（观测峰值 4 个），且会顺带 fetch 非目标市场。这是 url 独立仓源插件（见「两类插件源」(b)）的必然代价——它的内容不在市场仓里，只能现拉。所以残留量与「本轮跑了多少次 update」正相关：按第一二步剪枝后调用次数大降，这类残留也跟着少了。

**残留数量在两次观测间波动极大，不要把具体数字当预期值，每次都实际 `ls` 一遍。** 同一轮完整刷新之后可能直接命中"无残留"——这类残留不是每次刷新都必然产生，取决于中途是否有克隆被打断，是正常结果，不要以为是命令写错了。两次观测的对照数据见 `references/verification-log.md`「temp_git_* 残留成因与两次观测」。

先看一眼规模与引用情况（只读）：

```bash
grep -c 'temp_git' ~/.claude/plugins/known_marketplaces.json ~/.claude/plugins/installed_plugins.json
du -sch ~/.claude/plugins/cache/temp_git_*/ | tail -1
```

两个文件的计数都是 `0`，说明没有配置指向这些目录；但零引用不等于可删——别的会话正在进行的 clone 同样零引用（2026-10-19 实测，清理期间新冒出 17 个，其中一个几秒内自行消失）。所以 `temp_git_*` 也交给下面 (b) 的 `--stage cleanup` 一起收：它只收**两小时内无改动**的那些，其余标「可能是别的进程正在 clone」保留。配置计数非 0 时它一个都不删，先查清是哪条配置在引用。

#### (b) 未被引用的历史版本目录——必须用白名单差集判定

**绝对不要按"每个插件保留最新版本、删掉其余"来清理。** 同一插件在不同项目目录下（`scope` 为 `project`）会各自钉住不同版本，"最新"只对当前项目成立。按"保留最新"会删掉其他项目正在使用的缓存，那些项目下次启动会加载失败或被迫重新下载。具体反例（`sdlc@ai-sdlc` 12 条 project 记录横跨 4 个版本等）见 `references/verification-log.md`「多版本钉版反例」。

唯一正确的判据是：把 `installed_plugins.json` 里 `.plugins[][].installPath` 的**全集**作为白名单，`cache/<marketplace>/<plugin>/<version>` 这一层里白名单之外的目录才是候选。`.plugins` 的每个值是**数组**（每个 scope 一条记录，各有自己的 `installPath` / `version`），两层都要展开。

**比对前两边路径必须统一格式，所以这一步用探测器的 `cleanup` 阶段做，不用 `jq` + `find` + `comm` 拼。** Windows 上 `installPath` 记的是 `C:\Users\...`（反斜杠），Git Bash 的 `find` 列出来是 `/c/Users/...`，按文字比对时**每一个在用版本都落进差集**、被当成孤儿。探测器对两边做同一套规范化（盘符形态、分隔符、大小写、末尾斜杠）后再求差集，并顺带完成反向检查与下面「必须剔除的那一项」：

```bash
"$PY" "$PROBE" --stage cleanup     # dry-run：只报告白名单 / 磁盘 / 未引用 / 可删数与体积，可删清单写进 /tmp/cache_orphan.txt
"$PY" "$PROBE" --stage cleanup --apply   # 真删
```

`--apply` 在两种情况下拒绝删除并 `exit=1`：反向检查非空（配置引用了但磁盘不存在），或第三步的刷新前快照 `/tmp/ip_before.json` 不存在。同一次运行还会收走 (a) 里久未改动的 `temp_git_*`，清单一并写进 `/tmp/cache_orphan.txt`。

清理收益随执行频率快速衰减，且大头始终在白名单内的在用版本里。如实告知用户这个量级（典型 10~700M，**不是**预期值），不要暗示清理能显著省空间。两次实测的差集规模对照见 `references/verification-log.md`「缓存清理两次差集规模」。

**反向检查必须为空**。非空说明有插件的配置指向了磁盘上不存在的缓存目录，缓存状态本身已异常——先回到第三步重新刷新把实体补齐，再重跑 dry-run。

**合理性检查**：「未引用」数应远小于「磁盘」数（本机实测 64 个版本目录里 7 个未引用）。两者接近时先怀疑比对本身出了错，不要 `--apply`。

**默认全量清理，无需征询**：dry-run 反向检查为空且存在可删候选时，直接跑 `--apply`，无需停下向用户提问。如实报告清理的目录数与释放的体积即可。

删除的代价：被删版本在需要降级/回滚时要重新从市场源下载，属于可恢复但需要网络。如果用户在当轮明确要求保留回滚版本，先从 `/tmp/cache_orphan.txt` 里删掉要留的行，再用 `while IFS= read -r orphan_dir; do rm -rf "$orphan_dir"; done < /tmp/cache_orphan.txt` 按剩余清单删，不跑 `--apply`（它会重新计算清单）。

**必须剔除的那一项：仍有进程在加载的版本目录（`cleanup` 阶段已自动剔除，输出里标「保留」并写明理由）。** 孤儿里若有某个版本正被某个 Claude Code 进程加载，删掉它不会「下次启动再下载」，而是**那个会话此后每轮工具调用都撞 hook 报错**，直到它 `/reload-plugins`。原因是 hook 命令在会话启动时就把 `${CLAUDE_PLUGIN_ROOT}` 展开成了带版本号的绝对路径（形如 `…/devkit-tool/6.21.0/hooks/codegraph-hint.js`），正在跑的进程不会因为配置文件改了而重新解析。

机械判据（探测器内置，命中任一即保留）：

1. **`.in_use/<pid>` 里有存活进程**——CLI 自己在每个版本目录下为每个加载它的进程写一个以 pid 命名的文件。这是主判据：它覆盖本会话之外的常驻 `claude agents`、别的项目里开着的会话，以及刷新前就已被 autoUpdate 顶掉的版本。Windows 上探活会误杀进程，一律按存活处理。
2. **刷新前快照 `/tmp/ip_before.json` 仍引用**——某孤儿的 `(marketplace, plugin, version)` 等于刷新前某条记录，兜住没有 `.in_use/` 的老版本 CLI。

只用第 2 条不够：2026-10-19 实测，第 2 条判可删的 24 个里有 3 个仍有存活进程（本会话加载的 `devkit-tool` 6.26.0 在快照之前已被 autoUpdate 顶掉，所以快照里没有它）。证据见 `references/verification-log.md`「快照判据漏掉 3 个在用目录」。

剔掉不累积：那个目录下次 sync 时仍在差集里，那时进程已退出或已 reload，会被正常收走。

## 已验证的坑

每条只列**现象 → 处置方向**；完整复现过程（具体插件版本、抽样数量、回执原文等）见 `references/verification-log.md`「已验证的坑 · 完整证据表」。

| 现象 | 处置方向 |
|------|----------|
| 用 `lastUpdated` 判断市场是否拉到新代码 | 不可作为判据，两个方向都已观测到反例。只信 HEAD：更新前存快照，更新后再取 HEAD 对比 |
| `git -C marketplaces/<name> log` 报 `fatal: not a git repository` | 该市场不是纯 git clone（官方 `.gcs-sha` 按内容哈希同步）。先 `ls -la` 看有无 `.git`；没有就改看 CLI 回执，或对比旗下插件的字段变化 |
| `plugin update` 找不到批量刷新写法 | CLI 设计上一次只处理一个 `<plugin>@<marketplace>`，自己拼循环（见第三步） |
| 同一插件多条相同 `version` / `installPath` 记录 | 不同项目各 `enable` 过一次，共用同一份缓存。只跑一次 update |
| 刷新后 skill / hook 行为没变 | 缓存刷新不热更新到运行中的进程。跑 `/reload-plugins`；涉及 `SessionStart` / `SessionEnd` / `PreCompact` 才必须重启（见第四步） |
| reload 后 hook 注入是"指针"文本但静态主体不在上下文 | 新版本把内容下沉到了 `SessionStart`，reload 不重放生命周期事件。必须重启会话或等一次 auto-compact |
| 核验循环里 `jq` / `sort` / `wc` / `comm` 突然 `command not found` | 循环变量名撞 zsh 的 `typeset -T PATH path` 绑定。改用 `ipath` / `_p` / `orphan_dir`，见第三步判据 |
| `for p in $plugins` 整体失败，报 `Plugin "<第一个>" not found` | zsh 默认不做单词分割。改成 `while IFS= read -r p`；无副作用，改好重跑即可 |
| 只在 project 装过的插件静默 `exit=1` 滚屏而过 | `--scope` 默认 `user`，无 user scope 记录的 id 会 exit=1 但循环不检查退出码。见第三步判定式 |
| `--scope project` 回执 `already at the latest version` 但前后 0 行 diff | cwd 隐式定位、不接受路径参数，cwd 不匹配时打印假成功。必须 `cd` 进该记录**自己的** `projectPath`，见第三步 |
| `cache/` 体积远大于已安装插件之和 | `temp_git_*` 残留。交给 `--stage cleanup` 收：零引用且两小时内无改动才删，别的进程正在进行的 clone 会保留，见第五步 (a) |
| 清理历史版本缓存后某项目插件失效或被迫重新下载 | 按"只保留最新版本"删了。必须用 `.plugins[][].installPath` 全集做白名单差集，见第五步 (b) |
| Windows 上白名单差集把全部在用版本列成可删 | `installPath` 是 `C:\...`、Git Bash `find` 给 `/c/...`，文字比对永不相等。用 `--stage cleanup`（两边先规范化再比），见第五步 (b) |
| Windows 上 bash 循环读到的清单是空的或上一轮的 | 原生 Python 把 `/tmp/x` 解析成 `C:\tmp\x`，Git Bash 的 `/tmp` 是 `%TEMP%`。探测器在 Windows 上默认写 `%TEMP%`，与 bash 的 `/tmp` 同一目录；自定义 `--out` 时两边用同一个路径 |
| Windows 上每条 `marketplace update` 都报 `Marketplace '<名字> ' not found`，回执里的名字看着完全正确 | 清单是 CRLF：`read -r` 把 `\r` 读进变量，传过去的名字末位多了个 CR。探测器自 6.43.1 起固定写 LF；读外部生成或历史清单前先 `tr -d '\r'` |
| `python3` 查得到却什么都跑不出来（无输出、无报错） | Windows 的 `WindowsApps\python3` 是 Microsoft Store 零字节桩。按 `python3` → `python` → `py -3` 逐个真跑 `--version` 解析，见「执行工作流」开头的 `$PY` |
| 全局插件是新版，在某个项目里用到的却是旧版 | 该项目有 project/local scope 记录钉着旧版，项目级优先加载。只刷 user scope 不会动它。按第二步清单逐条刷，探测器会在理由里标出比 user scope 落后的项目记录 |
| 一次完整刷新要跑 30~50 分钟 | 没做探测剪枝，把两类固定开销全付了一遍。先跑 `probe-refresh.py` 两阶段（合计约 8.5s），只对真有变化的调 CLI |
| 并发跑多个 `plugin update` 想加速 | 它们读改写同一 `installed_plugins.json` 且 CLI 内部无文件锁；flock 包住则退化成串行、零加速。加速只能靠减少调用次数 |
| `timeout 20 git ls-remote` 全部"探测失败"且总耗时几十毫秒 | macOS 默认无 `timeout` 二进制（Homebrew 的叫 `gtimeout`），命令整体 command not found，输出为空被误判。先 `command -v timeout gtimeout` 确认；探测器脚本走 python `subprocess.run(..., timeout=)` |
| 市场仓内源按 marketplace.json 条目的 `version` 判，判出「版本号落后」而 CLI 回执 `already at the latest version` | 条目 `version` 只是兜底，CLI 取**插件目录自己的 `plugin.json`**。顺序反了就是结构性误判（实测 `fusion@aisdlc-fusion`：条目 1.21.2 / 插件目录 1.21.3 / CLI 判 1.21.3）。见「两类插件源」(a) |
| 拿 `gitCommitSha` 判断插件要不要刷，几乎全判成"要刷"（实测 54/54 全错） | **`gitCommitSha` 从不参与 CLI 的 no-op 判断**，两类源都比版本号。url 源的版本号在远端仓根 manifest 里，取它不用 clone。见第四步 |
| url 源的 `source` 钉了 `sha` 却去探 `ref` 的 HEAD | `sha` 优先于 `ref`（钉 sha 无 ref 的源如 `mattpocock-skills`），探 HEAD 拿到的必然不是钉住的那个提交，是结构性必然误判 |
| `plugin list --json` 一条命令等 23 秒 | 共享同一类固定开销。enabled 直读 `~/.claude/settings.json` 与 `<projectPath>/.claude/settings.json`，探测器已内置 |
| `claude plugin marketplace remove <name>` 回执里夹着一行 `Also uninstalled N plugin from this marketplace` | 那不是提示而是**真删**：`installed_plugins.json` 里该插件的记录一并消失。迁移 directory 源到 git 源就是这个代价——remove → `marketplace add <git-url>` → 按**迁移前快照**逐条 `plugin install --scope` 重装。项目侧 `enabledPlugins` 声明不会被删，重装即复原，但**装到的是当前最新版**而非原版本，有意钉版的项目会被顶掉 |
| `marketplace update` / `add` 报 `Git clone timed out after 120s` | 默认超时不够，与网络无关——重试不加变量没用。照报错提示带 `CLAUDE_CODE_PLUGIN_GIT_TIMEOUT_MS=300000` 重跑（实测两仓各 3m45s / 3m08s） |
| 加长超时后仍报 `Git clone timed out after 300s`，但本仓 `git push` 明明很快 | CLI 每次是**重新浅克隆**整个市场仓，与本地增量 fetch 的成本不是一回事。不等它：市场目录本身就是 git clone，`git -C <marketplaces/<name>> fetch --depth 1 origin <ref>` + `git reset --hard FETCH_HEAD`，实测 4.3 秒；之后照常 `plugin update` 刷插件缓存（7 秒）。2026-12-14 实测 |
| `marketplace update` 报 `could not open '…<name>..clone/.git/objects/pack/tmp_pack_*'` 或 `fetch-pack: invalid index-pack output` | **与超时无关**——重试即过，实测重试那次耗时低于 120s 默认值，加超时变量是碰巧。疑似多会话并发 clone 同一路径互踩，成因未确认。失败不留 `..clone` 残留，直接重跑 |
| 第五步清理后某个会话每次工具调用都报 hook 错 | 删掉了那个会话**正在加载**的版本目录——hook 路径在会话启动时已固化成带版本号的绝对路径，进程不会因配置改动重解析。`--stage cleanup` 已按 `.in_use/<pid>` 存活进程与刷新前快照两条判据自动保留；手工删除时也先查 `.in_use/`，见第五步 (b)「必须剔除的那一项」 |
| `claude plugin update` 回执 `already at the latest version`，但远端仓明明加了文件 | 上游改了内容没升版本号。CLI 与版本号判据都按版本号走，缓存永远不动。用 `--sha-check` 挑出来交给 `sync-sha-plugins.py`，见「插件源与判据」(c)、第二步补充 |
| 扫描显示「缓存多出整个 ontology 目录」，像远端删了内容 | 那是 submodule 没初始化。`git submodule update --init` 之后再 diff；不初始化就同步会误删。见第二步补充 |

## 验证清单

- [ ] **没有**跑不带参数的 `claude plugin marketplace update`，也**没有**对每个已安装插件都调一次 `plugin update`；两层都先跑过探测（`--stage market` / `--stage plugin`），只对判定需要动的目标调 CLI
- [ ] 两个探测阶段的**顺序**是 market 在前、plugin 在后（插件层的版本比对必须读到已更新的市场清单）
- [ ] 探测结果里的 `PROBE_FAIL` / `NO_GIT` / 「判不了」项都被**列入了待刷**，没有被当成"已是最新"跳过
- [ ] 判断市场是否真的拉到新代码时用的是 HEAD 对比，**没有**拿 `lastUpdated` 当判据（它变了 / 没变都不能证明任何一个方向）
- [ ] 待刷清单里的每条记录都刷过一次，且清单是按 (id, scope, projectPath) **逐条**算的，不是按 id 去重后的数量
- [ ] 第三步用的是 `while IFS= read -r` 逐行读，不是 `for p in $plugins`（zsh 下后者必坏）
- [ ] 解释器是按 `python3` → `python` → `py -3` 真跑 `--version` 解析出来的，没有直接假定 `python3` 可用
- [ ] 读清单的循环带了 `tr -d '\r'`；若回执里出现 `Marketplace '<名字> ' not found` 而名字看着正确，先查清单行尾而不是改名
- [ ] 每条 `claude plugin update` 都**显式传了 `--scope`**（默认值是 `user`，只在项目里装过的 id 会静默 `exit=1` 滚屏而过）
- [ ] project/local scope 的刷新里，每条命令执行前都真的 `cd` 进了该记录**自己的** `projectPath`（不是随手挑的当前目录），且刷新后用快照 diff 核实了该记录的 `version`/`gitCommitSha`/`lastUpdated` 确实变化，而不是只信"already at the latest version"这句回执文字
- [ ] 第二步按默认行为**连未启用的安装记录一起**算进了待刷清单（没有带 `--enabled-only`，除非用户当轮明确要求只刷已启用的）
- [ ] project scope 出现跨大版本落后（如 `3.3.0` vs 市场 `3.12.2`）时已直接刷新、没有停下询问，且报告里逐条列出了这些记录（id、`projectPath`、旧版本 -> 新版本）
- [ ] 所有循环 / 临时变量都**没有**取名 `path` / `fpath` / `cdpath` / `manpath` 等 zsh 绑定变量名（会静默覆写 `$PATH`，表象是"jq 没装"）
- [ ] 每条 `claude plugin update` 的输出都在预期的三种正常结束态之一：`already at the latest version`、`updated from X to Y`、`refreshed from source`
- [ ] 关键插件已走**写后回读**核实：`installed_plugins.json` 的 `installPath`、磁盘上该缓存目录、目录内 `.claude-plugin/plugin.json` 的 `version` 三处一致（只看 CLI 回执不足以证明落盘）
- [ ] 第二步带上了 `--sha-check`（本机 `'^cctx-dev'`）；`/tmp/plugins_manual_sync.txt` 非空时跑过 `sync-sha-plugins.py`，且每个命中插件回读为 0 差异或「已最新」
- [ ] 若执行了第五步清理：确认在第三步刷新**之后**做的；`temp_git_*` 交给 `--stage cleanup` 收（零引用且两小时内无改动）；历史版本走的是 `--stage cleanup`（路径规范化后的白名单差集，不是 `jq` + `find` + `comm` 文字比对）；反向检查为空、「未引用」数远小于「磁盘」数；已 `--apply` 并报告释放体积（用户明确要求保留回滚版本时除外）；仍有存活进程在用（`.in_use/<pid>`）或刷新前快照仍引用的版本在输出里标为「保留」
- [ ] 已明确告知用户让新版本生效的**最小动作**：默认建议 `/reload-plugins`；仅当新版本改动了 `SessionStart` / `SessionEnd` / `PreCompact` 挂载点时才说”必须重启”（判断依据是**三处都查**：`plugin.json` 的 `hooks` 字段、`hooks/hooks.json` 的事件名、`hooks/` 目录下的脚本文件名，见第四步检测命令；只查其中一处会漏判，误判”无需重启”）
- [ ] 生效后的核实看的是**行为**（下一轮 hook 注入文本 / skill 内容确实变了），不是 reload 回执里的插件数量
