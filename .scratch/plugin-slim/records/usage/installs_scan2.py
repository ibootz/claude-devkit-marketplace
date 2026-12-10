# 未启用插件在全部已知项目目录的 enabledPlugins 扫描（只读）。项目目录来源：~/.claude.json 的 projects 键、installed_plugins.json 的 projectPath、extract 出的会话起始 cwd，再向上补到各 git 根不做。
import json, os, glob
H = os.path.expanduser('~'); OUT = os.path.dirname(os.path.abspath(__file__))
NAMES = ['devkit-omp','devkit-task-keeper','devkit-style-plain-talk','devkit-style-adhd','devkit-style-wenyan','devkit-session-auto-title','devkit-worktree-flow','devkit-plugin-eval']
dirs = set()
try: dirs |= set(json.load(open(H + '/.claude.json')).get('projects', {}).keys())
except Exception as e: print('claude.json', e)
ip = json.load(open(H + '/.claude/plugins/installed_plugins.json'))
for k, v in ip.get('plugins', {}).items():
    for e in v:
        if e.get('projectPath'): dirs.add(e['projectPath'])
for l in open(os.path.join(OUT, 'events.jsonl')):
    c = json.loads(l).get('cwd')
    if c: dirs.add(c)
dirs.add(H)
hits = {n: [] for n in NAMES}; read = 0; missing = 0
for d in sorted(dirs):
    for fn in ('settings.json', 'settings.local.json'):
        p = os.path.join(d, '.claude', fn)
        if not os.path.exists(p): missing += 1; continue
        try: ep = json.load(open(p)).get('enabledPlugins') or {}
        except Exception: continue
        read += 1
        for k, v in ep.items():
            for n in NAMES:
                if k.startswith(n + '@') or k == n: hits[n].append((d, fn, v))
for fn in ('settings.json', 'settings.local.json'):
    p = H + '/.claude/' + fn
    if os.path.exists(p):
        read += 1
        for k, v in (json.load(open(p)).get('enabledPlugins') or {}).items():
            for n in NAMES:
                if k.startswith(n + '@'): hits[n].append(('~(user)', fn, v))
print('候选项目目录', len(dirs), '读到的 settings 文件', read)
for n in NAMES: print(n, 'installed:', [k for k in ip.get('plugins', {}) if k.startswith(n + '@')], 'enabled hits:', hits[n])
json.dump(dict(dirs=len(dirs), read=read, hits=hits), open(os.path.join(OUT, 'installs2.json'), 'w'), ensure_ascii=False, indent=1)
