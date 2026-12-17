"""交接：gate（判一个单元的门禁）与 handoff（生成新一版交接包）。

门禁六条（01 §2.3）里 1、3、5、6 由脚本判；2、4 没有适用项时标「无适用项」，有适用项时读单元 gate_judgments
里的人判记录，没判过（或判过之后候选对象又有变化）输出「需人判」并给出判断所需的数据（05 §17）。
条件 6 只沿结构化关系收集依赖事实；单元正文 [[ID]] 只提到、没有结构化关系连到的事实不算依赖，另报 MENTION_ONLY 警告（05 §17）。
另加两项机械检查（不在六条里，但不加就会出现「刚判可交接、stale 就报状态矛盾」的自相矛盾）：
- 单元状态：只有收敛中、可交接、已交接的单元谈得上交接；
- 其余阻塞：错位、事项以 blocks 指向单元且未处置（02 §4 状态矛盾的同一口径）。
各条口径见 docs/devkit-design/02-数据与脚本规格.md §11。
"""
import os
import re

from . import body as bodymod
from . import ops, store
from .analysis import AnalysisError, deadline_dt, stale, unit_provisional
from .graph import Graph, is_closed, is_dead, label, sorted_objs, status
from .schema import (CONDITION_ITEM_FIELDS as CONDITION_SPEC, JUDGMENT_RESULTS, MATURITY, PENDING_MATURITY,
                     SCHEMA_VERSION, TYPE_LABEL)
from .validate import parse_dt, problem, validate_data

OK, FAIL, HUMAN, NA = '满足', '不满足', '需人判', '无适用项'
TIER_FREE, TIER_COND, TIER_NO = '无条件', '有条件', '不能交接'
CONVERGED = ('收敛中', '可交接', '已交接')
# 判成熟度时沿这些边找单元依赖的事实；经拍板、关键假设再走一层层下去，不经其他类型。
# 不含正文 [[ID]]（mentions）：用户 2026-12-14 拍板，门禁只认结构化关系，正文只提到的事实报 MENTION_ONLY（05 §17）。
# impact、stale 仍计 mentions（graph.FLOW 不动）。
FACT_RELS = {'relies_on', 'basis', 'assumes', 'decided_by'}
STRUCT_RELS_TEXT = 'relies_on、basis、assumes、decided_by、conditions'
UNKNOWN_MATURITY = '未表态'
COND_TITLES = {
    1: '承接的需求条目无缺口',
    2: '与已收敛的兄弟单元的契约不冲突',
    3: '阻塞型关键假设已处置',
    4: '拍板级事项中的重大评审发现已处置',
    5: '拍板级事项中没有到期未处置的时钟项',
    6: '依赖的上游能力成熟度满足交接档位表',
}


def _brief(o):
    return {'id': o.get('id'), 'title': o.get('title'), 'type': o.get('type'), 'status': status(o)}


def related_issues(space, g, uid):
    """与单元相关的事项：事项 blocks / about 单元，或单元 raises 事项。返回 {事项 ID: [关系]}。"""
    out = {}
    for e in g.in_.get(uid, []):
        src = space.objects.get(e.src)
        if src and src.get('type') == 'issue' and e.rel in ('blocks', 'about'):
            out.setdefault(e.src, []).append(e.rel)
    for e in g.out_.get(uid, []):
        dst = space.objects.get(e.dst)
        if dst and dst.get('type') == 'issue' and e.rel == 'raises':
            out.setdefault(e.dst, []).append('raises')
    return out


def unit_facts(space, g, uid):
    """单元依赖的事实：[(事实 ID, 路径文本)]。沿 FACT_RELS 走，中间只经未作废的拍板与关键假设。"""
    seen, found = {uid}, {}
    frontier = [(uid, [uid])]
    while frontier:
        nxt = []
        for cur, path in frontier:
            for e in sorted(g.out_.get(cur, []), key=lambda e: (e.dst, e.rel, e.via)):
                if e.rel not in FACT_RELS or e.dst in seen:
                    continue
                o = space.objects.get(e.dst)
                if o is None:
                    continue
                if o.get('type') == 'fact':
                    found.setdefault(e.dst, ' → '.join(path[1:] + [f'{e.rel} {e.dst}']) if len(path) > 1
                                     else f'{e.rel} {e.dst}')
                elif o.get('type') in ('decision', 'assumption') and not is_dead(o):
                    seen.add(e.dst)
                    nxt.append((e.dst, path + [f'{e.rel} {e.dst}']))
        frontier = nxt
    return sorted(found.items())


def fact_maturity(o):
    m = o.get('maturity')
    return m if m in MATURITY else UNKNOWN_MATURITY


def _cond_entries(o):
    c = o.get('conditions')
    return [x for x in c if isinstance(x, dict)] if isinstance(c, list) else []


def check_conditions(space, o, facts, tier6, now):
    """有条件交接三项的机械检查（05 §15）。facts 是条件 6 收集的依赖事实（含间接）。
    返回 {problems, hints, entries}：problems 让条件 6 不满足，hints 只提示。"""
    from .ops import earliest_recheck
    from .validate import _type_ok
    entries = _cond_entries(o)
    by_fact = {}
    for x in entries:
        if isinstance(x.get('fact'), str):
            by_fact.setdefault(x['fact'], x)
    dep = {f['id']: f for f in facts}
    problems, hints = [], []
    P = lambda code, msg: problems.append({'code': code, 'message': msg})
    H = lambda code, msg: hints.append({'code': code, 'message': msg})
    if tier6 == TIER_COND:
        for f in facts:
            if f['maturity'] not in PENDING_MATURITY:
                continue
            x = by_fact.get(f['id'])
            if x is None:
                P('COND_MISSING', f'依赖的事实 {f["title"]}({f["id"]}) 处于{f["maturity"]}，conditions 里没有它的条目；'
                                  f'用 set {o["id"]} conditions=… 写使用限制、重核时点、失败退路')
                continue
            lack = [name for k, name in (('limit', '使用限制'), ('recheck_at', '重核时点'), ('fallback', '失败退路'))
                    if _type_ok(CONDITION_SPEC[k], x.get(k)) is not None]
            if lack:
                P('COND_INCOMPLETE', f'事实 {f["title"]}({f["id"]}) 的 conditions 条目缺{"、".join(lack)}（或不合格）')
        for fid, x in sorted(by_fact.items()):
            if fid not in dep:
                H('COND_NOT_DEPENDENCY', f'conditions 里的 {label(space.objects.get(fid), fid)} 不在本单元依赖的事实里；'
                                         '多余就删掉，真依赖就补 relies_on')
            elif dep[fid]['maturity'] not in PENDING_MATURITY:
                H('COND_EXTRA', f'conditions 里的 {label(space.objects.get(fid), fid)} 已是「{dep[fid]["maturity"]}」，'
                                '这条可以删掉')
        v, d = earliest_recheck(entries, now.tzinfo)
        ck = o.get('clock') if isinstance(o.get('clock'), dict) else {}
        od = deadline_dt(ck.get('deadline'), now.tzinfo) if 'deadline' in ck else None
        if v is not None and (od is None or od > d):
            H('CLOCK_LATER', f'clock.deadline（{ck.get("deadline") or "未写"}）晚于 conditions 里最早的重核时点 {v}；'
                             '把 clock.deadline 改为它（读出 clock 合并后整体写回）')
    elif entries and tier6 == TIER_FREE:
        H('COND_UNUSED', f'单元判为「{tier6}」，用不上 conditions（{len(entries)} 条）；确认不再需要就 set --unset conditions')
    return {'problems': problems, 'hints': hints, 'entries': entries}


def mention_only(space, g, uid, dep_ids, cond_ids):
    """单元正文 [[ID]] 提到、但没有经结构化关系连到的事实：[{id, title, maturity, maturity_recorded, where}]。
    where 是正文里每一处出现的「路径:行号」。conditions 里写了的事实不算（由 COND_NOT_DEPENDENCY 另提示）。"""
    o = space.objects[uid]
    hit = sorted({e.dst for e in g.out_.get(uid, []) if e.rel == 'mentions'
                  and (space.objects.get(e.dst) or {}).get('type') == 'fact'
                  and e.dst not in dep_ids and e.dst not in cond_ids})
    if not hit:
        return []
    where = {}
    bp = os.path.join(space.root, o.get('body', ''))
    if os.path.isfile(bp):
        with open(bp, encoding='utf-8') as fh:
            for line, inner in bodymod.refs(fh.read()):
                if inner in hit:
                    where.setdefault(inner, []).append(f'{o["body"]}:{line}')
    out = []
    for fid in hit:
        f = space.objects[fid]
        out.append(dict(_brief(f), maturity=fact_maturity(f), maturity_recorded=f.get('maturity') in MATURITY,
                        where=where.get(fid, [])))
    return out


def _judgment_time(v, tz):
    if isinstance(v, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
        from datetime import datetime
        try:
            return datetime.fromisoformat(v).replace(tzinfo=tz)  # 纯日期按当天 00:00，偏保守：当天之后的变化都算更新
        except ValueError:
            return None
    return parse_dt(v)


def _changed_after(c, at):
    """候选对象在判定时刻 at 之后是否有足以推翻人判的变化。
    兄弟单元只看 history 里在 at 之后流转到收敛中（新收敛、从已交接或暂缓退回）：它的 updated 会被写人判、
    move 到可交接、进交接包这类与契约无关的操作顶上去，按 updated 判会让互为兄弟的单元互相作废（05 §17）。
    契约、事项看 updated。"""
    if c.get('type') == 'unit':
        hist = c.get('history') if isinstance(c.get('history'), list) else []
        return any(isinstance(h, dict) and h.get('to') == '收敛中' and (parse_dt(h.get('at')) or at) > at for h in hist)
    return (parse_dt(c.get('updated')) or at) > at


def human_judgment(o, no, candidates, now):
    """读单元 gate_judgments 里条件 no 的人判。返回 (记录或 None, 警告或 None)。
    候选对象在判定时刻 at 之后有变化（见 _changed_after）的，记录不再采信、回到需人判，给 JUDGMENT_OUTDATED。"""
    gj = o.get('gate_judgments')
    j = gj.get(str(no)) if isinstance(gj, dict) else None
    if not isinstance(j, dict) or j.get('result') not in JUDGMENT_RESULTS:
        return None, None
    at = _judgment_time(j.get('at'), now.tzinfo)
    newer = [c for c in candidates if at is None or _changed_after(c, at)]
    if newer:
        return None, (f'JUDGMENT_OUTDATED：条件 {no} 的人判（{j.get("by")} 于 {j.get("at")} 判{j.get("result")}）之后，'
                      f'{"、".join(label(c) for c in newer)} 又有变化；重新判过后用 set {o["id"]} gate_judgments=… 写回')
    return j, None


def _judged_reason(j):
    return f'人判{j["result"]}：{j.get("by")} 于 {j.get("at")} 判定；理由：{_line(j.get("note"))}'


def gate(space, uid, now, graph=None, package=None):
    """package：与本单元同一交接包一起交出的单元 ID 集合（handoff 传入；单独 gate 不传，按空集算）。"""
    o = space.objects.get(uid)
    if o is None or o.get('type') != 'unit':
        raise AnalysisError('NOT_FOUND', uid, f'{uid} 不存在或不是设计单元；用 list --type unit 查')
    g = graph or Graph(space)
    conds = []

    def cond(no, result, reasons, data=None):
        conds.append({'no': no, 'title': COND_TITLES[no], 'result': result, 'reasons': reasons, 'data': data or {}})

    # 1 承接需求
    reqs, reasons = [], []
    for e in g.out_.get(uid, []):
        if e.rel != 'covers':
            continue
        r = space.objects.get(e.dst)
        if r is None:
            reasons.append(f'covers 指向的 {e.dst} 不存在')
            continue
        reqs.append(dict(_brief(r), withdrawn=r.get('withdrawn') is True))
        if r.get('withdrawn') is True:
            reasons.append(f'承接的需求 {label(r)} 已撤回（withdrawn=true）；unlink 或改设计')
    if not reqs and not reasons:
        reasons.append('单元没有承接任何需求（没有 covers）；用 link <单元> covers <需求> 补上来源')
    cond(1, FAIL if reasons else OK, reasons, {'requirements': reqs})

    # 2 契约（需人判）
    parent = o.get('parent')
    siblings = [u for u in sorted_objs(space.objects.values()) if u.get('type') == 'unit' and u['id'] != uid
                and u.get('parent') == parent and status(u) in CONVERGED]
    sib_ids = {u['id'] for u in siblings}
    contracts = []
    for c in sorted_objs(x for x in space.objects.values() if x.get('type') == 'contract'):
        bound = sorted({e.dst for e in g.out_.get(c['id'], []) if e.rel == 'binds'})
        if uid in bound or sib_ids & set(bound):
            contracts.append(dict(_brief(c), level=c.get('level'), scope=c.get('scope'), frozen=c.get('frozen'),
                                  binds_this=uid in bound, binds=bound))
    warns = []
    d2 = {'parent': parent, 'converged_siblings': [_brief(u) for u in siblings], 'contracts': contracts}
    if not siblings and not contracts:
        cond(2, NA, ['没有已收敛的兄弟单元，也没有约束本单元的契约，无从冲突'], d2)
    else:
        j, w = human_judgment(o, 2, siblings + [space.objects[c['id']] for c in contracts], now)
        warns += [w] if w else []
        if j:
            cond(2, j['result'], [_judged_reason(j)], dict(d2, judgment=j))
        else:
            cond(2, HUMAN, ['契约是否冲突要读契约内容与兄弟单元正文判断；按 handoff-and-backflow reference 判，'
                            f'判过用 set {uid} gate_judgments=… 记下'], d2)

    # 3 阻塞型关键假设
    asm = {}
    for e in g.out_.get(uid, []):
        a = space.objects.get(e.dst)
        if e.rel == 'assumes' and a and a.get('type') == 'assumption' and a.get('blocking') is True:
            asm.setdefault(e.dst, set()).add('assumes')
    for e in g.in_.get(uid, []):
        a = space.objects.get(e.src)
        if e.rel == 'blocks' and a and a.get('type') == 'assumption':
            asm.setdefault(e.src, set()).add('blocks')
    reasons, rows = [], []
    for aid in sorted(asm):
        a = space.objects[aid]
        rows.append(dict(_brief(a), via=sorted(asm[aid]), blocking=a.get('blocking')))
        st = status(a)
        if st == '已证实':
            continue
        if st == '未验证':
            reasons.append(f'阻塞型关键假设 {label(a)} 仍未验证')
        else:
            reasons.append(f'阻塞型关键假设 {label(a)} 已「{st}」，依赖它的设计要改；改完 unlink 再判')
    cond(3, FAIL if reasons else OK, reasons, {'assumptions': rows})

    # 4 重大评审发现（需人判）
    rel_iss = related_issues(space, g, uid)
    open_major = []
    for iid in sorted(rel_iss):
        i = space.objects[iid]
        if i.get('grade') != '拍板级' or status(i) == '已处置':
            continue
        raised_by = sorted({e.src for e in g.in_.get(iid, []) if e.rel == 'raises'})
        open_major.append(dict(_brief(i), relations=rel_iss[iid],
                               raised_by=[dict(_brief(space.objects[r]), kind=space.objects[r].get('kind'))
                                          for r in raised_by if r in space.objects]))
    d4 = {'open_decision_issues': open_major}
    if not open_major:
        cond(4, NA, ['与单元相关的拍板级事项全部已处置（或没有），无待判项'], d4)
    else:
        j, w = human_judgment(o, 4, [space.objects[x['id']] for x in open_major], now)
        warns += [w] if w else []
        if j:
            cond(4, j['result'], [_judged_reason(j)], dict(d4, judgment=j))
        else:
            cond(4, HUMAN, ['哪些拍板级事项算「重大评审发现」数据里没有标记，要人判；下列是与单元相关、未处置的拍板级事项。'
                            f'判过用 set {uid} gate_judgments=… 记下'], d4)

    # 5 到期时钟
    reasons, rows = [], []
    for iid in sorted(rel_iss):
        i = space.objects[iid]
        if i.get('grade') != '拍板级' or status(i) == '已处置':
            continue
        ck = i.get('clock') if isinstance(i.get('clock'), dict) else {}
        due = deadline_dt(ck.get('deadline'), now.tzinfo) if 'deadline' in ck else None
        rows.append(dict(_brief(i), deadline=ck.get('deadline'), expired=bool(due and due <= now)))
        if due and due <= now:
            reasons.append(f'拍板级事项 {label(i)} 的最晚时点 {ck["deadline"]} 已到期，仍「{status(i)}」')
    cond(5, FAIL if reasons else OK, reasons, {'now': now.isoformat(), 'issues': rows})

    # 6 成熟度
    facts = []
    for fid, via in unit_facts(space, g, uid):
        f = space.objects[fid]
        facts.append(dict(_brief(f), maturity=fact_maturity(f), maturity_recorded=f.get('maturity') in MATURITY,
                          upstream=f.get('upstream'), via=via))
    bad = [f for f in facts if f['maturity'] in ('蓝图', '明确不支持', UNKNOWN_MATURITY)]
    pending = [f for f in facts if f['maturity'] in PENDING_MATURITY]
    reasons = [f'依赖的事实 {f["title"]}({f["id"]}) 成熟度为「{f["maturity"]}」'
               + ('' if f['maturity_recorded'] else '（没写 maturity，按未表态算）')
               + '；先换兜底方案、暂缓或登记错位' for f in bad]
    tier6 = TIER_NO if bad else (TIER_COND if pending else TIER_FREE)
    cc = check_conditions(space, o, facts, tier6, now)
    reasons += [f'{p["code"]}：{p["message"]}' for p in cc['problems']]
    mo = mention_only(space, g, uid, {f['id'] for f in facts},
                      {x.get('fact') for x in cc['entries'] if isinstance(x.get('fact'), str)})
    cond(6, FAIL if (bad or cc['problems']) else OK, reasons,
         {'facts': facts, 'tier': tier6, 'conditions_check': cc, 'mention_only': mo,
          'note': '没有依赖任何事实时按「全部已实现」算' if not facts else None})
    conds.sort(key=lambda c: c['no'])

    extra = []
    st = status(o)
    extra.append({'key': 'status', 'title': '单元状态允许交接', 'result': OK if st in CONVERGED else FAIL,
                  'reasons': [] if st in CONVERGED else [f'单元处于「{st}」；只有收敛中、可交接、已交接的单元判门禁']})
    others = sorted({e.src for e in g.in_.get(uid, []) if e.rel == 'blocks' and e.src in space.objects
                     and space.objects[e.src].get('type') != 'assumption' and not is_closed(space.objects[e.src])})
    extra.append({'key': 'blockers', 'title': '其余阻塞来源已处置（错位、事项）',
                  'result': FAIL if others else OK,
                  'reasons': [f'{TYPE_LABEL[space.objects[x]["type"]]} {label(space.objects[x])} 以 blocks 阻塞本单元，仍未处置'
                              for x in others]})

    pkg = set(package or ())
    unmet = [d for d in sorted({e.dst for e in g.out_.get(uid, []) if e.rel == 'depends_on'})
             if (space.objects.get(d) or {}).get('type') == 'unit'
             and status(space.objects[d]) not in ('可交接', '已交接', '作废') and d not in pkg]
    extra.append({'key': 'depends_on', 'title': '依赖的单元已可交接、已交接，或同包交出', 'result': FAIL if unmet else OK,
                  'reasons': [f'依赖的单元 {label(space.objects[d])} 处于「{status(space.objects[d])}」，'
                              '既没到可交接、已交接，也不在同一交接包里' for d in unmet]})

    prov = unit_provisional(space, g, uid)
    extra.append({'key': 'provisional', 'title': '依据里没有 AI 暂定拍板（单元与约束它的契约的 decided_by）',
                  'result': FAIL if prov else OK,
                  'reasons': [f'依据里的拍板 {label(space.objects[d])} 还是 AI 暂定，交接前要负责人处置：'
                              f'确认用 dd confirm {d} --decider <负责人>；推翻用新拍板 corrects 它，或 move 已撤题（08 §24 Q6-a）'
                              for d in prov]})

    mech_failed = any(c['result'] == FAIL for c in conds if c['no'] not in (2, 4)) or any(x['result'] == FAIL for x in extra)
    human_failed = any(c['result'] == FAIL for c in conds if c['no'] in (2, 4))
    verdict = TIER_NO if (mech_failed or human_failed) else tier6
    pending = [c['no'] for c in conds if c['result'] == HUMAN]
    st_items = stale(space, g)['items']
    warns += [f'事实 {f["title"]}({f["id"]}) 的快照已被更新的快照取代，尚未重核；成熟度可能已变'
              for f in facts if any(x['code'] == 'BASIS_OUTDATED' and x['id'] == f['id'] for x in st_items)]
    warns += [f'{h["code"]}：{h["message"]}' for h in cc['hints']]
    warns += [f'MENTION_ONLY：事实 {f["title"]}({f["id"]})（成熟度 {f["maturity"]}）在正文 {"、".join(f["where"]) or o.get("body")} '
              f'被 [[ID]] 提到，但没有经 {STRUCT_RELS_TEXT} 连到本单元，门禁不算它的成熟度；'
              f'若是真依赖请 link {uid} relies_on {f["id"]}；若只是背景可忽略' for f in mo]
    if pending:
        note = (f'结论只含脚本可判的部分与已记录的人判；条件 {"、".join(map(str, pending))} 由人或 AI 按 reference 另判，'
                f'判过用 set {uid} gate_judgments=… 记下再重跑 gate')
    else:
        note = '条件 2、4 已有人判记录或无适用项，结论已含全部六条'
    return {'unit': dict(_brief(o), handoff_tier=o.get('handoff_tier'), conditions=cc['entries']), 'verdict': verdict,
            'mechanical': '不满足' if mech_failed else '满足', 'pending_human': pending,
            'conditions': conds, 'extra': extra, 'warnings': warns, 'note': note}


def human_summary(r):
    """条件 2、4 的一句话状态，gate 回执首行、handoff 回执与交接包共用，保证三处说法一致。"""
    parts = []
    for c in r['conditions']:
        if c['no'] not in (2, 4):
            continue
        j = c['data'].get('judgment')
        parts.append(f'条件 {c["no"]} {c["result"]}' + (f'（人判，{j.get("by")}）' if j else ''))
    return '，'.join(parts)


def text_gate(r):
    u = r['unit']
    lines = [f'{u["title"]}({u["id"]}) [{u["status"]}]  门禁结论：{r["verdict"]}（机械条件{r["mechanical"]}，{human_summary(r)}）']
    for c in r['conditions']:
        lines.append(f'  {c["no"]}. {c["title"]}：{c["result"]}')
        lines += [f'       - {x}' for x in c['reasons']]
        if c['no'] == 6:
            lines += [f'       · {f["title"]}({f["id"]}) {f["maturity"]}  〔{f["via"]}〕' for f in c['data']['facts']]
            lines += [f'       · 三项 {x.get("fact")}：使用限制「{x.get("limit")}」；重核时点 {x.get("recheck_at")}；'
                      f'失败退路「{x.get("fallback")}」' for x in c['data']['conditions_check']['entries']]
        if c['no'] == 2:
            d = c['data']
            lines.append(f'       · 已收敛的兄弟单元：{"、".join(label(s) for s in d["converged_siblings"]) or "（无）"}')
            lines.append(f'       · 相关契约：{"、".join(label(x) for x in d["contracts"]) or "（无）"}')
        if c['no'] == 4:
            lines += [f'       · {label(x)} [{x["status"]}]' for x in c['data']['open_decision_issues']]
    for x in r['extra']:
        lines.append(f'  附加：{x["title"]}：{x["result"]}')
        lines += [f'       - {y}' for y in x['reasons']]
    lines += [f'  注意：{w}' for w in r['warnings']]
    return '\n'.join(lines)


# ---------- handoff ----------

def heads(space, g):
    """没有被任何交接包 supersedes 的交接包，即各条取代链的现行版。"""
    hs = [o for o in space.objects.values() if o.get('type') == 'handoff']
    superseded = {e.dst for o in hs for e in g.out_.get(o['id'], []) if e.rel == 'supersedes'}
    return sorted_objs(o for o in hs if o['id'] not in superseded)


def _chain_len(space, g, hid):
    n, cur, seen = 0, hid, set()
    while cur and cur not in seen:
        seen.add(cur)
        n += 1
        nxt = [e.dst for e in g.out_.get(cur, []) if e.rel == 'supersedes']
        cur = nxt[0] if nxt else None
    return n


def _related_units_of_issue(space, g, iid):
    us = {e.dst for e in g.out_.get(iid, []) if e.rel in ('blocks', 'about')
          and (space.objects.get(e.dst) or {}).get('type') == 'unit'}
    us |= {e.src for e in g.in_.get(iid, []) if e.rel == 'raises'
           and (space.objects.get(e.src) or {}).get('type') == 'unit'}
    return us


def _baseline(space, g, unit_ids):
    by_up = {}
    for uid in unit_ids:
        for fid, _ in unit_facts(space, g, uid):
            f = space.objects[fid]
            by_up.setdefault(f.get('upstream'), {})[fid] = fact_maturity(f)
    out = []
    for up in sorted(by_up, key=lambda x: (x is None, x or '')):
        snaps = [o for o in space.objects.values() if o.get('type') == 'snapshot' and o.get('upstream') == up] if up else []
        from .analysis import _snap_time
        latest = max(snaps, key=lambda s: (_snap_time(s).timestamp() if _snap_time(s) else 0, s['id'])) if snaps else None
        out.append({'upstream': up, 'snapshot': latest['id'] if latest else None,
                    'snapshot_version': latest.get('version') if latest else None,
                    'taken_at': latest.get('taken_at') if latest else None,
                    'facts': [{'id': k, 'maturity': v} for k, v in sorted(by_up[up].items())]})
    return out


def _lab(space, oid):
    return label(space.objects.get(oid), oid)


def _diff(space, prev, units, tiers, baseline, left):
    if prev is None:
        n_free = sum(1 for u in units if tiers[u] == TIER_FREE)
        return (f'首版：{len(units)} 个单元（无条件 {n_free}，有条件 {len(units) - n_free}）',
                {'previous': None, 'added': list(units), 'removed': [], 'kept': [], 'baseline_changes': [],
                 'left_to_impl_added': list(left), 'left_to_impl_removed': []})
    pu = prev.get('units') if isinstance(prev.get('units'), list) else []
    added = [u for u in units if u not in pu]
    removed = [u for u in pu if u not in units]
    kept = [u for u in units if u in pu]
    old_b = {(b.get('upstream')): b for b in prev.get('baseline', []) if isinstance(b, dict)}
    new_b = {b['upstream']: b for b in baseline}
    changes = []
    for up in sorted(set(old_b) | set(new_b), key=lambda x: (x is None, x or '')):
        ob, nb = old_b.get(up, {}), new_b.get(up, {})
        if ob.get('snapshot') != nb.get('snapshot'):
            changes.append(f'{_lab(space, up) if up else "未挂上游"} 快照 {ob.get("snapshot") or "—"} → {nb.get("snapshot") or "—"}')
        om = {f['id']: f['maturity'] for f in ob.get('facts', []) if isinstance(f, dict)}
        nm = {f['id']: f['maturity'] for f in nb.get('facts', [])}
        for fid in sorted(set(om) | set(nm)):
            if om.get(fid) != nm.get(fid):
                changes.append(f'{_lab(space, fid)} 成熟度 {om.get(fid) or "（不在基线）"} → {nm.get(fid) or "（移出基线）"}')
    pl = prev.get('left_to_impl') if isinstance(prev.get('left_to_impl'), list) else []
    l_add = [x for x in left if x not in pl]
    l_rem = [x for x in pl if x not in left]
    parts = [f'相对 {_lab(space, prev["id"])}（版本 {prev.get("version")}）']
    if added:
        parts.append('新增 ' + '、'.join(f'{_lab(space, u)}（{tiers[u]}）' for u in added))
    if removed:
        parts.append('移出 ' + '、'.join(f'{_lab(space, u)}（现状态 {status(space.objects.get(u, {})) or "不存在"}）'
                                      for u in removed))
    if kept:
        parts.append('保留 ' + '、'.join(f'{_lab(space, u)}（{tiers[u]}）' for u in kept))
    if changes:
        parts.append('基线变化：' + '，'.join(changes))
    if l_add or l_rem:
        parts.append('留给实施期：' + '，'.join(([f'新增 {"、".join(_lab(space, x) for x in l_add)}'] if l_add else []) +
                                          ([f'移出 {"、".join(_lab(space, x) for x in l_rem)}'] if l_rem else [])))
    return ('；'.join(parts), {'previous': prev['id'], 'added': added, 'removed': removed, 'kept': kept,
                               'baseline_changes': changes, 'left_to_impl_added': l_add, 'left_to_impl_removed': l_rem})


def md_path(hid):
    return f'handoffs/{hid}.md'


def handoff(space, unit_ids, title=None, owner=None, version=None, supersedes=None, now=None, rng=None):
    from . import ids as idsmod
    ops._precheck(space)
    sp = space.space_obj or {}
    if sp.get('kind') != '方案交接':
        raise ops.DDError([problem('KIND_NO_HANDOFF', sp.get('id', 'space.json'),
                                   f'空间类型是「{sp.get("kind")}」；只有方案交接型空间出交接包（问54）。'
                                   '确需交接先 set 改 kind 并在过程记录里留理由')])
    g = Graph(space)
    seen, units = set(), []
    for u in unit_ids:
        if u not in seen:
            seen.add(u)
            units.append(u)
    probs = []
    for u in units:
        o = space.objects.get(u)
        if o is None or o.get('type') != 'unit':
            probs.append(problem('NOT_FOUND', u, f'{u} 不存在或不是设计单元'))
    if probs:
        raise ops.DDError(probs)
    units = [o['id'] for o in sorted_objs(space.objects[u] for u in units)]

    hs = heads(space, g)
    if supersedes is None:
        if len(hs) > 1:
            raise ops.DDError([problem('HEAD_AMBIGUOUS', ','.join(h['id'] for h in hs),
                                       f'有 {len(hs)} 条交接包取代链：{"、".join(label(h) for h in hs)}；'
                                       '用 --supersedes <交接包ID> 指定取代哪一版，或 --supersedes none 另起一条链')])
        prev = hs[0] if hs else None
    elif supersedes == 'none':
        prev = None
    else:
        prev = space.objects.get(supersedes)
        if prev is None or prev.get('type') != 'handoff':
            raise ops.DDError([problem('NOT_FOUND', supersedes, f'{supersedes} 不存在或不是交接包')])
        if prev['id'] not in {h['id'] for h in hs}:
            raise ops.DDError([problem('NOT_HEAD', supersedes, f'{label(prev)} 已被更新的版本取代，只能取代各链的现行版：'
                                       f'{"、".join(label(h) for h in hs)}')])
    prev_units = prev.get('units', []) if prev else []

    for u in units:
        st = status(space.objects[u])
        if st == '可交接' or (st == '已交接' and u in prev_units):
            continue
        why = '已在别的交接包里' if st == '已交接' else f'处于「{st}」'
        probs.append(problem('UNIT_STATUS', u, f'{label(space.objects[u])} {why}；交接包只收可交接的单元，'
                                               '以及被取代那一版里仍为已交接的单元'))
    for u in prev_units:
        if u not in units and status(space.objects.get(u, {})) == '已交接':
            probs.append(problem('HANDOFF_DROPS_UNIT', u, f'{_lab(space, u)} 在被取代的 {label(prev)} 里且仍为已交接；'
                                                          '新版要么带上它，要么先把它 move 回收敛中（--note 写理由）'))
    if probs:
        raise ops.DDError(probs, '未改动任何文件。')

    now_s = now or store.now_iso()
    from .validate import parse_dt
    now_dt = parse_dt(now_s)
    gates = {u: gate(space, u, now_dt, g, package=set(units)) for u in units}
    for u, r in gates.items():
        if r['verdict'] == TIER_NO:
            for c in r['conditions'] + r['extra']:
                for why in c['reasons'] if c['result'] == FAIL else []:
                    probs.append(problem('GATE_FAILED', u, f'{c.get("no", "附加")} {c["title"]}：{why}'))
    if probs:
        raise ops.DDError(probs, '有单元过不了门禁，未改动任何文件；逐条处理后用 gate <单元ID> 复核再重试。')
    tiers = {u: gates[u]['verdict'] for u in units}

    try:
        hid = idsmod.new_id('handoff', set(space.objects), rng)
    except idsmod.IdExhausted as e:
        raise ops.DDError([problem('ID_EXHAUSTED', 'handoff', str(e))])
    if version is None:
        pv = prev.get('version') if prev else None
        if isinstance(pv, int) and not isinstance(pv, bool):
            version = pv + 1
        elif prev is not None and isinstance(pv, str) and re.fullmatch(r'\d+', pv):
            version = int(pv) + 1
        else:
            version = _chain_len(space, g, prev['id']) + 1 if prev else 1
    elif isinstance(version, str) and re.fullmatch(r'\d+', version):
        version = int(version)

    left = [o['id'] for o in sorted_objs(space.objects.values())
            if o.get('type') == 'issue' and o.get('grade') == '留给实施期' and status(o) == '已登记'
            and (not _related_units_of_issue(space, g, o['id']) or _related_units_of_issue(space, g, o['id']) & set(units))]
    baseline = _baseline(space, g, units)
    summary, diff = _diff(space, prev, units, tiers, baseline, left)
    hobj = {'schema': SCHEMA_VERSION, 'id': hid, 'type': 'handoff', 'title': title or f'交接包 v{version}',
            'owner': owner or sp.get('owner'), 'created': now_s, 'updated': now_s, 'version': version,
            'units': units, 'baseline': baseline, 'left_to_impl': left, 'diff_summary': summary}
    uc = {}
    for u in units:
        if tiers[u] != TIER_COND:
            continue
        rows = []
        for x in _cond_entries(space.objects[u]):
            f = space.objects.get(x.get('fact'))
            rows.append({'fact': x.get('fact'), 'fact_title': f.get('title') if f else None,
                         'maturity': fact_maturity(f) if f else None, 'limit': x.get('limit'),
                         'recheck_at': x.get('recheck_at'), 'fallback': x.get('fallback')})
        if rows:
            uc[u] = rows
    if uc:
        hobj['unit_conditions'] = uc
    if prev:
        hobj['refs'] = [{'rel': 'supersedes', 'to': prev['id']}]
    changed = [hobj]
    for u in units:
        o = dict(space.objects[u])
        o['handoff_tier'] = tiers[u]
        if status(o) == '可交接':
            o['history'] = list(o.get('history', [])) + [{'at': now_s, 'from': '可交接', 'to': '已交接',
                                                         'by': o['owner'], 'note': f'进入交接包 {hid}'}]
            o['status'] = '已交接'
        o['updated'] = now_s
        changed.append(o)
    after = space.copy_with(changed)
    errs = validate_data(after)
    if errs:
        raise ops.DDError(errs, '本次交接会让数据不合规，已拒绝写入，未改动任何文件。')
    mp = os.path.join(space.root, *md_path(hid).split('/'))
    if os.path.exists(mp):
        raise ops.DDError([problem('HANDOFF_MD_EXISTS', md_path(hid), '交接包 md 已存在，未覆盖')])
    text = handoff_md(after, hobj, gates, diff, now_s)
    os.makedirs(os.path.dirname(mp), exist_ok=True)
    with open(mp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    for o in changed:
        space.save(o)
    ops.after_write(after)
    return {'object': hobj, 'tiers': tiers, 'diff': diff, 'md': md_path(hid), 'gates': gates}


# ---------- 交接包 md：自足、不含插件专有语法 ----------

def _cell(s):
    if s is None or s == '':
        return '—'
    return str(s).replace('|', '\\|').replace('\n', ' ')


def _line(s):
    """列表项里的自由文本：换行压成空格，保持一条一行。"""
    return '—' if s is None or s == '' else ' '.join(str(s).split())


def _plain(space, oid):
    o = space.objects.get(oid)
    return f'{o.get("title")}({oid})' if o else f'不存在({oid})'


def handoff_md(space, h, gates, diff, now_s):
    import json
    g = Graph(space)
    P = lambda x: _plain(space, x)
    sp = space.space_obj or {}
    L = [f'# {h["title"]}({h["id"]})', '',
         f'> 交接包 v{h["version"]} 的冻结副本：由设计空间工具在 {now_s} 生成，之后不随数据更新；'
         '新一版另出一份文件并在下方写明取代关系。不需要任何插件即可阅读。', '',
         '## 概要', '',
         f'- 设计空间：{_plain(space, sp.get("id")) if sp else "—"}',
         f'- 版本：{h["version"]}',
         f'- 取代：{P(diff["previous"]) if diff["previous"] else "首版，不取代任何交接包"}',
         f'- 负责人：{h["owner"]}',
         f'- 差异摘要：{h["diff_summary"]}', '',
         '正文里的〔事实〕〔假设〕〔判断〕是断言强度标记：事实有出处，假设尚未证实，判断是设计者的推断。'
         '「标题(编号)」指向本文后面各节或附录里同一编号的条目；正文引用的过程记录等对象只在附录列来源索引，'
         '完整内容需回设计空间查看。门禁条件 2、4 是人判项：写明判定人、时刻与理由的是已判，「需人判」表示交接时未记录人判结论。', '']
    L += ['## 单元', '']
    for u in h['units']:
        o = space.objects[u]
        r = gates[u]
        L += [f'### {P(u)}：{r["verdict"]}交接', '']
        reqs = r['conditions'][0]['data']['requirements']
        L.append('- 承接需求：' + ('、'.join(P(x['id']) for x in reqs) or '—'))
        L.append('- 门禁：' + '；'.join(f'{c["no"]} {c["title"]} {c["result"]}' for c in r['conditions']))
        for c in r['conditions']:
            if c['no'] in (2, 4):
                j = c['data'].get('judgment')
                tail = (f'（判定人 {_line(j.get("by"))}，判于 {_line(j.get("at"))}；理由：{_line(j.get("note"))}）' if j
                        else '（交接时未记录人判结论）' if c['result'] == HUMAN else '')
                L.append(f'  - 条件 {c["no"]} {c["title"]}：{c["result"]}{tail}')
        facts = r['conditions'][5]['data']['facts']
        if r['verdict'] == TIER_COND:
            pend = [f for f in facts if f['maturity'] in PENDING_MATURITY]
            L.append('- 有条件交接：依赖' + '、'.join(sorted({f['maturity'] for f in pend}, key=MATURITY.index)) + '的能力 '
                     + '、'.join(f'{P(f["id"])}（{f["maturity"]}）' for f in pend) + '。逐条的使用限制、重核时点、失败退路：')
            for x in (h.get('unit_conditions') or {}).get(u, []):
                L += [f'  - {P(x["fact"])}（成熟度 {x.get("maturity") or "—"}）',
                      f'    - 使用限制：{_line(x.get("limit"))}',
                      f'    - 重核时点：{_line(x.get("recheck_at"))}',
                      f'    - 失败退路：{_line(x.get("fallback"))}']
        L.append('')
        bp = os.path.join(space.root, o.get('body', ''))
        if os.path.isfile(bp):
            with open(bp, encoding='utf-8') as fh:
                txt = fh.read()
            txt = bodymod.replace_refs(txt, P)
            L += ['#### 设计正文', '', bodymod.demote_headings(txt, 4).rstrip('\n'), '']
        else:
            L += ['（正文文件不存在）', '']
    L += ['## 上游基线', '']
    if h['baseline']:
        L += ['| 上游 | 快照 | 快照版本 | 快照时刻 | 事实与成熟度 |', '|---|---|---|---|---|']
        for b in h['baseline']:
            L.append(f'| {_cell(P(b["upstream"]) if b["upstream"] else "未挂上游")} | {_cell(P(b["snapshot"]) if b["snapshot"] else None)} | '
                     f'{_cell(b["snapshot_version"])} | {_cell(b["taken_at"])} | '
                     f'{_cell("、".join(P(f["id"]) + "：" + f["maturity"] for f in b["facts"]))} |')
    else:
        L.append('（不依赖任何上游事实）')
    L.append('')
    fids = sorted({f['id'] for b in h['baseline'] for f in b['facts']})
    if fids:
        L += ['### 事实明细', '', '| 事实 | 成熟度 | 坐标 | 核实方式 | 印证程度 | 核实于 |', '|---|---|---|---|---|---|']
        for fid in fids:
            f = space.objects[fid]
            L.append(f'| {_cell(P(fid))} | {_cell(fact_maturity(f))} | {_cell(f.get("coordinate"))} | '
                     f'{_cell(f.get("verify_method"))} | {_cell(f.get("confidence"))} | {_cell(f.get("verified_at"))} |')
        L.append('')
    # 关键假设与重核项
    asm = set()
    for u in h['units']:
        asm |= {x['id'] for x in gates[u]['conditions'][2]['data']['assumptions']}
        asm |= {e.dst for e in g.out_.get(u, []) if e.rel == 'assumes'}
    L += ['## 关键假设与上线前重核项', '']
    rows = [f'- {P(a)}：{status(space.objects[a])}，{"阻塞型" if space.objects[a].get("blocking") else "非阻塞型"}'
            + (f'；条件：{space.objects[a]["condition"]}' if space.objects[a].get('condition') else '')
            + (f'；验证方式：{space.objects[a]["verify_by"]}' if space.objects[a].get('verify_by') else '')
            for a in sorted(asm)]
    rechk = {}
    for u, xs in (h.get('unit_conditions') or {}).items():
        for x in xs:
            rechk.setdefault(x['fact'], []).append(f'{x.get("recheck_at")}（{P(u)}）')
    rows += [f'- 重核：{P(fid)} 成熟度为{fact_maturity(space.objects[fid])}，'
             + (f'重核时点 {"、".join(rechk[fid])}' if fid in rechk else '上线前重核')
             for fid in fids if fact_maturity(space.objects[fid]) in PENDING_MATURITY]
    L += (rows or ['（无）']) + ['']
    # 拍板索引
    decs = set()
    for u in h['units']:
        decs |= {e.dst for e in g.out_.get(u, []) if e.rel == 'decided_by'}
        for c in [space.objects[e.src] for e in g.in_.get(u, []) if e.rel == 'binds' and e.src in space.objects]:
            decs |= {e.dst for e in g.out_.get(c['id'], []) if e.rel == 'decided_by'}
    L += ['## 拍板索引', '']
    L += [f'- {P(d)}：{status(space.objects[d])}' + (f'；{space.objects[d]["content"]}' if space.objects[d].get('content') else '')
          for d in sorted(decs) if d in space.objects] or ['（无）']
    L.append('')
    # 错位索引
    mms = set()
    for u in h['units']:
        mms |= {e.src for e in g.in_.get(u, []) if e.rel in ('blocks', 'about')
                and (space.objects.get(e.src) or {}).get('type') == 'mismatch'}
    L += ['## 错位索引', '']
    L += [f'- {P(m)}' + (f'；暂按：{space.objects[m]["interim"]}' if space.objects[m].get('interim') else '')
          + (f'；还欠：{"、".join(space.objects[m]["owed"])}' if isinstance(space.objects[m].get('owed'), list) and space.objects[m]['owed'] else '')
          for m in sorted(mms)] or ['（无）']
    L.append('')
    # 契约
    cts = sorted({e.src for u in h['units'] for e in g.in_.get(u, []) if e.rel == 'binds' and e.src in space.objects})
    L += ['## 边界契约', '']
    if not cts:
        L += ['（无）', '']
    for c in cts:
        o = space.objects[c]
        L += [f'### {P(c)}', '',
              f'- 范围：{o.get("scope") or "—"}；级别：{o.get("level") or "—"}；冻结：{"是" if o.get("frozen") else "否"}',
              f'- 提供方：{o.get("producer") or "—"}；使用方：{o.get("consumer") or "—"}',
              '- 约束的单元：' + '、'.join(P(e.dst) for e in g.out_.get(c, []) if e.rel == 'binds'), '']
        if o.get('examples'):
            L += ['正反例：', '', '```json', json.dumps(o['examples'], ensure_ascii=False, indent=2, sort_keys=True), '```', '']
    # 留给实施期
    L += ['## 留给实施期', '', '下列事项由实施方在实施中自行决定；改变了交接的设计时报回设计方。', '']
    L += [f'- {P(i)}' + (f'；默认：{space.objects[i]["default_value"]}' if space.objects[i].get('default_value') else '')
          for i in h['left_to_impl']] or ['（无）']
    L.append('')
    # 附录：需求
    rq = sorted({x['id'] for u in h['units'] for x in gates[u]['conditions'][0]['data']['requirements']})
    L += ['## 附录：承接的需求', '']
    L += [f'- {P(r)}' + (f'；出处：{space.objects[r]["coordinate"]}' if space.objects[r].get('coordinate') else '')
          for r in rq] or ['（无）']
    L.append('')
    # 附录：正文引用的来源索引——单元正文 [[ID]] 提到、本文前面各节没有列出的对象（05 §17）
    listed = set(h['units']) | set(fids) | asm | decs | mms | set(cts) | set(h['left_to_impl']) | set(rq)
    cited = sorted({e.dst for u in h['units'] for e in g.out_.get(u, []) if e.rel == 'mentions'
                    and e.dst in space.objects and e.dst not in listed})
    L += ['## 附录：正文引用的来源索引', '',
          '单元正文引用了、但本文前面各节没有列出的对象。过程记录只列来源，不内联全文；完整记录需回设计空间查看。', '']
    rows = []
    for x in cited:
        o = space.objects[x]
        t = o.get('type')
        if t == 'record':
            rows.append(f'- {P(x)}：过程记录，kind {_line(o.get("kind"))}，状态 {status(o) or "—"}，'
                        f'空间内路径 {_line(o.get("body"))}（完整记录需回设计空间查看）')
        elif t == 'fact':
            rows.append(f'- {P(x)}：上游事实，成熟度 {fact_maturity(o)}，坐标 {_line(o.get("coordinate"))}；'
                        '正文只提到、没有结构化依赖，未进上游基线')
        else:
            rows.append(f'- {P(x)}：{TYPE_LABEL.get(t, t)}' + (f'，状态 {status(o)}' if status(o) else '')
                        + f'，空间内路径 {"space.json" if t == "space" else f"data/{t}/{x}.json"}')
    L += rows or ['（无）']
    return '\n'.join(L).rstrip('\n') + '\n'


def text_handoff(r):
    h = r['object']
    lines = [f'已生成 {label(h)}（版本 {h["version"]}）：{len(h["units"])} 个单元已交接；交接包 md：{r["md"]}',
             '档位：' + '、'.join(f'{u} {t}' for u, t in r['tiers'].items()),
             '差异摘要：' + h['diff_summary'],
             '人判：' + '；'.join(f'{u} {human_summary(g)}' for u, g in r['gates'].items())]
    if any(t == TIER_COND for t in r['tiers'].values()):
        lines.append('有条件交接单元的使用限制、重核时点、失败退路已逐条写进交接包 md 与 unit_conditions（05 §15）')
    return '\n'.join(lines)
