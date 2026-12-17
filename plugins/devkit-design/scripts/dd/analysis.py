"""分析：impact / stale / coverage / clock / brief。全部只读，输入一个 Space 与它的 Graph。

数据层被手改坏时照常运行（跳过形状不对的条目），因为断链这类问题恰恰只在坏数据上出现。
各判定口径的出处与推定见 docs/devkit-design/02-数据与脚本规格.md §10。
"""
import os
from collections import deque
from datetime import date, datetime, time, timedelta

from .graph import DEAD, Graph, created_key, is_closed, is_dead, label, sorted_objs, status
from .schema import PROVISIONAL, TYPE_LABEL
from .validate import DATE_RE, autonomy_of, parse_dt

STALE_KINDS = [
    ('BASIS_OUTDATED', '依据过时'),
    ('BASIS_INVALID', '依据失效'),
    ('BROKEN_LINK', '断链'),
    ('ORPHAN', '孤儿'),
    ('STATE_CONFLICT', '状态矛盾'),
]
KIND_LABEL = dict(STALE_KINDS)
# 血统边：设计上就指向旧对象，旧对象作废或被修正是常态，不算「依据失效」
LINEAGE_RELS = {'corrects', 'amends', 'supersedes', 'split_from'}  # amends 见 05 §14


class AnalysisError(Exception):
    def __init__(self, code, where, message):
        super().__init__(message)
        self.problem = {'code': code, 'where': where, 'message': message}


def _obj(space, oid):
    return space.objects.get(oid)


def _brief_obj(space, oid):
    o = _obj(space, oid) or {}
    return {'id': oid, 'title': o.get('title'), 'type': o.get('type'), 'status': status(o)}


def _step_text(space, e):
    return f'{label(_obj(space, e.src), e.src)} {e.rel} {label(_obj(space, e.dst), e.dst)}'


# ---------- impact ----------

def impact(space, oid, graph=None):
    """沿影响流向做广度优先遍历，已访问集合防环。每个受影响对象只出现一次，取最短路径。"""
    if oid not in space.objects:
        raise AnalysisError('NOT_FOUND', oid, f'空间里没有 {oid}')
    g = graph or Graph(space)
    seen = {oid}
    queue = deque([(oid, [])])
    out, revisits = [], 0
    while queue:
        cur, path = queue.popleft()
        for dep, e in g.dependents(cur):
            if dep not in space.objects:
                continue  # 断链由 stale 报
            if dep in seen:
                revisits += 1
                continue
            seen.add(dep)
            step = {'from': e.src, 'rel': e.rel, 'to': e.dst, 'via': e.via}
            p = path + [step]
            item = _brief_obj(space, dep)
            item.update(level=len(p), path=p,
                        path_text=' ← '.join([label(_obj(space, oid), oid)] +
                                             [f'{label(_obj(space, x["affected"]), x["affected"])}（{x["text"]}）'
                                              for x in _path_view(space, oid, p)]))
            out.append(item)
            queue.append((dep, p))
    out.sort(key=lambda x: (x['level'], x['id']))
    return {'root': _brief_obj(space, oid), 'affected': out, 'revisits_skipped': revisits}


def _path_view(space, root, path):
    cur, out = root, []
    for s in path:
        nxt = s['from'] if s['to'] == cur else s['to']
        out.append({'affected': nxt,
                    'text': f'{s["from"]} {s["rel"]} {s["to"]}'})
        cur = nxt
    return out


# ---------- stale ----------

def _snap_time(o):
    return parse_dt(o.get('taken_at')) or parse_dt(o.get('created'))


def _newer_snapshot(space, snap):
    """同一上游下、taken_at（缺则 created）晚于 snap 的最新快照；没有返回 None。"""
    t0 = _snap_time(snap)
    up = snap.get('upstream')
    if t0 is None or not isinstance(up, str):
        return None
    best = None
    for o in space.objects.values():
        if o.get('type') != 'snapshot' or o.get('upstream') != up or o.get('id') == snap.get('id'):
            continue
        t = _snap_time(o)
        if t is not None and t > t0 and (best is None or (t, o['id']) > (_snap_time(best), best['id'])):
            best = o
    return best


def _verified_after(fact, snap):
    """事实的 verified_at 是否不早于 snap 的时刻。纯日期按 snap 所在时区当天 00:00 算（同日不算重核）。"""
    v, t = fact.get('verified_at'), _snap_time(snap)
    if not isinstance(v, str) or t is None:
        return False
    if DATE_RE.match(v):
        try:
            d = datetime.combine(date.fromisoformat(v), time(0), tzinfo=t.tzinfo)
        except ValueError:
            return False
    else:
        d = parse_dt(v)
    return d is not None and d >= t


def _snap_file(space, snap, rel, cache):
    """快照目录里 rel 那一个文件的字节；路径不合规或读不到返回 None。单次 stale 调用内按 (快照, 文件) 缓存。

    只读这一个文件：stale 在每个写命令后的 render 里都会跑，不能整目录读。"""
    key = (snap.get('id'), rel)
    if key not in cache:
        data, p = None, snap.get('path')
        if isinstance(p, str) and isinstance(rel, str):
            base = os.path.normpath(p).replace(os.sep, '/')
            r = os.path.normpath(rel).replace(os.sep, '/')
            if not (os.path.isabs(p) or base.startswith('..') or os.path.isabs(rel) or r.startswith('..')):
                try:
                    with open(os.path.join(space.root, *base.split('/'), *r.split('/')), 'rb') as f:
                        data = f.read()
                except OSError:
                    data = None
        cache[key] = data
    return cache[key]


def _skip_dependent(o):
    return o is None or is_dead(o) or is_closed(o)


def _invalid_reason(space, g, t):
    """依赖目标 t 是否已失效；返回理由或 None。"""
    o = _obj(space, t)
    if o is None:
        return None
    if is_dead(o):
        return f'{TYPE_LABEL.get(o.get("type"), o.get("type"))}已是「{status(o)}」'
    if o.get('type') == 'decision':
        for e in g.in_.get(t, []):
            src = _obj(space, e.src)
            if e.rel == 'corrects' and src is not None and not is_dead(src):
                return f'拍板已被 {label(src)} 修正（corrects）'
    if o.get('type') == 'requirement' and o.get('withdrawn') is True:
        return '需求已撤回（withdrawn=true）'
    if o.get('type') == 'record' and status(o) == '部分失效':
        return '过程记录部分失效'
    return None


def stale(space, graph=None):
    g = graph or Graph(space)
    items = []

    def add(code, oid, target, via, message):
        items.append({'code': code, 'kind': KIND_LABEL[code], 'id': oid, 'target': target,
                      'via': via, 'message': message})

    # 依据过时：事实的快照被同一上游更新的快照取代，且事实未在新快照之后重核。
    # 事实写了 snapshot_file 时按内容判：该文件在新旧快照里逐字节相同就不报，记进 unchanged（05 §20）；
    # 读不到任一边的文件时退回按时间判，报出时说明原因。
    outdated, unchanged, cache = {}, [], {}
    for oid, o in space.objects.items():
        if o.get('type') != 'fact' or is_closed(o):
            continue
        snap = _obj(space, o.get('snapshot')) if isinstance(o.get('snapshot'), str) else None
        if snap is None or snap.get('type') != 'snapshot':
            continue
        newer = _newer_snapshot(space, snap)
        if newer is not None and not _verified_after(o, newer):
            sf, why = o.get('snapshot_file'), ''
            if isinstance(sf, str):
                old_b, new_b = _snap_file(space, snap, sf, cache), _snap_file(space, newer, sf, cache)
                if old_b is not None and old_b == new_b:
                    unchanged.append({'id': oid, 'snapshot': snap['id'], 'newer': newer['id'], 'file': sf})
                    continue
                if old_b is None:
                    why = f'；旧快照里读不到 {sf}，无从比内容，按时间判'
                elif new_b is None:
                    why = f'；所依据的 {sf} 在新快照里不存在'
                else:
                    why = f'；所依据的 {sf} 在新快照里内容已变'
            outdated[oid] = newer
            add('BASIS_OUTDATED', oid, newer['id'], 'field:snapshot',
                f'事实的快照 {label(snap)} 已被 {label(newer)} 取代，事实未在新快照之后重核{why}；'
                f'重核后用 set 把 snapshot 改为 {newer["id"]}、更新 verified_at')
    for a, b, e in g.dependencies():
        if b in outdated and not _skip_dependent(_obj(space, a)):
            add('BASIS_OUTDATED', a, b, e.via,
                f'依赖的事实 {label(_obj(space, b))} 已过时（快照被 {outdated[b]["id"]} 取代）；先重核该事实')

    # 依据失效
    for a, b, e in g.dependencies():
        if e.rel in LINEAGE_RELS or _skip_dependent(_obj(space, a)):
            continue
        why = _invalid_reason(space, g, b)
        if why:
            add('BASIS_INVALID', a, b, e.via, f'经 {e.rel} 依赖的 {label(_obj(space, b))} 已失效：{why}')

    # 断链（数据层引用、ID 字段、basis、正文 [[ID]]）
    for e in g.edges:
        if e.dst not in space.objects:
            add('BROKEN_LINK', e.src, e.dst, e.via, f'{e.rel} 指向的 {e.dst} 不存在')

    # 孤儿
    covers_in = {}
    for e in g.edges:
        if e.rel == 'covers':
            covers_in.setdefault(e.dst, []).append(e.src)
    for o in sorted_objs(space.objects.values()):
        oid, t = o.get('id'), o.get('type')
        if t == 'requirement' and o.get('withdrawn') is not True:
            live = [u for u in covers_in.get(oid, []) if _obj(space, u) and not is_dead(_obj(space, u))]
            if not live:
                add('ORPHAN', oid, None, None, '需求没有任何未作废的单元 covers 它')
        elif t == 'unit' and not is_dead(o):
            if not any(e.rel == 'covers' and e.dst in space.objects for e in g.out_.get(oid, [])):
                add('ORPHAN', oid, None, None, '单元没有任何需求来源（没有 covers）')
        if t in ('fact', 'requirement') or is_dead(o) or is_closed(o):
            continue
        formal = (t == 'decision') or 'strength' in o
        if formal and not (isinstance(o.get('basis'), list) and o['basis']):
            why = '拍板' if t == 'decision' else f'标了 strength={o.get("strength")} 的条目'
            add('ORPHAN', oid, None, None, f'正式结论没有任何 basis（按{why}推定为正式结论）')

    # 状态矛盾
    for o in sorted_objs(space.objects.values()):
        oid = o.get('id')
        if o.get('type') == 'unit' and status(o) in ('可交接', '已交接'):
            for e in g.in_.get(oid, []):
                src = _obj(space, e.src)
                if e.rel == 'blocks' and src is not None and not is_closed(src):
                    add('STATE_CONFLICT', oid, e.src, e.via,
                        f'单元已「{status(o)}」，但阻塞它的 {label(src)} 仍未处置')
        if o.get('type') == 'decision' and status(o) not in DEAD['decision']:
            for e in g.in_.get(oid, []):
                src = _obj(space, e.src)
                if e.rel == 'corrects' and src is not None and not is_dead(src):
                    add('STATE_CONFLICT', oid, e.src, e.via,
                        f'已被 {label(src)} 修正，状态仍是「{status(o)}」；用 move 改为 被修正')

    order = {c: i for i, (c, _) in enumerate(STALE_KINDS)}
    items.sort(key=lambda x: (order[x['code']], x['id'], x['target'] or '', x['via'] or ''))
    counts = {c: sum(1 for x in items if x['code'] == c) for c, _ in STALE_KINDS}
    unchanged.sort(key=lambda x: x['id'])
    return {'items': items, 'counts': counts, 'unchanged': unchanged}


# ---------- coverage ----------

def coverage(space, graph=None):
    g = graph or Graph(space)
    rows, uncovered, withdrawn_covered = [], [], []
    for o in sorted_objs(x for x in space.objects.values() if x.get('type') == 'requirement'):
        oid = o['id']
        units = sorted({e.src for e in g.in_.get(oid, []) if e.rel == 'covers'
                        and _obj(space, e.src) and not is_dead(_obj(space, e.src))})
        wd = o.get('withdrawn') is True
        rows.append({'id': oid, 'title': o.get('title'), 'withdrawn': wd, 'units': units})
        if wd and units:
            withdrawn_covered.append(oid)
        elif not wd and not units:
            uncovered.append(oid)
    no_req = [o['id'] for o in sorted_objs(space.objects.values())
              if o.get('type') == 'unit' and not is_dead(o)
              and not any(e.rel == 'covers' and e.dst in space.objects for e in g.out_.get(o['id'], []))]
    active = [r for r in rows if not r['withdrawn']]
    return {'requirements': rows,
            'summary': {'active': len(active), 'covered': sum(1 for r in active if r['units'])},
            'gaps': {'uncovered': uncovered, 'withdrawn_but_covered': withdrawn_covered,
                     'units_without_requirement': no_req}}


# ---------- clock ----------

def parse_now(s):
    d = parse_dt(s)
    if d is None:
        raise AnalysisError('USAGE', s, f'--now={s!r} 不合格：要带时区的 ISO 8601 时刻，如 2026-12-13T10:00:00+08:00')
    return d


def deadline_dt(v, tz):
    """clock.deadline -> 带时区时刻。纯日期表示「当天内都算没过」，即次日 00:00（按 tz）为到期时刻。"""
    if isinstance(v, str) and DATE_RE.match(v):
        try:
            return datetime.combine(date.fromisoformat(v) + timedelta(days=1), time(0), tzinfo=tz)
        except ValueError:
            return None
    return parse_dt(v)


def _span(td):
    secs = int(abs(td.total_seconds()))
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    return (f'{d} 天 ' if d else '') + (f'{h} 小时 ' if h or d else '') + f'{m} 分'


def clock(space, now, days=7):
    """到期：到期时刻 <= now（恰好到期算到期）。临近：now < 到期时刻 <= now + days 天。
    已结对象（graph.is_closed）的时钟不计。只有 trigger 没有 deadline 的列进 waiting。"""
    horizon = now + timedelta(days=days)
    expired, soon, waiting = [], [], []
    for o in sorted_objs(space.objects.values()):
        c = o.get('clock')
        if not isinstance(c, dict) or is_closed(o):
            continue
        item = _brief_obj(space, o['id'])
        item.update({k: c.get(k) for k in ('deadline', 'trigger', 'on_expire')})
        if 'deadline' not in c:
            if c.get('trigger'):
                waiting.append(item)
            continue
        due = deadline_dt(c['deadline'], now.tzinfo)
        if due is None:
            continue
        item['due_at'] = due.isoformat()
        if due <= now:
            item['remaining'] = '已过 ' + _span(now - due)
            expired.append((due, item))
        elif due <= horizon:
            item['remaining'] = '还剩 ' + _span(due - now)
            soon.append((due, item))
    key = lambda x: (x[0], x[1]['id'])
    return {'now': now.isoformat(), 'days': days,
            'expired': [i for _, i in sorted(expired, key=key)],
            'due_soon': [i for _, i in sorted(soon, key=key)],
            'waiting': waiting}


# ---------- brief ----------

def unresolved_blockers(space, g, unit_id):
    return sorted({e.src for e in g.in_.get(unit_id, []) if e.rel == 'blocks'
                   and _obj(space, e.src) is not None and not is_closed(_obj(space, e.src))})


def recent_changes(space, n):
    rows = []
    for o in space.objects.values():
        h = o.get('history')
        for i, x in enumerate(h if isinstance(h, list) else []):
            if isinstance(x, dict) and parse_dt(x.get('at')):
                rows.append((parse_dt(x['at']), o.get('id'), i, x))
    rows.sort(key=lambda r: (r[0], r[1], r[2]), reverse=True)
    return [{'at': x.get('at'), 'id': oid, 'title': _obj(space, oid).get('title'),
             'from': x.get('from'), 'to': x.get('to'), 'by': x.get('by'), 'note': x.get('note')}
            for _, oid, _, x in rows[:n]]


def invalid_assumptions(space, st):
    """已推翻 / 条件失效、且仍有未作废对象依赖它的关键假设。"""
    out = []
    for o in sorted_objs(space.objects.values()):
        if o.get('type') == 'assumption' and is_dead(o):
            deps = sorted({x['id'] for x in st['items'] if x['code'] == 'BASIS_INVALID' and x['target'] == o['id']})
            if deps:
                out.append(dict(_brief_obj(space, o['id']), dependents=deps))
    return out


# 单元阻塞状态（07 §21 Q1-a）。本函数只算不存。
BLOCK_DIRECT, BLOCK_INDIRECT, BLOCK_WAITING, BLOCK_READY = '直接被卡', '间接被卡', '等待上游单元', '可推进'
HANDOFF_OK = ('可交接', '已交接')
# 这三种单元不参与四档判定，状态栏直接写它们自己的单元状态
OUT_OF_SCOPE = ('已交接', '暂缓', '作废')


def _unit_deps(space, g, uid):
    """uid 经 depends_on 直接依赖的单元（已存在的单元），按 ID 排序。"""
    return sorted({e.dst for e in g.out_.get(uid, []) if e.rel == 'depends_on'
                   and (_obj(space, e.dst) or {}).get('type') == 'unit'})


def unit_states(space, g):
    """每个单元的阻塞状态与卡点链：{单元 ID: {state, blockers, via, waiting_on}}。

    - 直接被卡：unresolved_blockers 非空；blockers 为这些卡点。
    - 间接被卡：不直接被卡，但沿 depends_on 可达的单元里有直接被卡的；via 逐个列出
      {path: [本单元, …, 被卡单元], blockers: [卡点]}，每个被卡单元取最短路径。
    - 等待上游单元：不被卡，但直接依赖的单元里有没到「可交接」「已交接」的；waiting_on 列这些单元。
    - 可推进：以上都不是。
    作废、已交接、暂缓的单元：state 直接写它们的单元状态，不判四档，也不向依赖方传递阻塞
    （作废的依赖视为已撤销；已交接的已不拦人；暂缓的是负责人有意搁置，由等待上游体现）。
    遍历时已访问集合防环（环在 check 里报 DEPENDS_CYCLE）。"""
    live = lambda u: (_obj(space, u) or {}).get('type') == 'unit' and status(_obj(space, u)) not in OUT_OF_SCOPE
    blockers = {u: unresolved_blockers(space, g, u) for u, o in space.objects.items()
                if o.get('type') == 'unit' and live(u)}
    out = {}
    for uid, o in sorted(space.objects.items()):
        if o.get('type') != 'unit':
            continue
        if not live(uid):
            out[uid] = {'state': status(o), 'blockers': [], 'via': [], 'waiting_on': []}
            continue
        if blockers[uid]:
            out[uid] = {'state': BLOCK_DIRECT, 'blockers': blockers[uid], 'via': [], 'waiting_on': []}
            continue
        seen, queue, via = {uid}, deque([(uid, [uid])]), []
        while queue:
            cur, path = queue.popleft()
            for d in _unit_deps(space, g, cur):
                if d in seen or not live(d):
                    continue
                seen.add(d)
                if blockers[d]:
                    via.append({'path': path + [d], 'blockers': blockers[d]})
                else:
                    queue.append((d, path + [d]))
        if via:
            out[uid] = {'state': BLOCK_INDIRECT, 'blockers': [], 'via': via, 'waiting_on': []}
            continue
        waiting = [d for d in _unit_deps(space, g, uid)
                   if status(_obj(space, d)) not in HANDOFF_OK + ('作废',)]
        out[uid] = {'state': BLOCK_WAITING if waiting else BLOCK_READY, 'blockers': [], 'via': [],
                    'waiting_on': waiting}
    return out


def _indirect_closure(space, g, seeds):
    """沿 depends_on 反向收集依赖 seeds 的单元（传递），不含 seeds；已交接、暂缓、作废的单元不收、也不穿过。"""
    seen, queue, out = set(seeds), deque(seeds), set()
    while queue:
        cur = queue.popleft()
        for e in g.in_.get(cur, []):
            u = e.src
            if e.rel != 'depends_on' or u in seen:
                continue
            o = _obj(space, u)
            if not o or o.get('type') != 'unit' or status(o) in OUT_OF_SCOPE:
                continue
            seen.add(u)
            out.add(u)
            queue.append(u)
    return out


def leverage(space, g):
    """高杠杆卡点：未处置、且 blocks 至少一个未作废单元的对象。count = 直接卡住 + 沿 depends_on 间接卡住的单元数，降序。
    blocks 是直接卡住的单元，indirect 是间接卡住的单元；已交接、暂缓单元自己算直接被卡，但不向依赖方传递。"""
    lever = {}
    for e in g.edges:
        src, dst = _obj(space, e.src), _obj(space, e.dst)
        if e.rel == 'blocks' and src and dst and not is_closed(src) and not is_dead(dst):
            lever.setdefault(e.src, set()).add(e.dst)
    out = []
    for k, direct in lever.items():
        indirect = _indirect_closure(space, g, direct) - direct
        out.append(dict(_brief_obj(space, k), blocks=sorted(direct), indirect=sorted(indirect),
                        count=len(direct) + len(indirect)))
    out.sort(key=lambda x: (-x['count'], created_key(_obj(space, x['id']))))
    return out


# ---------- AI 暂定拍板（08 §24 Q6-a） ----------
# 默认口径（08 §25）：AI 暂定拍板不改变任何阻塞判定——卡点解除只看卡点对象自己的状态（事项已处置等）；
# 单元的依据里带着暂定拍板，用「暂定 N」标记与交接门禁兜底，不靠阻塞状态拦。

def unit_provisional(space, g, uid):
    """单元依据里的 AI 暂定拍板 ID：单元自己 decided_by 的，加 binds 它的契约 decided_by 的。"""
    srcs = [uid] + [e.src for e in g.in_.get(uid, []) if e.rel == 'binds'
                    and (_obj(space, e.src) or {}).get('type') == 'contract']
    return sorted({e.dst for s in srcs for e in g.out_.get(s, []) if e.rel == 'decided_by'
                   and status(_obj(space, e.dst) or {}) == PROVISIONAL})


def provisional_decisions(space, g):
    """全部 AI 暂定拍板（按 created 排序），带建议来源 advice、decider 与依赖它的单元 units。"""
    deps = {}
    for o in space.objects.values():
        if o.get('type') == 'unit':
            for d in unit_provisional(space, g, o['id']):
                deps.setdefault(d, []).append(o['id'])
    return [dict(_brief_obj(space, o['id']), decider=o.get('decider'), advice=o.get('advice'),
                 units=sorted(deps.get(o['id'], [])))
            for o in sorted_objs(space.objects.values())
            if o.get('type') == 'decision' and status(o) == PROVISIONAL]


BRIEF_UNIT_STATUS = ('探索中', '收敛中', '可交接')


def _units_in_state(space, g, state):
    st = unit_states(space, g)
    return [_brief_obj(space, o['id']) for o in sorted_objs(space.objects.values())
            if o.get('type') == 'unit' and status(o) in BRIEF_UNIT_STATUS and st[o['id']]['state'] == state]


def zero_block_units(space, g):
    """探索中 / 收敛中 / 可交接、且阻塞状态为可推进的单元（直接、间接被卡与等待上游的都不收）。"""
    return _units_in_state(space, g, BLOCK_READY)


def indirect_blocked_units(space, g):
    """探索中 / 收敛中 / 可交接、且间接被卡的单元，带卡点链 via。"""
    st = unit_states(space, g)
    return [dict(u, via=st[u['id']]['via']) for u in _units_in_state(space, g, BLOCK_INDIRECT)]


def waiting_units(space, g):
    """探索中 / 收敛中 / 可交接、且在等上游单元的单元，带 waiting_on。"""
    st = unit_states(space, g)
    return [dict(u, waiting_on=st[u['id']]['waiting_on']) for u in _units_in_state(space, g, BLOCK_WAITING)]


def brief(space, now, days=7, recent=10):
    g = Graph(space)
    st = stale(space, g)
    ck = clock(space, now, days)
    return {
        'now': ck['now'], 'days': days,
        'autonomy': autonomy_of(space),
        'provisional_decisions': provisional_decisions(space, g),
        'clock': {'expired': ck['expired'], 'due_soon': ck['due_soon']},
        'invalid_assumptions': invalid_assumptions(space, st),
        'zero_block_units': zero_block_units(space, g),
        'indirect_blocked_units': indirect_blocked_units(space, g),
        'waiting_units': waiting_units(space, g),
        'leverage': leverage(space, g),
        'recent_changes': recent_changes(space, recent),
        'stale_counts': st['counts'],
        'snapshot_diff': None,
        'snapshot_diff_note': '快照比对属于第 3 步（snapshot diff），本栏暂空',
    }
