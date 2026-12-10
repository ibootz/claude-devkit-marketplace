# 扫顶层会话里的真实用户提问，看用户发起型 skill 的触发措辞出现过没有，以及同回合是否加载了该 skill
import glob, os, json, re, collections as C
PAT = {
 'handoff-to': r'交接给|handoff|把上下文传给|让.{0,6}会话接着|开个新会话接着',
 'discover-unknowns': r'discover-unknowns|头脑风暴|挖.{0,4}未知',
 'orphan-process-cleaner': r'孤儿进程|游离进程|orphan',
 'restore-subscription': r'切回订阅|回到订阅|restore-subscription|订阅鉴权',
 'codegraph-index': r'知识图谱|codegraph|代码图谱|索引这个仓',
 'deps-investigator': r'依赖源码|jar ?包源码|node_modules.{0,6}(源码|代码)|第三方库(的)?实现',
 'init-architect': r'init-architect|初始化.{0,8}CLAUDE\.md|生成.{0,6}CLAUDE\.md',
 'key-module-analysis': r'key-module|分析核心模块|梳理模块架构|生成模块文档',
 'effort-report': r'effort-report|耗时.{0,6}ROI|ROI.{0,6}报告|全流程耗时',
 'bucket-audit': r'bucket-audit|占用大头|细化一下.{0,6}明细',
 'cascade-push': r'cascade-push|子模块.{0,8}(提交|推送)|submodule.{0,8}(push|提交|推送)',
 'claude-session-launch': r'后台会话|起一个.{0,4}会话|claude --bg|新开.{0,3}tab',
}
hits = C.defaultdict(lambda: [0, 0, []])
for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')):
    if '/-private-tmp' in f: continue
    turn_text = None; loaded = set(); turns = []
    for l in open(f, errors='replace'):
        try: r = json.loads(l)
        except Exception: continue
        if r.get('isSidechain'): continue
        m = r.get('message') or {}
        if r.get('type') == 'user' and not r.get('isMeta') and not r.get('isCompactSummary'):
            c = m.get('content')
            txt = c if isinstance(c, str) else (' '.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text') if isinstance(c, list) else '')
            if txt and '<task-notification>' not in txt and not txt.startswith('<local-command'):
                if turn_text is not None: turns.append((turn_text, loaded, ts))
                turn_text, loaded, ts = txt, set(), (r.get('timestamp') or '')[:10]
                for mm in re.finditer(r'<command-name>/?([\w:-]+)</command-name>', txt): loaded.add(mm.group(1).split(':')[-1])
        if r.get('type') == 'assistant' and isinstance(m.get('content'), list):
            for b in m['content']:
                if b.get('type') == 'tool_use' and b.get('name') == 'Skill':
                    loaded.add(str((b.get('input') or {}).get('skill', '')).split(':')[-1])
    if turn_text is not None: turns.append((turn_text, loaded, ts))
    for txt, ld, ts in turns:
        body = re.sub(r'<command-[^>]*>.*?</command-[^>]*>', '', txt, flags=re.S)[:3000]
        for k, p in PAT.items():
            if re.search(p, body, re.I) or k in ld:
                h = hits[k]; h[0] += 1; h[1] += k in ld
                if (len(h[2]) < 3 or k == "handoff-to") and k not in ld: h[2].append((ts, body[:90].replace('\n', ' ')))
for k in PAT:
    h = hits[k]; print(f'{k}: 措辞命中回合 {h[0]}，其中加载了该 skill {h[1]}'); [print('   ', x) for x in h[2]]
