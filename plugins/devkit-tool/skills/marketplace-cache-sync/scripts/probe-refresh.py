#!/usr/bin/env python3
"""探测「哪些 marketplace / 哪些插件真的需要刷新」，把 claude CLI 的调用次数降到最低。

背景：`claude plugin update <id>` 即使什么都不用做（回执 already at the latest version），
本机实测仍固定耗时约 25 秒；而它在无更新时对 installed_plugins.json 是零改动的。
所以「跳过一次必然 no-op 的 update」与「跑一次 no-op 的 update」结果完全等价，只是省掉 25 秒。
本脚本负责算出那个「必然 no-op」的集合，并把它从待刷清单里剔掉。

两个阶段必须分开跑，顺序不能颠倒：

  --stage market   探测各 marketplace 远端是否有新提交（并发 git ls-remote，本机 17 个约 5 秒）。
                   输出需要执行 `claude plugin marketplace update <name>` 的市场名单。
  --stage plugin   在市场已更新之后，算出真正需要 `claude plugin update` 的记录清单。
                   两类源都比版本号，只是版本号读的位置不同：市场仓内源读该插件目录自己的
                   .claude-plugin/plugin.json（纯本地，条目 version 仅兜底）；url 独立仓源
                   读远端仓根 .claude-plugin/plugin.json（一次 HTTP GET，不 clone），
                   按远端仓去重后本机只有十几个请求。
                   `--sha-check <regex>` 命中的插件改比远端 ref HEAD 与记录 gitCommitSha：
                   版本号没变而 sha 变了的记录 CLI 会判 no-op，写进 plugins_manual_sync.txt
                   交给 sync-sha-plugins.py 手动同步缓存。
  --stage cleanup  刷新完成之后，用 installPath 全集做白名单、算出 cache/ 下未被引用的历史版本目录，
                   剔除仍有存活进程在用（.in_use/<pid>）的版本，并收走久未改动的 temp_git_* 残留。
                   默认 dry-run 只报告；--apply 才删。两边路径统一规范化后再比，见 norm_path。

输出一律是「给人看的诊断 + 机器可读清单文件」两部分，清单文件路径见 --out 参数。
"""

import argparse
import concurrent.futures as futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

PLUGINS_HOME = os.path.normpath(os.path.expanduser("~/.claude/plugins"))
MARKETPLACES = os.path.join(PLUGINS_HOME, "marketplaces")
CACHE = os.path.join(PLUGINS_HOME, "cache")
INSTALLED = os.path.join(PLUGINS_HOME, "installed_plugins.json")
KNOWN = os.path.join(PLUGINS_HOME, "known_marketplaces.json")
USER_SETTINGS = os.path.expanduser("~/.claude/settings.json")

# 清单文件目录必须与 SKILL.md 里 bash 片段读的 /tmp 是同一个目录。
# Windows 上原生 Python 把 "/tmp/x" 解析成 C:\tmp\x，而 Git Bash 的 /tmp 映射到 %TEMP%
# （C:\Users\<u>\AppData\Local\Temp）——两边各读各写，bash 循环会读到不存在或上一轮残留的清单。
# macOS 的 tempfile.gettempdir() 是 /var/folders/...，不是 /tmp，所以只在 Windows 上换。
TMP_DIR = tempfile.gettempdir() if os.name == "nt" else "/tmp"

_MSYS_DRIVE = re.compile(r"^/([a-zA-Z])(/|$)")


def norm_path(p):
    """把一条路径规范成可直接做集合比对的形态。

    installed_plugins.json 在 Windows 上记的是 `C:\\Users\\...`，Git Bash 的 find / ls 给出的是
    `/c/Users/...`，大小写与分隔符也可能不一致。不统一就拿文字比，所有在用版本都会落进
    「磁盘有、配置未引用」的差集，被当成孤儿删掉。纯函数，便于回归测试。
    """
    if not p:
        return ""
    if os.name == "nt":
        m = _MSYS_DRIVE.match(p)
        if m:
            p = f"{m.group(1)}:/" + p[m.end():]
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))

# 自建 GitLab 的 API 需要 PRIVATE-TOKEN。取自环境变量，**值一律不进任何打印或异常文本**；
# 且只在目标主机与 $GITLAB_HOST 同主机时才附带，避免把内网凭证发给任意第三方主机。
GITLAB_HOST = os.environ.get("GITLAB_HOST", "").strip()
GITLAB_TOKEN = os.environ.get("GITLAB_TOKEN", "").strip()

# fetch_manifest_version 的哨兵返回值：manifest 取到了、但里面没有 version 字段。
# 这与「manifest 压根没取到」必须分开——前者要回落去比 sha，后者只能保守刷。
NO_VERSION = "manifest 无 version 字段"

# 走 ssh 的源在无凭证时会挂起等交互，这两个变量让它直接失败而不是卡住。
GIT_ENV = dict(
    os.environ,
    GIT_TERMINAL_PROMPT="0",
    GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=8",
)


def run_git(args, timeout=25):
    """跑一条 git 命令，返回 stdout（失败或超时返回空串）。

    注意不要用 shell 的 `timeout` 命令包装——macOS 默认没有这个二进制，
    包上去会让每条命令瞬间失败、被误判成「远端探测全挂」。这里用 subprocess 自带的超时。
    """
    try:
        r = subprocess.run(
            args, capture_output=True, text=True, env=GIT_ENV, timeout=timeout
        )
        return r.stdout.strip()
    except Exception:
        return ""


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_lines(path, lines):
    """写清单文件，行尾固定 LF（不受操作系统影响）。

    Windows 上 `open(..., "w")` 默认把 "\\n" 翻成 "\\r\\n"。下游 bash 的
    `while IFS= read -r` 会把 \\r 一起读进变量，于是传给 CLI 的是带 \\r 的名字：
    `claude plugin marketplace update "ai-sdlc\\r"` 回 `Marketplace 'ai-sdlc ' not found`
    （看起来只是名字末尾多了个空白），整份清单逐条失败而原因无从判断。
    2026-11-23 实测 14 条清单 14 条这样失败，见 references/verification-log.md。
    newline="\\n" 关掉平台翻译，两个平台都写纯 LF。
    """
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for line in lines:
            f.write(line + "\n")


def marketplace_manifest(mkt):
    """读某个市场的 marketplace.json（两种可能的位置都试）。"""
    for rel in (".claude-plugin/marketplace.json", "marketplace.json"):
        data = load_json(os.path.join(MARKETPLACES, mkt, rel))
        if data:
            return data
    return None


def marketplace_entry(mkt, plugin):
    data = marketplace_manifest(mkt)
    if not data:
        return None
    entries = data.get("plugins")
    if not isinstance(entries, list):
        return None
    for e in entries:
        if isinstance(e, dict) and e.get("name") == plugin:
            return e
    return None


def source_version(mkt, entry):
    """取「市场源里该插件当前声明的版本号」。

    **先读该插件目录自己的 plugin.json，读不到才回落 marketplace.json 条目的 version。**
    这个顺序是实测出来的、与 CLI 一致，不要凭直觉反过来：CLI 判 already at the latest
    version 时解析出的版本号取自**插件目录的 manifest**，条目上那个 version 只是它的兜底。

    2026-09-18 实测 fusion@aisdlc-fusion：marketplace.json 条目写 1.21.2、插件目录
    .claude-plugin/plugin.json 写 1.21.3，而 installed_plugins.json 的记录也是 1.21.3，
    CLI 回执 `already at the latest version (1.21.3)`。按旧顺序（条目优先）会判成「版本号
    落后：1.21.3 -> 1.21.2」，白付 2 × 25 秒；同一条误判在 project scope 上还会顺带把一个
    实际没有变化的版本标成「落后」。

    两处都拿不到返回 None，调用方按「判不了、保守刷一次」处理。
    """
    src = entry.get("source")
    if isinstance(src, str):
        base = os.path.join(MARKETPLACES, mkt, src.lstrip("./"))
        for rel in (".claude-plugin/plugin.json", "plugin.json"):
            data = load_json(os.path.join(base, rel))
            if data and data.get("version"):
                return data["version"]
    return entry.get("version") or None


def is_enabled(pid, rec):
    """判断某条安装记录当前是否处于 enabled。

    user scope 读 ~/.claude/settings.json；project/local scope 读该项目目录下的 settings。
    这样做是为了避开 `claude plugin list --json`——那条命令本机实测要 23 秒。
    key 不存在时按未启用处理（installed 但从未 enable 的插件不需要刷）。
    """
    scope = rec.get("scope")
    if scope == "user":
        cfg = load_json(USER_SETTINGS, {}) or {}
        return bool((cfg.get("enabledPlugins") or {}).get(pid))
    ppath = rec.get("projectPath")
    if not ppath:
        return False
    for name in ("settings.json", "settings.local.json"):
        cfg = load_json(os.path.join(ppath, ".claude", name), {}) or {}
        if (cfg.get("enabledPlugins") or {}).get(pid):
            return True
    return False


# --------------------------------------------------------- url 独立仓源的判据取值
#
# 这一节是本脚本最容易判错的地方，所以把「CLI 到底比什么」写在这里，不要凭直觉改。
#
# `claude plugin update` 判 `already at the latest version` 的条件（2.1.237 二进制里的函数
# yJT）是：installed_plugins.json 里该记录的 `version`，等于 CLI 从远端解析出的版本号。
# 解析优先级（辅助函数 S1e）逐条是：
#   1. 远端仓根 `.claude-plugin/plugin.json` 的 `version`   ← 本机全部 url 源都命中这一支
#   2. 所属 marketplace.json 条目上的 `version`
#   3. `gitCommitSha` 的前 12 位
#   4. archive / 本地 sha / 字面量 "unknown"
# **`gitCommitSha` 从不参与那个相等判断。** 所以拿 sha 当判据必然大面积误判：同一 id 的多条
# 记录共享同一个 version 却带不同 sha（cctx-dev-yxt-design-system 14 条里有 3 个不同 sha、
# version 全是 1.9.12）。2026-08-20 实测后果是 54 条被判待刷的记录 54 条回执都是
# `already at the latest version`，白付 22 分钟。
#
# 另一面：`version` 是字面量 "unknown" 时 CLI 恒重装（回执 `refreshed from source`），
# 这是**可以直接用的反向判据**——这类记录一律列入待刷，剪掉它就是漏刷。


def _looks_like_sha(s):
    return bool(s) and len(s) >= 12 and all(c in "0123456789abcdefABCDEF" for c in s)


def ls_remote_sha(url, rev):
    """取远端 ref 的 HEAD sha（40 位小写）。取不到返回空串。

    与 fetch_manifest_version 的分工：那个取「内容里的版本号」，这个取「提交号」。
    按 sha 判断的插件（--sha-check）只认提交号——上游改内容不升版本号时，版本号判据
    会把它们永久判成 skip，缓存永远不更新。
    """
    out = run_git(["git", "ls-remote", url, rev])
    if not out:
        return ""
    first = out.splitlines()[0].split("\t")[0].strip().lower()
    return first if _looks_like_sha(first) else ""



def url_revision(src):
    """取 url 源钉住的 revision。

    sha 优先于 ref：钉了 sha 的源就是钉死在那个提交上，此时 ref 无意义。曾经只读 `ref` 的写法
    对「有 sha、无 ref」的源（如 mattpocock-skills）会去探该仓 HEAD，拿到的必然不是钉住的
    那个提交——结构性必然误判，不是概率问题。
    """
    if not isinstance(src, dict):
        return "HEAD"
    return src.get("sha") or src.get("ref") or "HEAD"


def manifest_endpoints(url, rev, token=None, token_host=None):
    """构造「不 clone 就能取远端仓根 plugin.json」的候选 HTTP 端点。

    返回 [(endpoint, headers), ...] 按优先级排列。纯函数：不发请求、不读磁盘，便于回归测试。
    token / token_host 缺省时取自 $GITLAB_TOKEN / $GITLAB_HOST。

    判据值只是一个 JSON 文件里的字段，取一个文件不需要 clone——这是整个剪枝方案成立的前提。
    注意 `git ls-remote` 在这里帮不上忙：它只返回 ref→sha，**给不到文件内容**。它唯一的用处
    是上面第 3 支（manifest 没有 version 字段）时补一个 sha。
    """
    if token is None:
        token = GITLAB_TOKEN
    if token_host is None:
        token_host = urllib.parse.urlsplit(GITLAB_HOST).hostname or ""
    if not url:
        return []
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    repo = parts.path.lstrip("/")
    if repo.endswith(".git"):
        repo = repo[: -len(".git")]
    if not host or not repo:
        return []

    files = (".claude-plugin/plugin.json", "plugin.json")
    if host in ("github.com", "www.github.com"):
        return [
            (f"https://raw.githubusercontent.com/{repo}/{urllib.parse.quote(rev)}/{f}", {})
            for f in files
        ]

    # 其余一律按 GitLab REST v4 处理（自建 GitLab 是本机 url 源的绝大多数）。
    # project path 与文件路径都要整段 urlencode，斜杠转 %2F。
    headers = {}
    scheme = parts.scheme or "https"
    netloc = parts.netloc
    if token and host == token_host:
        headers = {"PRIVATE-TOKEN": token}
        # 附了凭证就不走明文——内网 GitLab 同时提供 https，源 url 写 http 不代表只能走 http。
        scheme = "https"
    base = f"{scheme}://{netloc}"
    proj = urllib.parse.quote(repo, safe="")
    return [
        (
            f"{base}/api/v4/projects/{proj}/repository/files/"
            f"{urllib.parse.quote(f, safe='')}/raw?ref={urllib.parse.quote(rev)}",
            headers,
        )
        for f in files
    ]


def fetch_manifest_version(url, rev, timeout=12):
    """取远端仓根 plugin.json 的 version，返回 (version, err)。

    err == NO_VERSION 表示「远端没有可用的 version」——manifest 取到了但没这个字段，或者候选
    端点全部 404（仓里压根没有 manifest）。这两种都要回落去比 sha，**不能当成探测失败**：
    404 是一个确定答案（文件不存在），与超时 / 401 / DNS 失败那种「不知道」性质不同。
    本机实测有两个 url 源正是这一类（fecenter-docs / agent-cli-docs 仓根无 manifest，
    它们的记录 version 就是 gitCommitSha 前 12 位）。

    其余非空 err 一律是真失败，调用方按保守侧「刷一次」处理。
    异常文本只记类型名或状态码，避免把带凭证的请求细节写进输出。
    """
    endpoints = manifest_endpoints(url, rev)
    err = "无可用端点（url 形态无法解析）"
    all_absent = bool(endpoints)
    for endpoint, headers in endpoints:
        req = urllib.request.Request(endpoint, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}"
            all_absent = all_absent and e.code == 404
            continue
        except Exception as e:
            err = type(e).__name__
            all_absent = False
            continue
        try:
            data = json.loads(body)
        except Exception:
            err = "manifest 不是合法 JSON"
            all_absent = False
            continue
        if isinstance(data, dict) and data.get("version"):
            return (str(data["version"]), "")
        return ("", NO_VERSION)
    return ("", NO_VERSION if all_absent else err)


def url_verdict(rec, remote_version, remote_sha12):
    """判一条 url 源记录要不要刷，返回 ("need"|"skip", 理由)。

    纯函数，判据全部来自入参。保守侧优先：缓存目录不存在、探测失败、判不了一律 need——
    剪枝只在能确证「跑 update 必然 no-op」时才生效，方向错了宁可多刷一次。
    """
    cur = rec.get("version") or ""
    install_path = rec.get("installPath") or ""
    if install_path and not os.path.isdir(install_path):
        return ("need", f"缓存目录不存在：{install_path}")
    if cur == "unknown":
        return ("need", "记录 version 是字面量 unknown，CLI 恒重装（refreshed from source）")
    if remote_version:
        if remote_version == cur:
            return ("skip", f"远端 manifest 版本一致（{cur}）")
        return ("need", f"版本号落后：{cur or '?'} -> {remote_version}")
    if remote_sha12:
        short = remote_sha12[:12]
        if cur and cur[:12] == short:
            return ("skip", f"manifest 无 version，回落比 sha 前 12 位一致（{short}）")
        return ("need", f"manifest 无 version，回落比 sha：{cur[:12] or '?'} -> {short}")
    return ("need", "远端 manifest 探测失败（网络/凭证/形态），保守刷一次")


# ---------------------------------------------------------------- stage: market


def stage_market(out_path):
    rows = []
    for name in sorted(os.listdir(MARKETPLACES)):
        d = os.path.join(MARKETPLACES, name)
        if not os.path.isdir(d):
            continue
        rows.append((name, d, os.path.isdir(os.path.join(d, ".git"))))

    def probe(row):
        name, d, has_git = row
        if not has_git:
            # 例如官方市场：按内容哈希做整体快照同步（只有 .gcs-sha，没有 .git），
            # 无法用 ls-remote 探。记下当前 .gcs-sha，无条件更新一次后再比对它是否变化。
            sha = ""
            p = os.path.join(d, ".gcs-sha")
            if os.path.isfile(p):
                try:
                    sha = open(p, encoding="utf-8").read().strip()[:12]
                except Exception:
                    pass
            return (name, "NO_GIT", "", "", sha)
        local = run_git(["git", "-C", d, "rev-parse", "HEAD"])
        out = run_git(["git", "-C", d, "ls-remote", "origin", "HEAD"])
        remote = out.split("\t")[0] if out else ""
        if not remote:
            return (name, "PROBE_FAIL", local, "", "")
        if remote == local:
            return (name, "SAME", local, remote, "")
        return (name, "STALE", local, remote, "")

    t0 = time.time()
    with futures.ThreadPoolExecutor(max_workers=16) as ex:
        results = list(ex.map(probe, rows))
    elapsed = time.time() - t0

    need = [r[0] for r in results if r[1] in ("STALE", "NO_GIT", "PROBE_FAIL")]
    write_lines(out_path, need)

    print(f"=== 阶段一：marketplace 远端探测（{len(rows)} 个，耗时 {elapsed:.1f}s）===")
    for name, state, local, remote, gcs in sorted(results, key=lambda x: (x[1], x[0])):
        if state == "SAME":
            print(f"  SAME       {name}  (HEAD {local[:8]})")
        elif state == "STALE":
            print(f"  STALE      {name}  {local[:8]} -> {remote[:8]}  需要 update")
        elif state == "NO_GIT":
            print(f"  NO_GIT     {name}  gcs-sha={gcs or '?'}  无法探测，无条件 update 一次")
        else:
            print(f"  PROBE_FAIL {name}  探测失败（网络/凭证），保守起见列入 update")
    print(f"\n需要执行 marketplace update 的市场 {len(need)} 个，已写入 {out_path}")
    if need:
        print("  " + " ".join(need))
    skipped = len(rows) - len(need)
    print(f"跳过 {skipped} 个已是最新的市场（每个约省 4~60s 的 clone）")
    return need


# ---------------------------------------------------------------- stage: plugin


def scope_lag_note(pid, rec, plugins):
    """project/local 记录与同 id 的 user 记录版本不一致时，返回一段提示；否则返回空串。

    在该项目目录里启动会话时，加载的是这条项目级记录钉的版本，不是全局那份。只刷 user scope
    的做法（`claude plugin update <id>` 不带 --scope）会让全局一直是新的、项目里一直是旧的，
    在项目里排查问题时看到的全是旧行为。实测 tech-support@tech-support-plugin：user 0.130.2、
    工作仓 project 0.81.0。
    """
    if rec.get("scope") == "user":
        return ""
    user_vers = {r.get("version") for r in plugins.get(pid, []) if r.get("scope") == "user"}
    user_vers.discard(None)
    if not user_vers or rec.get("version") in user_vers:
        return ""
    return f"（user scope 为 {'/'.join(sorted(user_vers))}，该项目内实际加载的是本条 {rec.get('version')}）"


def stage_plugin(out_path, only_enabled=False, sha_check=None):
    data = load_json(INSTALLED, {}) or {}
    plugins = data.get("plugins", {})

    inrepo, urlsrc, unknown, disabled = [], [], [], 0
    for pid, recs in plugins.items():
        plugin, _, mkt = pid.rpartition("@")
        for rec in recs:
            if only_enabled and not is_enabled(pid, rec):
                disabled += 1
                continue
            entry = marketplace_entry(mkt, plugin)
            if not entry:
                unknown.append((pid, rec, "市场清单里没有该插件条目"))
                continue
            src = entry.get("source")
            if isinstance(src, dict) and src.get("source") == "url":
                urlsrc.append((pid, rec, src.get("url"), url_revision(src)))
            elif isinstance(src, str):
                inrepo.append((pid, rec, mkt, entry))
            else:
                unknown.append((pid, rec, f"未识别的 source 形态：{src!r}"))

    need, skip, why = [], [], []

    # (1) 市场仓内源：比版本号。这正是 CLI 判定 already at the latest version 的依据。
    for pid, rec, mkt, entry in inrepo:
        cur = rec.get("version")
        src_ver = source_version(mkt, entry)
        install_path = rec.get("installPath") or ""
        if install_path and not os.path.isdir(install_path):
            need.append((pid, rec))
            why.append((pid, rec, f"缓存目录不存在：{install_path}"))
        elif cur == "unknown":
            # 与 url 源同一条反向判据：记录 version 是字面量 unknown 时 CLI 恒重装。
            # 本机这一类恰好也是市场源没声明版本号的那批，两条判据指向同一结论。
            need.append((pid, rec))
            why.append((pid, rec, "记录 version 是字面量 unknown，CLI 恒重装（refreshed from source）"))
        elif src_ver is None:
            need.append((pid, rec))
            why.append((pid, rec, "市场源未声明版本号，判不了，保守刷一次"))
        elif src_ver != cur:
            need.append((pid, rec))
            why.append((pid, rec, f"版本号落后：{cur} -> {src_ver}"))
        else:
            skip.append((pid, rec, f"版本号一致（{cur}）"))

    # (2) url 源（插件内容在独立 git 仓里，不在市场仓内）：判据同样是版本号，只是那个版本号
    #     住在**远端仓根的 .claude-plugin/plugin.json** 里，得去远端取一次（一个 HTTP GET，
    #     不 clone）。判据的完整依据见本文件「url 独立仓源的判据取值」一节。
    #     这类插件的 update 最慢——CLI 每次都真把那个仓拉下来，也是 temp_git_* 残留的来源。
    #     按 (url, revision) 去重后请求数从记录数塌缩到远端仓数（本机 110 条 -> 15 个仓）。
    def probe_remote(key):
        url, rev = key
        if not url:
            return (key, "", "", "url 缺失")
        ver, err = fetch_manifest_version(url, rev)
        if ver:
            return (key, ver, "", "")
        if err == NO_VERSION:
            # 落到 CLI 的第 3 支：判据变成 sha 前 12 位，此时 ls-remote 才是对的工具。
            out = run_git(["git", "ls-remote", url, rev])
            sha = out.split("\t")[0] if out else ""
            if not sha and _looks_like_sha(rev):
                # 源本来就钉死在一个 sha 上，ls-remote 查不到它（它是提交不是 ref），直接用它。
                sha = rev
            if sha:
                return (key, "", sha[:12], "")
            return (key, "", "", "manifest 无 version 且 sha 也取不到")
        return (key, "", "", err)

    keys = sorted({(url, rev) for _, _, url, rev in urlsrc})
    t0 = time.time()
    with futures.ThreadPoolExecutor(max_workers=16) as ex:
        probed = {r[0]: r[1:] for r in ex.map(probe_remote, keys)} if keys else {}
    url_elapsed = time.time() - t0

    # (2b) 按 sha 判断的插件：url 源里匹配 --sha-check 的插件改比「远端 ref HEAD」与记录的
    #      `gitCommitSha`。存在的理由——上游改内容不升版本号时，版本号判据会把它们永久判成
    #      skip，而 CLI 的 update 同样按版本号判 no-op，缓存永远停在旧内容上。本机 cctx 系列
    #      是这一类（2026-12-14 用户拍板：cctx 相关插件不看版本号，直接更新最新代码）。
    sha_heads = {}
    if sha_check:
        sha_keys = sorted({(url, rev) for pid, _, url, rev in urlsrc if re.search(sha_check, pid)})
        if sha_keys:
            # 并发压到 4：内网 GitLab 对 git-http 的并发 ls-remote 会瞬时限流，
            # 16 路并发下个别仓返回空（实测 cctx-dev-infra 失败，单独跑 0.5s 成功）。
            with futures.ThreadPoolExecutor(max_workers=4) as ex:
                heads = list(ex.map(lambda k: ls_remote_sha(k[0], k[1]), sha_keys))
            sha_heads = dict(zip(sha_keys, heads))

    manual = []
    for pid, rec, url, rev in urlsrc:
        remote_version, remote_sha12, err = probed.get((url, rev), ("", "", "未探测"))
        if sha_check and re.search(sha_check, pid):
            cur_ver = rec.get("version") or ""
            install_path = rec.get("installPath") or ""
            head = sha_heads.get((url, rev), "")
            cur_sha = (rec.get("gitCommitSha") or "").lower()
            if remote_version and remote_version != cur_ver:
                # 版本号也变了，CLI update 能正常刷新，走常规路径。
                need.append((pid, rec))
                why.append((pid, rec, f"版本号落后：{cur_ver or '?'} -> {remote_version}"))
            elif not install_path or not os.path.isdir(install_path):
                need.append((pid, rec))
                why.append((pid, rec, f"缓存目录不存在：{install_path}"))
            elif not cur_sha:
                need.append((pid, rec))
                why.append((pid, rec, "记录无 gitCommitSha，判不了，保守刷一次"))
            elif not head:
                need.append((pid, rec))
                why.append((pid, rec, "远端 sha 探测失败（ls-remote），保守刷一次"))
            elif cur_sha == head:
                skip.append((pid, rec, f"sha 一致（{head[:12]}），内容未变"))
            else:
                manual.append((pid, rec, url, rev, head))
            continue
        verdict, reason = url_verdict(rec, remote_version, remote_sha12)
        if verdict == "need":
            if err and not remote_version and not remote_sha12:
                reason = f"远端 manifest 探测失败（{err}），保守刷一次"
            need.append((pid, rec))
            why.append((pid, rec, reason))
        else:
            skip.append((pid, rec, reason))

    for pid, rec, reason in unknown:
        need.append((pid, rec))
        why.append((pid, rec, reason))

    why = [(pid, rec, reason + scope_lag_note(pid, rec, plugins)) for pid, rec, reason in why]

    write_lines(
        out_path,
        (
            f"{pid}|{rec.get('scope')}|{rec.get('projectPath') or ''}"
            for pid, rec in need
        ),
    )

    # 同一插件多条记录共享同一个 installPath，按 (pid, installPath) 去重后再写。
    manual_out = os.path.join(TMP_DIR, "plugins_manual_sync.txt")
    manual_lines, seen = [], set()
    for pid, rec, url, rev, head in manual:
        k = (pid, rec.get("installPath"))
        if k in seen:
            continue
        seen.add(k)
        manual_lines.append(f"{pid}|{url}|{rev}|{head}|{rec.get('installPath')}")
    write_lines(manual_out, manual_lines)

    print(
        f"=== 阶段二：插件层探测（url 源 {len(urlsrc)} 条记录去重成 {len(keys)} 个远端仓，"
        f"并发取 manifest 耗时 {url_elapsed:.1f}s）==="
    )
    print(f"  市场仓内源 {len(inrepo)} 条 / url 独立仓源 {len(urlsrc)} 条 / 判不了 {len(unknown)} 条")
    if only_enabled:
        print(f"  已按 enabled 过滤掉 {disabled} 条未启用记录")
    print(f"\n--- 需要刷新 {len(need)} 条 ---")
    for pid, rec, reason in why:
        tail = f"  @ {rec.get('projectPath')}" if rec.get("projectPath") else ""
        print(f"  {pid}  [{rec.get('scope')}]  {reason}{tail}")
    if manual_lines:
        print(
            f"\n--- 需手动同步 {len(manual_lines)} 个（版本号未变但远端 sha 变了，"
            f"plugin update 会判 no-op，缓存不会动）---"
        )
        for line in manual_lines:
            print(f"  {line}")
        print(f"清单已写入 {manual_out}（用 sync-sha-plugins.py 执行同步）")
    print(f"\n--- 可跳过 {len(skip)} 条（跑 update 必然是 no-op，每条约省 25s）---")
    for pid, rec, reason in skip[:80]:
        tail = f"  @ {rec.get('projectPath')}" if rec.get("projectPath") else ""
        print(f"  {pid}  [{rec.get('scope')}]  {reason}{tail}")
    saved = len(skip) * 25
    print(
        f"\n清单已写入 {out_path}\n"
        f"预计省下 {len(skip)} 次 update 调用 ≈ {saved // 60} 分 {saved % 60} 秒"
    )
    return need


# ---------------------------------------------------------------- stage: cleanup


def cache_diff(whitelist, actual):
    """白名单差集。返回 (orphans, missing)，两者都是 actual / whitelist 里的**原始**路径。

    orphans：磁盘有、配置未引用 → 可删候选。
    missing：配置引用了、磁盘不存在 → 缓存状态异常，调用方此时一条都不能删。
    比对前两边都过 norm_path，原始路径只用于输出与删除。纯函数，便于回归测试。
    """
    wl = {norm_path(p) for p in whitelist if p}
    act = {norm_path(p): p for p in actual}
    orphans = sorted(p for k, p in act.items() if k not in wl)
    missing = sorted(p for p in whitelist if p and norm_path(p) not in act)
    return orphans, missing


def loaded_versions(snapshot):
    """从刷新前快照取 {(marketplace, plugin, version)}——本会话启动时加载的极可能就是这些版本。

    hook 命令在会话启动时已把 ${CLAUDE_PLUGIN_ROOT} 展开成带版本号的绝对路径，删掉这些目录会让
    本会话此后每次工具调用都撞 hook 报错，直到 /reload-plugins。
    """
    out = set()
    for pid, recs in ((snapshot or {}).get("plugins") or {}).items():
        plugin, _, mkt = pid.rpartition("@")
        for r in recs:
            if r.get("version"):
                out.add((mkt, plugin, r["version"]))
    return out


def pid_alive(pid):
    """进程是否还活着。Windows 上 os.kill(pid, 0) 会调 TerminateProcess 真杀进程，绝不能用，
    改为一律当作存活（多留一个目录是可恢复的代价，杀掉一个会话不是）。"""
    if os.name == "nt":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def in_use_pids(version_dir, alive=pid_alive):
    """版本目录下 `.in_use/<pid>` 里登记、且进程仍存活的 pid 列表。

    `.in_use/` 由 Claude Code CLI 自己维护：每个加载了这一版的进程写一个以 pid 为名的文件
    （内容形如 {"pid": 77137, "procStart": "..."}）。刷新前快照只认得出「本会话」那一份，
    认不出常驻的 `claude agents`、别的项目里开着的会话、以及快照之前就被 autoUpdate 顶掉的版本；
    这些进程的 hook 路径同样固化在自己加载的版本目录上，删掉一样让它们每次工具调用都报错。
    `alive` 可注入，便于离线测试。
    """
    d = os.path.join(version_dir, ".in_use")
    if not os.path.isdir(d):
        return []
    out = []
    for name in sorted(os.listdir(d)):
        pid = None
        try:
            with open(os.path.join(d, name), encoding="utf-8") as f:
                pid = int((json.load(f) or {}).get("pid"))
        except (OSError, ValueError, TypeError, AttributeError):
            pid = int(name) if name.isdigit() else None
        if pid is not None and alive(pid):
            out.append(pid)
    return out


# temp_git_* 最近一次改动距今超过这个秒数才算残留。clone 进行中目录 mtime 会持续刷新；
# 市场 clone 超时上限可被 CLAUDE_CODE_PLUGIN_GIT_TIMEOUT_MS 调到 20 分钟以上，取 2 小时留足余量。
TEMP_GIT_STALE_SECONDS = 2 * 3600


def stale_temp_git(entries, now, threshold=TEMP_GIT_STALE_SECONDS):
    """从 [(name, mtime)] 里挑出可删的 temp_git_* 名字。纯函数，便于回归测试。

    只按「两份配置零引用」判会把别的进程正在进行的 clone 一起删掉——2026-10-19 实测清理期间
    又冒出 17 个新的 temp_git_*，其中一个几秒内就自行消失，说明它们是活的。
    """
    return sorted(n for n, m in entries if n.startswith("temp_git_") and now - m > threshold)


def dir_size(d):
    total = 0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def stage_cleanup(out_path, before_path, apply):
    data = load_json(INSTALLED, {}) or {}
    whitelist = sorted({r.get("installPath") for recs in (data.get("plugins") or {}).values() for r in recs if r.get("installPath")})

    # cache/<marketplace>/<plugin>/<version> 恰好是第 3 层；temp_git_* 由 SKILL.md 第五步 (a) 单独处理。
    actual = []
    for mkt in sorted(os.listdir(CACHE)) if os.path.isdir(CACHE) else []:
        mdir = os.path.join(CACHE, mkt)
        if mkt.startswith("temp_git_") or not os.path.isdir(mdir):
            continue
        for plugin in sorted(os.listdir(mdir)):
            pdir = os.path.join(mdir, plugin)
            if not os.path.isdir(pdir):
                continue
            for ver in sorted(os.listdir(pdir)):
                if os.path.isdir(os.path.join(pdir, ver)):
                    actual.append(os.path.join(pdir, ver))

    orphans, missing = cache_diff(whitelist, actual)

    snapshot = load_json(before_path)
    loaded = loaded_versions(snapshot)
    kept, candidates = [], []
    for p in orphans:
        rel = os.path.relpath(p, CACHE).replace("\\", "/").split("/")
        reasons = []
        if tuple(rel[:3]) in loaded:
            reasons.append("刷新前快照仍引用，本会话启动时可能加载的就是它")
        pids = in_use_pids(p)
        if pids:
            reasons.append(f"仍有存活进程在用 pid={','.join(map(str, pids))}")
        if reasons:
            kept.append((p, reasons))
        else:
            candidates.append(p)

    # temp_git_*：零引用之外，还要求久未改动，避开别的进程正在进行的 clone
    tg_entries = []
    for name in os.listdir(CACHE) if os.path.isdir(CACHE) else []:
        if name.startswith("temp_git_"):
            try:
                tg_entries.append((name, os.path.getmtime(os.path.join(CACHE, name))))
            except OSError:
                pass
    tg_refs = sum("temp_git" in (open(p, encoding="utf-8").read() if os.path.isfile(p) else "") for p in (KNOWN, INSTALLED))
    tg_stale = [] if tg_refs else stale_temp_git(tg_entries, time.time())
    tg_paths = [os.path.join(CACHE, n) for n in tg_stale]

    write_lines(out_path, candidates + tg_paths)

    size = sum(dir_size(p) for p in candidates)
    tg_size = sum(dir_size(p) for p in tg_paths)
    print("=== 阶段三：缓存历史版本清理（白名单差集，路径已统一规范化）===")
    print(f"  白名单 {len(whitelist)} / 磁盘 {len(actual)} / 未引用 {len(orphans)} / 可删 {len(candidates)}（{size / 1048576:.1f} MiB）")
    if snapshot is None:
        print(f"  ⚠ 刷新前快照 {before_path} 不存在，无法剔除本会话正在加载的版本；先按第三步存快照再跑")
    for p, reasons in kept:
        print(f"  保留（{'；'.join(reasons)}）  {p}")
    for p in candidates:
        print(f"  可删  {p}")
    print(f"\n  temp_git_*：共 {len(tg_entries)} 个，久未改动可删 {len(tg_stale)} 个（{tg_size / 1048576:.1f} MiB）")
    if tg_refs:
        print("  ⚠ 配置里出现 temp_git 引用，本次一个 temp_git_* 都不删；先查清是哪条配置在引用")
    elif len(tg_entries) > len(tg_stale):
        print(f"  其余 {len(tg_entries) - len(tg_stale)} 个两小时内有改动，可能是别的进程正在 clone，保留")
    size += tg_size
    candidates = candidates + tg_paths
    if missing:
        print(f"\n  ✗ 反向检查非空：{len(missing)} 条配置引用的缓存目录在磁盘上不存在，缓存状态异常，本次一条都不删。")
        print("    先回到第三步重新刷新把实体补齐，再重跑本阶段。")
        for p in missing:
            print(f"    缺失  {p}")
    print(f"\n可删清单已写入 {out_path}")

    if not apply:
        print("dry-run：未删除任何目录；确认后加 --apply 执行")
        return 0
    if missing or snapshot is None:
        print("未执行删除：反向检查非空或缺少刷新前快照", file=sys.stderr)
        return 1
    failed = []
    for p in candidates:
        try:
            shutil.rmtree(p)
        except OSError as e:
            failed.append((p, type(e).__name__))
    print(f"已删除 {len(candidates) - len(failed)} 个目录，释放约 {size / 1048576:.1f} MiB")
    for p, err in failed:
        print(f"  删除失败（{err}）  {p}")
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", choices=("market", "plugin", "cleanup"), required=True)
    ap.add_argument("--out", help=f"清单输出路径（默认按阶段取 {TMP_DIR} 下固定名）")
    ap.add_argument(
        "--before",
        help=f"cleanup 阶段用的刷新前快照（默认 {os.path.join(TMP_DIR, 'ip_before.json')}）",
    )
    ap.add_argument("--apply", action="store_true", help="cleanup 阶段真删（默认只 dry-run）")
    ap.add_argument(
        "--enabled-only",
        action="store_true",
        help="只刷 enabled 的安装记录（默认连未启用的一起刷）",
    )
    ap.add_argument(
        "--include-disabled",
        action="store_true",
        help="已是默认行为，保留仅为兼容旧调用",
    )
    ap.add_argument(
        "--sha-check",
        metavar="REGEX",
        help="对 id 匹配该正则的 url 源插件改比远端 ref HEAD 与记录 gitCommitSha"
        "（适用于上游改内容不升版本号的仓，本机常用 '^cctx-dev'）。"
        "命中且版本号未变、sha 变了的记录写进 plugins_manual_sync.txt，由 "
        "sync-sha-plugins.py 手动同步缓存",
    )
    args = ap.parse_args()

    if not os.path.isfile(INSTALLED):
        print(f"找不到 {INSTALLED}", file=sys.stderr)
        return 2

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if args.stage == "market":
        out = args.out or os.path.join(TMP_DIR, "mkt_to_update.txt")
        stage_market(out)
    elif args.stage == "plugin":
        out = args.out or os.path.join(TMP_DIR, "plugins_to_refresh.txt")
        stage_plugin(out, only_enabled=args.enabled_only, sha_check=args.sha_check)
    else:
        out = args.out or os.path.join(TMP_DIR, "cache_orphan.txt")
        before = args.before or os.path.join(TMP_DIR, "ip_before.json")
        return stage_cleanup(out, before, args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
