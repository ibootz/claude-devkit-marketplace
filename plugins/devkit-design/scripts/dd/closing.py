"""收尾：close-check（问37、问54 的收尾条件与结转清单）与 health（问64 的健康度量）。只读。

数据模型里没有「转出目的地」「答案被采纳」「重大评审发现」「回流原因」这些字段，相应的条目一律给
「需人判」加判断所需的数据，不臆造字段。口径见 docs/devkit-design/02-数据与脚本规格.md §11。
"""
import os
from collections import Counter

from . import body as bodymod
from .analysis import clock, provisional_decisions, stale
from .graph import Graph, is_closed, label, sorted_objs, status
from .handoff import heads
from .schema import TYPE_LABEL

OK, FAIL, HUMAN = '满足', '不满足', '需人判'
CLOSABLE, NEED_HUMAN, NOT_CLOSABLE = '可收尾', '需人确认', '不可收尾'
RECORD_DONE = ('已吸收', '作废', '已归档留证')


def _b(o, **kw):
    d = {'id': o.get('id'), 'title': o.get('title'), 'type': o.get('type'), 'status': status(o)}
    d.update(kw)
    return d


def close_check(space, now):
    g = Graph(space)
    sp = space.space_obj or {}
    kind = sp.get('kind')
    objs = sorted_objs(space.objects.values())
    of = lambda t: [o for o in objs if o.get('type') == t]
    conds, carry = [], []

    def cond(key, title, result, items, note=None):
        conds.append({'key': key, 'title': title, 'result': result, 'items': items, 'note': note})

    units = of('unit')
    if kind == '方案交接':
        bad = [_b(u) for u in units if status(u) not in ('已交接', '作废', '暂缓')]
        cond('units', '单元全为已交接或作废', FAIL if bad else OK, bad,
             '探索中、收敛中、可交接的单元要么交接、要么作废、要么暂缓后转出')
        pend = [h for h in heads(space, g)
                if any(status(space.objects.get(u, {})) != '已交接' for u in h.get('units', []))]
        cond('handoff_current', '现行交接包里没有已退回的单元', FAIL if pend else OK,
             [_b(h, units=[u for u in h.get('units', []) if status(space.objects.get(u, {})) != '已交接']) for h in pend],
             '现行包里的单元退回后包即「待更换」（问42），先出新一版')
    else:
        open_u = [_b(u) for u in units if status(u) not in ('作废',)]
        cond('answer', '答案已被使用者采纳', HUMAN, [],
             f'非交接空间按问54 收尾：由答案使用者（{sp.get("answer_user") or "space.json 没写 answer_user"}）'
             f'认定「{sp.get("goal") or "space.json 没写 goal"}」的答案已被采纳，并留过程记录')
        cond('units', '单元的去向', HUMAN if open_u else OK, open_u,
             '非交接空间不要求单元已交接；未作废的单元由人定去向，不交接的列入结转清单')
        carry += [dict(x, reason='非交接空间的单元，去向待人定') for x in open_u if x['status'] != '已交接']

    paused = [_b(u, deadline=(u.get('clock') or {}).get('deadline')) for u in units if status(u) == '暂缓']
    cond('paused', '暂缓的单元已明确转出', HUMAN if paused else OK, paused,
         '数据里没有转出去向字段；由人确认每个暂缓单元的目的地、接收方、恢复条件（问54）并写进结转清单')
    carry += [dict(x, reason='暂缓，须转出：记目的地、接收方、关联的原对象、恢复条件') for x in paused]

    mm_open = [_b(o, owed=o.get('owed')) for o in of('mismatch') if not is_closed(o)]
    rq_open = [_b(o, sent=o.get('sent'), outcome=o.get('outcome')) for o in of('request') if not is_closed(o)]
    cond('coordination', '错位与对外诉求已关闭，或已带走、转交', HUMAN if mm_open or rq_open else OK, mm_open + rq_open,
         '已关闭 = 错位 owed 为空数组、诉求 landed=true；其余由人确认带走或转交给谁')
    carry += [dict(x, reason='未关闭的错位，须带走或转交') for x in mm_open]
    carry += [dict(x, reason='未落地的对外诉求，须带走或转交') for x in rq_open]

    rec_open = [_b(o) for o in of('record') if status(o) not in RECORD_DONE]
    cond('records', '过程记录全部已吸收、作废或已归档留证', FAIL if rec_open else OK, rec_open,
         '有效、部分失效的过程记录用 move 定去向：已吸收 / 作废 / 已归档留证（问54、01 §5 第 2 条）')

    snap_missing = []
    for o in of('snapshot'):
        p = o.get('path')
        if not (isinstance(p, str) and os.path.isdir(os.path.join(space.root, *p.split('/')))):
            snap_missing.append(_b(o, path=p))
    cond('snapshots', '快照留档（快照目录都在）', FAIL if snap_missing else OK, snap_missing)

    # 其余进结转清单、不卡收尾的条目
    handed_left = {x for h in of('handoff') for x in (h.get('left_to_impl') or [])}
    for o in of('issue'):
        st, gr = status(o), o.get('grade')
        if st == '已处置':
            continue
        if gr == '留给实施期' and o['id'] in handed_left:
            continue
        why = {'留给实施期': '留给实施期但没进任何交接包', '默认项': '默认项（可被推翻）', '有意不定': '有意不定，等信号'}.get(
            gr, f'事项未处置（{st}）')
        carry.append(_b(o, grade=gr, reason=why))
    carry += [_b(o, blocking=o.get('blocking'), reason='关键假设未验证') for o in of('assumption') if status(o) == '未验证']
    carry += [_b(o, exit_condition=o.get('exit_condition'), reason='临时绕行仍在，须写退出去向')
              for o in of('workaround')]
    ck = clock(space, now)
    for x in ck['expired']:
        if x['id'] not in {c['id'] for c in carry}:
            carry.append(dict(x, reason=f'时钟已到期（{x.get("deadline")}），收尾前四选一：续期 / 启用退路 / 恢复收敛 / 作废'))

    # 留有 AI 暂定拍板：只警告（cli 转成 PROVISIONAL_AT_CLOSE），不改结论档位；任何档位都报（0.14.0 默认值，08 §26）
    provisional = provisional_decisions(space, g)

    results = [c['result'] for c in conds]
    verdict = NOT_CLOSABLE if FAIL in results else (NEED_HUMAN if HUMAN in results else CLOSABLE)
    order = {t: i for i, t in enumerate(TYPE_LABEL)}
    carry.sort(key=lambda x: (order.get(x['type'], 99), x['id']))
    return {'kind': kind, 'verdict': verdict, 'conditions': conds, 'carryover': carry, 'provisional': provisional,
            'now': ck['now'],
            'note': '结转清单 = 收尾时要打包转出或交代去向的条目（问54「本期不做、延到下期」）；本工具只列出，不改状态'}


def close_warnings(r):
    """close-check 的警告：每条仍是 AI 暂定的拍板一条 PROVISIONAL_AT_CLOSE。"""
    return [{'code': 'PROVISIONAL_AT_CLOSE', 'where': x['id'],
             'message': f'收尾时仍有 AI 暂定拍板「{x["title"]}」，依赖它的单元：{"、".join(x["units"]) or "（无）"}；'
                        f'收尾前请负责人处置：确认用 dd confirm {x["id"]} --decider <负责人>；推翻用新拍板 corrects 它后 '
                        f'move {x["id"]} 被修正，或 move {x["id"]} 已撤题 --note <原因>（08 §24 Q6-a、§26）'}
            for x in r.get('provisional') or []]


def text_close(r):
    lines = [f'收尾检查（{r["kind"]}）：{r["verdict"]}']
    for c in r['conditions']:
        lines.append(f'  {c["title"]}：{c["result"]}' + (f'（{len(c["items"])} 项）' if c['items'] else ''))
        lines += [f'     - {label(x)} [{x.get("status") or "—"}]' for x in c['items']]
        if c['note'] and c['result'] != OK:
            lines.append(f'     说明：{c["note"]}')
    if r.get('provisional'):
        lines.append(f'AI 暂定拍板（{len(r["provisional"])}，收尾前须负责人确认或推翻；不改上面的结论档位）')
        lines += [f'  {label(x)}：依赖它的单元 {"、".join(x["units"]) or "（无）"}' for x in r['provisional']]
    lines.append(f'结转清单（{len(r["carryover"])}）')
    lines += [f'  {label(x)} [{x.get("status") or "—"}]：{x["reason"]}' for x in r['carryover']]
    return '\n'.join(lines)


# ---------- health ----------

def _assertion_stats(space):
    per, tot = [], Counter()
    for u in sorted_objs(o for o in space.objects.values() if o.get('type') == 'unit'):
        p = os.path.join(space.root, u.get('body', ''))
        if not os.path.isfile(p):
            continue
        with open(p, encoding='utf-8') as f:
            c = Counter(m for _, m, _, _ in bodymod.assertions(f.read()))
        n = sum(c.values())
        tot.update(c)
        per.append({'id': u['id'], 'title': u.get('title'), 'facts': c['事实'], 'assumptions': c['假设'],
                    'judgements': c['判断'], 'total': n,
                    'judgement_ratio': f'{c["判断"]}/{n}' if n else None})
    n = sum(tot.values())
    return per, {'facts': tot['事实'], 'assumptions': tot['假设'], 'judgements': tot['判断'], 'total': n,
                 'judgement_ratio': f'{tot["判断"]}/{n}' if n else None}


def health(space):
    g = Graph(space)
    st = stale(space, g)
    objs = sorted_objs(space.objects.values())
    of = lambda t: [o for o in objs if o.get('type') == t]
    outdated = sorted({x['id'] for x in st['items'] if x['code'] == 'BASIS_OUTDATED'})
    invalid = sorted({x['id'] for x in st['items'] if x['code'] == 'BASIS_INVALID'})
    unverified = [_b(o, blocking=o.get('blocking')) for o in of('assumption') if status(o) == '未验证']
    major = []
    for o in of('issue'):
        if o.get('grade') == '拍板级' and status(o) != '已处置':
            rb = sorted(e.src for e in g.in_.get(o['id'], []) if e.rel == 'raises' and e.src in space.objects)
            major.append(_b(o, raised_by=[_b(space.objects[x], kind=space.objects[x].get('kind')) for x in rb]))
    backflow = []
    for u in of('unit'):
        for h in u.get('history', []) if isinstance(u.get('history'), list) else []:
            if isinstance(h, dict) and h.get('from') == '已交接' and h.get('to') == '收敛中':
                backflow.append({'id': u['id'], 'title': u.get('title'), 'at': h.get('at'), 'note': h.get('note'),
                                 'category': '未分类'})
    methods = {}
    for r in of('record'):
        targets = sorted({e.dst for e in g.out_.get(r['id'], []) if e.rel == 'absorbed_into' and e.dst in space.objects
                          and space.objects[e.dst].get('type') in ('unit', 'decision')})
        k = r.get('kind') or '未写 kind'
        m = methods.setdefault(k, {'kind': k, 'records': 0, 'adopted_conclusions': []})
        m['records'] += 1
        m['adopted_conclusions'] += [x for x in targets if x not in m['adopted_conclusions']]
    method_rows = sorted(methods.values(), key=lambda x: x['kind'])
    for m in method_rows:
        m['adopted_conclusions'].sort()
        m['adopted'] = len(m['adopted_conclusions'])
    waivers = [_b(o, breaks=o.get('breaks'), exit_condition=o.get('exit_condition')) for o in of('workaround')]
    per_unit, total = _assertion_stats(space)
    sp = space.space_obj or {}
    return {
        'budget': sp.get('budget'),
        'outdated_basis': {'count': len(outdated), 'ids': outdated},
        'invalid_basis': {'count': len(invalid), 'ids': invalid},
        'unverified_assumptions': {'count': len(unverified), 'items': unverified},
        'open_review_findings': {'count': len(major), 'items': major,
                                 'note': '数据里没有「重大评审发现」标记，列的是未处置的拍板级事项及提出它的记录，哪些算重大评审发现由人判'},
        'backflow': {'count': len(backflow), 'items': backflow,
                     'note': '回流 = 单元从已交接退回收敛中；数据里没有回流原因字段，「上游真的变了 / 本组漏问了」两类由人按 note 分'},
        'methods': {'items': method_rows,
                    'note': '方法 = 过程记录的 kind；被采纳的结论 = 该类记录 absorbed_into 指向的单元与拍板'},
        'waivers': {'count': len(waivers), 'items': waivers,
                    'note': '数据里没有「规则豁免」对象，按临时绕行（突破规则的权宜做法）统计'},
        'judgement_assertions': {'total': total, 'units': per_unit},
        'note': '只统计、不判优劣，不按人排名（问64）',
    }


def text_health(r):
    lines = ['健康度量（只统计、不判优劣，不按人排名）', f'  投入上限：{r["budget"] or "—"}',
             f'  依据过期的条目：{r["outdated_basis"]["count"]}（依据失效另有 {r["invalid_basis"]["count"]}）',
             f'  未验证的假设：{r["unverified_assumptions"]["count"]}',
             f'  未处置的拍板级事项（重大评审发现候选，需人判）：{r["open_review_findings"]["count"]}',
             f'  交接后回流：{r["backflow"]["count"]}（原因分类需人判）']
    for m in r['methods']['items']:
        lines.append(f'  方法 {m["kind"]}：记录 {m["records"]} 条，被采纳的结论 {m["adopted"]} 个')
    lines.append(f'  规则豁免（按临时绕行计）：{r["waivers"]["count"]}')
    t = r['judgement_assertions']['total']
    lines.append(f'  〔判断〕断言占比：{t["judgement_ratio"] or "无断言"}（事实 {t["facts"]}，假设 {t["assumptions"]}，判断 {t["judgements"]}）')
    for u in r['judgement_assertions']['units']:
        lines.append(f'     {u["title"]}({u["id"]})：{u["judgement_ratio"] or "无断言"}')
    return '\n'.join(lines)
