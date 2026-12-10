# 第一遍（续）：统计拦截类证据的来源
#  - tool_result 里的 PreToolUse 拦截文本：按 check=xxx 与 hook 脚本名归类
#  - attachment hook_blocking_error / hook_non_blocking_error：按命令里的脚本名归类
# 输出：blocks.tsv
import glob, os, json, re, collections as C
OUT = os.path.dirname(os.path.abspath(__file__))

def sessions():
    for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')):
        if '-private-tmp' in f: continue
        with open(f, errors='replace') as fh:
            head = [next(fh, '') for _ in range(50)]
        if any('"entrypoint":"sdk-cli"' in l for l in head): continue
        yield f

def text_of(c):
    if isinstance(c, str): return c
    if isinstance(c, list): return ' '.join(text_of(x.get('text', x.get('content', ''))) if isinstance(x, dict) else str(x) for x in c)
    return str(c or '')

SCRIPT = re.compile(r'hooks/(?:guards/)?([\w.-]+\.(?:js|py|sh))')
CHECK = re.compile(r'check=([\w.-]+)')
cnt = C.Counter(); first = {}; last = {}
for f in sessions():
    for l in open(f, errors='replace'):
        hit_tr = '"tool_result"' in l and ('check=' in l or 'hook error' in l or 'hook blocking' in l.lower())
        hit_at = '"hook_blocking_error"' in l or '"hook_non_blocking_error"' in l or '"hook_cancelled"' in l
        if not (hit_tr or hit_at): continue
        try: r = json.loads(l)
        except Exception: continue
        if r.get('isSidechain'): continue
        ts = (r.get('timestamp') or '')[:10]
        keys = []
        if hit_at:
            a = r.get('attachment') or {}
            s = json.dumps(a, ensure_ascii=False)
            sc = SCRIPT.findall(s)
            ck = CHECK.findall(s)
            keys.append((a.get('type'), a.get('hookEvent') or '', sc[0] if sc else '?', ck[0] if ck else ''))
        if hit_tr and r.get('type') == 'user':
            for b in (r.get('message') or {}).get('content') or []:
                if isinstance(b, dict) and b.get('type') == 'tool_result':
                    s = text_of(b.get('content'))
                    if 'hook error' not in s and 'check=' not in s: continue
                    if not re.search(r'(PreToolUse|PostToolUse):\w+ hook', s): continue
                    sc = SCRIPT.findall(s); ck = CHECK.findall(s)
                    keys.append(('tool_result', re.search(r'(PreToolUse|PostToolUse)', s).group(1), sc[0] if sc else '?', ck[0] if ck else ''))
        for k in keys:
            cnt[k] += 1
            first[k] = min(first.get(k, ts), ts); last[k] = max(last.get(k, ts), ts)
with open(os.path.join(OUT, 'blocks.tsv'), 'w') as o:
    for k, v in cnt.most_common():
        o.write(f'{v}\t{first[k]}\t{last[k]}\t' + '\t'.join(k) + '\n')
print(open(os.path.join(OUT, 'blocks.tsv')).read())
