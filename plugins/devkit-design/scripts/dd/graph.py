"""引用图：把对象之间的全部指向并成一张有向图，供 impact / stale / coverage / brief / render / graph 共用。

边的五种来源（02 §4「脚本据此建图」；正文 [[ID]] 「并入同一张图」；conditions 见 05 §15）：
- refs：rel 取 02 §4 表的值；
- basis：rel 记为 basis；
- 存 ID 的专有字段（upstream、snapshot、parent、split_from、units、left_to_impl、terms）：rel 记为字段名；
- 设计单元 conditions 每项的 fact（有条件交接三项，05 §15）：rel 记为 conditions，via 为 field:conditions；
- 设计单元与过程记录的正文里的 [[ID]]：rel 记为 mentions，发出方是 body 指向该正文的对象。
  没有对象认领的正文（check 报 BODY_ORPHAN）不进图。

每条边是 Edge(src, dst, rel, via)。via 说明边从哪来：refs / basis / field:<字段> / <正文路径>:<行号>。

影响流向（FLOW，02 只给了 rel 的含义，流向是推定，见 04 §10）：
- 'back'：dst 变了波及 src（src 依赖 dst），如 relies_on、depends_on、covers、amends、basis、mentions、conditions、全部 ID 字段；
- 'fwd'：src 变了波及 dst，如 blocks（假设推翻 → 被阻塞的单元）、absorbed_into、raises；
- 'both'：binds（契约与它约束的单元互相牵连）。

本模块只读，不做校验；数据被手改坏时跳过形状不对的条目，不抛异常。
"""
import os
from collections import namedtuple
from datetime import datetime, timezone

from . import body as bodymod
from . import ids as idsmod
from .schema import BODY_DIR, MACHINES, SPECIFIC
from .validate import parse_dt

Edge = namedtuple('Edge', 'src dst rel via')

FLOW = {
    'covers': 'back', 'relies_on': 'back', 'assumes': 'back', 'decided_by': 'back',
    'binds': 'both', 'blocks': 'fwd', 'corrects': 'back', 'amends': 'back', 'supersedes': 'back',
    'absorbed_into': 'fwd', 'raises': 'fwd', 'about': 'back',
    'basis': 'back', 'mentions': 'back',
    'depends_on': 'back',   # 被依赖的单元变了，依赖方受波及（07 §21 Q1-a）
    'conditions': 'back',   # 单元 conditions 里的事实：与 relies_on 同向（05 §15）
}
# 存 ID 的专有字段，一律 'back'（持有方依赖被指向方）
ID_FIELDS = sorted({k for t, fs in SPECIFIC.items() for k, spec in fs.items()
                    if isinstance(spec, tuple) and spec[0] in ('ref', 'reflist')})
FLOW.update({f: 'back' for f in ID_FIELDS})

# ---------- 对象状态的判定（stale / clock / brief / render 共用）----------

# 作废类状态：对象自身已不再成立。依赖它的对象「依据失效」；它自己不再被要求跟进。
DEAD = {
    'unit': {'作废'}, 'decision': {'被修正', '已撤题'},
    'assumption': {'已推翻', '条件失效'}, 'record': {'作废'},
}
# 已结：时钟不再计、阻塞视为已解除。
#   有状态机的类：终态，加 关键假设 已证实。
#   错位、对外诉求没有状态机，只看可选字段，取最保守口径（见 04 §10）：
#     错位 owed 写成空数组 [] 才算已处置（没写 owed = 仍欠确认）；
#     对外诉求 landed 为 true 才算已处置。
#   临时绕行、其余无状态机的类：永不视为已结。


def status(o):
    s = o.get('status')
    return s if isinstance(s, str) else None


def is_dead(o):
    return status(o) in DEAD.get(o.get('type'), set())


def is_closed(o):
    t, s = o.get('type'), status(o)
    m = MACHINES.get(t)
    if m is not None:
        return s in m['terminal'] or (t == 'assumption' and s == '已证实')
    if t == 'mismatch':
        return o.get('owed') == []
    if t == 'request':
        return o.get('landed') is True
    return False


def disposition(o):
    """错位、对外诉求的派生分组名（视图「按状态分组」用；这两类没有 status）。"""
    t = o.get('type')
    if t == 'mismatch':
        owed = o.get('owed')
        if owed == []:
            return '已处置（owed 为空）'
        return '仍欠确认' if isinstance(owed, list) else '未写 owed（按仍欠确认处理）'
    if t == 'request':
        if o.get('landed') is True:
            return '已落地'
        if isinstance(o.get('outcome'), str):
            return f'有答复：{o["outcome"]}'
        return '已发出待答复' if o.get('sent') is True else '未发出'
    return None


# ---------- 排序与时刻 ----------

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def created_key(o):
    """02 §8 Q1：列表按 created 排序；created 坏了排最前，同刻按 ID。"""
    return (parse_dt(o.get('created')) or _EPOCH, str(o.get('id')))


def sorted_objs(objs):
    return sorted(objs, key=created_key)


# ---------- 建图 ----------

def _safe_body(root, rel):
    if not isinstance(rel, str):
        return None
    norm = os.path.normpath(rel).replace(os.sep, '/')
    if os.path.isabs(rel) or norm.startswith('..'):
        return None
    p = os.path.join(root, norm)
    return p if os.path.isfile(p) else None


class Graph:
    """edges 按 (src, 来源顺序) 稳定排序；out_ / in_ 为 id -> [Edge]。"""

    def __init__(self, space):
        self.space = space
        self.objects = space.objects
        self.edges = []
        for oid in sorted(self.objects):
            self.edges += self._edges_of(oid, self.objects[oid])
        self.out_, self.in_ = {}, {}
        for e in self.edges:
            self.out_.setdefault(e.src, []).append(e)
            self.in_.setdefault(e.dst, []).append(e)

    def _edges_of(self, oid, o):
        out = []
        refs = o.get('refs')
        for r in refs if isinstance(refs, list) else []:
            if isinstance(r, dict) and isinstance(r.get('rel'), str) and isinstance(r.get('to'), str):
                out.append(Edge(oid, r['to'], r['rel'], 'refs'))
        basis = o.get('basis')
        for b in basis if isinstance(basis, list) else []:
            if idsmod.is_id(b):
                out.append(Edge(oid, b, 'basis', 'basis'))
        for f in ID_FIELDS:
            v = o.get(f)
            vals = v if isinstance(v, list) else [v]
            for x in vals:
                if isinstance(x, str) and idsmod.is_id(x):
                    out.append(Edge(oid, x, f, 'field:' + f))
        conds = o.get('conditions') if o.get('type') == 'unit' else None
        seen_c = set()
        for c in conds if isinstance(conds, list) else []:
            x = c.get('fact') if isinstance(c, dict) else None
            if isinstance(x, str) and idsmod.is_id(x) and x not in seen_c:
                seen_c.add(x)
                out.append(Edge(oid, x, 'conditions', 'field:conditions'))
        if o.get('type') in BODY_DIR:
            p = _safe_body(self.space.root, o.get('body'))
            if p:
                with open(p, encoding='utf-8') as fh:
                    text = fh.read()
                seen = set()
                for line, inner in bodymod.refs(text):
                    if idsmod.is_id(inner) and inner != oid and inner not in seen:
                        seen.add(inner)
                        out.append(Edge(oid, inner, 'mentions', f'{o["body"]}:{line}'))
        return out

    def exists(self, oid):
        return oid in self.objects

    def dependents(self, oid):
        """oid 变了会直接波及的对象：[(受影响 ID, Edge)]，按 ID 排序。"""
        out = []
        for e in self.in_.get(oid, []):
            if FLOW.get(e.rel) in ('back', 'both'):
                out.append((e.src, e))
        for e in self.out_.get(oid, []):
            if FLOW.get(e.rel) in ('fwd', 'both'):
                out.append((e.dst, e))
        return sorted(out, key=lambda x: (x[0], x[1].rel, x[1].via))

    def dependencies(self):
        """全部「A 依赖 B」：[(A, B, Edge)]，供依据过时 / 依据失效逐条判。"""
        out = []
        for e in self.edges:
            f = FLOW.get(e.rel)
            if f in ('back', 'both'):
                out.append((e.src, e.dst, e))
            if f in ('fwd', 'both'):
                out.append((e.dst, e.src, e))
        return out


def label(o, oid=None):
    """「标题(ID)」。对象不存在时写「不存在(ID)」。"""
    if o is None:
        return f'不存在({oid})'
    return f'{o.get("title")}({o.get("id")})'
