#!/usr/bin/env python3
"""回到会话原来的目录，恢复一个已关闭的 Claude Code 会话。

用法：
  python3 open_session.py <sessionId 或前缀>                 # 默认：iTerm2 新 tab 里 cd 原目录并 --resume
  python3 open_session.py <id> --mode print                 # 只打印命令
  python3 open_session.py <id> --mode bg                    # 后台恢复（claude --bg --resume），之后 claude attach
  python3 open_session.py <id> --fork                       # 以分叉方式恢复（新 sessionId，原会话不动）
  python3 open_session.py <id> --dry-run                    # 只解析目录与命令，不执行

退出码：0 已打开或已打印；2 找不到或前缀不唯一；3 会话正在运行且没给 --fork / --force；4 打开失败。
iTerm2 新 tab 只在 macOS 上可用；其它平台或未装 iTerm2 时自动退回 print。
"""

import argparse
import os
import shlex
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import find_sessions as fs  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ITERM_APP = "/Applications/iTerm.app"
WORKTREE_SEG = "/.claude/worktrees/"


def locate(prefix):
    hits = [p for p in fs.list_session_files() if os.path.basename(p).startswith(prefix)]
    return hits


def resolve_cwd(cwd):
    """返回 (实际进入的目录, 说明)。原目录不在时：worktree 退回主仓，其它退回最近的存在的上级目录。"""
    if cwd and os.path.isdir(cwd):
        return cwd, ""
    if not cwd:
        return os.path.expanduser("~"), "会话没有记录工作目录，改在家目录打开"
    if WORKTREE_SEG in cwd:
        root = cwd.split(WORKTREE_SEG, 1)[0]
        if os.path.isdir(root):
            return root, f"原 worktree {cwd} 已删除，改在主仓 {root} 打开（分支与未合回的改动不在这里）"
    parent = cwd
    while parent and not os.path.isdir(parent):
        nxt = os.path.dirname(parent)
        if nxt == parent:
            break
        parent = nxt
    return parent or os.path.expanduser("~"), f"原目录 {cwd} 已不存在，改在最近的上级目录 {parent} 打开"


def build_command(cwd, sid, fork):
    parts = ["claude", "--allow-dangerously-skip-permissions", "--resume", sid]
    if fork:
        parts.append("--fork-session")
    return f"cd {shlex.quote(cwd)} && " + " ".join(parts)


def open_iterm_tab(command):
    esc = command.replace("\\", "\\\\").replace('"', '\\"')
    r = subprocess.run([
        "osascript",
        "-e", 'tell application "iTerm" to tell current window to create tab with default profile',
        "-e", f'tell application "iTerm" to tell current session of current window to write text "{esc}"',
    ], capture_output=True, text=True)
    return r.returncode, (r.stderr or r.stdout).strip()


def main():
    ap = argparse.ArgumentParser(description="回到原目录恢复一个 Claude Code 会话")
    ap.add_argument("session", help="sessionId 或其唯一前缀")
    ap.add_argument("--mode", choices=["tab", "bg", "print"], default="tab")
    ap.add_argument("--fork", action="store_true", help="分叉恢复：新 sessionId，原会话记录不动")
    ap.add_argument("--force", action="store_true", help="会话正在运行也照样恢复（两个进程会同时写一份记录）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    hits = locate(args.session)
    if len(hits) != 1:
        print(f"ERROR: 前缀 {args.session} 匹配到 {len(hits)} 个会话，需要唯一", file=sys.stderr)
        for p in hits[:10]:
            print(f"  {os.path.basename(p)[:-6]}", file=sys.stderr)
        return 2
    path = hits[0]
    sid = os.path.basename(path)[:-6]
    info = fs.scan_session_file(path)
    live = fs.live_sessions()
    if sid in live and not (args.fork or args.force):
        print(f"RUNNING: 会话 {sid}（{live[sid] or '无名字'}）正在运行，切到它所在的终端窗口即可；"
              f"确要另开一份用 --fork（新 sessionId，不碰原会话）", file=sys.stderr)
        return 3

    cwd, note = resolve_cwd(info["cwd"])
    command = build_command(cwd, sid, args.fork)
    title = info["customTitle"] or info["agentName"] or info["aiTitle"] or "（无标题）"
    print(f"会话：{title}  ·  {sid}")
    print(f"目录：{cwd}" + (f"  ·  分支（记录时）{info['branch']}" if info["branch"] else ""))
    if note:
        print(f"注意：{note}")
    print(f"命令：{command}")
    if args.dry_run:
        return 0

    mode = args.mode
    if mode == "tab" and not (sys.platform == "darwin" and os.path.isdir(ITERM_APP)):
        print("说明：iTerm2 新 tab 只支持 macOS 且装了 iTerm2，已退回 print，请在终端执行上面的命令")
        return 0
    if mode == "print":
        return 0
    if mode == "tab":
        code, err = open_iterm_tab(command)
        if code:
            print(f"ERROR: osascript 失败：{err}", file=sys.stderr)
            return 4
        print("已在 iTerm2 新 tab 中打开")
        return 0
    exe = shutil.which("claude")
    if not exe:
        print("ERROR: PATH 里找不到 claude", file=sys.stderr)
        return 4
    argv = [exe, "--allow-dangerously-skip-permissions", "--bg", "--resume", sid] + (["--fork-session"] if args.fork else [])
    r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    print((r.stdout or "").strip())
    if r.returncode:
        print(f"ERROR: {(r.stderr or '').strip()}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
