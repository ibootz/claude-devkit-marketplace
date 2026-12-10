# 子代理会话（<session>/subagents/*.jsonl）里的 Skill 工具调用与 agent-browser / codegraph 命令数，窗口内；只读
import glob, os, json, re, collections as C
CUT = '2026-10-29T09:00:00'
EP = 1793232000
OUT = os.path.dirname(os.path.abspath(__file__))
cgl = []; skill = C.Counter(); nfiles = 0; ncalls = 0; ab = 0; cg = 0
for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*/subagents/*.jsonl')):
    if '-private-tmp' in f or not os.path.exists(f) or os.path.getmtime(f) < EP: continue  # 断链软链跳过
    nfiles += 1
    for l in open(f, errors='replace'):
        if '"tool_use"' not in l: continue
        try: r = json.loads(l)
        except Exception: continue
        if (r.get('timestamp') or '') < CUT: continue
        m = r.get('message') or {}
        if r.get('type') != 'assistant' or not isinstance(m.get('content'), list): continue
        for b in m['content']:
            if not isinstance(b, dict) or b.get('type') != 'tool_use': continue
            ncalls += 1
            if b.get('name') == 'Skill': skill[str((b.get('input') or {}).get('skill'))] += 1
            if b.get('name') == 'Bash':
                c = (b.get('input') or {}).get('command') or ''
                if re.search(r'\bagent-browser\b', c): ab += 1
                if (mm := re.search(r'(?:^|[;&|(\s])codegraph\s+(query|callers|impact|explore|search|context|status|init|index|sync)', c)): cg += 1; cgl.append((r.get('timestamp','')[:10], os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(f)))), c[max(0, mm.start()-60):mm.end()+60]))
json.dump(dict(files=nfiles, tool_calls=ncalls, skill=dict(skill), agent_browser_cmds=ab, codegraph_cmds=cg, codegraph_list=cgl), open(os.path.join(OUT, 'sub_skills.json'), 'w'), ensure_ascii=False, indent=1)
print(nfiles, ncalls, dict(skill.most_common(40)), ab, cg)
