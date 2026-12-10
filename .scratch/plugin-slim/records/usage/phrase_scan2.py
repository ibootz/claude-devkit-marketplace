# 窗口版触发措辞扫描（改自 plugin-effect-audit/phrase_scan.py）：用户真实提问里出现 skill 触发措辞的回合数，及同回合是否加载了该 skill
# 正则是本脚本自拟的措辞，会漏同义说法；命中也可能只是在讨论该 skill（而非要求它做事），所以只当「用户是否提过需求」的粗标尺。
import glob, os, json, re, collections as C
CUT = '2026-10-29T09:00:00'; EP = 1793232000
OUT = os.path.dirname(os.path.abspath(__file__))
PAT = {
 'discover-unknowns': r'头脑风暴|brainstorm|挖.{0,4}未知|先别急着动手|我说不清要什么|不知道该问什么|discover-unknowns',
 'diagram-types': r'该用什么图|哪种图更|什么图型|图型选型|有没有更好的图|diagram-types',
 'new-thing-understand': r'帮我看懂|吃透|快速了解.{0,6}(新技术|新系统|新业务)|接手.{0,4}(新业务|新系统)|梳理全景|new-thing-understand',
 'new-thing-leverage': r'怎么把这个用到我们系统|为我所用|要不要引入这个|怎么迁过去|new-thing-leverage',
 'orphan-process-cleaner': r'孤儿进程|游离进程|后台还有什么在跑|端口被占|清理.{0,4}进程|orphan',
 'restore-subscription': r'切回订阅|不想用 ?api ?key|改回官方模型|回到订阅|Invalid API key|API Usage Billing|restore-subscription',
 'session-review-import': r'导入.{0,6}(对话|会话)记录|审阅.{0,6}会话|NAS 上的会话|session-review-import',
 'bucket-audit': r'占用大头|细化.{0,6}明细|bucket-audit|这个分类里到底',
 'codegraph-index': r'知识图谱|codegraph|代码图谱|索引这个仓|建图',
 'cascade-push': r'cascade-push|子模块.{0,8}(提交|推送)|submodule.{0,8}(push|提交|推送)',
 'cascade-pull': r'cascade-pull|拉一下代码|更新代码|同步仓库|更新子模块|submodule.{0,10}(旧|更新|最新)',
 'claude-session-launch': r'后台会话|起一个.{0,4}会话|claude --bg|新开.{0,3}tab|交接给|claude-session-launch',
 'commit-push': r'提交推送|推上去|push 一下|commit and push|提交并推送|commit-push',
 'marketplace-cache-sync': r'更新插件市场|刷新.{0,4}插件缓存|插件.{0,6}没生效|marketplace update|升级 ?dws|marketplace-cache-sync',
 'tech-doc': r'写文档|出一份报告|整理成文档|写方案|写 ?README|HTML 版|评审这份文档|tech-doc(?!-lite)',
 'tech-doc-lite': r'简报|简版|精简版|汇报版|一页看懂|做成 ?PPT|tech-doc-lite',
 'show-me': r'画出来|画个图|给我看看|可视化一下|图解一下|show.?me',
 'svg-diagram': r'画架构图|流程图|时序图|泳道|甘特|ER 图|组织架构|出张图|svg-diagram',
 'excalidraw-diagram': r'excalidraw|可拖拽',
 'second-opinion': r'旁审|second.?opinion|让 ?(codex|agy|omp)|找别的模型|挑挑刺',
 'ultraverify': r'ultraverify|证伪|独立复核',
 'doc-org': r'整理一下这个目录|文档太乱|按规范迁移|目录结项|检查文档组织|doc-org',
 'complexity-first': r'别重复造轮子|最小实现|先看看有没有现成的|过度设计|先复用|complexity-first',
 'zh-disambiguate': r'有歧义|消歧|歧义审计|读着有歧义|zh-disambiguate',
}
hits = C.defaultdict(lambda: [0, 0, []])
for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')):
    if '/-private-tmp' in f or not os.path.exists(f) or os.path.getmtime(f) < EP: continue
    head = open(f, errors='replace').readlines()[:50]
    if any('"entrypoint":"sdk-cli"' in l for l in head): continue
    turn_text = None; loaded = set(); turns = []
    for l in open(f, errors='replace'):
        try: r = json.loads(l)
        except Exception: continue
        if r.get('isSidechain') or (r.get('timestamp') or '') < CUT: continue
        m = r.get('message') or {}
        if r.get('type') == 'user' and not r.get('isMeta') and not r.get('isCompactSummary'):
            c = m.get('content')
            if isinstance(c, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c): continue
            txt = c if isinstance(c, str) else (' '.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text') if isinstance(c, list) else '')
            if txt and not txt.startswith('<task-notification>') and not txt.startswith('<local-command') and not txt.startswith('Stop hook feedback'):
                if turn_text is not None: turns.append((turn_text, loaded, ts))
                turn_text, loaded, ts = txt, set(), (r.get('timestamp') or '')[:10]
                for mm in re.finditer(r'<command-name>/?([\w:-]+)</command-name>', txt): loaded.add(mm.group(1).split(':')[-1])
        if r.get('type') == 'assistant' and isinstance(m.get('content'), list):
            for b in m['content']:
                if isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') == 'Skill':
                    loaded.add(str((b.get('input') or {}).get('skill', '')).split(':')[-1])
    if turn_text is not None: turns.append((turn_text, loaded, ts))
    for txt, ld, ts in turns:
        body = re.sub(r'<command-[^>]*>.*?</command-[^>]*>', '', txt, flags=re.S)
        body = re.sub(r'<system-reminder>.*?</system-reminder>', '', body, flags=re.S)[:3000]
        for k, pt in PAT.items():
            if re.search(pt, body, re.I):
                h = hits[k]; h[0] += 1; h[1] += k in ld
                if k not in ld and len(h[2]) < 3: h[2].append((ts, body[:80].replace('\n', ' ')))
res = {}
for k in PAT:
    h = hits[k]; res[k] = dict(matched=h[0], loaded=h[1], missed_examples=h[2])
    print(f'{k}: 措辞命中回合 {h[0]}，其中同回合加载了该 skill {h[1]}')
    for x in h[2]: print('    漏例', x)
json.dump(res, open(os.path.join(OUT, 'phrase_scan2.json'), 'w'), ensure_ascii=False, indent=1)
