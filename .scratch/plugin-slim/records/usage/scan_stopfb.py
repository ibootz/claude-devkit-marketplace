# 窗口内 Stop hook feedback 的首行/关键词聚类（只读会话记录）
import glob, os, json, re, collections as C
CUT = '2026-10-29T09:00:00'
c = C.Counter(); ex = {}
for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')):
    if '-private-tmp' in f: continue
    for l in open(f, errors='replace'):
        if 'Stop hook feedback' not in l: continue
        try: r = json.loads(l)
        except Exception: continue
        if r.get('isSidechain') or (r.get('timestamp') or '') < CUT: continue
        m = r.get('message') or {}
        cc = m.get('content'); s = cc if isinstance(cc, str) else json.dumps(cc, ensure_ascii=False)
        if 'Stop hook feedback' not in s[:60] and 'Stop hook feedback' not in s[:200]: continue
        k = re.sub(r'\d+', 'N', s[:120]).replace('\\n', ' ')
        c[k] += 1; ex.setdefault(k, s[:700])
for k, v in c.most_common(40): print(v, '|', k)
print('---')
for k, v in list(ex.items())[:12]: print(v, '\n=====')
