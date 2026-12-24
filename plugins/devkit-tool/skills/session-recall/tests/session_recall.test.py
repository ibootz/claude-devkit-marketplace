#!/usr/bin/env python3
"""session-recall 两个脚本的纯函数回归用例（离线：只在临时目录造文件，不读本机会话、不调 claude、不开终端）。

跑法：python3 plugins/devkit-tool/skills/session-recall/tests/session_recall.test.py
"""

import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, SCRIPTS)


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fs = load("find_sessions")
op = load("open_session")
FAILED = []


def check(label, got, want):
    if got == want:
        print(f"  PASS  {label}")
    else:
        print(f"  FAIL  {label}\n          期望 {want!r}\n          实得 {got!r}")
        FAILED.append(label)


print("parse_keywords")
check("同义词按 | 拆、转小写、去空白", fs.parse_keywords(["Webhook| 回调 ", "tf"]),
      [("Webhook| 回调 ", ["webhook", "回调"]), ("tf", ["tf"])])
check("空参数丢弃", fs.parse_keywords(["|", ""]), [])

print("scan_session_file")
with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "s.jsonl")
    lines = [
        {"type": "permission-mode", "permissionMode": "default"},
        {"parentUuid": None, "cwd": "/repo/中文 目录", "gitBranch": "feat/x", "type": "user",
         "message": {"role": "user", "content": "hi"}},
        {"type": "ai-title", "aiTitle": "旧标题", "sessionId": "s"},
        {"type": "custom-title", "customTitle": "改名后", "sessionId": "s"},
        {"type": "ai-title", "aiTitle": "新 AI 标题", "sessionId": "s"},
    ]
    with open(p, "w", encoding="utf-8") as f:
        for x in lines:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    info = fs.scan_session_file(p)
    check("cwd 取第一处、中文与空格原样", info["cwd"], "/repo/中文 目录")
    check("分支", info["branch"], "feat/x")
    check("同类标题取最后一条", info["aiTitle"], "新 AI 标题")
    check("custom-title", info["customTitle"], "改名后")

print("_dialog_text")
check("用户文字", fs._dialog_text({"type": "user", "message": {"content": "找 webhook"}}), "找 webhook")
check("工具输出不算", fs._dialog_text({"type": "user", "message": {"content": [
    {"type": "tool_result", "content": "webhook"}]}}), "")
check("AI 文字与工具参数都算", fs._dialog_text({"type": "assistant", "message": {"content": [
    {"type": "text", "text": "好"}, {"type": "tool_use", "input": {"cmd": "ls"}}]}}), '好\n{"cmd": "ls"}')
check("meta 行不算", fs._dialog_text({"type": "user", "isMeta": True, "message": {"content": "x"}}), "")
check("附件不算", fs._dialog_text({"type": "attachment", "attachment": {"x": "webhook"}}), "")

print("score + verdict")
recs = [
    {"sessionId": "a", "path": "", "title": "钉钉回调排查", "aiTitle": "", "cwd": "/w/dt", "branch": "main",
     "lastActive": 1, "prompts": ["webhook 收不到"]},
    {"sessionId": "b", "path": "", "title": "别的", "aiTitle": "", "cwd": "/w/x", "branch": "main",
     "lastActive": 2, "prompts": ["钉钉群消息"]},
]
kws = fs.parse_keywords(["回调|webhook", "钉钉"])
rows = fs.score(recs, kws, deep=False)
check("覆盖全部关键词的排第一", [r["sessionId"] for r in rows], ["a", "b"])
check("verdict single", fs.verdict(rows, len(kws)), "single")
check("verdict none", fs.verdict([], 2), "none")
two_full = [{"covered": 2, "score": 10}, {"covered": 2, "score": 6}]
check("verdict dominant（1.5 倍以上）", fs.verdict(two_full, 2), "dominant")
check("verdict ambiguous", fs.verdict([{"covered": 2, "score": 10}, {"covered": 2, "score": 9}], 2), "ambiguous")

print("resolve_cwd / build_command")
with tempfile.TemporaryDirectory() as d:
    d = os.path.realpath(d)
    check("目录在就原样用", op.resolve_cwd(d), (d, ""))
    gone_wt = os.path.join(d, ".claude", "worktrees", "wt1")
    cwd, note = op.resolve_cwd(gone_wt)
    check("删掉的 worktree 退回主仓", cwd, d)
    check("worktree 退回有说明", "worktree" in note, True)
    cwd, note = op.resolve_cwd(os.path.join(d, "a", "b"))
    check("普通目录退回最近的上级", cwd, d)
check("没记录目录退回家目录", op.resolve_cwd("")[0], os.path.expanduser("~"))
check("命令带 cd 与引号", op.build_command("/x/中文 目录", "sid", False),
      "cd '/x/中文 目录' && claude --allow-dangerously-skip-permissions --resume sid")
check("fork 追加参数", op.build_command("/x", "sid", True).endswith("--resume sid --fork-session"), True)

print()
if FAILED:
    print(f"失败 {len(FAILED)} 条")
    sys.exit(1)
print("全部通过")
