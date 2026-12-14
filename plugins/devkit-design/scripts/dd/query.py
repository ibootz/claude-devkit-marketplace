"""查询：show / list / graph。只读，数据被手改坏时照常运行。"""
from .analysis import AnalysisError
from .graph import FLOW, Graph, created_key, status
from .schema import TYPES


def _edge_row(space, e, other):
    o = space.objects.get(other)
    return {'rel': e.rel, 'id': other, 'via': e.via, 'exists': o is not None,
            'title': (o or {}).get('title'), 'type': (o or {}).get('type'), 'status': status(o or {})}


def show(space, oid):
    o = space.objects.get(oid)
    if o is None:
        raise AnalysisError('NOT_FOUND', oid, f'空间里没有 {oid}；用 list 查 ID')
    g = Graph(space)
    out = [_edge_row(space, e, e.dst) for e in g.out_.get(oid, [])]
    inc = [_edge_row(space, e, e.src) for e in g.in_.get(oid, [])]
    key = lambda r: (r['rel'], r['id'], r['via'])
    return {'object': o, 'outgoing': sorted(out, key=key), 'incoming': sorted(inc, key=key),
            'affects': [x for x, _ in g.dependents(oid) if x in space.objects]}


def list_objects(space, types=None, statuses=None, owner=None, grep=None):
    bad = [t for t in types or [] if t not in TYPES]
    if bad:
        raise AnalysisError('USAGE', ','.join(bad), f'--type 取值应为 {", ".join(TYPES)} 之一')
    rows = []
    for o in sorted(space.objects.values(), key=created_key):
        if types and o.get('type') not in types:
            continue
        if statuses and status(o) not in statuses:
            continue
        if owner and o.get('owner') != owner:
            continue
        if grep and grep not in str(o.get('title', '')):
            continue
        rows.append({'id': o.get('id'), 'type': o.get('type'), 'title': o.get('title'),
                     'status': status(o), 'owner': o.get('owner'), 'created': o.get('created')})
    return rows


def graph_json(space):
    g = Graph(space)
    nodes = [{'id': oid, 'type': o.get('type'), 'title': o.get('title'), 'status': status(o), 'missing': False}
             for oid, o in sorted(space.objects.items())]
    missing = sorted({e.dst for e in g.edges if e.dst not in space.objects})
    nodes += [{'id': m, 'type': None, 'title': None, 'status': None, 'missing': True} for m in missing]
    edges = [{'from': e.src, 'to': e.dst, 'rel': e.rel, 'via': e.via, 'flow': FLOW.get(e.rel),
              'missing': e.dst not in space.objects}
             for e in sorted(g.edges, key=lambda e: (e.src, e.dst, e.rel, e.via))]
    return {'nodes': nodes, 'edges': edges}


def _esc(s):
    return str(s).replace('\\', '\\\\').replace('"', '\\"').replace('\r', ' ').replace('\n', ' ')


def _dq(s):
    return '"' + _esc(s) + '"'


def graph_dot(space):
    data = graph_json(space)
    lines = ['digraph dd {', '  rankdir=LR;', '  node [shape=box, fontname="sans-serif"];']
    for n in data['nodes']:
        if n['missing']:
            lines.append(f'  {_dq(n["id"])} [label={_dq("不存在 " + n["id"])}, style=dashed, color=red];')
        else:
            # \n 是 dot 标签里的换行转义，标题本身的引号、反斜杠、换行先转义
            lab = '"' + _esc(n['title']) + '\\n' + _esc(n['id']) + \
                  (' [' + _esc(n['status']) + ']' if n['status'] else '') + '"'
            lines.append(f'  {_dq(n["id"])} [label={lab}];')
    for e in data['edges']:
        attrs = f'label={_dq(e["rel"])}' + (', style=dashed, color=red' if e['missing'] else '')
        lines.append(f'  {_dq(e["from"])} -> {_dq(e["to"])} [{attrs}];')
    lines.append('}')
    return '\n'.join(lines) + '\n'

