# 【2026-12-10 窗口版】复制自 plugin-effect-audit/analyze.py，只改路径与 skill 清单来源；第 1~16 节口径不变。
# 统计：读 extract.py 产出的 events.jsonl，逐组件出指标。输出 results.txt（人读）与 results.json（数字）
import json, os, re, collections as C, statistics as S, sys, datetime

OUT = os.path.dirname(os.path.abspath(__file__))
SESS = [json.loads(l) for l in open(os.path.join(OUT, 'events.jsonl'))]
# 10-13 改名前的插件名（marketplace.json renames）换算成现名
RENAMES = json.load(open(os.path.join(OUT, '..', '..', '..', '..', '.claude-plugin', 'marketplace.json'))).get('renames', {})
def canon(pl): return RENAMES.get(pl) or pl
for _s in SESS:
    for _e in _s['ev']:
        if _e[0] == 'B': _e[3] = canon(_e[3])
        if _e[0] == 'D': _e[3] = canon(_e[3])
R = {}
lines = []
def p(*a):
    s = ' '.join(str(x) for x in a); lines.append(s); print(s)
def pct(a, b): return f'{a}/{b}（{100*a/b:.1f}%）' if b else f'{a}/0'
def med(xs): return S.median(xs) if xs else 0
def q(xs, f):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(len(xs) * f))] if xs else 0

nturn = sum(1 for s in SESS for e in s['ev'] if e[0] == 'P' and len(e) == 4)
ntool = sum(1 for s in SESS for e in s['ev'] if e[0] == 'T')
nagent = sum(1 for s in SESS for e in s['ev'] if e[0] == 'T' and e[2] in ('Agent', 'Task'))
p(f'# 口径：会话 {len(SESS)}，真实用户提问 {nturn}，主会话工具调用 {ntool}，其中 Agent 派发 {nagent}')
R['base'] = dict(sessions=len(SESS), prompts=nturn, tools=ntool, agents=nagent)

# ---------- 1. 注入开销 ----------
p('\n## 1. 注入开销（主会话记录里的 hook_additional_context，按正文指纹归属）')
inj = C.defaultdict(lambda: [0, 0, set()])
for s in SESS:
    for e in s['ev']:
        if e[0] == 'I':
            k = e[3]; inj[k][0] += 1; inj[k][1] += e[4]; inj[k][2].add(s['f'])
R['inject'] = {}
for k, (n, ch, ss) in sorted(inj.items(), key=lambda x: -x[1][1]):
    p(f'{k:50s} 次数 {n:6d}  总字数 {ch:9d}  平均 {ch//n:5d} 字/次  覆盖会话 {len(ss)}')
    R['inject'][k] = dict(n=n, chars=ch, avg=ch // n, sessions=len(ss))

# ---------- 2. 拦截类：拦下后下一步 ----------
def next_calls(ev, i, k=5):
    out = []
    for x in ev[i + 1:]:
        if x[0] == 'P' and len(x) == 4: break
        if x[0] == 'T': out.append(x)
        if len(out) >= k: break
    return out

def call_index(ev):
    return {e[5]: j for j, e in enumerate(ev) if e[0] == 'T'}

def deny_followups(pred, label, same_fix):
    nxt = C.Counter(); n = 0; per_sess = C.Counter(); examples = []
    for s in SESS:
        ev = s['ev']; ci = call_index(ev)
        for i, e in enumerate(ev):
            if e[0] != 'D' or not pred(e): continue
            n += 1; per_sess[s['f']] += 1
            orig = ev[ci[e[2]]] if e[2] in ci else None
            after = next_calls(ev, i, 3)
            if not after: nxt['回合结束、没再调用'] += 1; continue
            x = after[0]
            if orig and x[2] == orig[2] and x[3] == orig[3]: nxt['原样重发'] += 1
            elif orig and x[2] == orig[2]: nxt[same_fix(orig, x)] += 1
            else: nxt[f'改用其它工具（{x[2]}）'] += 1
            if len(examples) < 3 and orig: examples.append((orig[3], x[3]))
    rep = sum(1 for v in per_sess.values() if v >= 2)
    p(f'{label}: 拦截 {n} 次，涉及会话 {len(per_sess)}，同一会话被拦 ≥2 次的会话 {rep}，单会话最多 {max(per_sess.values()) if per_sess else 0}')
    p('  下一步：', dict(nxt.most_common()))
    return dict(n=n, sessions=len(per_sess), repeat_sessions=rep, max_per_session=max(per_sess.values()) if per_sess else 0, next=dict(nxt))

p('\n## 2. 拦截类 hook：拦下后的下一步（同一回合内、拦截后的第一次工具调用）')
def cd_fix(o, x):
    c = x[3].get('cmd', '')
    if re.match(r'\s*cd\s', c): return '仍以 cd 开头（换了参数）'
    return '改写后再发（不以 cd 开头）'
R['cd-guard'] = deny_followups(lambda e: e[5] == 'cd-guard', 'cd-guard', cd_fix)
R['bash-guard'] = deny_followups(lambda e: e[5] == 'bash-guard' or (e[3] == 'devkit-discipline' and e[4] == 'bash-guard.js'), 'bash-guard（agent-browser 护栏）', lambda o, x: '改写后再发')
R['agent-dispatch'] = deny_followups(lambda e: e[5] == 'agent-dispatch' or e[4] == 'agent-dispatch.js', 'agent-dispatch（结构字段拦截）', lambda o, x: '改字段后再派')

# cd-guard：被拦的 cd 片段是什么形态、会话内是否「学会」
seg = C.Counter()
for s in SESS:
    for e in s['ev']:
        if e[0] == 'D' and e[5] == 'cd-guard':
            m = re.search(r'违规片段：(cd [^"]{0,80})', e[6])
            if m:
                t = m.group(1)
                if s['cwd'] and t.strip() in ('cd ' + s['cwd'],): seg['cd 到会话 cwd 本身'] += 1
                elif '/.claude/worktrees/' in t: seg['cd 进 worktree'] += 1
                else: seg['其它'] += 1
p('  cd-guard 被拦片段分类：', dict(seg))
R['cd-guard']['segments'] = dict(seg)
# 被拦前后同会话 Bash 里以 cd 开头的尝试率
att = []
for s in SESS:
    ev = s['ev']; bash = [e for e in ev if e[0] == 'T' and e[2] == 'Bash']
    if not bash: continue
    d = sum(1 for e in ev if e[0] == 'D' and e[5] == 'cd-guard')
    att.append((len(bash), d))
tb = sum(a for a, _ in att); td = sum(d for _, d in att)
p(f'  全部会话 Bash 调用 {tb}，其中被 cd-guard 拦 {td}（每百次 Bash {100*td/max(tb,1):.2f} 次）')
R['cd-guard']['bash_total'] = tb

# ---------- 3. PostToolUse 事后提醒（write-guard / portable-shell-lint） ----------
p('\n## 3. PostToolUse 事后提醒：提醒后同一回合 5 次调用内是否动了同一文件')
def post_followups(plugin, script, label):
    n = 0; same = 0; newf = 0; nothing = 0; kinds = C.Counter(); per = C.Counter(); exts = C.Counter()
    for s in SESS:
        ev = s['ev']
        for i, e in enumerate(ev):
            if e[0] != 'B' or e[3] != plugin or e[4] != script or 'blocking_error' not in e[5] or 'non_blocking' in e[5]: continue
            n += 1; per[s['f']] += 1
            # 找触发它的那次 Write/Edit：向前最近的 T
            src = None
            for x in reversed(ev[:i]):
                if x[0] == 'T' and x[2] in ('Write', 'Edit', 'MultiEdit'): src = x; break
            fp = (src[3].get('fp') if src else '') or ''
            exts[os.path.splitext(fp)[1] or os.path.basename(fp)] += 1
            if 'CLAUDE.md' in e[5]: kinds['CLAUDE.md 行数'] += 1
            elif '行' in e[5]: kinds['源码行数'] += 1
            after = next_calls(ev, i, 5)
            if any(a[2] in ('Write', 'Edit', 'MultiEdit') and a[3].get('fp') == fp for a in after): same += 1
            elif any(a[2] == 'Write' and a[3].get('fp') != fp for a in after): newf += 1
            else: nothing += 1
    p(f'{label}: 提醒 {n} 次，涉及会话 {len(per)}；5 次调用内再改同一文件 {pct(same, n)}，写了别的新文件 {pct(newf, n)}，都没有 {pct(nothing, n)}')
    p('  被提醒文件扩展名：', dict(exts.most_common(10)))
    return dict(n=n, sessions=len(per), same=same, newfile=newf, none=nothing, exts=dict(exts.most_common(10)))
R['write-guard'] = post_followups('devkit-discipline', 'write-guard.js', 'write-guard（discipline）')
R['portable-shell-lint'] = post_followups('devkit-portable-shell', 'portable-shell-lint.js', 'portable-shell-lint')
# 同一文件被 write-guard 反复提醒
rep = C.Counter()
for s in SESS:
    ev = s['ev']
    for i, e in enumerate(ev):
        if e[0] == 'B' and e[3] == 'devkit-discipline' and e[4] == 'write-guard.js' and 'non_blocking' not in e[5]:
            src = next((x for x in reversed(ev[:i]) if x[0] == 'T' and x[2] in ('Write', 'Edit', 'MultiEdit')), None)
            if src: rep[(s['f'], src[3].get('fp'))] += 1
mult = [v for v in rep.values() if v >= 2]
p(f'  write-guard：被提醒的（会话, 文件）对 {len(rep)} 个，其中同一文件在同一会话被提醒 ≥2 次的 {len(mult)} 个，这些对共占提醒 {sum(mult)} 次')
R['write-guard']['pairs'] = len(rep); R['write-guard']['repeat_pairs'] = len(mult); R['write-guard']['repeat_hits'] = sum(mult)

# hook 自身报错（非阻断错误、取消），按插件
p('\n## 4. devkit hook 自身报错（hook_non_blocking_error / hook_cancelled），按插件与脚本')
errs = C.Counter(); errkind = C.Counter()
for s in SESS:
    for e in s['ev']:
        if e[0] == 'B' and ('non_blocking' in e[5] or 'cancelled' in e[5]) and e[3].startswith('devkit-'):
            errs[(e[3], e[4])] += 1
            errkind['插件目录已不存在（会话中途升级了插件）' if 'Plugin directory does not exist' in e[5] else ('hook_cancelled' if 'cancelled' in e[5] else '其它')] += 1
for k, v in errs.most_common(): p(f'  {k[0]} / {k[1]}: {v}')
p('  原因分类：', dict(errkind))
R['hook_errors'] = {f'{k[0]}/{k[1]}': v for k, v in errs.items()}; R['hook_error_kinds'] = dict(errkind)

# ---------- 5. Stop 回合末审查 ----------
p('\n## 5. stop-audit（回合末出处审查）线上数据')
judg = []; blocks = []; dur = []
for s in SESS:
    ev = s['ev']
    for i, e in enumerate(ev):
        if e[0] == 'S' and e[2] == 'summary':
            for cmd, ms in e[3]:
                if 'stop-audit' in cmd or cmd.startswith('回合末出处审查'):
                    judg.append((e[1][:10], 'command' if 'stop-audit' in cmd else 'prompt'))
                    if ms is not None: dur.append((ms, 'command' if 'stop-audit' in cmd else 'prompt'))
        if e[0] == 'S' and e[2] == 'feedback' and '回合末出处审查' in e[3]:
            after = []
            for x in ev[i + 1:]:
                if x[0] == 'P' and len(x) == 4: break
                after.append(x)
            ntool = sum(1 for x in after if x[0] == 'T')
            probe = sum(1 for x in after if x[0] == 'T' and x[2] in ('Read', 'Grep', 'Glob', 'Bash'))
            kind = '能查没查' if '本轮当场就能查' in e[3] or '能查没查' in e[3] else ('无据定论' if '没附出处' in e[3] or '无据' in e[3] else '其它')
            blocks.append((e[1][:10], ntool, probe, kind))
p(f'判定次数（stop_hook_summary 里出现本 hook）{len(judg)}：', dict(C.Counter(k for _, k in judg)), '日期', min(d for d, _ in judg) if judg else '-', '..', max(d for d, _ in judg) if judg else '-')
for kind in ('prompt', 'command'):
    ds = [m / 1000 for m, k in dur if k == kind]
    if ds: p(f'  {kind} 型耗时：n={len(ds)} 中位 {med(ds):.1f}s p90 {q(ds, .9):.1f}s 最长 {max(ds):.1f}s ≥30s {sum(1 for d in ds if d >= 30)} 次')
p(f'打回 {len(blocks)} 次（Stop hook feedback 含「回合末出处审查」），占判定 {pct(len(blocks), len(judg))}')
p('  打回类型：', dict(C.Counter(b[3] for b in blocks)))
p(f'  打回后本回合又调了工具的 {pct(sum(1 for b in blocks if b[1] > 0), len(blocks))}，其中含只读检索（Read/Grep/Glob/Bash）的 {pct(sum(1 for b in blocks if b[2] > 0), len(blocks))}')
R['stop-audit'] = dict(judgments=len(judg), by_kind=dict(C.Counter(k for _, k in judg)), blocks=len(blocks),
                       block_kinds=dict(C.Counter(b[3] for b in blocks)), blocks_then_tool=sum(1 for b in blocks if b[1] > 0),
                       blocks_then_probe=sum(1 for b in blocks if b[2] > 0),
                       dur={k: dict(n=len([m for m, kk in dur if kk == k]), med=med([m / 1000 for m, kk in dur if kk == k]), p90=q([m / 1000 for m, kk in dur if kk == k], .9)) for k in ('prompt', 'command')})

# ---------- 6. clickable-paths：回复里文件路径的写法 ----------
p('\n## 6. clickable-paths：主会话回复文字里提到本机文件的写法（按该回合注入的版本分组）')
def turn_groups():
    """按回合切分：返回 (session, 回合注入组件→extra, 回合内事件)"""
    for s in SESS:
        cur = None
        for e in s['ev']:
            if e[0] == 'P' and len(e) == 4:
                if cur: yield s, cur
                cur = {'ts': e[1], 'inj': {}, 'ev': []}
            elif cur is not None:
                if e[0] == 'I': cur['inj'][e[3]] = e[6]
                cur['ev'].append(e)
        if cur: yield s, cur
TURNS = list(turn_groups())
g = C.defaultdict(C.Counter)
for s, t in TURNS:
    v = t['inj'].get('clickable-paths/clickable-paths', 'none') if 'clickable-paths/clickable-paths' in t['inj'] else 'none'
    if v is None: v = 'old'
    for e in t['ev']:
        if e[0] == 'X':
            f = e[3]
            for k in ('link', 'link_bt', 'bare_abs', 'code_path', 'bare_rel'): g[v][k] += f.get(k, 0)
            g[v]['texts'] += 1
            if any(f.get(k) for k in ('link', 'link_bt', 'bare_abs', 'code_path', 'bare_rel')): g[v]['texts_with_path'] += 1
R['clickable'] = {}
for v, c in g.items():
    tot = c['link'] + c['link_bt'] + c['bare_abs'] + c['code_path'] + c['bare_rel']
    p(f'  注入版本={v}: 文字块 {c["texts"]}，含路径的 {c["texts_with_path"]}；路径提及 {tot}：可点链接 {pct(c["link"], tot)}，'
      f'整条套反引号的链接 {pct(c["link_bt"], tot)}，裸绝对路径 {pct(c["bare_abs"], tot)}，inline code 路径 {pct(c["code_path"], tot)}，裸 path:行号 {pct(c["bare_rel"], tot)}')
    R['clickable'][v] = dict(c); R['clickable'][v]['mentions'] = tot
# 按周看可点链接占比
wk = C.defaultdict(C.Counter)
for s, t in TURNS:
    w = datetime.date.fromisoformat(t['ts'][:10]).isocalendar()[1]
    for e in t['ev']:
        if e[0] == 'X':
            f = e[3]
            for k in ('link', 'link_bt', 'bare_abs', 'code_path', 'bare_rel'): wk[w][k] += f.get(k, 0)
p('  按 ISO 周：可点链接 / 套反引号链接 / 全部路径提及')
R['clickable_weekly'] = {}
for w in sorted(wk):
    c = wk[w]; tot = sum(c.values())
    p(f'    W{w}: {c["link"]}/{c["link_bt"]}/{tot}  可点占比 {100*c["link"]/max(tot,1):.0f}%  套反引号占链接 {100*c["link_bt"]/max(c["link"]+c["link_bt"],1):.1f}%')
    R['clickable_weekly'][w] = dict(c)

# ---------- 7. insight ----------
p('\n## 7. insight：★ Insight 框出现次数')
ins_turns = 0; ins_boxes = 0; code_turns = 0; code_turns_ins = 0; inj_turns = 0
for s, t in TURNS:
    has_inj_sess = True
    b = sum(e[3].get('insight', 0) for e in t['ev'] if e[0] == 'X')
    wrote = any(e[0] == 'T' and e[2] in ('Write', 'Edit', 'MultiEdit') for e in t['ev'])
    ins_boxes += b; ins_turns += b > 0
    if wrote: code_turns += 1; code_turns_ins += b > 0
p(f'回合 {len(TURNS)}，出现 ★ Insight 的回合 {pct(ins_turns, len(TURNS))}，框总数 {ins_boxes}；有 Write/Edit 的回合 {code_turns}，其中出现框的 {pct(code_turns_ins, code_turns)}')
sess_ins = C.Counter()
for s in SESS:
    sess_ins[sum(e[3].get('insight', 0) for e in s['ev'] if e[0] == 'X') > 0] += 1
p(f'  会话层面：出现过框的会话 {pct(sess_ins[True], len(SESS))}')
R['insight'] = dict(turns=len(TURNS), turns_with_box=ins_turns, boxes=ins_boxes, write_turns=code_turns, write_turns_with_box=code_turns_ins, sessions_with_box=sess_ins[True])

# ---------- 8. readable-citations ----------
p('\n## 8. readable-citations：落盘 md 与回复里的章节引用写法')
md = C.Counter(); txt = C.Counter()
for s, t in TURNS:
    for e in t['ev']:
        if e[0] == 'T' and e[2] in ('Write', 'Edit', 'MultiEdit') and e[3].get('mdf'):
            f = e[3]['mdf']; md['writes'] += 1
            for k in ('sect', 'md_anchor', 'md_link', 'link', 'link_bt', 'bare_abs'): md[k] += f.get(k, 0)
        if e[0] == 'X':
            for k in ('sect', 'md_anchor', 'md_link'): txt[k] += e[3].get(k, 0)
p(f'  写 md（Write/Edit 到 *.md）{md["writes"]} 次：指向 md 的相对/本地链接 {md["md_link"]}，其中带 #锚点 {pct(md["md_anchor"], md["md_link"])}；裸「§数字」出现 {md["sect"]} 次；file:/vscode: 链接 {md["link"]}')
p(f'  回复文字：指向 md 的链接 {txt["md_link"]}，带 #锚点 {pct(txt["md_anchor"], txt["md_link"])}；「§数字」{txt["sect"]} 次')
R['citations'] = dict(md=dict(md), text=dict(txt))

# ---------- 9. token-saver ----------
p('\n## 9. token-saver：整读 >100KB 文件的提醒之后')
n = 0; again_full = 0; again_ol = 0; grep_after = 0; per = C.Counter(); files = C.Counter()
for s in SESS:
    ev = s['ev']; ci = call_index(ev)
    for i, e in enumerate(ev):
        if e[0] == 'I' and e[3] == 'token-saver/read-notice':
            n += 1; per[s['f']] += 1
            src = ev[ci[e[5]]] if e[5] in ci else None
            fp = src[3].get('fp') if src else None
            files[(s['f'], fp)] += 1
            rest = [x for x in ev[i + 1:] if x[0] == 'T']
            later = [x for x in rest if x[2] == 'Read' and x[3].get('fp') == fp]
            if any(x[3].get('ol') == 0 for x in later): again_full += 1
            if any(x[3].get('ol') == 1 for x in later): again_ol += 1
p(f'提醒 {n} 次，涉及会话 {len(per)}；同一会话内之后又整读同一文件 {pct(again_full, n)}，之后带 offset/limit 读同一文件 {pct(again_ol, n)}')
p(f'  每会话提醒次数中位 {med(list(per.values()))}、最多 {max(per.values()) if per else 0}；（会话, 文件）对 {len(files)}，同一文件被提醒 ≥2 次的 {sum(1 for v in files.values() if v >= 2)}')
# 对照：所有 Read 调用里带 offset/limit 的比例，提醒过的会话 vs 没提醒过的会话
olr = {True: [0, 0], False: [0, 0]}
for s in SESS:
    had = any(e[0] == 'I' and e[3] == 'token-saver/read-notice' for e in s['ev'])
    for e in s['ev']:
        if e[0] == 'T' and e[2] == 'Read': olr[had][1] += 1; olr[had][0] += e[3].get('ol', 0)
p(f'  Read 带 offset/limit 的比例：被提醒过的会话 {pct(*olr[True])}，没被提醒过的会话 {pct(*olr[False])}（选择偏差：前者本来就在读大文件）')
R['token-saver'] = dict(n=n, sessions=len(per), again_full=again_full, again_ol=again_ol, ol_rate=olr)

# ---------- 10. codegraph-hint ----------
p('\n## 10. codegraph-hint：收到提示的回合里是否用了 codegraph')
CG = re.compile(r'(?:^|[;&|(\s])codegraph\s+(query|callers|impact|explore|search|context|status|init|index|sync)')
hint_turns = 0; cg_turns = 0; grep_turns = 0; cg_calls = 0; grep_calls = 0; cwd_hint = C.Counter()
for s, t in TURNS:
    if 'tool/codegraph-hint' not in t['inj']: continue
    hint_turns += 1
    c = sum(1 for e in t['ev'] if e[0] == 'T' and e[2] == 'Bash' and CG.search(e[3].get('cmd', '')))
    gcount = sum(1 for e in t['ev'] if e[0] == 'T' and e[2] in ('Grep', 'Glob'))
    cg_calls += c; grep_calls += gcount; cg_turns += c > 0; grep_turns += gcount > 0
    cwd_hint[s['cwd']] += 1
p(f'收到提示的回合 {hint_turns}：用了 codegraph 的回合 {cg_turns}（调用 {cg_calls} 次）；用了 Grep/Glob 的回合 {grep_turns}（调用 {grep_calls} 次）')
allcg = sum(1 for s in SESS for e in s['ev'] if e[0] == 'T' and e[2] == 'Bash' and CG.search(e[3].get('cmd', '')))
p(f'  全部主会话里 codegraph 子命令调用 {allcg} 次')
home = os.path.expanduser('~')
def real_graph(cwd):
    d = cwd
    for _ in range(64):
        if os.path.isdir(os.path.join(d, '.codegraph')) and d != home: return d
        g = os.path.join(d, '.git')
        if os.path.isdir(g): return None
        if os.path.isfile(g):
            try: gd = open(g).read()
            except Exception: gd = ''
            if '/worktrees/' in gd: return None
        nd = os.path.dirname(d)
        if nd == d: return None
        d = nd
    return None
fake = sum(v for k, v in cwd_hint.items() if k and not real_graph(k))
p(f'  按会话起始 cwd 在今天的磁盘上复查：提示回合里 cwd 找不到真图谱（只命中 ~/.codegraph 或目录已删）的 {pct(fake, hint_turns)}')
for k, v in cwd_hint.most_common(12): p(f'    {v:4d}  {k}  → {real_graph(k) if k else None}')
R['codegraph'] = dict(hint_turns=hint_turns, cg_turns=cg_turns, cg_calls=cg_calls, grep_turns=grep_turns, grep_calls=grep_calls, all_cg=allcg, fake=fake)

# ---------- 11. 会话级规则注入（10-13 由 CLAUDE.md 迁入的三条） ----------
p('\n## 11. 10-13 由用户级 CLAUDE.md 迁入的三段会话级注入：迁入前后对比（比较的是投放位置，规则内容前后都在）')
CUT = '2026-10-13'
def per_period(fn):
    out = {}
    for lab, cond in (('迁入前', lambda d: d < CUT), ('迁入后', lambda d: d >= CUT)):
        out[lab] = fn([s for s in SESS if cond((s['t0'] or '')[:10])])
    return out
# 11a 跨会话通信：SendMessage 发往其它会话前，本会话是否调过 ListAgents
def sm(ss):
    first = 0; withla = 0; total = 0
    for s in ss:
        la = False; seen = False
        for e in s['ev']:
            if e[0] == 'T' and e[2] == 'ListAgents': la = True
            if e[0] == 'T' and e[2] == 'SendMessage':
                total += 1
                if not seen: first += 1; withla += la; seen = True
    return dict(sessions_with_sendmessage=first, first_sm_after_listagents=withla, sendmessage_calls=total)
r = per_period(sm)
for k, v in r.items(): p(f'  跨会话通信 {k}: 用过 SendMessage 的会话 {v["sessions_with_sendmessage"]}，首次 SendMessage 前已调过 ListAgents 的 {pct(v["first_sm_after_listagents"], v["sessions_with_sendmessage"])}')
R['tool-session-start'] = r
# 11b 浏览器：agent-browser 与其它浏览器手段
def br(ss):
    c = C.Counter(); first_core = [0, 0]
    for s in ss:
        launched = False; core = False
        for e in s['ev']:
            if e[0] != 'T': continue
            cmd = e[3].get('cmd', '') if e[2] == 'Bash' else ''
            if 'playwright' in e[2].lower() or 'chrome' in e[2].lower() and e[2].startswith('mcp__'): c['mcp 浏览器工具'] += 1
            if re.search(r'\bbrowser-harness\b', cmd): c['browser-harness'] += 1
            if re.search(r'npx playwright|playwright (open|codegen|test)|from playwright|require\(.playwright', cmd): c['playwright 脚本/CLI'] += 1
            if re.search(r'\bagent-browser\b', cmd):
                c['agent-browser'] += 1
                if 'skills get core' in cmd: core = True
                if re.search(r'agent-browser(?:\s+--\S+(?:\s+\S+)?)*\s+(open|goto|navigate)\b', cmd) and not launched:
                    launched = True; first_core[1] += 1; first_core[0] += core
    return dict(calls=dict(c), first_open_after_core=first_core[0], sessions_opened=first_core[1])
r = per_period(br)
for k, v in r.items(): p(f'  浏览器 {k}: {v["calls"]}；首次 open 前已跑 skills get core 的会话 {pct(v["first_open_after_core"], v["sessions_opened"])}')
R['agent-browser-session-start'] = r
# 11c 跨平台脚本：Write 新建 .sh/.bash
def sh(ss):
    w = 0; shw = 0; shf = []
    for s in ss:
        for e in s['ev']:
            if e[0] == 'T' and e[2] == 'Write':
                w += 1; fp = str(e[3].get('fp') or '')
                if fp.endswith('.sh') or fp.endswith('.bash'):
                    shw += 1; shf.append(fp)
    return dict(writes=w, sh_writes=shw, examples=shf[:6])
r = per_period(sh)
for k, v in r.items(): p(f'  跨平台脚本 {k}: Write {v["writes"]} 次，其中写 .sh/.bash {pct(v["sh_writes"], v["writes"])}；例 {v["examples"][:4]}')
R['portable-shell-session-start'] = r

# ---------- 12. worktree-cwd-recovery ----------
p('\n## 12. worktree-cwd-recovery：git worktree remove 之后 cwd 是否丢失')
WR = re.compile(r'git\s+(?:-C\s+\S+\s+)?worktree\s+remove')
def wr(ss):
    n = 0; lost = 0
    for s in ss:
        ev = s['ev']; ci = call_index(ev)
        for i, e in enumerate(ev):
            if e[0] == 'T' and e[2] == 'Bash' and WR.search(e[3].get('cmd', '')):
                n += 1
                nxt = [x for x in ev[i + 1:i + 40] if x[0] in ('E',)]
                bash_after = [x for x in ev[i + 1:] if x[0] == 'T' and x[2] == 'Bash'][:3]
                ids = {x[5] for x in bash_after}
                if any(x[2] in ids and re.search(r'cwd|[Ww]orking directory|No such file', x[3]) for x in nxt): lost += 1
    return dict(removes=n, cwd_lost_after=lost)
R['worktree-cwd-recovery'] = {}
for lab, lo, hi in (('全部', '0', '9'),):
    v = wr(SESS); R['worktree-cwd-recovery'] = v
    p(f'  {lab}: 含 git worktree remove 的 Bash {v["removes"]} 次，之后 3 次 Bash 内出现 cwd 丢失类报错 {pct(v["cwd_lost_after"], v["removes"])}')

# ---------- 13. dispatch-ledger / working-discipline ----------
p('\n## 13. 每轮纪律注入与派发账本：没有对照组，只给开销与几项可机械核对的行为基线')
par = [0, 0]
for s in SESS:
    by = C.Counter()
    for e in s['ev']:
        if e[0] == 'T': by[e[4]] += 1
    par[1] += len(by); par[0] += sum(1 for v in by.values() if v >= 2)
p(f'  含工具调用的助手消息 {par[1]}，其中一条消息并发 ≥2 个工具调用的 {pct(par[0], par[1])}')
am = C.Counter()
for s in SESS:
    for e in s['ev']:
        if e[0] == 'T' and e[2] in ('Agent', 'Task'):
            am['total'] += 1; am['model'] += bool(e[3].get('model')); am['name'] += bool(e[3].get('name'))
p(f'  Agent 派发 {am["total"]}：显式给 model {pct(am["model"], am["total"])}，给 name {pct(am["name"], am["total"])}')
R['discipline_baseline'] = dict(parallel_msgs=par[0], tool_msgs=par[1], agent=dict(am))
# 账本：按账本里「自上次派发以来检索 N 次」分桶看本回合是否派发
LED = re.compile(r'(\d+)\s*次')
buck = C.defaultdict(lambda: [0, 0])
for s, t in TURNS:
    ex = t['inj'].get('discipline/dispatch-ledger')
    if ex is None: continue
    m = re.search(r'自上次派发以来[^\d]{0,20}(\d+)', ex or '')
    k = 'na' if not m else ('0-5' if int(m.group(1)) < 6 else ('6-19' if int(m.group(1)) < 20 else '20+'))
    buck[k][1] += 1; buck[k][0] += any(e[0] == 'T' and e[2] in ('Agent', 'Task') for e in t['ev'])
p('  账本显示的「自上次派发以来检索次数」分桶 → 本回合派发了 Agent 的回合占比：', {k: pct(*v) for k, v in sorted(buck.items())})
R['ledger_buckets'] = {k: v for k, v in buck.items()}

# agent-dispatch 自动补名提示之后，同会话后续派发是否自带 name
an = [0, 0]; base = [0, 0]
for s in SESS:
    ev = s['ev']; seen = False
    for e in ev:
        if e[0] == 'I' and e[3] == 'discipline/agent-dispatch:autofill': seen = True
        if e[0] == 'T' and e[2] in ('Agent', 'Task'):
            if seen: an[1] += 1; an[0] += bool(e[3].get('name'))
            else: base[1] += 1; base[0] += bool(e[3].get('name'))
p(f'  agent-dispatch 自动补名：会话内第一次补名提示之后的派发自带 name {pct(*an)}；同会话首次提示之前（含从未提示的会话）{pct(*base)}')
R['agent-dispatch']['autofill_after'] = an; R['agent-dispatch']['autofill_before'] = base

# ---------- 14. compact-agent-status ----------
p('\n## 14. compact-agent-status：压缩后注入的后台子代理状态表')
tabs = 0; with_done = 0; with_run = 0; comp_total = 0; comp_after_1019 = 0
for s in SESS:
    for e in s['ev']:
        if e[0] == 'C':
            comp_total += 1; comp_after_1019 += e[1][:10] >= '2026-10-19'
        if e[0] == 'I' and e[3] == 'discipline/compact-agent-status':
            tabs += 1; x = e[6] or ''
            with_done += ('已完成' in x); with_run += ('进行中' in x or '运行中' in x)
p(f'  压缩边界 {comp_total} 次（10-19 上线后 {comp_after_1019}）；注入状态表 {tabs} 次，表里含「已完成」项 {with_done}，含「进行中」项 {with_run}')
R['compact-agent-status'] = dict(compactions=comp_total, compactions_after=comp_after_1019, tables=tabs, with_done=with_done, with_running=with_run)

# ---------- 15. skills ----------
p('\n## 15. skill 调用：Skill 工具调用 + 用户斜杠命令 + skill 清单可见性')
import glob as _g
DEV = sorted(os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(p)))) + ':' + os.path.basename(os.path.dirname(p)) for p in _g.glob(os.path.join(OUT, '..', '..', '..', '..', 'plugins', '*', 'skills', '*', 'SKILL.md')))
OLD_NS = {'devkit-tool': ['devkit-core'], 'devkit-agent-browser': ['agent-browser'], 'devkit-complexity-first': ['complexity-first'], 'devkit-discipline': ['working-discipline']}
ALIAS = {}
for full in DEV:
    ns, short = full.split(':')
    ALIAS[full] = {full} | {o + ':' + short for o in OLD_NS.get(ns, [])}
    if short == 'discover-unknowns': ALIAS[full] |= {'discover-unknowns:discover-unknowns', 'devkit-discover-unknowns:discover-unknowns', 'discover-unknowns:brainstorm'}
# 每个 skill 第一次出现在任一会话清单里的日期（之前的会话它还不存在，不计入可见性分母）
listed_first = {}
for _s in SESS:
    for _e in _s['ev']:
        if _e[0] == 'L':
            for k, v in _e[2].items():
                if v: listed_first[k] = min(listed_first.get(k, _e[1][:10]), _e[1][:10])
sk_tool = C.Counter(); sk_slash = C.Counter(); sk_first = {}; sk_last = {}
lst = C.defaultdict(C.Counter)
for s in SESS:
    first_listing = None
    for e in s['ev']:
        if e[0] == 'T' and e[2] == 'Skill':
            k = e[3].get('skill') or ''
            for full in DEV:
                if k in ALIAS[full] or k == full.split(':')[1]:
                    sk_tool[full] += 1; d = e[1][:10]; sk_first[full] = min(sk_first.get(full, d), d); sk_last[full] = max(sk_last.get(full, d), d)
        if e[0] == 'P' and len(e) == 4:
            for c in e[2]:
                c = c.strip().lstrip('/')
                for full in DEV:
                    if c in ALIAS[full] or c == full.split(':')[1]:
                        sk_slash[full] += 1; d = e[1][:10]; sk_first[full] = min(sk_first.get(full, d), d); sk_last[full] = max(sk_last.get(full, d), d)
        if e[0] == 'L' and first_listing is None:
            first_listing = (e[1][:10], e[2])
    if first_listing:
        for k, v in first_listing[1].items():
            if k in listed_first and first_listing[0] >= listed_first[k]: lst[k][v] += 1
usage = json.load(open(os.path.expanduser('~/.claude.json'))).get('skillUsage', {})
R['skills'] = {}
for full in DEV:
    u = usage.get(full, {}); short = full.split(':')[1]
    u2 = usage.get(short, {})
    lt = lst[full]; nl = sum(lt.values())
    p(f'  {full:45s} Skill工具 {sk_tool[full]:3d}  斜杠 {sk_slash[full]:3d}  skillUsage {u.get("usageCount", 0)}(+短名 {u2.get("usageCount", 0)})  '
      f'首末 {sk_first.get(full, "-")}..{sk_last.get(full, "-")}  上架 {listed_first.get(full, "-")} 起的会话清单：带说明 {lt[2]} / 只有名字 {lt[1]} / 不在 {lt[0]}（共 {nl}）')
    R['skills'][full] = dict(tool=sk_tool[full], slash=sk_slash[full], usage=u.get('usageCount', 0), usage_short=u2.get('usageCount', 0),
                             first=sk_first.get(full), last=sk_last.get(full), listing=dict(lt))


# ---------- 16. 补充 ----------
p('\n## 16. 补充指标')
# 16a 每轮注入在会话内累积（UserPromptSubmit 注入会留在会话历史里，直到压缩）
acc = []
for s in SESS:
    tot = C.Counter()
    for e in s['ev']:
        if e[0] == 'I' and e[2] == 'UserPromptSubmit' and e[3].split('/')[0] in ('discipline', 'clickable-paths', 'readable-citations', 'tool'):
            tot[e[3]] += e[4]
    if tot: acc.append((sum(tot.values()), tot))
acc.sort(key=lambda x: x[0])
vals = [a for a, _ in acc]
p(f'  devkit 每轮注入（纪律每轮要点 + 可点击路径 + 自足引用 + 派发账本 + codegraph）在单会话内累积字数：会话 {len(vals)}，中位 {med(vals):.0f}，p90 {q(vals, .9)}，最多 {max(vals) if vals else 0}')
per_turn = C.Counter(); nt = 0
for s, t in TURNS:
    if 'discipline/working-discipline:UPS' in t['inj']: nt += 1
p(f'  每轮注入合计：平均每次 UserPromptSubmit 约 {(R["inject"]["discipline/working-discipline:UPS"]["avg"] + R["inject"]["clickable-paths/clickable-paths"]["avg"] + R["inject"]["readable-citations/readable-citations"]["avg"] + R["inject"]["discipline/dispatch-ledger"]["avg"])} 字（四项平均值相加）')
R['accumulate'] = dict(sessions=len(vals), median=med(vals), p90=q(vals, .9), max=max(vals) if vals else 0)
# 16b insight：零工具调用回合（纯问答）里出的框
z = [0, 0]
for s, t in TURNS:
    tools = sum(1 for e in t['ev'] if e[0] == 'T')
    if tools == 0:
        z[1] += 1; z[0] += any(e[0] == 'X' and e[3].get('insight') for e in t['ev'])
p(f'  insight：本回合零工具调用（纯问答）的回合 {z[1]}，其中出了框 {pct(*z)}（规则要求纯问答不给）')
R['insight']['zero_tool_turns'] = z
# 16c 自足引用：§ 引用带不带标题
md = C.Counter(); tx = C.Counter()
for s, t in TURNS:
    for e in t['ev']:
        if e[0] == 'T' and e[2] in ('Write', 'Edit', 'MultiEdit') and e[3].get('mdf'):
            f = e[3]['mdf']; md['sect'] += f.get('sect', 0); md['titled'] += f.get('sect_titled', 0); md['md_link'] += f.get('md_link', 0); md['md_anchor'] += f.get('md_anchor', 0)
        if e[0] == 'X':
            f = e[3]; tx['sect'] += f.get('sect', 0); tx['titled'] += f.get('sect_titled', 0); tx['md_link'] += f.get('md_link', 0); tx['md_anchor'] += f.get('md_anchor', 0)
p(f'  自足引用（落盘 md）：「§数字」{md["sect"]} 处，紧跟标题文字的 {pct(md["titled"], md["sect"])}；相对 md 链接 {md["md_link"]}，带 #锚点 {pct(md["md_anchor"], md["md_link"])}')
p(f'  自足引用（回复文字）：「§数字」{tx["sect"]} 处，紧跟标题文字的 {pct(tx["titled"], tx["sect"])}；相对 md 链接 {tx["md_link"]}，带 #锚点 {pct(tx["md_anchor"], tx["md_link"])}')
R['citations2'] = dict(md=dict(md), text=dict(tx))
# 16d agent-browser：用了浏览器的会话是否加载过 skill
ab = [0, 0]
for s in SESS:
    opened = any(e[0] == 'T' and e[2] == 'Bash' and re.search(r'agent-browser(?:\s+--\S+(?:\s+\S+)?)*\s+(open|goto|navigate)\b', e[3].get('cmd', '')) for e in s['ev'])
    if opened:
        ab[1] += 1
        ab[0] += any(e[0] == 'T' and e[2] == 'Skill' and (e[3].get('skill') or '').endswith('agent-browser') for e in s['ev']) or any(e[0] == 'P' and any('agent-browser' in c for c in e[2]) for e in s['ev'])
p(f'  agent-browser：跑过 agent-browser open/goto/navigate 的会话 {ab[1]}，其中加载过 agent-browser skill 的 {pct(*ab)}')
R['ab_skill'] = ab
# 16e handoff-to：用过 SendMessage 的会话里加载过 handoff-to 的
ho = [0, 0]
for s in SESS:
    if any(e[0] == 'T' and e[2] == 'SendMessage' for e in s['ev']):
        ho[1] += 1; ho[0] += any(e[0] == 'T' and e[2] == 'Skill' and 'handoff' in (e[3].get('skill') or '') for e in s['ev'])
p(f'  handoff-to：用过 SendMessage 的会话 {ho[1]}，其中加载过 handoff-to 的 {pct(*ho)}')
# 16f 跨平台脚本：交付位置（不在 /tmp、jobs 临时目录、.scratch）的 .sh/.bash 写入
TMP = re.compile(r'^/tmp/|^/private/tmp/|/\.claude/jobs/|/\.scratch/|/tmp/')
for lab, cond in (('10-13 前', lambda d: d < '2026-10-13'), ('10-13 起', lambda d: d >= '2026-10-13')):
    w = 0; dl = []
    for s in SESS:
        if not cond((s['t0'] or '')[:10]): continue
        for e in s['ev']:
            if e[0] == 'T' and e[2] == 'Write':
                w += 1; fp = str(e[3].get('fp') or '')
                if (fp.endswith('.sh') or fp.endswith('.bash')) and not TMP.search(fp): dl.append(fp)
    p(f'  跨平台脚本 {lab}：Write {w} 次，交付位置的 .sh/.bash {len(dl)}：{dl[:5]}')
    R.setdefault('sh_delivered', {})[lab] = dict(writes=w, n=len(dl), ex=dl[:8])
# 16g write-guard 提醒的文件明细
wg = C.Counter()
for s in SESS:
    ev = s['ev']
    for i, e in enumerate(ev):
        if e[0] == 'B' and e[3] == 'devkit-discipline' and e[4] == 'write-guard.js' and 'non_blocking' not in e[5]:
            m = re.search(r'(\d{4,6})\s*行', e[5]); src = next((x for x in reversed(ev[:i]) if x[0] == 'T' and x[2] in ('Write', 'Edit', 'MultiEdit')), None)
            wg[(os.path.basename(str(src[3].get('fp'))) if src else '?', e[1][:10])] += 1
p('  write-guard 被提醒的文件（文件名, 日期）→ 次数：', dict(wg.most_common(15)))

json.dump(R, open(os.path.join(OUT, 'results.json'), 'w'), ensure_ascii=False, indent=1, default=lambda o: list(o) if isinstance(o, set) else str(o))
open(os.path.join(OUT, 'results.txt'), 'w').write('\n'.join(lines) + '\n')
