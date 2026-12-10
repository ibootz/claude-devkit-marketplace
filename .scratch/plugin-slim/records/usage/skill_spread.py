# 被调用过的 devkit skill：分布在几天、几个会话（Skill 工具调用 + 用户斜杠命令）。输出 skill_spread.txt
import json, os, collections as C
D = os.path.dirname(os.path.abspath(__file__))
DEV = json.load(open(os.path.join(D, 'skills.json')))
OLD = {'devkit-tool': ['devkit-core'], 'devkit-agent-browser': ['agent-browser'], 'devkit-complexity-first': ['complexity-first'], 'devkit-discipline': ['working-discipline']}
def match(k):
    for full in DEV:
        ns, short = full.split(':')
        if k == full or k == short or k in [o + ':' + short for o in OLD.get(ns, [])]: return full
days = C.defaultdict(set); sess = C.defaultdict(set)
for l in open(os.path.join(D, 'events.jsonl')):
    s = json.loads(l)
    for e in s['ev']:
        ks = []
        if e[0] == 'T' and e[2] == 'Skill': ks = [e[3].get('skill') or '']
        if e[0] == 'P' and len(e) == 4: ks = [c.strip().lstrip('/') for c in e[2]]
        for k in ks:
            f = match(k)
            if f: days[f].add(e[1][:10]); sess[f].add(s['f'])
out = [f'{f:45s} 天数 {len(days[f]):3d} 会话 {len(sess[f]):3d}' for f in DEV]
open(os.path.join(D, 'skill_spread.txt'), 'w').write('\n'.join(out) + '\n'); print('\n'.join(out))
