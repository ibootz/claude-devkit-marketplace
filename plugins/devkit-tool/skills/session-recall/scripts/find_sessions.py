#!/usr/bin/env python3
"""按关键词在本机 Claude Code 历史会话里找回一个已关闭的会话（只读）。

数据源（全部只读）：
  ~/.claude/history.jsonl                每条用户输入，带 project（启动目录）与 sessionId
  ~/.claude/projects/<目录>/<id>.jsonl   会话全文；取 custom-title / ai-title / agent-name / cwd / gitBranch
  `claude agents --json`                 正在运行的会话，用来标「运行中」

两档：
  默认    只搜标题、用户输入、目录与分支，秒级
  --deep  另对会话全文（含 AI 回复与工具输出）做字节级子串匹配，噪声大，只在默认档找不到时用

用法：
  python3 find_sessions.py 关键词1 关键词2 ...            # 多个关键词，各自独立计分
  python3 find_sessions.py 'webhook|回调' 钉钉           # 一个关键词内用 | 写同义词，任一命中即算这个关键词命中
  python3 find_sessions.py 关键词 --deep --days 30 --limit 10 --json
  python3 find_sessions.py --id 4229bde7                 # 按 sessionId 前缀查一条
"""

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

CLAUDE_HOME = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
PROJECTS = os.path.join(CLAUDE_HOME, "projects")
HISTORY = os.path.join(CLAUDE_HOME, "history.jsonl")
DEEP_DEFAULT_DAYS = 90
TMP_PREFIXES = ("/private/tmp", "/tmp/", "/private/var/folders", "/var/folders")

W_TITLE, W_PLACE, W_PROMPT, W_DEEP = 6.0, 4.0, 2.0, 1.0

RE_CWD = re.compile(rb'"cwd":\s*"((?:[^"\\]|\\.)*)"')
RE_BRANCH = re.compile(rb'"gitBranch":\s*"((?:[^"\\]|\\.)*)"')
TITLE_KEYS = {b'"custom-title"': "customTitle", b'"ai-title"': "aiTitle", b'"agent-name"': "agentName"}


def _unjson(raw):
    try:
        return json.loads(b'"' + raw + b'"')
    except Exception:
        return raw.decode("utf-8", "replace")


def scan_session_file(path):
    """读一份会话 jsonl，取标题、cwd、分支。只解析需要的行。"""
    info = {"customTitle": "", "aiTitle": "", "agentName": "", "cwd": "", "branch": ""}
    with open(path, "rb") as f:
        for line in f:
            head = line[:48]
            for marker, key in TITLE_KEYS.items():
                if marker in head:
                    try:
                        info[key] = json.loads(line).get(key) or info[key]
                    except Exception:
                        pass
                    break
            if not info["cwd"] and b'"cwd":' in line:
                m = RE_CWD.search(line)
                if m:
                    info["cwd"] = _unjson(m.group(1))
                    b = RE_BRANCH.search(line)
                    info["branch"] = _unjson(b.group(1)) if b else ""
    return info


def load_history():
    """sessionId -> {'prompts': [(ts, text)], 'project': 启动目录}"""
    out = {}
    if not os.path.isfile(HISTORY):
        return out
    with open(HISTORY, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except Exception:
                continue
            sid = d.get("sessionId")
            text = (d.get("display") or "").strip()
            if not sid or not text or text.startswith("/"):
                continue
            rec = out.setdefault(sid, {"prompts": [], "project": d.get("project") or ""})
            rec["prompts"].append((d.get("timestamp") or 0, text))
    return out


def live_sessions():
    """正在运行的会话 sessionId -> 名字。claude 不在 PATH 或调用失败时返回空。"""
    exe = shutil.which("claude")
    if not exe:
        return {}
    try:
        r = subprocess.run([exe, "agents", "--json"], capture_output=True, text=True, timeout=20)
        return {s.get("sessionId"): s.get("name") or "" for s in json.loads(r.stdout or "[]")}
    except Exception:
        return {}


def list_session_files():
    if not os.path.isdir(PROJECTS):
        return []
    files = []
    for d in os.listdir(PROJECTS):
        p = os.path.join(PROJECTS, d)
        if not os.path.isdir(p):
            continue
        for name in os.listdir(p):
            if name.endswith(".jsonl"):
                files.append(os.path.join(p, name))
    return files


def parse_keywords(raw):
    """每个参数是一个关键词，参数内用 | 分隔同义词。返回 [(显示名, [小写变体])]"""
    out = []
    for item in raw:
        variants = [v.strip().lower() for v in item.split("|") if v.strip()]
        if variants:
            out.append((item, variants))
    return out


def snippet(text, variants, width=70):
    low = text.lower()
    for v in variants:
        i = low.find(v)
        if i >= 0:
            start = max(0, i - width // 3)
            s = text[start:start + width].replace("\n", " ")
            return ("…" if start else "") + s + ("…" if start + width < len(text) else "")
    return ""


NOISE_MARKERS = (b'"type":"attachment"', b'"type":"api-request', b'"type":"file-history-snapshot"')


def _dialog_text(d):
    """取一行里对话本身的文字：用户手打的文字、AI 的回复与工具调用参数；工具输出与系统附件不算。"""
    t = d.get("type")
    if t not in ("user", "assistant") or d.get("isMeta"):
        return ""
    content = (d.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    parts = []
    for c in content or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "text":
            parts.append(c.get("text") or "")
        elif c.get("type") == "tool_use":
            parts.append(json.dumps(c.get("input") or {}, ensure_ascii=False))
    return "\n".join(parts)


def rg_candidates(files, keywords):
    """有 rg 时先用它按文件粗筛，返回含任一关键词变体的文件集合；没有 rg 返回 None。"""
    exe = shutil.which("rg")
    if not exe:
        return None
    cmd = [exe, "-l", "-i", "-F", "--no-messages"]
    for _, variants in keywords:
        for v in variants:
            cmd += ["-e", v]
    hit = set()
    for i in range(0, len(files), 400):
        r = subprocess.run(cmd + files[i:i + 400], capture_output=True, text=True)
        hit.update(x for x in r.stdout.splitlines() if x)
    return hit


def deep_hits(path, keywords):
    """在对话文字里数关键词，返回 {关键词显示名: (命中次数, 片段)}。不区分大小写。"""
    pat = re.compile(b"|".join(re.escape(v.encode("utf-8")) for _, vs in keywords for v in vs), re.I)
    out = {}
    try:
        f = open(path, "rb")
    except OSError:
        return out
    with f:
        for line in f:
            if not pat.search(line) or any(m in line for m in NOISE_MARKERS):
                continue
            try:
                text = _dialog_text(json.loads(line))
            except Exception:
                continue
            low = text.lower()
            for name, variants in keywords:
                n = sum(low.count(v) for v in variants)
                if n:
                    cnt, seg = out.get(name, (0, ""))
                    out[name] = (cnt + n, seg or snippet(text, variants))
    return out


def build_records(args):
    hist = load_history()
    live = live_sessions()
    current = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    since = None
    if args.days:
        since = dt.datetime.now().timestamp() - args.days * 86400
    records = []
    for path in list_session_files():
        sid = os.path.basename(path)[:-6]
        if args.id and not sid.startswith(args.id):
            continue
        if sid == current and not args.id:
            continue
        mtime = os.path.getmtime(path)
        if since and mtime < since:
            continue
        info = scan_session_file(path)
        h = hist.get(sid, {})
        cwd = info["cwd"] or h.get("project", "")
        if not args.include_tmp and not args.id and cwd.startswith(TMP_PREFIXES):
            continue
        prompts = [t for _, t in sorted(h.get("prompts", []))]
        records.append({
            "sessionId": sid,
            "path": path,
            "title": info["customTitle"] or info["agentName"] or info["aiTitle"],
            "aiTitle": info["aiTitle"],
            "cwd": cwd,
            "cwdExists": bool(cwd) and os.path.isdir(cwd),
            "branch": info["branch"],
            "lastActive": mtime,
            "prompts": prompts,
            "live": sid in live,
            "liveName": live.get(sid, ""),
        })
    return records


def score(records, keywords, deep):
    scored = []
    cand = rg_candidates([r["path"] for r in records], keywords) if deep else None
    for r in records:
        total, covered, why = 0.0, 0, []
        titles = " ".join(x for x in (r["title"], r["aiTitle"]) if x).lower()
        place = f'{r["cwd"]} {r["branch"]}'.lower()
        dh = deep_hits(r["path"], keywords) if deep and (cand is None or r["path"] in cand) else {}
        for name, variants in keywords:
            s = 0.0
            if any(v in titles for v in variants):
                s += W_TITLE
                why.append(f"标题含「{name}」")
            if any(v in place for v in variants):
                s += W_PLACE
                why.append(f"目录/分支含「{name}」")
            hits = [p for p in r["prompts"] if any(v in p.lower() for v in variants)]
            if hits:
                s += W_PROMPT + 0.5 * min(len(hits), 5)
                why.append(f"你的输入含「{name}」：{snippet(hits[0], variants)}")
            if name in dh:
                n, seg = dh[name]
                s += W_DEEP + 0.1 * min(n, 20)
                if not hits:
                    why.append(f"对话正文含「{name}」{n} 处：{seg}")
            if s:
                covered += 1
                total += s
        if covered:
            scored.append(dict(r, score=round(total, 1), covered=covered, why=why))
    scored.sort(key=lambda x: (x["covered"], x["score"], x["lastActive"]), reverse=True)
    return scored


def verdict(scored, n_kw):
    """给调用方一个机械提示：single / dominant / ambiguous / none。最终是否直接打开由 SKILL.md 定。"""
    if not scored:
        return "none"
    full = [s for s in scored if s["covered"] == n_kw]
    if len(full) == 1:
        return "single"
    if full and len(full) >= 2 and full[0]["score"] >= 1.5 * full[1]["score"]:
        return "dominant"
    if not full and len(scored) == 1:
        return "single"
    return "ambiguous"


def fmt_time(ts):
    return dt.datetime.fromtimestamp(ts).astimezone().strftime("%Y-%m-%d %H:%M %Z")


def render(rows, v, total, scope):
    print(f"verdict: {v}  （候选 {total} 个，显示前 {len(rows)} 个；范围：{scope}）")
    for i, r in enumerate(rows, 1):
        flags = []
        if r.get("live"):
            flags.append(f"运行中:{r['liveName']}" if r["liveName"] else "运行中")
        if not r["cwdExists"]:
            flags.append("目录已不存在")
        print(f"\n[{i}] {r['title'] or '（无标题）'}" + (f"  〔{'，'.join(flags)}〕" if flags else ""))
        print(f"    最后活跃 {fmt_time(r['lastActive'])}  ·  得分 {r.get('score', '-')}  ·  命中关键词 {r.get('covered', '-')} 个")
        print(f"    目录 {r['cwd'] or '（未记录）'}" + (f"  ·  分支 {r['branch']}" if r["branch"] else ""))
        print(f"    sessionId {r['sessionId']}  ·  用户输入 {len(r['prompts'])} 条")
        if r["prompts"]:
            print(f"    首句：{r['prompts'][0][:80].replace(chr(10), ' ')}")
        for w in r.get("why", [])[:4]:
            print(f"    · {w}")


def main():
    ap = argparse.ArgumentParser(description="按关键词找回已关闭的 Claude Code 会话（只读）")
    ap.add_argument("keywords", nargs="*", help="关键词；参数内用 | 写同义词")
    ap.add_argument("--deep", action="store_true", help="另搜会话全文（含 AI 回复与工具输出）")
    ap.add_argument("--days", type=float, help="只看最近 N 天活跃过的会话；--deep 不给时默认 90，给 0 表示不限")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--include-tmp", action="store_true", help="包含临时目录里起的会话（默认排除）")
    ap.add_argument("--id", help="按 sessionId 前缀查")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.deep and args.days is None:
        args.days = DEEP_DEFAULT_DAYS
    keywords = parse_keywords(args.keywords)
    if not keywords and not args.id:
        ap.error("至少给一个关键词，或用 --id")
    records = build_records(args)
    if args.id:
        rows = sorted(records, key=lambda r: r["lastActive"], reverse=True)
        v = "single" if len(rows) == 1 else ("none" if not rows else "ambiguous")
    else:
        rows = score(records, keywords, args.deep)
        v = verdict(rows, len(keywords))
    total = len(rows)
    rows = rows[: args.limit]
    if args.json:
        for r in rows:
            r.pop("path", None)
            r["prompts"] = r["prompts"][:3]
        print(json.dumps({"verdict": v, "total": total, "results": rows}, ensure_ascii=False, indent=1))
    else:
        scope = ("标题+你的输入+目录" + ("+对话正文" if args.deep else "")
                 + (f"，最近 {args.days:g} 天" if args.days else "，不限时间"))
        render(rows, v, total, scope)


if __name__ == "__main__":
    main()
