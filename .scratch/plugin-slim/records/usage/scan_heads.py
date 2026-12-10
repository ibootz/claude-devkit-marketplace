# 第一遍：收集会话记录里所有 hook 相关 attachment 的指纹（事件 + 正文首行），用于把注入归属到插件
# 输出：heads.tsv（次数、总字数、attachment.type、hookEvent、首行）
import glob, os, json, collections as C, sys

OUT = os.path.dirname(os.path.abspath(__file__))
CUT = '2026-10-29T09:00:00'  # 窗口起点（UTC），晚于 10-29 旧审计抽取时刻（本机时间 16:52）

def sessions():
    for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')):
        if '-private-tmp' in f: continue
        with open(f, errors='replace') as fh:
            head = [next(fh, '') for _ in range(50)]
        if any('"entrypoint":"sdk-cli"' in l for l in head): continue
        yield f

def items(content):
    if isinstance(content, list):
        for x in content:
            yield x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    elif content is not None:
        yield content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)

cnt = C.Counter(); chars = C.Counter(); nsess = 0
for f in sessions():
    nsess += 1
    for l in open(f, errors='replace'):
        if '"attachment"' not in l or 'hook' not in l: continue
        try: r = json.loads(l)
        except Exception: continue
        if r.get('isSidechain') or (r.get('timestamp') or '') < CUT: continue
        a = r.get('attachment') or {}
        t = a.get('type') or ''
        if 'hook' not in t: continue
        for s in items(a.get('content') if 'content' in a else a.get('stderr') or a.get('blockingError') or a.get('stdout')):
            first = s.strip().split('\n', 1)[0][:90]
            k = (t, a.get('hookEvent') or '', a.get('hookName') or '', first)
            cnt[k] += 1; chars[k] += len(s)
        if not ('content' in a or a.get('stderr') or a.get('blockingError') or a.get('stdout')):
            k = (t, a.get('hookEvent') or '', a.get('hookName') or '', '<无正文> keys=' + ','.join(sorted(a.keys())))
            cnt[k] += 1
with open(os.path.join(OUT, 'heads.tsv'), 'w') as o:
    for k, v in cnt.most_common():
        o.write(f'{v}\t{chars[k]}\t' + '\t'.join(k).replace('\n', ' ') + '\n')
print('sessions', nsess, 'distinct', len(cnt))
