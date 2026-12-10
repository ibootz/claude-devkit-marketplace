# 查 devkit 各插件的装载情况：installed_plugins.json（scope/projectPath/版本）+ 用户级与各项目 .claude/settings*.json 的 enabledPlugins
# 项目清单 = installed_plugins.json 里出现过的 projectPath ∪ ~/.claude.json 的 projects 键 ∪ 窗口内会话的起始 cwd（events.jsonl）。只读。
import json, os, glob, collections as C
OUT = os.path.dirname(os.path.abspath(__file__))
H = os.path.expanduser('~')
inst = json.load(open(H + '/.claude/plugins/installed_plugins.json'))['plugins']
dk = {k: v for k, v in inst.items() if k.startswith('devkit-') and k.endswith('@claude-devkit-marketplace')}
projects = set()
for v in inst.values():
    for e in v:
        if e.get('projectPath'): projects.add(e['projectPath'])
try: projects |= set(json.load(open(H + '/.claude.json')).get('projects', {}).keys())
except Exception as ex: print('claude.json', ex)
for l in open(os.path.join(OUT, 'events.jsonl')):
    c = json.loads(l).get('cwd')
    if c: projects.add(c)
def rd(p):
    try: return json.load(open(p))
    except Exception: return None
user = (rd(H + '/.claude/settings.json') or {}).get('enabledPlugins', {})
userl = (rd(H + '/.claude/settings.local.json') or {}).get('enabledPlugins', {})
proj = {}   # plugin -> [(project, file, value)]
nfiles = 0
for pr in sorted(projects):
    for fn in ('settings.json', 'settings.local.json'):
        fp = os.path.join(pr, '.claude', fn)
        d = rd(fp)
        if d is None: continue
        nfiles += 1
        for k, v in (d.get('enabledPlugins') or {}).items():
            if k.startswith('devkit-'): proj.setdefault(k, []).append((pr, fn, v))
allp = sorted(os.path.basename(p) for p in glob.glob(os.path.join(OUT, '..', '..', '..', '..', 'plugins', '*')))
res = {}
print(f'项目目录候选 {len(projects)}，其中读到的 .claude/settings*.json 文件 {nfiles}')
for name in allp:
    key = name + '@claude-devkit-marketplace'
    r = dict(installed=[(e.get('scope'), e.get('projectPath'), e.get('version')) for e in inst.get(key, [])],
             user_enabled=user.get(key), user_local_enabled=userl.get(key), project_settings=proj.get(key, []))
    res[name] = r
    print(f'{name}: installed_plugins.json {len(r["installed"])} 条 {[x[0] for x in r["installed"]]} 版本 {sorted(set(x[2] for x in r["installed"]))}；user settings.enabledPlugins={r["user_enabled"]}；user local={r["user_local_enabled"]}；项目 settings 里出现 {len(r["project_settings"])} 处')
    for x in r['installed']:
        if x[0] != 'user': print('    装载', x)
    for x in r['project_settings']: print('    项目 settings', x)
json.dump(res, open(os.path.join(OUT, 'installs.json'), 'w'), ensure_ascii=False, indent=1)
