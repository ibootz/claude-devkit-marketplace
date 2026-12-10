# 2026-12-10 窗口版补充统计：读 events.jsonl（extract.py 产出）与 sub_skills.json，补 analyze.py 没有的组件。输出 results2.txt / results2.json
# 全部机械统计，不调模型。口径见 20261210-usage-stats.md 末节。
import json, os, re, glob, collections as C, datetime, statistics as S

OUT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(OUT, '..', '..', '..', '..'))
SESS = [json.loads(l) for l in open(os.path.join(OUT, 'events.jsonl'))]
SUB = json.load(open(os.path.join(OUT, 'sub_skills.json')))
lines = []; R = {}
def p(*a):
    s = ' '.join(str(x) for x in a); lines.append(s); print(s)
def pct(a, b): return f'{a}/{b}（{100*a/b:.1f}%）' if b else f'{a}/0'
def isP(e): return e[0] == 'P' and len(e) == 4
def tail(ev, i):
    out = []
    for x in ev[i + 1:]:
        if isP(x): break
        out.append(x)
    return out

# ---------- 0. 窗口与会话 ----------
allts = [e[1] for s in SESS for e in s['ev'] if e[1]]
p(f'# 窗口：{min(allts)[:19]}Z .. {max(allts)[:19]}Z；纳入会话 {len(SESS)}，真实提问 {sum(1 for s in SESS for e in s["ev"] if isP(e))}')
EP = 1793232000
files = [f for f in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')) if '-private-tmp' not in f and os.path.exists(f) and os.path.getmtime(f) >= EP]
p(f'  mtime 在窗口内的顶层会话文件 {len(files)}；其中被排除的无头(sdk-cli)等 {len(files) - len(SESS)}（含窗口内无任何 P/T 事件的）')
R['base'] = dict(files_in_window=len(files), sessions=len(SESS), first=min(allts), last=max(allts))

# ---------- 1. skill 调用与调用后效果 ----------
SK = sorted(os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(x)))) + ':' + os.path.basename(os.path.dirname(x))
            for x in glob.glob(os.path.join(REPO, 'plugins', '*', 'skills', '*', 'SKILL.md')))
SHORT = {k.split(':')[1]: k for k in SK}
def which(name):
    name = (name or '').strip().lstrip('/')
    if name in SK: return name
    sh = name.split(':')[-1]
    if name.startswith('devkit-') or name == sh:
        return SHORT.get(sh)
    return None
def has_bash(t, rx): return any(x[0] == 'T' and x[2] == 'Bash' and re.search(rx, x[3].get('cmd', '')) for x in t)
def has_write(t, rx): return any(x[0] == 'T' and x[2] in ('Write', 'Edit', 'MultiEdit') and re.search(rx, str(x[3].get('fp') or '')) for x in t)
EFFECT = {   # 调用后同一回合内出现的下游动作（机械判据；写明「做了相关动作」不等于「做对了」）
 'commit-push': ('同回合出现 git push', lambda t: has_bash(t, r'\bgit\b.*\bpush\b')),
 'show-me': ('同回合写出 .svg/.html/.png/.md 或跑 svg 渲染', lambda t: has_write(t, r'\.(svg|html|png|md)$') or has_bash(t, r'render\.py|to_png\.py')),
 'tech-doc': ('同回合写出 .md/.html 或跑 html_pack', lambda t: has_write(t, r'\.(md|html)$') or has_bash(t, r'html_pack\.py')),
 'tech-doc-lite': ('同回合写出 .html 或跑 deck.py', lambda t: has_write(t, r'\.html$') or has_bash(t, r'deck\.py')),
 'marketplace-cache-sync': ('同回合跑 claude plugin / marketplace 命令', lambda t: has_bash(t, r'claude\s+plugin|marketplace')),
 'claude-session-launch': ('同回合跑 claude --bg / -n / osascript', lambda t: has_bash(t, r'\bclaude\b[^\n|;]*\s(--bg|-n)\b|osascript')),
 'cascade-pull': ('同回合跑 git pull / submodule', lambda t: has_bash(t, r'git\b.*(pull|submodule)')),
 'cascade-push': ('同回合跑 git push', lambda t: has_bash(t, r'git\b.*\bpush\b')),
 'svg-diagram': ('同回合跑 render.py / to_png.py / outline.py', lambda t: has_bash(t, r'(render|to_png|outline)\.py')),
 'excalidraw-diagram': ('同回合写 .excalidraw', lambda t: has_write(t, r'\.excalidraw')),
 'second-opinion': ('同回合跑 second_opinion.py', lambda t: has_bash(t, r'second_opinion\.py')),
 'doc-org': ('同回合跑 doc_check.py', lambda t: has_bash(t, r'doc_check\.py')),
 'ultraverify': ('同回合派发子代理（盲问）', lambda t: any(x[0] == 'T' and x[2] in ('Agent', 'Task') for x in t)),
 'orphan-process-cleaner': ('同回合跑 ps/lsof', lambda t: has_bash(t, r'\bps\b|lsof')),
}
use = C.defaultdict(lambda: dict(tool=0, slash=0, slash_meta=0, eff=0, dates=[], sess=set()))
bypass = C.defaultdict(C.Counter)   # skill 的脚本被直接跑、但同会话没加载 skill
SCRIPT_RX = {'svg-diagram': r'(render|to_png|outline)\.py', 'second-opinion': r'second_opinion\.py', 'doc-org': r'doc_check\.py', 'tech-doc': r'html_pack\.py', 'tech-doc-lite': r'deck\.py|wiki\.py'}
for s in SESS:
    ev = s['ev']; loaded = set()
    for i, e in enumerate(ev):
        names = []
        if e[0] == 'T' and e[2] == 'Skill':
            k = which((e[3] or {}).get('skill')); 
            if k: u = use[k]; u['tool'] += 1; names.append(k)
        if e[0] == 'P':
            for c in e[2]:
                k = which(c)
                if k:
                    u = use[k]
                    if len(e) == 4: u['slash'] += 1; names.append(k)
                    else: u['slash_meta'] += 1
        for k in names:
            u = use[k]; u['dates'].append(e[1][:10]); u['sess'].add(s['f']); loaded.add(k.split(':')[1])
            sh = k.split(':')[1]
            if sh in EFFECT:
                u['eff_n'] = u.get('eff_n', 0) + 1
                if EFFECT[sh][1](tail(ev, i)): u['eff'] += 1
    for e in ev:
        if e[0] == 'T' and e[2] == 'Bash':
            for sh, rx in SCRIPT_RX.items():
                if re.search(rx, e[3].get('cmd', '')):
                    bypass[sh]['bash_calls'] += 1
                    if sh not in loaded: bypass[sh]['no_skill_calls'] += 1
    for sh, rx in SCRIPT_RX.items():
        if any(e[0] == 'T' and e[2] == 'Bash' and re.search(rx, e[3].get('cmd', '')) for e in ev):
            bypass[sh]['sessions'] += 1
            if sh not in loaded: bypass[sh]['sessions_no_skill'] += 1
p('\n## 1. skill 调用（主会话：Skill 工具 / 用户斜杠；子代理：sub_skills.json）与调用后同回合下游动作')
R['skills'] = {}
for k in SK:
    u = use[k]; sh = k.split(':')[1]
    subn = sum(v for kk, v in SUB['skill'].items() if which(kk) == k)
    eff = ''
    if sh in EFFECT and u.get('eff_n'): eff = f'{EFFECT[sh][0]} {pct(u["eff"], u["eff_n"])}'
    p(f'  {k:46s} Skill工具 {u["tool"]:3d}  斜杠 {u["slash"]:3d}（meta {u["slash_meta"]}） 子代理 {subn:3d}  会话 {len(u["sess"]):3d}  末次 {max(u["dates"]) if u["dates"] else "-"}  {eff}')
    R['skills'][k] = dict(tool=u['tool'], slash=u['slash'], slash_meta=u['slash_meta'], sub=subn, sessions=len(u['sess']), last=max(u['dates']) if u['dates'] else None,
                          eff_n=u.get('eff_n', 0), eff=u['eff'], effect_def=EFFECT.get(sh, (None,))[0])
p('  脚本被直接跑但同会话没加载对应 skill：', {k: dict(v) for k, v in bypass.items()})
R['bypass'] = {k: dict(v) for k, v in bypass.items()}

# 清单可见性：各 skill 最近一次「带说明」出现在会话清单里的日期（判断 disabled 的起点）
vis = {}
for s in SESS:
    for e in s['ev']:
        if e[0] == 'L':
            for k, v in e[2].items():
                if v == 2: vis[k] = max(vis.get(k, ''), e[1][:10])
p('  清单里「带说明」最后出现日：', {k: v for k, v in vis.items() if k.split(':')[1] in ('excalidraw-diagram', 'complexity-first', 'zh-disambiguate', 'codegraph-index', 'ultraverify', 'second-opinion', 'svg-diagram')})
R['listing_last'] = vis

# ---------- 2. stop-audit 各路 ----------
p('\n## 2. stop-audit 各路打回（Stop hook feedback 里的路标题；一条反馈可含多路）与打回后行为')
ROUTES = [('出处审查', '回合末出处审查'), ('链接审查', '回合末链接审查'), ('卡点审查', '回合末卡点审查'), ('释义审查', '回合末释义审查'), ('裸值审查', '回合末裸值审查'),
          ('链接核对(term-links,机械)', '回合末链接核对'), ('词条核对(wiki-check,机械)', '回合末词条核对'), ('GitLab 链接核对(机械)', '回合末 GitLab 链接核对')]
rt = C.defaultdict(lambda: dict(rep=0, n=0, rewrote=0, tools=0, probe=0, link_up=0, link_cmp=0, gloss_up=0, gloss_cmp=0, sess=set(), first='9', last=''))
nfb = 0; judg = 0; dur = []
for s in SESS:
    ev = s['ev']
    for i, e in enumerate(ev):
        if e[0] == 'S' and e[2] == 'summary':
            for cmd, ms in e[3]:
                if 'stop-audit' in cmd: judg += 1
        if not (e[0] == 'S' and e[2] == 'feedback'): continue
        txt = e[3]
        if not any(h in txt for _, h in ROUTES): continue
        nfb += 1
        pre = next((x for x in reversed(ev[:i]) if x[0] == 'X'), None)
        post_ev = tail(ev, i)
        post = next((x for x in post_ev if x[0] == 'X'), None)
        ntool = sum(1 for x in post_ev if x[0] == 'T'); nprobe = sum(1 for x in post_ev if x[0] == 'T' and x[2] in ('Read', 'Grep', 'Glob', 'Bash'))
        for name, h in ROUTES:
            if h not in txt: continue
            r = rt[name]; r['n'] += 1; r['sess'].add(s['f'])
            r['first'] = min(r['first'], e[1][:10]); r['last'] = max(r['last'], e[1][:10])
            if any(y[0] == 'S' and y[2] == 'feedback' and h in y[3] for y in post_ev): r['rep'] += 1
            if post: r['rewrote'] += 1
            if ntool: r['tools'] += 1
            if nprobe: r['probe'] += 1
            if pre and post:
                pf, qf = pre[3], post[3]
                unl = lambda f: f.get('bare_abs', 0) + f.get('code_path', 0) + f.get('bare_rel', 0)
                if name in ('链接审查', '链接核对(term-links,机械)', 'GitLab 链接核对(机械)'):
                    r['link_cmp'] += 1; r['link_up'] += qf.get('link', 0) > pf.get('link', 0) or unl(qf) < unl(pf)
                if name in ('卡点审查', '释义审查'):
                    r['gloss_cmp'] += 1; r['gloss_up'] += (qf.get('ai_u', 0) + qf.get('nf', 0) + qf.get('quote', 0)) > (pf.get('ai_u', 0) + pf.get('nf', 0) + pf.get('quote', 0))
p(f'  stop_hook_summary 里出现 stop-audit 的判定次数 {judg}（含每次 Stop，含后台叫醒后的 Stop，不等于回合数）；含任一路标题的打回消息 {nfb}')
R['stop_audit'] = dict(judgments=judg, feedback_msgs=nfb, routes={})
sub_prov = C.Counter()
for s in SESS:
    for e in s['ev']:
        if e[0] == 'S' and e[2] == 'feedback' and '回合末出处审查' in e[3]:
            seg = e[3].split('回合末出处审查', 1)[1][:400]
            sub_prov['无据定论(没附出处)' if '没附出处' in seg else ('能查没查' if '当场就能查' in seg else '其它')] += 1
for name, r in rt.items():
    extra = ''
    if r['link_cmp']: extra += f'；重写后可点链接增加或未链接路径减少 {pct(r["link_up"], r["link_cmp"])}'
    if r['gloss_cmp']: extra += f'；重写后「AI 理解/未找到出处/「」」括注数增加 {pct(r["gloss_up"], r["gloss_cmp"])}'
    p(f'  {name:26s} 打回 {r["n"]:4d}  同回合内又被同一路打回 {r["rep"]:3d}  涉及会话 {len(r["sess"]):3d}  首末 {r["first"]}..{r["last"]}  打回后本回合有新回复文字 {pct(r["rewrote"], r["n"])}；又调了工具 {pct(r["tools"], r["n"])}；含只读检索 {pct(r["probe"], r["n"])}{extra}')
    R['stop_audit']['routes'][name] = dict(n=r['n'], sessions=len(r['sess']), rewrote=r['rewrote'], tools=r['tools'], probe=r['probe'], link_up=r['link_up'], link_cmp=r['link_cmp'], gloss_up=r['gloss_up'], gloss_cmp=r['gloss_cmp'], first=r['first'], last=r['last'])
p('  出处审查两类：', dict(sub_prov)); R['stop_audit']['prov_kinds'] = dict(sub_prov)

# ---------- 3. 后台事实审查 ----------
p('\n## 3. stop-fact-audit 后台事实审查（asyncRewake 叫醒；记录里三种落点：user 消息 u / queued_command 附件 q / queue-operation 入队 o，按「会话+被审回复开头引文」去重，优先 u>q>o）')
PRI = {'u': 0, 'q': 1, 'o': 2}
fa = C.Counter(); fa_next = C.Counter(); fa_kinds = C.Counter(); fa_dates = []; fa_model = C.defaultdict(C.Counter); src_cnt = C.Counter()
for s in SESS:
    ev = s['ev']; best = {}
    for i, e in enumerate(ev):
        if not (e[0] == 'S' and e[2] == 'factaudit'): continue
        t = e[3]; src = e[4] if len(e) > 4 else 'u'
        src_cnt[src] += 1
        m = re.search(r'开头为「(.{0,50})', t)
        key = m.group(1) if m else t[:120]
        if key not in best or PRI[src] < PRI[best[key][1]]: best[key] = (i, src)
    for key, (i, src) in best.items():
        e = ev[i]; t = e[3]
        if '后台事实审查' not in t: fa['非事实审查类叫醒'] += 1; continue
        mdl = re.search(r'异步审查 · ([\w.\-\[\]]+)', t); mdl = mdl.group(1) if mdl else '旧格式(无模型标)'
        fa_dates.append(e[1][:10])
        if '没有出结果' in t[:500] or '超时' in t[:300]: kind = '超时'
        elif '失败，报错' in t[:500] or '时失败' in t[:300]: kind = '失败'
        else: kind = '发现问题'
        fa[kind] += 1; fa_model[mdl][kind] += 1; fa_model[mdl]['_first'] = min(fa_model[mdl].get('_first', '9'), e[1][:10]); fa_model[mdl]['_last'] = max(fa_model[mdl].get('_last', ''), e[1][:10])
        if kind != '发现问题': continue
        for k in re.findall(r'(事实错误|范围不足|漏答)[:：]', t): fa_kinds[k] += 1
        post = tail(ev, i) if src == 'u' else ev[i + 1:i + 40]
        x = next((y for y in post if y[0] == 'X'), None)
        fa_next['有后续回复文字'] += bool(x)
        fa_next['后续回复以「更正」开头'] += bool(x and x[3].get('correct'))
        fa_next['叫醒后又调了工具'] += any(y[0] == 'T' for y in post)
        fa_next['叫醒后读/查(Read,Grep,Glob,Bash)'] += any(y[0] == 'T' and y[2] in ('Read', 'Grep', 'Glob', 'Bash') for y in post)
p('  原始落点计数：', dict(src_cnt), '；去重后叫醒事件：', dict(fa), '；按审查模型：', {k: dict(v) for k, v in fa_model.items()})
p('  问题条目类型：', dict(fa_kinds), '；日期范围', (min(fa_dates), max(fa_dates)) if fa_dates else None)
nf = fa['发现问题']
p('  发现问题的叫醒之后（u 来源取到下个真实提问；q/o 来源取其后 40 个事件）：', {k: pct(v, nf) for k, v in fa_next.items()})
R['fact_audit'] = dict(src=dict(src_cnt), wake=dict(fa), by_model={k: dict(v) for k, v in fa_model.items()}, kinds=dict(fa_kinds), next=dict(fa_next))
hasfa = sum(1 for s in SESS for e in s['ev'] if e[0] == 'S' and e[2] == 'summary' and any('stop-fact-audit' in c for c, _ in e[3]))
p(f'  stop_hook_summary 里出现 stop-fact-audit 的次数 {hasfa}（只能当「跑过」的下限，不等于叫醒数）')

# ---------- 4. write-guard 三项 ----------
p('\n## 4. write-guard 三项检查')
wg = C.Counter(); wgn = []
for s in SESS:
    ev = s['ev']
    for i, e in enumerate(ev):
        if e[0] == 'B' and e[3] == 'devkit-discipline' and e[4] == 'write-guard.js' and 'non_blocking' not in e[5]:
            kind = 'CLAUDE.md 行数' if 'CLAUDE.md' in e[5][:300] and 'exceeds' in e[5] else ('mermaid' if 'mermaid' in e[5].lower() else ('源码行数' if 'exceeds source limit' in e[5] else '其它'))
            wg[kind] += 1
            src = next((x for x in reversed(ev[:i]) if x[0] == 'T' and x[2] in ('Write', 'Edit', 'MultiEdit')), None)
            fp = (src[3].get('fp') if src else '') or ''
            after = [x for x in tail(ev, i) if x[0] == 'T'][:5]
            same = any(a[2] in ('Write', 'Edit', 'MultiEdit') and a[3].get('fp') == fp for a in after)
            newf = [a for a in after if a[2] == 'Write' and a[3].get('fp') != fp]
            samedir = any(os.path.dirname(str(a[3].get('fp'))) == os.path.dirname(fp) and os.path.splitext(str(a[3].get('fp')))[1] == os.path.splitext(fp)[1] for a in newf)
            wgn.append((kind, same, bool(newf), samedir))
p('  提醒次数（按检查项）：', dict(wg))
n = len(wgn)
p(f'  提醒后 5 次调用内：再改同一文件 {pct(sum(1 for w in wgn if w[1]), n)}；写了别的新文件 {pct(sum(1 for w in wgn if w[2]), n)}；其中新文件与原文件同目录同扩展名（拆分迹象，上限口径）{pct(sum(1 for w in wgn if w[3]), n)}')
mm = [0, 0]  # md 写入含 mermaid 的次数 / 其中同会话此前调过 show-me
for s in SESS:
    ev = s['ev']; shown = False
    for e in ev:
        if e[0] == 'T' and e[2] == 'Skill' and (e[3] or {}).get('skill', '').endswith('show-me'): shown = True
        if e[0] == 'P' and any('show-me' in c for c in e[2]): shown = True
        if e[0] == 'T' and e[2] in ('Write', 'Edit', 'MultiEdit') and (e[3].get('mdf') or {}).get('mmd'):
            mm[0] += 1; mm[1] += shown
p(f'  mermaid 机会：写/改 md 且内容含 ```mermaid 的次数 {mm[0]}，其中此前同会话调过 show-me {mm[1]}；write-guard 触发 mermaid 提醒 {wg.get("mermaid", 0)} 次')
R['write_guard'] = dict(kinds=dict(wg), n=n, same=sum(1 for w in wgn if w[1]), newf=sum(1 for w in wgn if w[2]), samedir=sum(1 for w in wgn if w[3]), mermaid_chances=mm)

# ---------- 5. insight 周趋势 ----------
p('\n## 5. insight 出框率按周')
wk = C.defaultdict(lambda: [0, 0, 0, 0])
cur = None
for s in SESS:
    turn = None
    for e in s['ev']:
        if isP(e):
            if turn: 
                w = turn['w']; wk[w][0] += 1; wk[w][1] += turn['box'] > 0; wk[w][2] += turn['wrote']; wk[w][3] += (turn['box'] > 0 and turn['wrote'] > 0)
            turn = dict(w=datetime.date.fromisoformat(e[1][:10]).isocalendar()[1], box=0, wrote=0)
        elif turn:
            if e[0] == 'X': turn['box'] += e[3].get('insight', 0)
            if e[0] == 'T' and e[2] in ('Write', 'Edit', 'MultiEdit'): turn['wrote'] += 1
    if turn:
        w = turn['w']; wk[w][0] += 1; wk[w][1] += turn['box'] > 0; wk[w][2] += turn['wrote']; wk[w][3] += (turn['box'] > 0 and turn['wrote'] > 0)
for w in sorted(wk): p(f'  W{w}: 回合 {wk[w][0]}，出框回合 {pct(wk[w][1], wk[w][0])}')
R['insight_weekly'] = {w: wk[w] for w in wk}

# ---------- 6. codegraph-hint 注入明细 ----------
p('\n## 6. codegraph-hint 注入明细')
cgi = [(s['t0'][:10] if s['t0'] else '-', e[1][:10], s['cwd']) for s in SESS for e in s['ev'] if e[0] == 'I' and e[3] == 'tool/codegraph-hint']
p(f'  注入 {len(cgi)} 次；会话 {len(set(c[2] for c in cgi))} 个 cwd；日期 {sorted(set(c[1] for c in cgi))}；cwd {dict(C.Counter(c[2] for c in cgi))}')
CGR = re.compile(r'(?:^|[;&|(\s])codegraph\b')
cgb = [(s['f'], e[3].get('cmd', '')[:80]) for s in SESS for e in s['ev'] if e[0] == 'T' and e[2] == 'Bash' and CGR.search(e[3].get('cmd', ''))]
p(f'  主会话 Bash 里出现 codegraph 字样的调用 {len(cgb)}：{cgb[:4]}')
R['codegraph'] = dict(injections=len(cgi), dates=sorted(set(c[1] for c in cgi)), cwd=dict(C.Counter(c[2] for c in cgi)), bash_mentions=len(cgb))

# ---------- 7. complexity-first / zh-disambiguate 「时机出现」 ----------
p('\n## 7. complexity-first / zh-disambiguate：时机出现次数（机械代理）与调用')
# complexity-first 时机代理：同一回合 Write 一个此前本会话未出现过的源码文件（新文件）
SRC = re.compile(r'\.(py|js|ts|tsx|jsx|java|go|rs|sh|vue|kt|rb|c|cpp|cs)$')
newsrc_turns = 0; ns_files = 0; ns_sess = set(); newdep = 0
for s in SESS:
    seen = set(); inturn = False
    for e in s['ev']:
        if isP(e): inturn = False
        if e[0] == 'T' and e[2] in ('Read', 'Edit', 'MultiEdit', 'Write') and e[3].get('fp'):
            fp = e[3]['fp']
            if e[2] == 'Write' and fp not in seen and SRC.search(fp) and '/tmp/' not in fp and '/.scratch/' not in fp:
                ns_files += 1; ns_sess.add(s['f']); 
                if not inturn: newsrc_turns += 1; inturn = True
            seen.add(fp)
        if e[0] == 'T' and e[2] == 'Bash' and re.search(r'\b(npm|pnpm|yarn)\s+(i|install|add)\s+\S|pip3?\s+install\s+\S|mvn .*dependency:get', e[3].get('cmd', '')): newdep += 1
p(f'  complexity-first：本会话此前没读写过的源码文件被 Write（≈新建新文件）{ns_files} 次，涉及回合 {newsrc_turns}、会话 {len(ns_sess)}（排除 /tmp 与 .scratch）；npm/pip install 命令 {newdep}；Skill 调用 {R["skills"].get("devkit-complexity-first:complexity-first", {}).get("tool", 0)}；清单中带说明的最后日期 {vis.get("devkit-complexity-first:complexity-first", "-")}')
# zh-disambiguate 时机代理：Write/Edit 到 *.md 的次数（任意语言，上限口径）；用户措辞另见 phrase_scan2
mdw = sum(1 for s in SESS for e in s['ev'] if e[0] == 'T' and e[2] in ('Write', 'Edit', 'MultiEdit') and str(e[3].get('fp') or '').endswith('.md') and (e[3].get('n') or 0) >= 800)
p(f'  zh-disambiguate：Write/Edit 写入 ≥800 字的 .md {mdw} 次（不分中英，上限口径）；Skill 调用 {R["skills"].get("devkit-discipline:zh-disambiguate", {}).get("tool", 0)}；清单带说明最后日期 {vis.get("devkit-discipline:zh-disambiguate", "-")}')
R['timing'] = dict(new_src_files=ns_files, new_src_turns=newsrc_turns, new_src_sessions=len(ns_sess), md_writes_ge800=mdw)

# ---------- 8. agent-browser 注入后的使用 ----------
p('\n## 8. devkit-agent-browser：会话开头注入后 agent-browser 命令的使用')
OPEN = re.compile(r'agent-browser(?:\s+--\S+(?:\s+\S+)?)*\s+(open|goto|navigate)\b')
inj = used = opened = core_first = 0; used_noinj = 0; calls_inj = 0
for s in SESS:
    has = any(e[0] == 'I' and e[3] == 'agent-browser/session-start' for e in s['ev'])
    ab = [e for e in s['ev'] if e[0] == 'T' and e[2] == 'Bash' and re.search(r'\bagent-browser\b', e[3].get('cmd', ''))]
    if has: inj += 1
    if has and ab: used += 1; calls_inj += len(ab)
    if (not has) and ab: used_noinj += 1
    if has and ab:
        core = False
        for e in ab:
            c = e[3].get('cmd', '')
            if 'skills get core' in c: core = True
            if OPEN.search(c): opened += 1; core_first += core; break
p(f'  有注入的会话 {inj}，其中用了 agent-browser 命令的 {pct(used, inj)}（命令共 {calls_inj} 条）；无注入却用了的会话 {used_noinj}；有注入且 open 过的会话 {opened}，首次 open 前已跑 `skills get core` {pct(core_first, opened)}；子代理里 agent-browser 命令 {SUB["agent_browser_cmds"]} 条')
R['agent_browser'] = dict(inj_sessions=inj, used=used, opened=opened, core_first=core_first, no_inj_used=used_noinj, sub_cmds=SUB['agent_browser_cmds'])

# ---------- 9. ultraverify 关键词注入 ----------
p('\n## 9. ultraverify 关键词触发')
uv = [0, 0, 0]
def tsec(t): return datetime.datetime.fromisoformat(t.replace('Z', '+00:00')).timestamp()
for s in SESS:
    ev = s['ev']
    for i, e in enumerate(ev):
        if e[0] == 'I' and e[3] == 'ultraverify/keyword-trigger':
            uv[0] += 1
            turn = []
            for x in ev[i + 1:]:
                if isP(x) and tsec(x[1]) - tsec(e[1]) > 2: break   # 同一秒内的 P 视为本注入所属的提问（记录里注入与提问的先后不固定）
                turn.append(x)
            uv[1] += any(x[0] == 'T' and x[2] == 'Skill' and 'ultraverify' in str((x[3] or {}).get('skill')) for x in turn)
            uv[2] += any(x[0] == 'T' and x[2] in ('Agent', 'Task') for x in turn)
p(f'  keyword-trigger 注入 {uv[0]} 次；同回合调了 ultraverify skill {pct(uv[1], uv[0])}；同回合派发了子代理 {pct(uv[2], uv[0])}')
R['ultraverify'] = dict(inj=uv[0], skill=uv[1], agent=uv[2])

# ---------- 10. doc-org 注入 ----------
p('\n## 10. doc-org 会话级注入与 doc_check.py')
dj = [e for s in SESS for e in s['ev'] if e[0] == 'I' and e[3] == 'doc-org/session-start']
dc = sum(1 for s in SESS for e in s['ev'] if e[0] == 'T' and e[2] == 'Bash' and 'doc_check.py' in e[3].get('cmd', ''))
p(f'  注入 {len(dj)} 次（会话 {len(set(s["f"] for s in SESS if any(e[0]=="I" and e[3]=="doc-org/session-start" for e in s["ev"])))}），首末 {min(e[1][:10] for e in dj) if dj else "-"}..{max(e[1][:10] for e in dj) if dj else "-"}；Bash 跑 doc_check.py {dc} 次')
R['doc_org'] = dict(inj=len(dj), doc_check=dc)

# ---------- 11. clickable-paths 全量 ----------
p('\n## 11. clickable-paths 总占比（全部文字块，不分注入版本）')
tot = C.Counter()
for s in SESS:
    for e in s['ev']:
        if e[0] == 'X':
            for k in ('link', 'link_bt', 'bare_abs', 'code_path', 'bare_rel'): tot[k] += e[3].get(k, 0)
T = sum(tot.values()); p(f'  路径提及 {T}：可点链接 {pct(tot["link"], T)}；inline code 路径 {pct(tot["code_path"], T)}；裸绝对路径 {tot["bare_abs"]}；裸 path:行号 {tot["bare_rel"]}；整条套反引号链接 {tot["link_bt"]}')
# 同一会话内：有 clickable 注入的回合 vs 无注入的回合
for lab, cond in (('11-23 之前（链接审查/链接核对 Stop 路上线前）', lambda d: d < '2026-11-23'), ('11-23 起', lambda d: d >= '2026-11-23')):
    c2 = C.Counter()
    for s in SESS:
        for e in s['ev']:
            if e[0] == 'X' and cond(e[1][:10]):
                for k in ('link', 'link_bt', 'bare_abs', 'code_path', 'bare_rel'): c2[k] += e[3].get(k, 0)
    T2 = sum(c2.values()); p(f'  {lab}：路径提及 {T2}，可点链接 {pct(c2["link"], T2)}，inline code 路径 {pct(c2["code_path"], T2)}')
    R.setdefault('clickable_split', {})[lab] = dict(c2)
# 剔除 Stop hook 打回后的重写：只算每个回合里第一条 Stop 反馈之前的文字块（首稿），看注入本身的效果
for lab, cond in (('首稿 11-23 之前', lambda d: d < '2026-11-23'), ('首稿 11-23 起', lambda d: d >= '2026-11-23')):
    c3 = C.Counter()
    for s in SESS:
        blocked = False
        for e in s['ev']:
            if isP(e): blocked = False
            if e[0] == 'S' and e[2] == 'feedback': blocked = True
            if e[0] == 'X' and not blocked and cond(e[1][:10]):
                for k in ('link', 'link_bt', 'bare_abs', 'code_path', 'bare_rel'): c3[k] += e[3].get(k, 0)
    T3 = sum(c3.values()); p(f'  {lab}（不含被 Stop 打回后的重写）：路径提及 {T3}，可点链接 {pct(c3["link"], T3)}，inline code 路径 {pct(c3["code_path"], T3)}')
    R.setdefault('clickable_first_draft', {})[lab] = dict(c3)
R['clickable_total'] = dict(tot)

# ---------- 12. 未启用插件的注入痕迹（会话记录里是否出现过它们的注入/skill） ----------
p('\n## 12. 未启用插件在会话记录里的痕迹（skill 清单 / 注入 / Skill 调用）')
for k in ('devkit-omp:ompi', 'devkit-task-keeper:tk-board', 'devkit-worktree-flow:worktree-flow', 'devkit-plugin-eval:run-eval'):
    lst = sum(1 for s in SESS for e in s['ev'] if e[0] == 'L' and e[2].get(k, 0)); p(f'  {k}: 会话清单事件里出现 {lst} 次；Skill 调用 {R["skills"][k]["tool"]}；斜杠 {R["skills"][k]["slash"]}')

json.dump(R, open(os.path.join(OUT, 'results2.json'), 'w'), ensure_ascii=False, indent=1, default=lambda o: list(o) if isinstance(o, set) else str(o))
open(os.path.join(OUT, 'results2.txt'), 'w').write('\n'.join(lines) + '\n')
