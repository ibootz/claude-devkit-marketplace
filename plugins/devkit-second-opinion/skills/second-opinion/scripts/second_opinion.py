#!/usr/bin/env python3
"""旁审：把当前对话交给宿主以外的 CLI 只读作答，结果落盘。

两步用法（路径相对本 skill 目录）：
    python3 scripts/second_opinion.py prepare --mode <模式>
        建运行目录、按模式写好待填的输入骨架，打印目录路径。
    python3 scripts/second_opinion.py run --dir <运行目录> [--cli agy,omp] [--timeout 1800]
        校验输入（隔离模式扫倾向词）、拼提示词、并发调旁审方，每家写 <cli>.md，最后打印汇总。

另有 `check --dir <运行目录>`：只做 run 的校验，不调任何 CLI。
补证据续接：`followup --dir <运行目录> [--cli agy] [--evidence <文件>]`，续接首轮记下的会话
（sessions/<cli>.json），把补充证据（默认 evidence.md）发过去复核，结果写 <cli>.round<N>.md。

模式（中英文都收）：review/审议、critique/挑刺、decide/决策、parallel/并行分析、free/自由。
退出码：0 至少一家答出来；1 全部没答出来；2 输入不合格（缺文件、骨架没填、命中倾向词等）。
默认请哪几家、顺序、模型：见同目录 reviewers_config.py。
平台：macOS、Linux、Windows（Windows 未实测）。
"""

import argparse
import concurrent.futures
import datetime as dt
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reviewers_config  # noqa: E402

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_DIR = os.path.join(SKILL_DIR, "templates")

MODES = {
    "review": "审议",
    "critique": "挑刺",
    "decide": "决策",
    "parallel": "并行分析",
    "free": "自由指令",
}
MODE_ALIASES = {"审议": "review", "挑刺": "critique", "决策": "decide", "并行分析": "parallel",
                "自由": "free", "自由指令": "free"}

ALL_CLIS = reviewers_config.CLIS
HOSTS = ("claude", "codex")

# D22：中立陈述里出现即打回的倾向词
LEANING_WORDS = ("我认为", "我建议", "推荐", "倾向", "更好", "显然", "最佳", "首选", "结论是")

PLACEHOLDER = "<!-- 填写"
DEFAULT_TIMEOUT = 1800
DEFAULT_EFFORT = "xhigh"
# omp 默认模型 kimi-k3.1-pro 的思考档只有 low/high/max，没有 xhigh，按用户拍板取它的 max 当作 xhigh 档（spec D28）
DEFAULT_EFFORT_BY_CLI = {"omp": "max"}
TRANSCRIPT_ROUNDS = 5
TRANSCRIPT_BUDGET = 40000
TOOL_LINE_CUT = 200
MAX_TRANSCRIPT_BYTES = 16 * 1024 * 1024

# agy 模型名自带等级时拒收 --effort 的两种报错原文
EFFORT_REJECTED = ("--effort is not supported", "conflicts with --effort")

HEADER = ("你是旁审方，只读：可以读 {cwd} 下的文件来查证，不得修改任何文件、不得派子代理。"
          "每条意见必须给依据：path:行号，查不到写「未查证」。\n"
          "你只能读仓库文件，查不了日志、服务状态、配置中心、数据库这类运行时证据；材料里给出的运行时证据由主模型查得，"
          "照它判断。某条意见要靠材料里没有的运行时证据才判得准时，照常给出当前判断，再在全部意见之后单列一行：\n"
          "- [缺证据] <要查什么、用来判哪条意见>：<建议的只读查询>\n"
          "主模型会去查，查到后在同一会话里把证据发给你，请你据此复核。")


def read_text(path, errors="strict"):
    with open(path, encoding="utf-8", errors=errors) as f:
        return f.read()


def set_utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def die(msg, code=2):
    print(msg, file=sys.stderr)
    sys.exit(code)


def norm_mode(m):
    m = (m or "").strip()
    m = MODE_ALIASES.get(m, m)
    if m not in MODES:
        die(f"未知模式：{m}。可选：review/审议、critique/挑刺、decide/决策、parallel/并行分析、free/自由")
    return m


def isolated(meta):
    return meta["mode"] in ("decide", "parallel") or (meta["mode"] == "free" and meta.get("blind"))


# ---------- 宿主与会话 ----------

def detect_host(env=None):
    env = os.environ if env is None else env
    if env.get("CLAUDE_CODE_SESSION_ID") or env.get("CLAUDECODE"):
        return "claude"
    if env.get("CODEX_THREAD_ID") or env.get("PLUGIN_ROOT") or any(k.startswith("CODEX_") for k in env):
        return "codex"
    return None


def session_id(host, env=None):
    env = os.environ if env is None else env
    if host == "claude":
        return env.get("CLAUDE_CODE_SESSION_ID") or ""
    return env.get("CODEX_THREAD_ID") or ""


def find_transcript(host, sid, env=None):
    env = os.environ if env is None else env
    if not sid:
        return None
    if host == "claude":
        base = env.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
        hits = glob.glob(os.path.join(base, "projects", "*", f"{sid}.jsonl"))
    else:
        base = env.get("CODEX_HOME") or os.path.expanduser("~/.codex")
        hits = glob.glob(os.path.join(base, "sessions", "**", f"rollout-*-{sid}.jsonl"), recursive=True)
    if not hits:
        return None
    return max(hits, key=os.path.getmtime)


# ---------- 对话记录截取（D13） ----------

def read_rows(path):
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        if size > MAX_TRANSCRIPT_BYTES:
            f.seek(size - MAX_TRANSCRIPT_BYTES)
            f.readline()  # 丢掉被截断的首行
        data = f.read().decode("utf-8", "replace")
    rows = []
    for ln in data.splitlines():
        if not ln.strip():
            continue
        try:
            rows.append(json.loads(ln))
        except ValueError:
            pass
    return rows


def one_line(s, n=TOOL_LINE_CUT):
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _claude_user_text(row):
    if row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
        return None
    if row.get("isCompactSummary") or row.get("isVisibleInTranscriptOnly"):
        return None
    c = (row.get("message") or {}).get("content")
    if isinstance(c, str):
        if c.startswith("<command-") or c.startswith("<local-command"):
            return None
        return c
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return None
        t = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
        return t or None
    return None


def _claude_tool_summary(b):
    inp = b.get("input") or {}
    if b.get("name") == "Agent":
        return f"{inp.get('description', '')} | {inp.get('prompt', '')}"
    for k in ("command", "file_path", "pattern", "skill", "url", "query"):
        if inp.get(k):
            return inp[k]
    return json.dumps(inp, ensure_ascii=False)


def claude_rounds(rows):
    """按真实用户提问切轮。每轮：{'user': 文本, 'extra': [中途补充], 'tools': [一行摘要], 'reply': 最后一段文字}"""
    rounds = []
    cur = None
    for row in rows:
        if row.get("isSidechain"):
            continue
        u = _claude_user_text(row)
        if u is not None:
            cur = {"user": u, "extra": [], "tools": [], "reply": ""}
            rounds.append(cur)
            continue
        if cur is None:
            continue
        at = row.get("attachment") if row.get("type") == "attachment" else None
        if isinstance(at, dict) and at.get("type") == "queued_command" and isinstance(at.get("prompt"), str):
            origin = at.get("origin") or {}
            if not origin or origin.get("kind") == "human":
                cur["extra"].append(at["prompt"])
            continue
        if row.get("type") != "assistant":
            continue
        c = (row.get("message") or {}).get("content")
        if isinstance(c, str):
            if c.strip():
                cur["reply"] = c
            continue
        if not isinstance(c, list):
            continue
        for b in c:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                cur["tools"].append(f"[工具 {b.get('name')}] {one_line(_claude_tool_summary(b))}")
            elif b.get("type") == "text" and b.get("text", "").strip():
                cur["reply"] = b["text"]
    return rounds


def _codex_text(content, kinds):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") in kinds)


def codex_rounds(rows):
    rounds = []
    cur = None
    for row in rows:
        if row.get("type") != "response_item":
            continue
        p = row.get("payload") or {}
        t = p.get("type")
        if t == "message" and p.get("role") == "user":
            text = _codex_text(p.get("content"), ("input_text", "text"))
            # 宿主注入的环境块、技能清单（尖括号标签开头）与 AGENTS.md 指令块不是用户原话
            head = text.lstrip()
            if not head or head.startswith("<") or head.startswith("# AGENTS.md instructions"):
                continue
            cur = {"user": text, "extra": [], "tools": [], "reply": ""}
            rounds.append(cur)
        elif cur is None:
            continue
        elif t == "message" and p.get("role") == "assistant":
            text = _codex_text(p.get("content"), ("output_text", "text"))
            if text.strip():
                cur["reply"] = text
        elif t in ("function_call", "custom_tool_call", "local_shell_call"):
            arg = p.get("arguments") or p.get("input") or p.get("action") or ""
            if not isinstance(arg, str):
                arg = json.dumps(arg, ensure_ascii=False)
            cur["tools"].append(f"[工具 {p.get('name') or t}] {one_line(arg)}")
    return rounds


def render_round(i, r, tools=True):
    out = [f"=== 第 {i} 轮 ===", f"[用户]\n{r['user']}"]
    for e in r["extra"]:
        out.append(f"[用户中途补充]\n{e}")
    if tools and r["tools"]:
        out.append("[助手的工具调用，每次一行摘要]\n" + "\n".join(r["tools"]))
    elif r["tools"]:
        out.append(f"[助手的工具调用 {len(r['tools'])} 次，超预算已省略]")
    out.append(f"[助手回复]\n{r['reply'] or '（本轮还没有文字回复）'}")
    return "\n".join(out)


def build_transcript(rounds, n=TRANSCRIPT_ROUNDS, budget=TRANSCRIPT_BUDGET):
    picked = rounds[-n:]
    total = len(rounds)
    budget -= 80  # 给开头那行轮次说明留位，保证总长不超预算
    first_no = total - len(picked) + 1
    texts = [render_round(first_no + k, r) for k, r in enumerate(picked)]
    # 超预算：先丢最早一轮，只剩最新一轮时先省工具行，再截断
    while len(texts) > 1 and sum(len(t) + 2 for t in texts) > budget:
        texts.pop(0)
        picked.pop(0)
        first_no += 1
    if len(texts[0]) > budget:
        texts[0] = render_round(first_no, picked[0], tools=False)
    if len(texts[0]) > budget:
        # 掐头去尾都会丢关键内容（头是用户原话，尾是助手回复），砍中间
        half = (budget - 30) // 2
        texts[0] = texts[0][:half] + "\n…（中间超预算截断）…\n" + texts[0][-half:]
    dropped = total - len(texts)
    head = f"（共 {total} 轮，以下是最近 {len(texts)} 轮；更早的 {dropped} 轮未给）" if dropped else f"（共 {total} 轮，全部给出）"
    return head + "\n\n" + "\n\n".join(texts)


# ---------- 输入校验 ----------

def required_inputs(meta):
    m = meta["mode"]
    if isolated(meta):
        files = ["statement.md"]
    elif m == "free":
        files = ["instruction.md"]
    else:
        files = ["focus.md", "conclusion.md"]
    if not isolated(meta) and meta.get("needs_brief"):
        files.append("brief.md")
    return files


def scan_leaning(text):
    hits = []
    for no, line in enumerate(text.splitlines(), 1):
        for w in LEANING_WORDS:
            if w in line:
                hits.append((no, w, line.strip()))
    return hits


STATEMENT_SECTIONS = ("问题", "约束", "已知事实", "仓库路径")


def check_inputs(d, meta):
    problems = []
    for name in required_inputs(meta):
        p = os.path.join(d, name)
        if not os.path.exists(p):
            problems.append(f"缺 {name}")
            continue
        text = read_text(p)
        if PLACEHOLDER in text:
            problems.append(f"{name} 里还有没填的「{PLACEHOLDER} …-->」占位")
        body = re.sub(r"^#.*$", "", text, flags=re.M).strip()
        if not body:
            problems.append(f"{name} 只有标题没有内容")
    st = os.path.join(d, "statement.md")
    if isolated(meta) and os.path.exists(st):
        text = read_text(st)
        need = STATEMENT_SECTIONS + (("选项",) if meta["mode"] == "decide" else ())
        for sec in need:
            if not re.search(rf"^##\s*{sec}\s*$", text, flags=re.M):
                problems.append(f"statement.md 缺「## {sec}」一栏")
        for no, w, line in scan_leaning(text):
            problems.append(f"statement.md:{no} 命中倾向词「{w}」：{line}")
    return problems


# ---------- 提示词 ----------

def read(d, name):
    p = os.path.join(d, name)
    return read_text(p).strip() if os.path.exists(p) else ""


def read_optional(d, name):
    """可选输入：骨架没填（还带占位）就当没给。"""
    text = read(d, name)
    return "" if PLACEHOLDER in text else text


def template(name):
    return read_text(os.path.join(TEMPLATE_DIR, name)).strip()


def build_prompt(d, meta, transcript_text):
    mode = meta["mode"]
    parts = [HEADER.format(cwd=meta["cwd"])]
    if mode == "free":
        parts.append("## 任务\n" + read(d, "instruction.md"))
        fmt = read_optional(d, "format.md")
        parts.append("## 输出格式\n" + (fmt or "按任务要求作答，每条结论给依据。"))
    else:
        parts.append(template(f"{mode}.md"))
    if isolated(meta):
        parts.append("## 材料：问题陈述\n" + read(d, "statement.md"))
    else:
        if transcript_text is not None:
            parts.append("## 材料一：对话记录（脚本从会话文件截取的原文）\n<transcript>\n" + transcript_text + "\n</transcript>")
        else:
            parts.append("## 材料一：对话经过（主模型转述，不是原文）\n" + read(d, "brief.md"))
        if mode != "free":
            parts.append("## 材料二：主模型请你看的焦点\n" + read(d, "focus.md"))
        concl = read_optional(d, "conclusion.md")
        if concl:
            parts.append("## 材料三：主模型的结论\n" + concl)
    return "\n\n".join(parts) + "\n"


# ---------- 调用旁审方 ----------

def load_config():
    try:
        return reviewers_config.load()
    except reviewers_config.ConfigError as e:
        die(f"旁审方配置有误：{e}")


def env_override(cli, key, default=None):
    return os.environ.get(f"SECOND_OPINION_{cli.upper()}_{key}") or default


def build_command(cli, exe, prompt, cwd, timeout, out_file, with_effort=True, session=None, resume=False):
    """返回 (argv, stdin 文本)。各家只读手段见 README「只读」一节。

    会话都落在各家默认存储里，供 followup 续接（spec D30）。session：claude / omp 首轮由脚本生成的 UUID，
    续接时为首轮记下的会话 id；codex / agy 首轮不传（id 从输出里取），续接时传。resume=True 表示续接。
    """
    # 优先级：环境变量 > 用户配置 > 内置默认
    config = load_config()
    model = env_override(cli, "MODEL", config["models"].get(cli))
    explicit_effort = env_override(cli, "EFFORT", config["efforts"].get(cli))
    effort = explicit_effort or DEFAULT_EFFORT_BY_CLI.get(cli, DEFAULT_EFFORT)
    if cli == "codex":
        if resume:
            # resume 子命令没有 -s / -C：沙箱沿用首轮的 read-only（2026-12-12 实测日志 sandbox: read-only、写文件失败），
            # 工作目录靠 subprocess 的 cwd
            argv = [exe, "exec", "resume", session, "--skip-git-repo-check", "-o", out_file,
                    "-c", f'model_reasoning_effort="{effort}"']
        else:
            # --json 让 stdout 输出事件流，从 thread.started 事件里取会话 id；答案仍读 -o 文件
            argv = [exe, "exec", "-s", "read-only", "--skip-git-repo-check", "--json",
                    "-C", cwd, "-o", out_file, "-c", f'model_reasoning_effort="{effort}"']
        if model:
            argv += ["-m", model]
        return argv + ["-"], prompt
    if cli == "agy":
        # json 输出里有 conversation_id 与 response
        argv = [exe, "--dangerously-skip-permissions", "--add-dir", cwd,
                "--output-format", "json", "--print-timeout", f"{timeout}s"]
        if resume:
            argv += ["--conversation", session]
        # 默认模型名已带等级，只有用户显式设了等级（环境变量或配置）才传 --effort
        if with_effort and explicit_effort:
            argv += ["--effort", effort]
        if model:
            argv += ["--model", model]
        return argv + [f"--print={prompt}"], None
    if cli == "claude":
        argv = [exe, "-p", "--permission-mode", "bypassPermissions", "--tools", "Read,Grep,Glob",
                "--strict-mcp-config", "--effort", effort, "--output-format", "text"]
        argv += ["--resume", session] if resume else ["--session-id", session]
        if model:
            argv += ["--model", model]
        return argv + [prompt], None
    if cli == "omp":
        # --session-id 对不存在的 id 新建、对已有的 id 续接
        argv = [exe, "-p", "--session-id", session, "--no-tools", "--tools", "read,grep,glob", "--thinking", effort]
        if model:
            argv += ["--model", model]
        return argv + [prompt], None
    raise ValueError(cli)


def last_json_line(text):
    """从输出里取最后一行能解析的 JSON 对象；没有返回 None。"""
    for line in reversed((text or "").splitlines()):
        s = line.strip()
        if s.startswith("{"):
            try:
                obj = json.loads(s)
            except ValueError:
                continue
            if isinstance(obj, dict):
                return obj
    return None


def codex_thread_id(text):
    for line in (text or "").splitlines():
        s = line.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("thread_id"):
            return obj["thread_id"]
    return None


def clean_answer(cli, text):
    text = text or ""
    if cli == "agy":
        text = re.sub(r"^(?:\s*Working\.*\s*\n)+", "", text)
    return text.strip()


def tail(s, n=2000):
    s = (s or "").strip()
    return s if len(s) <= n else "…" + s[-n:]


def call_one(cli, prompt, cwd, timeout, d, resume_id=None):
    """调一家旁审方。resume_id 非空时续接该会话（followup），否则开新会话。res["session"] 为可续接的会话 id。"""
    started = time.time()
    res = {"cli": cli, "ok": False, "reason": "", "answer": "", "stderr": "", "exit": None, "seconds": 0.0,
           "note": "", "session": None}
    exe = shutil.which(cli)
    if not exe:
        res["reason"] = f"未安装：PATH 里找不到 {cli}"
        return res
    out_file = os.path.join(d, f".{cli}.last.txt")
    if os.path.exists(out_file):
        os.remove(out_file)  # 免得续接失败时读到上一轮的答案
    env = dict(os.environ)
    if cli == "claude":
        # 嵌套调用时别让子进程以为自己在宿主会话里
        for k in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_ENTRYPOINT"):
            env.pop(k, None)
    resume = resume_id is not None
    session = resume_id if resume else (str(uuid.uuid4()) if cli in ("claude", "omp") else None)

    def run(with_effort):
        argv, stdin_text = build_command(cli, exe, prompt, cwd, timeout, out_file, with_effort=with_effort,
                                         session=session, resume=resume)
        return subprocess.run(argv, input=stdin_text if stdin_text is not None else "", cwd=cwd, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout + 15)

    try:
        p = run(True)
        if cli == "agy" and p.returncode != 0 and any(m in (p.stderr or "") for m in EFFORT_REJECTED):
            # agy 的模型名自带思考等级（如 gemini-4-neon-xhigh），这类模型拒收 --effort：去掉重跑一次
            res["note"] = "agy 当前模型不收 --effort，已去掉该参数重跑，思考等级按模型自带"
            p = run(False)
    except subprocess.TimeoutExpired as e:
        res["seconds"] = round(time.time() - started, 1)
        res["reason"] = f"超时：{timeout} 秒内没有返回"
        res["stderr"] = tail(e.stderr if isinstance(e.stderr, str) else (e.stderr or b"").decode("utf-8", "replace"))
        return res
    except OSError as e:
        res["reason"] = f"启动失败：{e}"
        return res
    res["seconds"] = round(time.time() - started, 1)
    res["exit"] = p.returncode
    res["stderr"] = tail(p.stderr)
    answer = p.stdout
    if cli == "codex":
        # stdout 是 --json 事件流（续接时是进度文字），答案只认 -o 文件
        answer = read_text(out_file, "replace") if os.path.exists(out_file) else ""
        session = session or codex_thread_id(p.stdout)
    elif cli == "agy":
        obj = last_json_line(p.stdout)
        if obj is not None:
            answer = str(obj.get("response") or "")
            session = session or obj.get("conversation_id")
    res["session"] = session
    answer = clean_answer(cli, answer)
    if p.returncode != 0:
        hint = reviewers_config.failure_hint(cli, (p.stderr or "") + (p.stdout or ""))
        res["reason"] = f"报错：退出码 {p.returncode}" + (f"，{hint}" if hint else "")
        res["answer"] = answer or p.stdout  # 留 stdout 原文供排查（codex 的报错事件、agy 的非 JSON 输出在这里）
    elif not answer:
        res["reason"] = "报错：退出码 0 但输出为空"
    else:
        res["ok"] = True
        res["answer"] = answer
    return res


def git_status(cwd):
    git = shutil.which("git")
    if not git:
        return None
    try:
        p = subprocess.run([git, "-C", cwd, "status", "--porcelain"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def result_name(cli, rnd):
    return f"{cli}.md" if rnd == 1 else f"{cli}.round{rnd}.md"


def write_result(d, meta, r, source, git_warning=None, rnd=1):
    mode_cn = MODES[meta["mode"]]
    title = f"{mode_cn}" if rnd == 1 else f"{mode_cn}，第 {rnd} 轮"
    lines = [f"# 旁审结果：{r['cli']}（{title}）", "",
             f"- 上下文：{source}",
             f"- 耗时：{r['seconds']} 秒；退出码：{r['exit']}"]
    if r.get("session"):
        lines.append(f"- 会话 id：{r['session']}（followup 据此续接）")
    if r.get("note"):
        lines.append(f"- 说明：{r['note']}")
    if r["cli"] == "agy":
        lines.append("- 只读：软只读（agy 以 --dangerously-skip-permissions 运行，只靠提示词约束）")
    if git_warning:
        lines += [""] + git_warning
    lines.append("")
    if r["ok"]:
        lines += ["## 原文", "", r["answer"]]
    else:
        lines += [f"没答出来：{r['reason']}", ""]
        if r["stderr"]:
            lines += ["## 报错原文（stderr 末尾）", "", "```", r["stderr"], "```"]
        if r["answer"]:
            lines += ["", "## stdout 原文", "", "```", tail(r["answer"]), "```"]
    path = os.path.join(d, result_name(r["cli"], rnd))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def session_file(d, cli):
    return os.path.join(d, "sessions", f"{cli}.json")


def save_session(d, cli, sid, rnd):
    # 每家一个文件：Claude Code 下每家一个子代理并发各跑一次，共用一个文件会互相覆盖
    os.makedirs(os.path.join(d, "sessions"), exist_ok=True)
    with open(session_file(d, cli), "w", encoding="utf-8") as f:
        json.dump({"cli": cli, "id": sid, "round": rnd}, f, ensure_ascii=False)


def git_change_warning(before, after):
    if before is not None and after is not None and before != after:
        return ["⚠ 旁审期间工作区 git status 有变化（可能是旁审方写了文件，也可能是别的进程）：",
                "```", after.rstrip() or "（变为干净）", "```"]
    return None


def finish(d, meta, results, source, git_warning, rnd):
    """写每家结果与汇总，返回退出码。"""
    title = f"旁审汇总（{MODES[meta['mode']]}）" if rnd == 1 else f"旁审汇总（{MODES[meta['mode']]}，续接轮）"
    summary = [f"# {title}", "", f"- 运行目录：{d}", f"- 上下文：{source}", ""]
    for r in results:
        r_rnd = r.get("round", rnd)
        path = write_result(d, meta, r, source, git_warning, r_rnd)
        if r["ok"] and r.get("session"):
            save_session(d, r["cli"], r["session"], r_rnd)
        state = "答出来了" if r["ok"] else f"没答出来：{r['reason']}"
        summary.append(f"- {r['cli']}：{state}（{r['seconds']} 秒）→ {path}")
    if git_warning:
        summary += [""] + git_warning
    text = "\n".join(summary) + "\n"
    # 只请一家时（每家一个子代理各跑一次）不写汇总文件，免得几个进程互相覆盖；警告已写进各家结果
    if len(results) > 1:
        name = "summary.md" if rnd == 1 else "summary.followup.md"
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    if not any(r["ok"] for r in results):
        print("全部旁审方都没答出来", file=sys.stderr)
        return 1
    return 0


# ---------- 子命令 ----------

def cmd_prepare(a):
    mode = norm_mode(a.mode)
    host = a.host or detect_host()
    if host not in HOSTS:
        die("判不出宿主：既没有 CLAUDE_CODE_SESSION_ID 也没有 CODEX_* 环境变量。加 --host claude 或 --host codex。")
    sid = session_id(host)
    cwd = os.path.abspath(a.cwd or os.getcwd())
    config = load_config()
    peers = default_clis(host, config)
    meta = {"mode": mode, "blind": bool(a.blind), "host": host, "session_id": sid, "cwd": cwd,
            "created": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
    if not isolated(meta):
        tp = find_transcript(host, sid)
        meta["transcript"] = tp
        meta["needs_brief"] = tp is None
    root = a.root or os.path.join(tempfile.gettempdir(), "second-opinion")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    d = os.path.join(root, sid or "no-session", f"{stamp}-{mode}")
    os.makedirs(d, exist_ok=True)
    for name in required_inputs(meta) + (["format.md"] if mode == "free" else []) + \
            (["conclusion.md"] if mode == "free" and not isolated(meta) else []):
        src = os.path.join(TEMPLATE_DIR, "inputs", "statement-decide.md" if name == "statement.md" and mode == "decide" else name)
        dst = os.path.join(d, name)
        if not os.path.exists(dst):
            shutil.copyfile(src, dst)
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(d)
    print(f"默认旁审方：{'、'.join(peers) or '无，要用 --cli 点名'}（{config['source']}）")
    todo = required_inputs(meta)
    print("待填：" + "、".join(os.path.join(d, n) for n in todo))
    if mode == "free":
        print("可选：format.md（输出格式）" + ("、conclusion.md（主模型结论）" if not isolated(meta) else "") + "，不用就删掉文件")
    if meta.get("needs_brief"):
        print("没找到本会话的对话记录文件，审议类改用主模型转述：brief.md 必填，结果会标「上下文为主模型转述」")


def load_meta(d):
    p = os.path.join(d, "meta.json")
    if not os.path.exists(p):
        die(f"{d} 下没有 meta.json，先跑 prepare")
    return json.loads(read_text(p))


def default_clis(host, config):
    return [c for c in config["reviewers"] if c != host]


def pick_clis(meta, arg):
    peers = [c for c in ALL_CLIS if c != meta["host"]]
    if arg:
        clis = [c.strip().lower() for c in arg.split(",") if c.strip()]
        clis = ["claude" if c in ("cc", "claude-code") else c for c in clis]
        bad = [c for c in clis if c not in ALL_CLIS]
        if bad:
            die(f"不认识的 CLI：{'、'.join(bad)}。可选：{'、'.join(peers)}")
        own = [c for c in clis if c not in peers]
        if own:
            die(f"宿主是 {meta['host']}，不请宿主自己：{'、'.join(own)}。可选：{'、'.join(peers)}")
        return list(dict.fromkeys(clis))
    # 没点名时任何模式都请配置里启用的、宿主以外的全部（spec D27）；点了名的不受启用名单限制
    config = load_config()
    clis = default_clis(meta["host"], config)
    if not clis:
        die(f"配置里除宿主 {meta['host']} 外没有启用别的旁审方（{config['source']}）：在 reviewers 里加一家，或用 --cli 点名")
    return clis


def validate(d):
    meta = load_meta(d)
    problems = check_inputs(d, meta)
    if problems:
        die("输入不合格，改完再跑：\n" + "\n".join(f"- {p}" for p in problems))
    return meta


def cmd_check(a):
    validate(a.dir)
    print("输入合格")


def cmd_run(a):
    d = os.path.abspath(a.dir)
    meta = validate(d)
    clis = pick_clis(meta, a.cli)
    timeout = a.timeout or int(os.environ.get("SECOND_OPINION_TIMEOUT") or DEFAULT_TIMEOUT)
    transcript_text = None
    if isolated(meta):
        source = "中立陈述（上下文隔离，没有对话记录）"
    elif meta.get("transcript") and os.path.exists(meta["transcript"]):
        rows = read_rows(meta["transcript"])
        rounds = claude_rounds(rows) if meta["host"] == "claude" else codex_rounds(rows)
        if rounds:
            transcript_text = build_transcript(rounds)
            source = "对话记录原文（脚本截取）"
        else:
            source = None
    else:
        source = None
    if not isolated(meta) and transcript_text is None:
        if not read(d, "brief.md"):
            die("对话记录读不到，且 brief.md 为空：写好 brief.md（对话经过的详细转述）再跑")
        source = "上下文为主模型转述"
    prompt = build_prompt(d, meta, transcript_text)
    # 每家一个子代理各跑一次 run 时会并发写同一份 prompt.md，先写临时文件再原子替换
    tmp = os.path.join(d, f".prompt.{os.getpid()}.md")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(prompt)
    os.replace(tmp, os.path.join(d, "prompt.md"))
    if a.dry_run:
        print(f"dry-run：提示词已写到 {os.path.join(d, 'prompt.md')}，将请 {'、'.join(clis)}，未调用")
        return 0
    before = git_status(meta["cwd"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(clis)) as ex:
        results = list(ex.map(lambda c: call_one(c, prompt, meta["cwd"], timeout, d), clis))
    git_warning = git_change_warning(before, git_status(meta["cwd"]))
    return finish(d, meta, results, source, git_warning, 1)


FOLLOWUP_ASK = ("## 任务：据补充证据复核\n"
                "这是同一次旁审的第 {rnd} 轮，你上一轮的意见在本会话里。下面是主模型按旁审方列的「缺证据」去查到的运行时证据。"
                "据它复核你上一轮的每一条意见，按上一轮的输出格式把全部意见完整重给一遍，不只给有变化的。"
                "因证据改判的条目，在该条末尾注「（据补充证据改判，原为 <原判断>）」；仍缺的证据照旧单列「[缺证据]」。")


def check_evidence(path, meta):
    if not os.path.exists(path):
        return [f"缺 {os.path.basename(path)}：先把补查到的证据写进去"]
    text = read_text(path)
    problems = []
    if PLACEHOLDER in text:
        problems.append(f"{os.path.basename(path)} 里还有没填的「{PLACEHOLDER} …-->」占位")
    if not re.sub(r"^#.*$", "", text, flags=re.M).strip():
        problems.append(f"{os.path.basename(path)} 只有标题没有内容")
    if isolated(meta):
        # 隔离类模式的补充证据同样不许带倾向，否则独立性在第二轮丢掉
        for no, w, line in scan_leaning(text):
            problems.append(f"{os.path.basename(path)}:{no} 命中倾向词「{w}」：{line}")
    return problems


def cmd_followup(a):
    d = os.path.abspath(a.dir)
    meta = load_meta(d)
    ev_path = os.path.abspath(a.evidence) if a.evidence else os.path.join(d, "evidence.md")
    problems = check_evidence(ev_path, meta)
    if problems:
        die("补充证据不合格，改完再跑：\n" + "\n".join(f"- {p}" for p in problems))
    evidence = read_text(ev_path).strip()
    if a.cli:
        clis = pick_clis(meta, a.cli)
    else:
        clis = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(d, "sessions", "*.json")))
    if not clis:
        die("运行目录里没有可续接的会话（sessions/ 为空）：首轮没答出来的旁审方续接不了，要么用 run 重新请")
    timeout = a.timeout or int(os.environ.get("SECOND_OPINION_TIMEOUT") or DEFAULT_TIMEOUT)
    jobs = []
    for cli in clis:
        sp = session_file(d, cli)
        if not os.path.exists(sp):
            die(f"{cli} 没有可续接的会话（缺 {sp}）：它首轮没答出来，或没被请过")
        s = json.loads(read_text(sp))
        rnd = int(s.get("round", 1)) + 1
        prompt = HEADER.format(cwd=meta["cwd"]) + "\n\n" + FOLLOWUP_ASK.format(rnd=rnd) + \
            "\n\n## 补充证据（主模型查得）\n" + evidence + "\n"
        with open(os.path.join(d, f"{cli}.round{rnd}.prompt.md"), "w", encoding="utf-8") as f:
            f.write(prompt)
        jobs.append((cli, s["id"], rnd, prompt))
    if a.dry_run:
        for cli, sid, rnd, _ in jobs:
            print(f"dry-run：{cli} 将续接会话 {sid} 跑第 {rnd} 轮，提示词在 {os.path.join(d, f'{cli}.round{rnd}.prompt.md')}，未调用")
        return 0
    source = "续接首轮会话 + 主模型补充的证据"

    def go(job):
        cli, sid, rnd, prompt = job
        r = call_one(cli, prompt, meta["cwd"], timeout, d, resume_id=sid)
        r["round"] = rnd
        return r

    before = git_status(meta["cwd"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        results = list(ex.map(go, jobs))
    git_warning = git_change_warning(before, git_status(meta["cwd"]))
    return finish(d, meta, results, source, git_warning, 2)


def main(argv=None):
    set_utf8()
    ap = argparse.ArgumentParser(description="旁审：请宿主以外的 CLI 只读作答")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="建运行目录并写好输入骨架")
    p.add_argument("--mode", required=True)
    p.add_argument("--blind", action="store_true", help="自由指令改上下文隔离（用户说「独立」「盲审」时）")
    p.add_argument("--host", choices=("claude", "codex"))
    p.add_argument("--cwd", help="旁审方可读的仓库目录，默认当前目录")
    p.add_argument("--root", help="运行目录的上级，默认 <系统临时目录>/second-opinion")
    p.set_defaults(fn=cmd_prepare)
    c = sub.add_parser("check", help="只校验输入")
    c.add_argument("--dir", required=True)
    c.set_defaults(fn=cmd_check)
    r = sub.add_parser("run", help="并发调旁审方并落盘")
    r.add_argument("--dir", required=True)
    r.add_argument("--cli", help="逗号分隔，如 agy,omp；不给则请配置里启用的全部")
    r.add_argument("--timeout", type=int, help=f"单家超时秒数，默认 {DEFAULT_TIMEOUT}")
    r.add_argument("--dry-run", action="store_true", help="只写 prompt.md，不调用")
    r.set_defaults(fn=cmd_run)
    fu = sub.add_parser("followup", help="续接首轮会话，把补查的证据发给旁审方复核")
    fu.add_argument("--dir", required=True)
    fu.add_argument("--cli", help="逗号分隔；不给则续接 sessions/ 里记下的全部")
    fu.add_argument("--evidence", help="补充证据文件，默认 <运行目录>/evidence.md")
    fu.add_argument("--timeout", type=int, help=f"单家超时秒数，默认 {DEFAULT_TIMEOUT}")
    fu.add_argument("--dry-run", action="store_true", help="只写各家提示词，不调用")
    fu.set_defaults(fn=cmd_followup)
    a = ap.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
