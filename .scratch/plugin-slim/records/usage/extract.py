# 【2026-12-10 窗口版】复制自 .scratch/plugin-effect-audit/extract.py，改动：只取 ts >= CUT 的事件；skill 清单改为按 plugins/*/skills/* 动态枚举；
#   新增指纹（doc-org、ultraverify 关键词）、Stop 反馈保留 3000 字、后台事实审查叫醒（task-notification）单独成事件 ['S', ts, 'factaudit', text]。
# 主抽取：一次遍历会话记录，按时间顺序落每个会话的事件流，供 analyze.py 统计
# 口径：
#   - 只看 ~/.claude/projects/*/*.jsonl 顶层文件；排除路径含 -private-tmp 的目录、前 50 行含 entrypoint=sdk-cli 的无头会话
#   - 只看主会话行（isSidechain 为真的行跳过）
# 输出：events.jsonl（每行一个会话：{f, proj, cwd, t0, ev:[...]}）
# 事件形态（列表，首元素是类型）：
#   ['P', ts, slash_cmds[], text_head]                          真实用户提问（非 tool_result、非 isMeta、非压缩摘要）
#   ['T', ts, name, inp, msg_id, tool_use_id]                    工具调用（inp 是按工具裁剪过的输入摘要）
#   ['D', ts, tool_use_id, plugin, script, check, text_head]     PreToolUse 拦截（tool_result 里的 hook error）
#   ['E', ts, tool_use_id, text_head]                            其它报错结果里与 cwd 丢失有关的（worktree-cwd-recovery 用）
#   ['I', ts, hookEvent, comp, chars, tool_use_id, extra]        hook 注入（additional_context），comp 按正文指纹归属
#   ['B', ts, hookEvent, plugin, script, text_head, tool_use_id] hook_blocking_error / non_blocking_error / cancelled
#   ['S', ts, kind, data]                                        Stop：kind=summary(data=[[cmd_head, ms],...]) / feedback(data=text_head)
#   ['C', ts, trigger]                                           压缩边界
#   ['L', ts, {skill: 0/1/2}]                                    skill 清单：0 不在清单 / 1 只有名字 / 2 带说明
#   ['X', ts, msg_id, feats]                                     助手文字块的机械特征
import glob, os, json, re, sys

OUT = os.path.dirname(os.path.abspath(__file__))
CUT = '2026-10-29T09:00:00'   # 窗口起点（UTC）：晚于 10-29 旧审计抽取时刻（本机时间 16:52 = 08:52Z）
REPO = os.path.abspath(os.path.join(OUT, '..', '..', '..', '..'))
DEVKIT_SKILLS = sorted(os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(p)))) + ':' + os.path.basename(os.path.dirname(p))
                       for p in glob.glob(os.path.join(REPO, 'plugins', '*', 'skills', '*', 'SKILL.md')))
OLD_NS = {}
def aliases(sk):
    ns, short = sk.split(':')
    out = [sk] + [o + ':' + short for o in OLD_NS.get(ns, [])]
    if short == 'discover-unknowns': out += ['discover-unknowns:discover-unknowns', 'devkit-discover-unknowns:discover-unknowns']
    return out

# 注入正文指纹 → 组件
FP = [
    ('# 跨会话通信（devkit-tool', 'tool/session-start'),
    ('# codegraph 已建图仓', 'tool/codegraph-hint'),
    ('# 浏览器自动化（', 'agent-browser/session-start'),
    ('# 交付脚本跨平台（', 'portable-shell/session-start'),
    ('# 终端超链接未启用', 'clickable-paths/hyperlink-check'),
    ('# 文件路径写成可点击链接', 'clickable-paths/clickable-paths'),
    ('# 引用别处的章节要自足', 'readable-citations/readable-citations'),
    ('# token 节用', 'token-saver/session'),
    ('此文件约 ', 'token-saver/read-notice'),
    ('本会话附加"教学洞察"', 'insight/session-start'),
    ('# AI 工作纪律（会话级常驻', 'discipline/working-discipline:SS'),
    ('# AI 工作纪律 · 每轮要点', 'discipline/working-discipline:UPS'),
    ('# 派发账本', 'discipline/dispatch-ledger'),
    ('# 后台子代理状态', 'discipline/compact-agent-status'),
    ('[agent-dispatch]', 'discipline/agent-dispatch:autofill'),
    ('# 串行检索计数', 'discipline/probe-throttle'),
    ('# 文档放哪、怎么起名', 'doc-org/session-start'),
    ('本轮用户写了 ultraverify', 'ultraverify/keyword-trigger'),
]

def comp_of(s):
    s2 = s.lstrip()
    for k, v in FP:
        if s2.startswith(k): return v
    return None

PLUG = re.compile(r'claude-devkit-marketplace/([\w.-]+)/[^/\s"]+/hooks/(?:guards/)?([\w.-]+\.js)')
PLUG2 = re.compile(r'This hook comes from the ([\w.-]+)@([\w.-]+) plugin')
SCRIPT = re.compile(r'hooks/(?:guards/)?([\w.-]+\.(?:js|py|sh))')
CHECK = re.compile(r'check=([\w.-]+)')
SLASH = re.compile(r'<command-name>/?([^<]+)</command-name>')

FENCE = re.compile(r'```.*?```', re.S)
LINK = re.compile(r'\[([^\]\n]{1,300})\]\(((?:file|vscode)://[^)\s]+)\)')
ANYLINK = re.compile(r'\[[^\]\n]{1,300}\]\([^)\s]+\)')
BARE_ABS = re.compile(r'(?<![\w(/])/(?:Users|private|tmp|var|opt)/[^\s`\'"）)\]，。、；：]+')
CODE_PATH = re.compile(r'`([^`\n]{0,200}?\.(?:md|js|ts|tsx|jsx|py|java|json|ya?ml|sh|txt|vue|go|sql|xml|toml|kt|css|html)(?::\d+)?)`')
BARE_REL_LINE = re.compile(r'(?<![\w/`\[(])[\w.-]+(?:/[\w.-]+)*\.(?:md|js|ts|tsx|py|java|json|ya?ml|sh|vue|go|sql|kt)(?::\d+)(?![\w`])')
SECTION = re.compile(r'§\s?\d')
MD_ANCHOR_LINK = re.compile(r'\]\((?![a-z]+:)[^)\s]*\.md#[^)\s]+\)')   # 不含 file:/vscode:/http: 这类带 scheme 的链接
MD_LINK = re.compile(r'\]\((?![a-z]+:)[^)\s]*\.md(?:#[^)\s]*)?\)')
SECT_TITLED = re.compile(r'§\s?\d+(?:\.\d+)*\s?[「（(]?[\u4e00-\u9fffA-Za-z]')

def feats(t):
    f = {'len': len(t)}
    if '★ Insight' in t: f['insight'] = t.count('★ Insight')
    # 2026-12-10 窗口版新增特征（stop-audit 各路打回后的改写、write-guard mermaid 机会）
    n_ai = t.count('AI 理解'); n_nf = t.count('未找到出处') + t.count('未找到定义')
    if n_ai: f['ai_u'] = n_ai
    if n_nf: f['nf'] = n_nf
    if '更正' in t[:300]: f['correct'] = 1
    if '```mermaid' in t: f['mmd'] = t.count('```mermaid')
    if '「' in t: f['quote'] = t.count('「')
    body = FENCE.sub(' ', t)
    links = list(LINK.finditer(body))
    ok = bt = 0
    for m in links:
        if m.start() > 0 and body[m.start() - 1] == '`': bt += 1
        else: ok += 1
    rest = ANYLINK.sub(' ', body)
    rest_nocode = re.sub(r'`[^`\n]*`', ' ', rest)
    bare = len(BARE_ABS.findall(rest_nocode))
    code = len(CODE_PATH.findall(rest))
    rel = len(BARE_REL_LINE.findall(rest_nocode))
    if ok: f['link'] = ok
    if bt: f['link_bt'] = bt
    if bare: f['bare_abs'] = bare
    if code: f['code_path'] = code
    if rel: f['bare_rel'] = rel
    s = len(SECTION.findall(body))
    if s: f['sect'] = s
    st = len(SECT_TITLED.findall(body))
    if st: f['sect_titled'] = st
    a = len(MD_ANCHOR_LINK.findall(body))
    if a: f['md_anchor'] = a
    ml = len(MD_LINK.findall(body))
    if ml: f['md_link'] = ml
    return f

def text_of(c):
    if isinstance(c, str): return c
    if isinstance(c, list): return '\n'.join(text_of(x.get('text', x.get('content', ''))) if isinstance(x, dict) else str(x) for x in c)
    return str(c or '')

def inp_summary(name, i):
    if not isinstance(i, dict): return {}
    if name == 'Bash': return {'cmd': (i.get('command') or '')[:600]}
    if name == 'Read': return {'fp': i.get('file_path'), 'ol': int(i.get('offset') is not None or i.get('limit') is not None)}
    if name in ('Write',):
        c = i.get('content') or ''
        return {'fp': i.get('file_path'), 'n': len(c), 'mdf': feats(c) if str(i.get('file_path', '')).endswith('.md') else None}
    if name in ('Edit', 'MultiEdit'):
        c = i.get('new_string') or ''.join((e.get('new_string') or '') for e in (i.get('edits') or []) if isinstance(e, dict))
        return {'fp': i.get('file_path'), 'n': len(c), 'mdf': feats(c) if str(i.get('file_path', '')).endswith('.md') else None}
    if name in ('Agent', 'Task'):
        return {'name': i.get('name'), 'model': i.get('model'), 'st': i.get('subagent_type'), 'desc': (i.get('description') or '')[:80],
                'bg': i.get('run_in_background')}
    if name == 'Skill': return {'skill': i.get('skill')}
    if name == 'SendMessage': return {'to': str(i.get('to') or i.get('recipient') or i.get('name') or '')[:80]}
    if name in ('Grep', 'Glob'): return {'path': i.get('path'), 'pat': str(i.get('pattern'))[:80]}
    return {}

PLUG3 = re.compile(r'claude-devkit-marketplace/([\w.-]+)/')
def plugin_of(s):
    m = PLUG.search(s)
    if m: return m.group(1), m.group(2)
    m3 = PLUG3.search(s)
    if m3:
        sc = SCRIPT.findall(s); return m3.group(1), (sc[0] if sc else '?')
    m2 = PLUG2.search(s); sc = SCRIPT.findall(s)
    return (m2.group(1) if m2 else '?'), (sc[0] if sc else '?')

def sessions():
    for f in sorted(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl'))):
        if '-private-tmp' in f: continue
        if os.path.getmtime(f) < 1793232000: continue  # 文件最后修改早于 2026-10-29（保守下限；真正过滤在行 ts）
        with open(f, errors='replace') as fh:
            head = [next(fh, '') for _ in range(50)]
        if any('"entrypoint":"sdk-cli"' in l for l in head): continue
        yield f

SKIP_TYPES = ('"type":"api-request-blob"', '"type":"prompt_snapshot"', '"type":"file-history-snapshot"', '"type":"api-request"')
# 2026-12-10 窗口版：fork/resume 的会话文件会原样带着祖先会话的历史行（uuid 相同），按 uuid 全局去重，只保留第一次见到的那条
SEEN = set(); DUP = 0
out = open(os.path.join(OUT, 'events.jsonl'), 'w')
n = 0
for f in sessions():
    ev = []; cwd = None; t0 = None
    for l in open(f, errors='replace'):
        if any(s in l[:400] for s in SKIP_TYPES) and '"attachment"' not in l[:400]: continue
        try: r = json.loads(l)
        except Exception: continue
        if r.get('isSidechain'): continue
        t = r.get('type'); ts = r.get('timestamp') or ''
        if ts and ts < CUT: continue
        _u = r.get('uuid')
        if _u:
            if _u in SEEN: DUP += 1; continue
            SEEN.add(_u)
        if ts and not t0: t0 = ts
        if not cwd and r.get('cwd'): cwd = r['cwd']
        if t == 'queue-operation' and r.get('operation') == 'enqueue':
            qc = r.get('content') or ''
            if isinstance(qc, str) and qc.startswith('<task-notification>') and ('Stop hook feedback' in qc[:200] or '后台事实审查' in qc[:300]):
                ev.append(['S', ts, 'factaudit', qc[:2500], 'o'])
            continue
        if t == 'attachment':
            a = r.get('attachment') or {}
            at = a.get('type') or ''
            if at == 'queued_command':
                qp = a.get('prompt') or ''
                if isinstance(qp, str) and qp.startswith('<task-notification>') and ('Stop hook feedback' in qp[:200] or '后台事实审查' in qp[:300]):
                    ev.append(['S', ts, 'factaudit', qp[:2500], 'q'])
                continue
            if at == 'hook_additional_context':
                c = a.get('content')
                for s in (c if isinstance(c, list) else [c]):
                    if not isinstance(s, str): continue
                    comp = comp_of(s)
                    if comp:
                        extra = s[:3000] if comp == 'discipline/compact-agent-status' else (s[:200] if comp in ('discipline/dispatch-ledger', 'token-saver/read-notice', 'discipline/agent-dispatch:autofill') else None)
                        if comp == 'clickable-paths/clickable-paths':  # 1.8.0 起点名「整条链接外面套反引号」
                            extra = 'v18' if ('不套反引号' in s or '套一层反引号' in s) else 'old'
                        ev.append(['I', ts, a.get('hookEvent'), comp, len(s), a.get('toolUseID'), extra])
            elif at in ('hook_blocking_error', 'hook_non_blocking_error', 'hook_cancelled'):
                s = json.dumps(a, ensure_ascii=False)
                if 'claude-devkit-marketplace' in s or 'stop-audit' in s or '回合末出处审查' in s or 'CLAUDE_PLUGIN_ROOT' in s:
                    p, sc = plugin_of(s)
                    ev.append(['B', ts, a.get('hookEvent'), p, sc, (at + ' ' + text_of(a.get('blockingError') or a.get('stderr') or a.get('content') or ''))[:400], a.get('toolUseID')])
            elif at == 'skill_listing':
                names = a.get('names'); content = a.get('content') or ''
                if isinstance(names, str):
                    try: names = eval(names, {})
                    except Exception: names = []
                names = set(names or [])
                d = {}
                for sk in DEVKIT_SKILLS:
                    d[sk] = 0
                    for al in aliases(sk):
                        if ('- ' + al + ':') in content: d[sk] = 2; break
                        if al in names or ('- ' + al + '\n') in content or content.endswith('- ' + al): d[sk] = 1
                ev.append(['L', ts, d, a.get('skillCount'), bool(a.get('isInitial'))])
            continue
        if t == 'system':
            st = r.get('subtype')
            if st == 'compact_boundary':
                ev.append(['C', ts, (r.get('compactMetadata') or {}).get('trigger')])
            elif st == 'stop_hook_summary':
                infos = [[(h.get('command') or '')[:60], h.get('durationMs')] for h in (r.get('hookInfos') or [])]
                ev.append(['S', ts, 'summary', infos, r.get('preventedContinuation'), r.get('hookErrors')])
            continue
        m = r.get('message') or {}
        if t == 'assistant' and isinstance(m.get('content'), list):
            for b in m['content']:
                if not isinstance(b, dict): continue
                if b.get('type') == 'tool_use':
                    ev.append(['T', ts, b.get('name', '?'), inp_summary(b.get('name'), b.get('input')), m.get('id'), b.get('id')])
                elif b.get('type') == 'text' and b.get('text'):
                    ev.append(['X', ts, m.get('id'), feats(b['text'])])
            continue
        if t == 'user':
            c = m.get('content')
            if isinstance(c, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in c):
                for b in c:
                    if not (isinstance(b, dict) and b.get('type') == 'tool_result'): continue
                    s = text_of(b.get('content'))
                    if re.search(r'(PreToolUse|PostToolUse):\w+ hook', s[:400]) and ('hook error' in s[:400] or 'check=' in s):
                        p, sc = plugin_of(s); ck = CHECK.findall(s)
                        ev.append(['D', ts, b.get('tool_use_id'), p, sc, ck[0] if ck else '', s[:400]])
                    elif b.get('is_error') or 'cwd was reset' in s[:300] or 'Working directory' in s[:300]:
                        if re.search(r'cwd|[Ww]orking directory|No such file or directory', s[:400]):
                            ev.append(['E', ts, b.get('tool_use_id'), s[:300]])
                continue
            if r.get('isCompactSummary'): continue
            s = text_of(c)
            if s.startswith('Stop hook feedback'):
                ev.append(['S', ts, 'feedback', s[:3000]]); continue
            if r.get('isMeta'):
                cmds = SLASH.findall(s)
                if cmds: ev.append(['P', ts, cmds, s[:200], 'meta'])
                continue
            if s.startswith('<task-notification>') and ('Stop hook feedback' in s[:200] or '后台事实审查' in s[:300]):
                ev.append(['S', ts, 'factaudit', s[:2500], 'u']); continue
            if s.startswith('<task-notification>') or s.startswith('<local-command'): continue
            ev.append(['P', ts, SLASH.findall(s), s[:200]])
    if any(e[0] in ('P', 'T') for e in ev):
        out.write(json.dumps({'f': f, 'proj': f.split('/projects/')[1].split('/')[0], 'cwd': cwd, 't0': t0, 'ev': ev}, ensure_ascii=False) + '\n')
        n += 1
print('sessions written', n, '去重丢弃的重复记录行', DUP)
