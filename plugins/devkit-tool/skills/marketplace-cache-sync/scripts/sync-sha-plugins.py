#!/usr/bin/env python3
"""把插件缓存目录同步到远端 ref 的最新内容。

为什么需要它：`claude plugin update` 按**版本号**判 no-op。有些上游仓改了内容却不升版本号，
CLI 会回执 `already at the latest version` 而对缓存目录零改动——缓存永远停在旧内容上。
probe-refresh.py 的 `--sha-check` 把这类记录按「远端 HEAD sha vs 记录 gitCommitSha」挑出来，
写进 plugins_manual_sync.txt；本脚本负责真正把缓存目录更新到那个 HEAD。

清单每行：`<id>|<url>|<ref>|<远端sha>|<installPath>`

行为：

- 默认 dry-run，只报告每个插件的差异（新增 / 修改 / 删除的文件数与样例）；`--apply` 才写。
- `--apply` 先把 installPath 整目录打包到 `--backup-dir`（默认 `<tmp>/cache-sync-backup/`）。
- 保留目标目录里的 `.in_use/`（CLI 的进程标记，删了正在跑的会话每轮 hook 报错）与
  `.quality-lint-state.json`（运行时状态）；其余以远端为准：新增、覆盖、删除。
- 远端仓有 `.gitmodules` 时先初始化 submodule。不初始化会把它显示成「目标多出整目录」，
  看起来像远端删了内容——本机 apaas / dpaas 两个仓踩过这个误判。

只写缓存目录，不改 installed_plugins.json。同步后 CLI 下次 update 仍会按版本号判 no-op，
不会把这里同步的内容覆盖回去。
"""

import argparse
import concurrent.futures as futures
import filecmp
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time

TMP_DIR = tempfile.gettempdir() if os.name == "nt" else "/tmp"
IGNORE_NAMES = {".git", ".in_use", ".quality-lint-state.json"}


def run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def ensure_repo(url, rev, repos_dir):
    """把远端 ref 拉到 repos_dir 下的本地目录，返回 (目录, 错误)。

    fetch + checkout FETCH_HEAD 而不是 clone --branch：ref 可能是一个提交 sha 而不是分支名，
    `clone --branch <sha>` 会失败。
    """
    slug_src = url.rstrip("/").split("/")[-1].replace(".git", "") or "repo"
    slug = f"{slug_src}-{hashlib.sha1(url.encode()).hexdigest()[:8]}"
    dest = os.path.join(repos_dir, slug)
    if not os.path.isdir(os.path.join(dest, ".git")):
        os.makedirs(dest, exist_ok=True)
        r = run(["git", "-C", dest, "init", "-q"])
        if r.returncode != 0:
            return "", f"git init 失败: {r.stderr.strip()[:120]}"
        run(["git", "-C", dest, "remote", "add", "origin", url])
    steps = [
        ["git", "-C", dest, "fetch", "--depth", "1", "origin", rev],
        ["git", "-C", dest, "reset", "--hard", "-q", "FETCH_HEAD"],
        ["git", "-C", dest, "clean", "-ffdq"],
    ]
    for cmd in steps:
        r = run(cmd)
        if r.returncode != 0:
            return "", f"{' '.join(cmd)} 失败: {(r.stderr or r.stdout).strip()[:160]}"
    if os.path.isfile(os.path.join(dest, ".gitmodules")):
        r = run(["git", "-C", dest, "submodule", "update", "--init", "--depth", "1"])
        if r.returncode != 0:
            return "", f"submodule 初始化失败: {(r.stderr or r.stdout).strip()[:160]}"
    return dest, ""


def scan(root):
    """列出目录树里的文件与目录（相对路径），跳过 IGNORE_NAMES。"""
    files, dirs = set(), set()
    for base, dnames, fnames in os.walk(root):
        dnames[:] = [d for d in dnames if d not in IGNORE_NAMES]
        rel_base = os.path.relpath(base, root)
        if rel_base != ".":
            dirs.add(rel_base)
        for f in fnames:
            if f in IGNORE_NAMES:
                continue
            files.add(f if rel_base == "." else os.path.join(rel_base, f))
    return files, dirs


def plan_changes(src, dst):
    sf, _ = scan(src)
    df, _ = scan(dst)
    added = sorted(sf - df)
    removed = sorted(df - sf)
    modified = sorted(
        p
        for p in (sf & df)
        if not filecmp.cmp(os.path.join(src, p), os.path.join(dst, p), shallow=False)
    )
    return added, modified, removed


def apply_plan(src, dst, plan):
    added, modified, removed = plan
    for rel in added + modified:
        s, d = os.path.join(src, rel), os.path.join(dst, rel)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copy2(s, d)
    for rel in removed:
        p = os.path.join(dst, rel)
        if os.path.isfile(p) or os.path.islink(p):
            os.remove(p)
    # 删完文件后清掉空目录；.in_use 里有文件，不会被误删。
    for base, _dnames, _fnames in os.walk(dst, topdown=False):
        if base == dst or os.path.basename(base) in IGNORE_NAMES:
            continue
        try:
            if not os.listdir(base):
                os.rmdir(base)
        except OSError:
            pass


def backup_dir(install_path, backup_root):
    os.makedirs(backup_root, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = install_path.rstrip("/").split(os.sep)[-2] + "-" + install_path.rstrip("/").split(os.sep)[-1]
    base = os.path.join(backup_root, f"{name}-{stamp}")
    archive = shutil.make_archive(
        base, "gztar", root_dir=os.path.dirname(install_path), base_dir=os.path.basename(install_path)
    )
    return archive


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", dest="list_path", default=os.path.join(TMP_DIR, "plugins_manual_sync.txt"),
                    help="probe-refresh.py --stage plugin --sha-check 产出的清单")
    ap.add_argument("--apply", action="store_true", help="真同步（默认只 dry-run 报告差异）")
    ap.add_argument("--backup-dir", default=os.path.join(TMP_DIR, "cache-sync-backup"),
                    help="--apply 前的备份目录")
    ap.add_argument("--repos-dir", default=os.path.join(TMP_DIR, "cache-sync-repos"),
                    help="远端仓的本地工作目录")
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    if not os.path.isfile(args.list_path):
        print(f"找不到清单 {args.list_path}，先跑 probe-refresh.py --stage plugin --sha-check <regex>", file=sys.stderr)
        return 2
    with open(args.list_path, encoding="utf-8") as f:
        rows = [line.strip().split("|") for line in f if line.strip()]
    if not rows:
        print("清单为空，无需同步")
        return 0

    os.makedirs(args.repos_dir, exist_ok=True)
    targets = {}
    for row in rows:
        pid, url, rev, head, install_path = (row + [""] * 5)[:5]
        if not (pid and url and rev and install_path):
            print(f"跳过格式不完整的行：{row}", file=sys.stderr)
        else:
            targets[(url, rev)] = (url, rev)

    fetch_errors = {}
    with futures.ThreadPoolExecutor(max_workers=6) as ex:
        results = dict(zip(targets, ex.map(lambda k: ensure_repo(k[0], k[1], args.repos_dir), targets)))
    for k, (dest, err) in results.items():
        if err:
            fetch_errors[k] = err

    total_added = total_modified = total_removed = 0
    synced = []
    for pid, url, rev, head, install_path in rows:
        key = (url, rev)
        if key in fetch_errors:
            print(f"[拉取失败] {pid}: {fetch_errors[key]}")
            continue
        if not os.path.isdir(install_path):
            print(f"[跳过] {pid}: 缓存目录不存在 {install_path}")
            continue
        src = results[key][0]
        plan = plan_changes(src, install_path)
        added, modified, removed = plan
        total_added += len(added)
        total_modified += len(modified)
        total_removed += len(removed)
        if not (added or modified or removed):
            print(f"[已最新] {pid}  {install_path}")
            continue
        print(f"[{'同步' if args.apply else '待同步'}] {pid}  新增 {len(added)} / 修改 {len(modified)} / 删除 {len(removed)}")
        for rel in (added + modified + removed)[:5]:
            print(f"    {rel}")
        if args.apply:
            archive = backup_dir(install_path, args.backup_dir)
            apply_plan(src, install_path, plan)
            remain = plan_changes(src, install_path)
            state = "回读一致" if not any(remain) else f"回读仍有差异 {tuple(len(x) for x in remain)}"
            print(f"    备份 {archive}；{state}")
            synced.append(pid)

    print(
        f"\n合计：新增 {total_added} / 修改 {total_modified} / 删除 {total_removed}，"
        f"{'已同步 ' + str(len(synced)) + ' 个插件' if args.apply else 'dry-run 未写任何文件，加 --apply 执行'}"
    )
    return 1 if fetch_errors else 0


if __name__ == "__main__":
    sys.exit(main())
