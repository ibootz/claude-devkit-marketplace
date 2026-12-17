"""看板与单元汇总的数据层（07 §21 Q2-a、Q4-a；取值见 07 §23）。

一份数据，三处用：`dd board --format json` 直接输出；views/board.html 内联同一份 JSON 并据此画图；
views/units/*.md（unitviews.py）按同一份单元汇总写正文。阻塞状态与卡点链一律取 analysis.unit_states、
卡点表一律取 analysis.leverage，本模块不另算。

确定性：只读数据，不读当前时刻；单元与对象按 ID 或 created、同刻按 ID 排序；同样的数据生成两次，字节相同。
"""
import html as htmllib
import json
import posixpath

from . import analysis
from .graph import Graph, disposition, is_closed, sorted_objs, status
from .schema import TYPE_LABEL

UNITS_DIR = 'units'
UNATTACHED_FILE = '未归属.md'
HTML_NAME = 'board.html'

# 颜色键 -> (图例名, 填充, 描边, 是否虚线)
COLORS = {
    'red': ('直接被卡（停住）', '#fbbcbc', '#c81e1e', False),
    'orange': ('待负责人拍板（等你）', '#fdd9a0', '#d97706', False),
    'yellow': ('间接被卡', '#fdf3a7', '#ca8a04', False),
    'blue': ('等待上游单元', '#cfe8fc', '#2563eb', False),
    'green': ('可推进', '#bbf7d0', '#16a34a', False),
    'gray': ('已交接', '#d1d5db', '#6b7280', False),
    'dashed': ('暂缓或作废', '#f3f4f6', '#9ca3af', True),
}
REL_BLOCK, REL_ABOUT = '直接卡住', '关联'


# ---------- 对象条目 ----------

def who(o):
    """待谁处理：事项、关键假设取负责人；错位取 owed（空数组为已处置）；对外诉求取对象方。"""
    t = o.get('type')
    if t == 'mismatch':
        owed = o.get('owed')
        if isinstance(owed, list):
            return '、'.join(str(x) for x in owed) if owed else ''
        return '未写 owed'
    if t == 'request':
        return o.get('target') if isinstance(o.get('target'), str) else '未写对象方'
    return o.get('owner') if isinstance(o.get('owner'), str) else ''


def entry(space, oid, **extra):
    """一个对象的条目：id、标题、类型、状态、待谁处理，path 是相对空间根的链接目标。"""
    from . import views
    o = space.objects.get(oid) or {}
    d = {'id': oid, 'title': o.get('title'), 'type': o.get('type'),
         'type_label': TYPE_LABEL.get(o.get('type'), ''),
         'status': status(o) or disposition(o) or '', 'who': who(o) if o else '',
         'path': views.target(o, space.root, '.') if o else ''}
    d.update(extra)
    return d


def unit_files(space):
    """{单元 ID: units/ 下的文件名}。沿用单元正文的文件名（design/<ID>-<标题>.md 取末段）；
    没有正文路径、与未归属视图重名或与别的单元重名时退回 <ID>.md。"""
    names, count = {}, {}
    for uid in sorted(u for u, o in space.objects.items() if o.get('type') == 'unit'):
        b = space.objects[uid].get('body')
        fn = posixpath.basename(b.replace('\\', '/')) if isinstance(b, str) and b else ''
        if not fn.endswith('.md') or fn == UNATTACHED_FILE:
            fn = f'{uid}.md'
        names[uid] = fn
        count[fn] = count.get(fn, 0) + 1
    return {u: (fn if count[fn] == 1 else f'{u}.md') for u, fn in names.items()}


# ---------- 单元汇总（Q4-a） ----------

def _pending_decision(space, o):
    return o.get('type') == 'issue' and o.get('grade') == '拍板级' and status(o) == '待答'


def unit_summary(space, g, st, uid):
    """单元汇总：依据、指向它的对象、过程记录、依赖双向、阻塞状态与卡点链。"""
    out = g.out_.get(uid, [])
    basis = {}
    for e in out:
        if e.rel in ('relies_on', 'decided_by', 'assumes') and e.dst in space.objects:
            basis.setdefault(e.dst, e.rel)
    pointing = {}
    for e in g.in_.get(uid, []):
        s = space.objects.get(e.src)
        if e.rel in ('blocks', 'about') and s and s.get('type') in ('issue', 'mismatch', 'assumption', 'request'):
            if e.rel == 'blocks' or e.src not in pointing:
                pointing[e.src] = e.rel
    records = sorted({e.src for e in g.in_.get(uid, [])
                      if e.rel == 'absorbed_into' and (space.objects.get(e.src) or {}).get('type') == 'record'})
    deps = sorted({e.dst for e in out if e.rel == 'depends_on' and e.dst in space.objects})
    dependents = sorted({e.src for e in g.in_.get(uid, []) if e.rel == 'depends_on' and e.src in space.objects})
    key = lambda i: (analysis.created_key(space.objects[i]))
    s = st[uid]
    return {
        # 依据里的 AI 暂定拍板（单元 decided_by 加约束它的契约 decided_by），08 §24 Q6-a；节点上的「暂定 N」取它的长度
        'provisional': [entry(space, i, advice=space.objects[i].get('advice')) for i in analysis.unit_provisional(space, g, uid)],
        'basis': [entry(space, i, rel=basis[i]) for i in sorted(basis, key=key)],
        'pointing': [entry(space, i, rel=REL_BLOCK if pointing[i] == 'blocks' else REL_ABOUT,
                           open=pointing[i] == 'blocks' and not is_closed(space.objects[i]))
                     for i in sorted(pointing, key=key)],
        'records': [entry(space, i) for i in sorted(records, key=key)],
        'depends_on': [entry(space, i) for i in deps],
        'depended_by': [entry(space, i) for i in dependents],
        'state': s['state'],
        'blockers': [entry(space, i) for i in s['blockers']],
        'via': [{'path': v['path'], 'blockers': [entry(space, i) for i in v['blockers']]} for v in s['via']],
        'waiting_on': [entry(space, i) for i in s['waiting_on']],
    }


def unattached(space, g):
    """不挂任何单元的事项、错位、对外诉求、关键假设。
    事项、错位、诉求：没有指向单元的 blocks 或 about；关键假设：与单元之间没有 blocks、about、assumes 任一连线。"""
    def to_unit(oid):
        return any(e.rel in ('blocks', 'about') and (space.objects.get(e.dst) or {}).get('type') == 'unit'
                   for e in g.out_.get(oid, []))

    def assumed(oid):
        return any(e.rel == 'assumes' and (space.objects.get(e.src) or {}).get('type') == 'unit'
                   for e in g.in_.get(oid, []))

    out = {}
    for t, label in (('issue', 'issues'), ('mismatch', 'mismatches'), ('request', 'requests'), ('assumption', 'assumptions')):
        rows = []
        for o in sorted_objs(x for x in space.objects.values() if x.get('type') == t):
            if not to_unit(o['id']) and not (t == 'assumption' and assumed(o['id'])):
                rows.append(entry(space, o['id'], closed=is_closed(o)))
        out[label] = rows
    return out


# ---------- 看板数据 ----------

def _color(space, u, s):
    """阻塞状态 -> 颜色键。直接被卡：卡点全是待答的拍板级事项（只等负责人）为橙，其余为红。"""
    st = s['state']
    if st == analysis.BLOCK_DIRECT:
        return 'orange' if all(_pending_decision(space, space.objects[b]) for b in s['blockers']) else 'red'
    return {analysis.BLOCK_INDIRECT: 'yellow', analysis.BLOCK_WAITING: 'blue', analysis.BLOCK_READY: 'green',
            '已交接': 'gray', '暂缓': 'dashed', '作废': 'dashed'}.get(st, 'green')


def _layers(ids, deps):
    """拓扑分层：无依赖的在第 0 层（最上），其余 = 1 + 依赖的最大层。成环时（check 会报）环上节点按 0 兜底。"""
    memo = {}

    def lv(u, stack):
        if u in memo:
            return memo[u]
        if u in stack:
            return 0
        stack.add(u)
        r = 1 + max((lv(d, stack) for d in deps[u]), default=-1)
        stack.discard(u)
        memo[u] = r
        return r

    return {u: lv(u, set()) for u in ids}


def build(space, g=None):
    g = g or Graph(space)
    st = analysis.unit_states(space, g)
    files = unit_files(space)
    ids = sorted(st)
    deps = {u: sorted({e.dst for e in g.out_.get(u, []) if e.rel == 'depends_on' and e.dst in st}) for u in ids}
    layer = _layers(ids, deps)
    nodes = []
    for u in ids:
        o = space.objects[u]
        c = _color(space, u, st[u])
        nodes.append(dict(entry(space, u), owner=o.get('owner'), parent=o.get('parent'),
                          file=f'{UNITS_DIR}/{files[u]}', color=c, color_label=COLORS[c][0], layer=layer[u],
                          **unit_summary(space, g, st, u)))
    layers = {}
    for u in ids:
        layers.setdefault(layer[u], []).append(u)
    blockers = []
    for x in analysis.leverage(space, g):
        blockers.append(dict(entry(space, x['id']), count=x['count'], direct=x['blocks'], indirect=x['indirect']))
    legend = [{'color': k, 'label': v[0], 'count': sum(1 for n in nodes if n['color'] == k)}
              for k, v in COLORS.items()]
    sp = space.space_obj or {}
    prov = [dict(entry(space, x['id'], advice=x['advice'], decider=x['decider']), units=x['units'])
            for x in analysis.provisional_decisions(space, g)]
    return {'space': {'id': sp.get('id'), 'title': sp.get('title'), 'autonomy': analysis.autonomy_of(space)},
            'units': nodes, 'provisional': prov,
            'edges': [{'from': u, 'to': d} for u in ids for d in deps[u]],
            'layers': [layers[k] for k in sorted(layers)], 'blockers': blockers, 'legend': legend,
            'unattached': unattached(space, g)}


# ---------- HTML ----------

NW, NH, GX, GY, MG = 190, 46, 52, 64, 16
CSS = """
body{font:14px/1.5 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;margin:16px;color:#1f2937}
h1{font-size:18px;margin:0 0 4px}h2{font-size:15px;margin:12px 0 6px}
.note{color:#6b7280;font-size:12px;margin:0 0 10px}
.cols{display:flex;gap:20px;align-items:flex-start}.left{flex:3;min-width:0}.right{flex:2;min-width:0}
.graph{overflow:auto;border:1px solid #e5e7eb;border-radius:6px;padding:4px;background:#fff}
.legend span{display:inline-block;margin:2px 10px 2px 0;font-size:12px}
.legend i{display:inline-block;width:14px;height:10px;border:2px solid;margin-right:4px;vertical-align:middle}
.node{cursor:pointer}.node.sel rect.box{stroke-width:3.5}
table{border-collapse:collapse;width:100%;font-size:12px}th,td{border:1px solid #e5e7eb;padding:3px 6px;text-align:left;vertical-align:top}
th{background:#f9fafb}.u{color:#2563eb;cursor:pointer;margin-right:6px;white-space:nowrap}
#detail{margin-top:10px;border:1px solid #e5e7eb;border-radius:6px;padding:8px 12px;min-height:40px}
#detail h3{margin:0 0 4px;font-size:15px}#detail h4{margin:8px 0 2px;font-size:13px}#detail ul{margin:0;padding-left:20px}
.tag{font-size:11px;color:#6b7280}
"""
JS = """
(function(){
var D=JSON.parse(document.getElementById('board-data').textContent),U={};
D.units.forEach(function(u){U[u.id]=u;});
function el(t,x,c){var e=document.createElement(t);if(x!=null)e.textContent=x;if(c)e.className=c;return e;}
function lab(o){return (o.title||'')+'('+o.id+')';}
function ref(o){var a=el('a',lab(o));if(o.path)a.setAttribute('href','../'+o.path);return a;}
function meta(o){var m=[o.type_label,o.rel,o.status,o.who?'待：'+o.who:''].filter(Boolean).join(' · ');return el('span',m?'　'+m:'','tag');}
function sec(box,title,list,f){box.appendChild(el('h4',title+'（'+list.length+'）'));
 if(!list.length){box.appendChild(el('div','（无）','tag'));return;}
 var ul=el('ul');list.forEach(function(x){var li=el('li');f(li,x);ul.appendChild(li);});box.appendChild(ul);}
function line(li,o){li.appendChild(ref(o));li.appendChild(meta(o));}
function uref(li,o){var u=U[o.id]||o,a=el('a',lab(u));if(U[o.id])a.setAttribute('href',U[o.id].file);li.appendChild(a);li.appendChild(el('span','　'+(U[o.id]?U[o.id].state:''),'tag'));}
function show(id){var u=U[id];if(!u)return;var b=document.getElementById('detail');b.textContent='';
 document.querySelectorAll('.node.sel').forEach(function(n){n.classList.remove('sel');});
 var n=document.querySelector('.node[data-u="'+id+'"]');if(n)n.classList.add('sel');
 var h=el('h3',lab(u));b.appendChild(h);
 var p=el('div','单元状态：'+u.status+'　阻塞状态：'+u.state+'　负责人：'+(u.owner||'—')+'　');
 var a=el('a','单元视图');a.setAttribute('href',u.file);p.appendChild(a);b.appendChild(p);
 if(u.blockers.length)sec(b,'直接卡点',u.blockers,line);
 if(u.via.length)sec(b,'间接卡点链',u.via,function(li,v){li.appendChild(el('span',v.path.map(function(i){return U[i]?lab(U[i]):i;}).join(' → ')+' ｜卡点：'));
  v.blockers.forEach(function(o,i){if(i)li.appendChild(el('span','、'));li.appendChild(ref(o));});});
 if(u.waiting_on.length)sec(b,'等待上游单元',u.waiting_on,uref);
 if(u.provisional.length)sec(b,'依据里的 AI 暂定拍板（交接门禁不放行）',u.provisional,line);
 sec(b,'依据的事实、拍板、假设',u.basis,line);
 sec(b,'指向它的事项、错位、诉求、假设',u.pointing,line);
 sec(b,'吸收进它的过程记录',u.records,line);
 sec(b,'依赖的单元',u.depends_on,uref);
 sec(b,'依赖它的单元',u.depended_by,uref);}
document.querySelectorAll('[data-u]').forEach(function(e){e.addEventListener('click',function(){show(e.getAttribute('data-u'));});});
})();
"""


def _e(s):
    return htmllib.escape('' if s is None else str(s), quote=True)


def _short(s, n=13):
    s = s or ''
    return s if len(s) <= n else s[:n] + '…'


def _svg(data):
    layers = data['layers']
    if not layers:
        return '<p class="note">（无设计单元）</p>'
    widest = max(len(x) for x in layers)
    wmax = widest * NW + (widest - 1) * GX
    width = wmax + 2 * MG + 44
    height = len(layers) * NH + (len(layers) - 1) * GY + 2 * MG
    pos = {}
    for i, ids in enumerate(layers):
        w = len(ids) * NW + (len(ids) - 1) * GX
        x0 = MG + (wmax - w) // 2
        for k, u in enumerate(ids):
            pos[u] = (x0 + k * (NW + GX), MG + i * (NH + GY))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
           '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
           '<path d="M0,0 L10,5 L0,10 z" fill="#6b7280"/></marker></defs>']
    for e in data['edges']:
        (x1, y1), (x2, y2) = pos[e['from']], pos[e['to']]
        a, b = x1 + NW // 2, x2 + NW // 2
        out.append(f'<path d="M{a},{y1} C{a},{y1 - 30} {b},{y2 + NH + 30} {b},{y2 + NH}" fill="none" '
                   f'stroke="#6b7280" stroke-width="1.3" marker-end="url(#ar)"/>')
    for n in data['units']:
        x, y = pos[n['id']]
        _, fill, stroke, dash = COLORS[n['color']]
        dash_attr = ' stroke-dasharray="5 3"' if dash else ''
        tip = f'{n["title"]}({n["id"]})：{n["status"]}，{n["state"]}'
        out.append(f'<g class="node" data-u="{_e(n["id"])}"><title>{_e(tip)}</title>'
                   f'<rect class="box" x="{x}" y="{y}" width="{NW}" height="{NH}" rx="6" fill="{fill}" stroke="{stroke}" '
                   f'stroke-width="2"{dash_attr}/>'
                   f'<text x="{x + 8}" y="{y + 19}" font-size="13">{_e(_short(n["title"]))}</text>'
                   f'<text x="{x + 8}" y="{y + 37}" font-size="11" fill="#6b7280">{_e(n["id"])} · {_e(n["status"])}</text>')
        if n['blockers']:
            names = '；'.join(f'{b["title"]}({b["id"]})' for b in n['blockers'])
            out.append(f'<g><title>{_e("直接卡点：" + names)}</title>'
                       f'<rect x="{x + NW + 4}" y="{y + NH // 2 - 9}" width="36" height="18" rx="4" '
                       f'fill="#fff" stroke="{stroke}" stroke-width="1.5"/>'
                       f'<text x="{x + NW + 22}" y="{y + NH // 2 + 4}" font-size="11" text-anchor="middle">卡{len(n["blockers"])}</text></g>')
        if n['provisional']:
            names = '；'.join(f'{b["title"]}({b["id"]})' for b in n['provisional'])
            out.append(f'<g><title>{_e("依据里的 AI 暂定拍板：" + names)}</title>'
                       f'<rect x="{x + NW - 52}" y="{y - 9}" width="56" height="18" rx="4" '
                       f'fill="#f5f3ff" stroke="#7c3aed" stroke-width="1.5"/>'
                       f'<text x="{x + NW - 24}" y="{y + 4}" font-size="11" text-anchor="middle" fill="#5b21b6">暂定 {len(n["provisional"])}</text></g>')
        out.append('</g>')
    out.append('</svg>')
    return ''.join(out)


def _table(data):
    if not data['blockers']:
        return '<p class="note">（当前没有未处置、且卡住单元的卡点）</p>'
    byid = {n['id']: n for n in data['units']}
    unit = lambda i: f'<span class="u" data-u="{_e(i)}">{_e(byid[i]["title"] if i in byid else "")}({_e(i)})</span>'
    rows = ['<table><tr><th>卡点</th><th>类型</th><th>状态</th><th>待谁处理</th><th>卡住的单元</th></tr>']
    for b in data['blockers']:
        href = '../' + b['path']
        cell = (f'<b>直接 {len(b["direct"])}</b>：' + ''.join(unit(i) for i in b['direct'])
                + (f'<br><b>间接 {len(b["indirect"])}</b>：' + ''.join(unit(i) for i in b['indirect']) if b['indirect'] else ''))
        rows.append(f'<tr><td><a href="{_e(href)}">{_e(b["title"])}({_e(b["id"])})</a></td><td>{_e(b["type_label"])}</td>'
                    f'<td>{_e(b["status"])}</td><td>{_e(b["who"])}</td><td>{cell}</td></tr>')
    rows.append('</table>')
    return ''.join(rows)


def _prov_table(data):
    if not data['provisional']:
        return ''
    byid = {n['id']: n for n in data['units']}
    unit = lambda i: f'<span class="u" data-u="{_e(i)}">{_e(byid[i]["title"] if i in byid else "")}({_e(i)})</span>'
    rows = ['<h2>AI 暂定拍板（待负责人确认或推翻）</h2>',
            '<table><tr><th>拍板</th><th>建议来源</th><th>置信度</th><th>依赖它的单元</th></tr>']
    for b in data['provisional']:
        a = b['advice'] or {}
        rows.append(f'<tr><td><a href="{_e("../" + b["path"])}">{_e(b["title"])}({_e(b["id"])})</a></td>'
                    f'<td>{_e(a.get("source"))}</td><td>{_e(a.get("confidence"))}</td>'
                    f'<td>{"".join(unit(i) for i in b["units"]) or "（无）"}</td></tr>')
    rows.append('</table>')
    return ''.join(rows)


def render_html(space, data=None):
    data = data or build(space)
    sp = data['space']
    title = f'{sp.get("title") or ""}({sp.get("id") or ""}) 单元看板'
    legend = ''.join(f'<span><i style="background:{COLORS[x["color"]][1]};border-color:{COLORS[x["color"]][2]};'
                     f'border-style:{"dashed" if COLORS[x["color"]][3] else "solid"}"></i>{_e(x["label"])} {x["count"]}</span>'
                     for x in data['legend'])
    blob = json.dumps(data, ensure_ascii=False, sort_keys=True).replace('</', '<\\/')
    from .views import NOTICE
    return '\n'.join([
        '<!DOCTYPE html>', f'<!-- {NOTICE} -->',
        '<html lang="zh-CN"><head><meta charset="utf-8">', f'<title>{_e(title)}</title>', f'<style>{CSS}</style></head><body>',
        f'<h1>{_e(title)}</h1>',
        '<p class="note">被依赖的单元在上，箭头指向它依赖的单元；点单元节点看汇总。本文件由脚本生成，勿手改。'
        '<a href="README.md">返回视图索引</a></p>',
        '<div class="cols"><div class="left"><h2>单元依赖图</h2>', f'<div class="legend">{legend}</div>',
        f'<div class="graph">{_svg(data)}</div>', '<div id="detail"><span class="tag">点上方单元节点，或右侧表里的单元，展开汇总。</span></div></div>',
        f'<div class="right"><h2>卡点表（按卡住单元数降序）</h2>{_table(data)}{_prov_table(data)}</div></div>',
        f'<script id="board-data" type="application/json">{blob}</script>', f'<script>{JS}</script>', '</body></html>', ''])
