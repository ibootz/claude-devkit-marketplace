#!/usr/bin/env python3
"""dd.py 交接与收尾回归：gate 三种结论与每条原因；handoff 取代链、baseline、left_to_impl、diff_summary、
冻结 md；close-check 三档结论与结转清单；health 各项统计；export 可读性与确定性；migrate 框架与拒绝未知版本。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_handoff.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import re
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (NOW, cli, cli_json, expect, finish, init_space, load, ops, refused,  # noqa: E402
                         snapshot_tree, write)
from dd import closing, export, handoff, migrate, store  # noqa: E402
from dd.analysis import parse_now, stale  # noqa: E402

NOW_DT = parse_now(NOW)


def mk(root, type_, *pairs, status=None, title=None):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), now=NOW)['id']


def link(root, a, rel, b):
    ops.link(load(root), a, rel, b, now=NOW)


def move(root, oid, to, note=None, at=NOW):
    return ops.move(load(root), oid, to, note, now=at)


def ready_unit(root, title, maturity='已实现', body='正文\n'):
    """建一个过机械门禁的单元：承接一条需求、依赖一条事实、正文存在、已到收敛中。返回 (单元, 需求, 事实)。"""
    rq = mk(root, 'requirement', title=f'{title}的需求')
    fa = mk(root, 'fact', f'maturity={maturity}', title=f'{title}的事实') if maturity else mk(root, 'fact', title=f'{title}的事实')
    un = mk(root, 'unit', title=title)
    write(root, f'design/{un}.md', body)
    link(root, un, 'covers', rq)
    link(root, un, 'relies_on', fa)
    move(root, un, '收敛中')
    return un, rq, fa


def set_cond(root, un, *facts, recheck='2027-01-10'):
    items = [{'fact': f, 'limit': '只读调用，不依赖新字段', 'recheck_at': recheck, 'fallback': '退回旧接口'} for f in facts]
    return ops.set_fields(load(root), un, ['conditions=' + json.dumps(items, ensure_ascii=False)], now=NOW)


def cond(r, no):
    return [c for c in r['conditions'] if c['no'] == no][0]


def extra(r, key):
    return [x for x in r['extra'] if x['key'] == key][0]


print('\n[1] gate：三种结论与逐条原因')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    u1, rq1, fa1 = ready_unit(root, '全部已实现')
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('全部已实现 → 无条件', r['verdict'] == '无条件' and r['mechanical'] == '满足', r['verdict'])
    expect('条件 1、3、5、6 满足，2、4 需人判', [c['result'] for c in r['conditions']] ==
           ['满足', '需人判', '满足', '需人判', '满足', '满足'], [c['result'] for c in r['conditions']])
    expect('pending_human = [2, 4]', r['pending_human'] == [2, 4])

    u2, _, fa2 = ready_unit(root, '含实现中', maturity='实现中')
    r = handoff.gate(load(root), u2, NOW_DT)
    expect('含实现中但没写 conditions → 不能交接，原因 COND_MISSING，data.tier 仍为有条件',
           r['verdict'] == '不能交接' and cond(r, 6)['data']['tier'] == '有条件'
           and [p['code'] for p in cond(r, 6)['data']['conditions_check']['problems']] == ['COND_MISSING']
           and fa2 in cond(r, 6)['reasons'][0], cond(r, 6))
    set_cond(root, u2, fa2)
    r = handoff.gate(load(root), u2, NOW_DT)
    expect('含实现中且 conditions 三项齐全 → 有条件', r['verdict'] == '有条件' and cond(r, 6)['result'] == '满足', cond(r, 6))

    for m in ('蓝图', '明确不支持', '未表态'):
        u, _, _ = ready_unit(root, f'含{m}', maturity=m)
        r = handoff.gate(load(root), u, NOW_DT)
        expect(f'含{m} → 不能交接，条件 6 原因写明成熟度', r['verdict'] == '不能交接' and cond(r, 6)['result'] == '不满足'
               and m in cond(r, 6)['reasons'][0], cond(r, 6)['reasons'])
    u3, _, _ = ready_unit(root, '没写成熟度', maturity=None)
    r = handoff.gate(load(root), u3, NOW_DT)
    expect('事实没写 maturity 按未表态 → 不能交接', r['verdict'] == '不能交接' and '按未表态算' in cond(r, 6)['reasons'][0],
           cond(r, 6)['reasons'])

    # 经拍板间接依赖蓝图事实也算
    u4, _, _ = ready_unit(root, '经拍板依赖蓝图')
    fb = mk(root, 'fact', 'maturity=蓝图', title='蓝图事实')
    dc = mk(root, 'decision', f'basis={fb}', status='已定', title='某拍板')
    link(root, dc, 'relies_on', fb)
    link(root, u4, 'decided_by', dc)
    r = handoff.gate(load(root), u4, NOW_DT)
    f6 = {f['id']: f for f in cond(r, 6)['data']['facts']}
    expect('经 decided_by → 拍板 → relies_on 找到的蓝图事实也算', fb in f6 and r['verdict'] == '不能交接'
           and dc in f6[fb]['via'], f6.get(fb))

    # 正文 [[ID]] 提到的事实也算依赖
    fm = mk(root, 'fact', 'maturity=实现中', title='正文提到的事实')
    u5, _, _ = ready_unit(root, '正文提到', body=f'〔事实〕平台支持 [[{fm}]]\n')
    set_cond(root, u5, fm)
    r = handoff.gate(load(root), u5, NOW_DT)
    expect('正文 [[ID]] 提到的实现中事实 → 有条件', r['verdict'] == '有条件'
           and fm in [f['id'] for f in cond(r, 6)['data']['facts']], r['verdict'])

    # 没有任何事实依赖
    rq = mk(root, 'requirement')
    u6 = mk(root, 'unit', title='无事实')
    write(root, f'design/{u6}.md', '正文\n')
    link(root, u6, 'covers', rq)
    move(root, u6, '收敛中')
    r = handoff.gate(load(root), u6, NOW_DT)
    expect('没有依赖任何事实 → 无条件，并注明', r['verdict'] == '无条件' and cond(r, 6)['data']['note'], cond(r, 6))

    # 条件 1
    u7 = mk(root, 'unit', title='无需求')
    write(root, f'design/{u7}.md', '正文\n')
    move(root, u7, '收敛中')
    r = handoff.gate(load(root), u7, NOW_DT)
    expect('没有 covers → 条件 1 不满足', cond(r, 1)['result'] == '不满足' and r['verdict'] == '不能交接', cond(r, 1))
    ops.set_fields(load(root), rq1, ['withdrawn=true'], now=NOW)
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('承接的需求已撤回 → 条件 1 不满足', cond(r, 1)['result'] == '不满足' and '撤回' in cond(r, 1)['reasons'][0])
    ops.set_fields(load(root), rq1, [], ['withdrawn'], now=NOW)

    # 条件 3
    asn = mk(root, 'assumption', 'blocking=true', title='阻塞假设')
    link(root, u1, 'assumes', asn)
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('阻塞型假设未验证 → 条件 3 不满足', cond(r, 3)['result'] == '不满足' and '未验证' in cond(r, 3)['reasons'][0])
    nb = mk(root, 'assumption', 'blocking=false', title='非阻塞假设')
    link(root, u1, 'assumes', nb)
    move(root, asn, '已证实')
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('阻塞型已证实、非阻塞型未验证 → 条件 3 满足', cond(r, 3)['result'] == '满足', cond(r, 3))
    a2 = mk(root, 'assumption', 'blocking=false', title='用 blocks 阻塞的假设')
    link(root, a2, 'blocks', u1)
    move(root, a2, '已推翻')
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('以 blocks 阻塞的假设已推翻 → 条件 3 不满足，提示改设计后 unlink', cond(r, 3)['result'] == '不满足'
           and 'unlink' in cond(r, 3)['reasons'][0], cond(r, 3)['reasons'])
    ops.unlink(load(root), a2, 'blocks', u1, now=NOW)

    # 条件 5 与 4
    iss = mk(root, 'issue', 'grade=拍板级', 'clock={"deadline": "2026-12-10"}', title='到期的拍板级事项')
    link(root, iss, 'about', u1)
    pr = mk(root, 'record', 'kind=审视', title='一次审视')
    link(root, pr, 'raises', iss)
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('相关拍板级事项最晚时点已到期 → 条件 5 不满足', cond(r, 5)['result'] == '不满足', cond(r, 5))
    d4 = cond(r, 4)['data']['open_decision_issues']
    expect('条件 4 给出未处置的拍板级事项与提出它的记录', [x['id'] for x in d4] == [iss]
           and d4[0]['raised_by'][0]['id'] == pr and d4[0]['raised_by'][0]['kind'] == '审视', d4)
    r = handoff.gate(load(root), u1, parse_now('2026-12-09T10:00:00+08:00'))
    expect('基准时刻早于最晚时点 → 条件 5 满足', cond(r, 5)['result'] == '满足')
    ops.move(load(root), iss, '已答待吸收', now=NOW)
    ops.move(load(root), iss, '已处置', pairs=['exit=改设计'], now=NOW)
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('事项已处置 → 条件 5 满足、条件 4 无待判项', cond(r, 5)['result'] == '满足'
           and cond(r, 4)['data']['open_decision_issues'] == [])

    # 条件 2 数据
    ct = mk(root, 'contract', 'level=红线', title='接口契约')
    link(root, ct, 'binds', u1)
    link(root, ct, 'binds', u2)
    r = handoff.gate(load(root), u1, NOW_DT)
    d2 = cond(r, 2)['data']
    expect('条件 2 给出已收敛的兄弟单元与相关契约', u2 in [s['id'] for s in d2['converged_siblings']]
           and [c['id'] for c in d2['contracts']] == [ct] and d2['contracts'][0]['binds'] == sorted([u1, u2]), d2['contracts'])

    # 附加：状态与其余阻塞
    mm = mk(root, 'mismatch', 'owed=["平台组"]', title='错位')
    link(root, mm, 'blocks', u1)
    r = handoff.gate(load(root), u1, NOW_DT)
    expect('未处置的错位阻塞 → 附加项不满足、不能交接', extra(r, 'blockers')['result'] == '不满足'
           and r['verdict'] == '不能交接', extra(r, 'blockers'))
    ops.set_fields(load(root), mm, ['owed=[]'], now=NOW)
    ue = mk(root, 'unit', title='还在探索')
    r = handoff.gate(load(root), ue, NOW_DT)
    expect('探索中的单元 → 附加项状态不满足', extra(r, 'status')['result'] == '不满足' and r['verdict'] == '不能交接')

    # CLI
    code, j = cli_json('--space', root, 'gate', u1, '--now', NOW)
    expect('CLI gate --json 退出码 0，verdict 与进程内一致', code == 0 and j['result']['verdict'] == '无条件', j.get('result', {}).get('verdict'))
    code, out = cli('--space', root, 'gate', u4, '--now', NOW)
    expect('CLI gate 文本：不能交接也退出码 0，写明需人判', code == 0 and '不能交接' in out and '需人判' in out, out)
    code, j = cli_json('--space', root, 'gate', 'UN-ZZZZ')
    expect('单元不存在 → NOT_FOUND 退出码 1', code == 1 and j['errors'][0]['code'] == 'NOT_FOUND')
    code, j = cli_json('--space', root, 'gate', rq1)
    expect('给的不是单元 → NOT_FOUND', code == 1 and j['errors'][0]['code'] == 'NOT_FOUND')

print('\n[2] handoff：门禁拒绝、首版、取代链、diff_summary、冻结 md')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream', title='平台')
    src = os.path.join(T, 'src')
    write(src, 'a.md', 'v1\n')
    from dd import upstream
    s1 = upstream.snapshot_add(load(root), us, src, 'v1', now='2026-12-01T10:00:00+08:00')
    a, rqa, faa = ready_unit(root, '单元甲', body=f'# 甲\n\n〔事实〕平台已支持 [[{mk(root, "fact", "maturity=已实现", title="甲的旁证")}]]\n')
    ops.set_fields(load(root), faa, [f'upstream={us}', f'snapshot={s1["id"]}'], now=NOW)
    b, _, fab = ready_unit(root, '单元乙', maturity='实现中')
    ops.set_fields(load(root), fab, [f'upstream={us}'], now=NOW)
    ops.set_fields(load(root), b, ['conditions=' + json.dumps([{'fact': fab, 'limit': '只用分页|不用排序', 'recheck_at': '2027-01-10',
                                                               'fallback': '退回全量拉取\n由负责人拍板'}], ensure_ascii=False)], now=NOW)
    c, _, _ = ready_unit(root, '单元丙', maturity='蓝图')
    move(root, a, '可交接')
    move(root, b, '可交接')
    left = mk(root, 'issue', 'grade=留给实施期', title='分页大小')
    link(root, left, 'about', a)
    left_free = mk(root, 'issue', 'grade=留给实施期', title='日志格式')
    other = mk(root, 'unit', title='别的单元')
    left_other = mk(root, 'issue', 'grade=留给实施期', title='别的单元的事项')
    link(root, left_other, 'about', other)

    expect('收敛中的单元不能进交接包', refused(handoff.handoff, load(root), [c], now=NOW) == ['UNIT_STATUS'])
    move(root, c, '可交接')
    before = snapshot_tree(root)
    code, j = cli_json('--space', root, 'handoff', a, c, '--now', NOW)
    expect('有单元过不了门禁 → 整体拒绝 GATE_FAILED，退出码 1', code == 1 and {e['code'] for e in j['errors']} == {'GATE_FAILED'}
           and all(e['where'] == c for e in j['errors']), j['errors'])
    expect('门禁拒绝时一个字节都没改', snapshot_tree(root) == before)

    code, j = cli_json('--space', root, 'handoff', b, a, '--now', NOW)
    expect('首版交接成功', code == 0, j)
    h1 = j['result']['object']
    expect('首版：version=1、无 supersedes、单元按创建时刻再按 ID 排序', h1['version'] == 1 and 'refs' not in h1
           and h1['units'] == sorted([a, b]), h1)
    expect('档位：甲无条件、乙有条件', j['result']['tiers'] == {a: '无条件', b: '有条件'}, j['result']['tiers'])
    sp = load(root)
    expect('单元移到已交接并写 handoff_tier', [(sp.objects[x]['status'], sp.objects[x]['handoff_tier']) for x in (a, b)]
           == [('已交接', '无条件'), ('已交接', '有条件')])
    expect('history 末条写明进入哪个交接包', sp.objects[a]['history'][-1]['note'] == f'进入交接包 {h1["id"]}')
    expect('left_to_impl：相关的与不挂任何单元的，不含别的单元的', h1['left_to_impl'] == sorted([left, left_free]), h1['left_to_impl'])
    bl = {x['upstream']: x for x in h1['baseline']}
    expect('baseline 按上游列最新快照与事实成熟度', bl[us]['snapshot'] == s1['id'] and bl[us]['snapshot_version'] == 'v1'
           and {f['id']: f['maturity'] for f in bl[us]['facts']} == {faa: '已实现', fab: '实现中'}, h1['baseline'])
    expect('diff_summary 首版写单元数与档位', h1['diff_summary'] == '首版：2 个单元（无条件 1，有条件 1）', h1['diff_summary'])
    mdp = os.path.join(root, 'handoffs', h1['id'] + '.md')
    with open(mdp, encoding='utf-8') as f:
        md = f.read()
    expect('交接包 md 落在 handoffs/<ID>.md', j['result']['md'] == f'handoffs/{h1["id"]}.md' and os.path.isfile(mdp))
    expect('交接包 md 自足：不含 [[、内联正文与基线、留给实施期', '[[' not in md and '平台已支持 甲的旁证(' in md
           and '## 上游基线' in md and '分页大小' in md and '有条件交接' in md, md[:400])
    expect('内联正文的标题降级', '##### 甲' in md, md)
    expect('交接包数据存 unit_conditions 快照（只含有条件单元，带事实名与成熟度）',
           h1.get('unit_conditions') == {b: [{'fact': fab, 'fact_title': '单元乙的事实', 'maturity': '实现中',
                                              'limit': '只用分页|不用排序', 'recheck_at': '2027-01-10',
                                              'fallback': '退回全量拉取\n由负责人拍板'}]}, h1.get('unit_conditions'))
    expect('交接包 md 逐条渲染三项（事实名(ID)、使用限制、重核时点、失败退路，换行压成一行）',
           f'  - 单元乙的事实({fab})（成熟度 实现中）' in md and '    - 使用限制：只用分页|不用排序' in md
           and '    - 重核时点：2027-01-10' in md and '    - 失败退路：退回全量拉取 由负责人拍板' in md
           and '须写在下面的正文里' not in md, md)
    expect('重核项一栏带重核时点', f'- 重核：单元乙的事实({fab}) 成熟度为实现中，重核时点 2027-01-10（单元乙({b})）' in md, md)
    expect('check 全过（交接后数据合规）', cli('--space', root, 'check')[0] == 0)
    with open(os.path.join(root, 'views', 'handoffs.md'), encoding='utf-8') as f:
        hv = f.read()
    expect('handoffs 视图链到交接包 md、标现行', f'../handoffs/{h1["id"]}.md' in hv and '| 现行 |' in hv, hv)

    # 新一版：乙退回、新快照、加单元
    s2 = upstream.snapshot_add(load(root), us, src, 'v2', now='2026-12-05T10:00:00+08:00')
    ops.set_fields(load(root), faa, [f'snapshot={s2["id"]}', 'verified_at=2026-12-06'], now=NOW)
    ops.set_fields(load(root), fab, ['maturity=已实现'], now=NOW)
    d, _, _ = ready_unit(root, '单元丁')
    move(root, d, '可交接')
    expect('新版漏掉上一版仍已交接的单元 → HANDOFF_DROPS_UNIT',
           sorted(refused(handoff.handoff, load(root), [d], now=NOW)) == ['HANDOFF_DROPS_UNIT', 'HANDOFF_DROPS_UNIT'])
    move(root, b, '收敛中', note='实施回流：要改设计')
    with open(os.path.join(root, 'views', 'handoffs.md'), encoding='utf-8') as f:
        expect('现行版有单元退回 → 视图标待更换', '待更换' in f.read())
    r = handoff.handoff(load(root), [a, d], now='2026-12-13T12:00:00+08:00')
    h2 = r['object']
    expect('第二版 version=2 且 supersedes 第一版', h2['version'] == 2 and h2['refs'] == [{'rel': 'supersedes', 'to': h1['id']}], h2)
    expect('结构化差异：新增丁、移出乙、保留甲', (r['diff']['added'], r['diff']['removed'], r['diff']['kept']) == ([d], [b], [a]), r['diff'])
    ds = h2['diff_summary']
    expect('diff_summary 文本写明新增、移出（现状态）、保留、基线变化',
           f'新增 单元丁({d})（无条件）' in ds and f'移出 单元乙({b})（现状态 收敛中）' in ds and f'保留 单元甲({a})' in ds
           and f'快照 {s1["id"]} → {s2["id"]}' in ds and '成熟度 实现中 → （移出基线）' in ds, ds)
    expect('已交接的甲留在已交接，history 不新增', load(root).objects[a]['status'] == '已交接'
           and len(load(root).objects[a]['history']) == 3)
    sp = load(root)
    expect('handoff 写后 stale 无状态矛盾', stale(sp)['counts']['STATE_CONFLICT'] == 0, stale(sp)['counts'])
    with open(os.path.join(root, 'views', 'handoffs.md'), encoding='utf-8') as f:
        hv = f.read()
    expect('视图：第一版已被取代、第二版现行', '已被取代' in hv and '| 现行 |' in hv)
    with open(mdp, encoding='utf-8') as f:
        expect('第一版 md 冻结不变', f.read() == md)

    # 多条链
    e, _, _ = ready_unit(root, '单元戊')
    move(root, e, '可交接')
    h3 = handoff.handoff(load(root), [e], supersedes='none', now=NOW)['object']
    expect('--supersedes none 另起一条链', 'refs' not in h3 and h3['version'] == 1)
    f_, _, _ = ready_unit(root, '单元己')
    move(root, f_, '可交接')
    expect('有两条链时不指定 → HEAD_AMBIGUOUS', refused(handoff.handoff, load(root), [f_], now=NOW) == ['HEAD_AMBIGUOUS'])
    expect('取代已被取代的版本 → NOT_HEAD', refused(handoff.handoff, load(root), [f_], supersedes=h1['id'], now=NOW) == ['NOT_HEAD'])
    expect('单元 ID 不存在 → NOT_FOUND', refused(handoff.handoff, load(root), ['UN-ZZZZ'], now=NOW) == ['NOT_FOUND'])

with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root, kind='调研预演')
    u, _, _ = ready_unit(root, '调研单元')
    move(root, u, '可交接')
    expect('非方案交接空间不出交接包 → KIND_NO_HANDOFF', refused(handoff.handoff, load(root), [u], now=NOW) == ['KIND_NO_HANDOFF'])

print('\n[3] close-check：三档结论与结转清单')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    a, _, _ = ready_unit(root, '甲')
    r = closing.close_check(load(root), NOW_DT)
    expect('有收敛中的单元 → 不可收尾，units 条件列出它', r['verdict'] == '不可收尾'
           and [x['id'] for x in [c for c in r['conditions'] if c['key'] == 'units'][0]['items']] == [a], r['conditions'])
    move(root, a, '可交接')
    handoff.handoff(load(root), [a], now=NOW)
    pr = mk(root, 'record', 'kind=调研', title='调研记录')
    r = closing.close_check(load(root), NOW_DT)
    expect('有效的过程记录 → 不可收尾', r['verdict'] == '不可收尾'
           and [c for c in r['conditions'] if c['key'] == 'records'][0]['result'] == '不满足')
    move(root, pr, '已归档留证')
    r = closing.close_check(load(root), NOW_DT)
    expect('单元已交接、记录已归档 → 可收尾', r['verdict'] == '可收尾', [(c['key'], c['result']) for c in r['conditions']])
    p = mk(root, 'unit', title='暂缓的单元')
    ops.move(load(root), p, '暂缓', pairs=['clock={"deadline": "2027-01-15"}'], now=NOW)
    mm = mk(root, 'mismatch', title='没关的错位')
    wa = mk(root, 'workaround', title='绕行')
    iss = mk(root, 'issue', 'grade=有意不定', 'awaiting=平台排期', title='等信号')
    r = closing.close_check(load(root), NOW_DT)
    expect('只剩暂缓与未关错位 → 需人确认', r['verdict'] == '需人确认', [(c['key'], c['result']) for c in r['conditions']])
    carry = {x['id']: x['reason'] for x in r['carryover']}
    expect('结转清单含暂缓单元、未关错位、临时绕行、有意不定事项', {p, mm, wa, iss} <= set(carry), carry)
    expect('暂缓单元的结转理由写明要记目的地与恢复条件', '目的地' in carry[p] and '恢复条件' in carry[p])
    os.rename(os.path.join(root, 'snapshots'), os.path.join(root, 'snapshots-x'))
    os.makedirs(os.path.join(root, 'snapshots'))
    us = mk(root, 'upstream')
    fake = ops.new(load(root), 'snapshot', '丢了目录的快照', '张强', None, [f'upstream={us}', 'path=snapshots/x/y'], now=NOW)['id']
    r = closing.close_check(load(root), NOW_DT)
    expect('快照目录不在 → 快照留档不满足、不可收尾', r['verdict'] == '不可收尾'
           and [x['id'] for x in [c for c in r['conditions'] if c['key'] == 'snapshots'][0]['items']] == [fake])
    code, j = cli_json('--space', root, 'close-check', '--now', NOW)
    expect('CLI close-check 退出码 0、verdict 一致', code == 0 and j['result']['verdict'] == '不可收尾')

with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root, kind='讨论对齐')
    r = closing.close_check(load(root), NOW_DT)
    expect('非交接空间：答案是否被采纳需人判 → 需人确认', r['verdict'] == '需人确认'
           and [c for c in r['conditions'] if c['key'] == 'answer'][0]['result'] == '需人判')

print('\n[4] health：各项统计与〔判断〕占比')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    fa = mk(root, 'fact', 'maturity=已实现')
    un = mk(root, 'unit', title='甲')
    write(root, f'design/{un}.md', f'〔事实〕有出处 [[{fa}]]\n\n〔判断〕这样最省事\n\n〔判断〕风险可控\n\n〔假设〕平台会补 [[{fa}]]\n')
    mk(root, 'assumption', 'blocking=true', title='未验证')
    iss = mk(root, 'issue', 'grade=拍板级', title='评审发现')
    pr = mk(root, 'record', 'kind=审视', title='审视')
    link(root, pr, 'raises', iss)
    dc = mk(root, 'decision', status='已定', title='拍板')
    pr2 = mk(root, 'record', 'kind=拷问', title='拷问')
    link(root, pr2, 'absorbed_into', dc)
    link(root, pr2, 'absorbed_into', un)
    mk(root, 'workaround', 'breaks=绕过网关', title='绕行')
    r = closing.health(load(root))
    t = r['judgement_assertions']['total']
    expect('〔判断〕占比 2/4，按单元也列', t['judgement_ratio'] == '2/4' and t['facts'] == 1 and t['assumptions'] == 1
           and r['judgement_assertions']['units'][0]['judgement_ratio'] == '2/4', r['judgement_assertions'])
    expect('未验证假设 1 条', r['unverified_assumptions']['count'] == 1)
    expect('未处置拍板级事项带提出它的记录与 kind', r['open_review_findings']['items'][0]['raised_by'][0]['kind'] == '审视')
    m = {x['kind']: x for x in r['methods']['items']}
    expect('方法贡献：拷问被采纳 2 个结论，审视 0 个', m['拷问']['adopted'] == 2 and m['审视']['adopted'] == 0, m)
    expect('规则豁免按临时绕行计 1 条', r['waivers']['count'] == 1)
    expect('不按人排名：结果里没有按负责人的分组', 'owner' not in json.dumps(r, ensure_ascii=False))
    code, out = cli('--space', root, 'health')
    expect('CLI health 退出码 0、写明只统计不判优劣', code == 0 and '只统计、不判优劣' in out and '2/4' in out, out)

print('\n[5] export：普通 md、无插件语法残留、链接都能解析、确定性')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream', title='平台')
    src = os.path.join(T, 'src')
    write(src, 'secret-content.md', '快照里的原文 SNAPSHOT_BODY\n')
    from dd import upstream
    upstream.snapshot_add(load(root), us, src, 'v1', now=NOW)
    a, rq, fa = ready_unit(root, '含 | 竖线的单元', body='# 标题\n\n〔事实〕见 [[FA-PLACE]]\n')
    with open(os.path.join(root, f'design/{a}.md'), 'w', encoding='utf-8') as f:
        f.write(f'# 标题\n\n〔事实〕平台支持 [[{fa}]]\n')
    move(root, a, '可交接')
    handoff.handoff(load(root), [a], now=NOW)
    pr = mk(root, 'record', 'kind=调研', title='调研')
    write(root, load(root).objects[pr]['body'], f'结论见 [[{a}]]\n')
    out = os.path.join(T, 'out')
    code, j = cli_json('--space', root, 'export', out)
    expect('export 成功', code == 0, j)
    files = {}
    for d, _, fs in os.walk(out):
        for fn in fs:
            p = os.path.join(d, fn)
            with open(p, encoding='utf-8') as f:
                files[os.path.relpath(p, out).replace(os.sep, '/')] = f.read()
    expect('导出含 README、objects、design、records、handoffs、views',
           {'README.md', f'design/{a}.md', 'objects/unit.md', 'objects/fact.md', 'views/README.md', 'views/units.md'} <= set(files)
           and any(k.startswith('records/') for k in files) and any(k.startswith('handoffs/') for k in files), sorted(files))
    expect('全部是 .md', all(k.endswith('.md') for k in files), [k for k in files if not k.endswith('.md')])
    expect('没有 [[ID]] 残留', not any('[[' in v for v in files.values()), [k for k, v in files.items() if '[[' in v])
    expect('不链 data/*.json、不出现 space.json', not any(re.search(r'\.json[>)#]', v) or 'space.json' in v for v in files.values()))
    expect('不导出快照内容', not any('SNAPSHOT_BODY' in v for v in files.values()) and not any(k.startswith('snapshots/') for k in files))
    bad = []
    for k, v in files.items():
        for m in re.finditer(r'\]\(<([^>]+)>\)', v):
            tgt = m.group(1)
            path, _, anchor = tgt.partition('#')
            full = os.path.normpath(os.path.join(os.path.dirname(os.path.join(out, k)), path))
            if not os.path.isfile(full):
                bad.append((k, tgt))
            elif anchor and f'<a id="{anchor}"></a>' not in open(full, encoding='utf-8').read():
                bad.append((k, tgt))
    expect('每条相对链接的文件与锚点都存在', not bad, bad[:5])
    expect('正文 [[ID]] 改成「标题(ID)」链接到 objects 的锚点',
           f'({fa})](<../objects/fact.md#{fa}>)' in files[f'design/{a}.md'], files[f'design/{a}.md'])
    expect('对象节列字段的中文含义与英文名', '状态（status）' in files['objects/unit.md'] and '成熟度（maturity）' in files['objects/fact.md'])
    expect('README 说明强度标记与快照不导出', '〔事实〕' in files['README.md'] and '不导出快照内容' in files['README.md'])
    before = {k: v for k, v in files.items()}
    code, j = cli_json('--space', root, 'export', out)
    expect('非空目录不加 --overwrite → 拒绝', code == 1 and j['errors'][0]['code'] == 'EXPORT_NOT_EMPTY')
    code, j = cli_json('--space', root, 'export', out, '--overwrite')
    again = {}
    for d, _, fs in os.walk(out):
        for fn in fs:
            p = os.path.join(d, fn)
            with open(p, encoding='utf-8') as f:
                again[os.path.relpath(p, out).replace(os.sep, '/')] = f.read()
    expect('--overwrite 重导出字节相同（确定性，可 diff）', code == 0 and again == before)
    other = os.path.join(T, 'other')
    write(other, 'keep.txt', '别人的文件\n')
    code, j = cli_json('--space', root, 'export', other, '--overwrite')
    expect('不是导出结果的非空目录即使 --overwrite 也拒绝', code == 1 and os.path.isfile(os.path.join(other, 'keep.txt')))
    code, j = cli_json('--space', root, 'export', os.path.join(root, 'exp'))
    expect('导出目录在空间里 → EXPORT_OVERLAP', code == 1 and j['errors'][0]['code'] == 'EXPORT_OVERLAP')

print('\n[6] migrate：框架、空迁移示例、拒绝未知版本')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un = mk(root, 'unit')
    code, j = cli_json('--space', root, 'migrate')
    expect('全部已是当前版本 → 无需迁移，退出码 0', code == 0 and j['result']['migrated'] == [] and '无需迁移' in j['result']['message'])
    expect('当前迁移表为空', migrate.MIGRATIONS == {})
    r = migrate.migrate(root, target=2, migrations={1: migrate._noop_example}, dry_run=True)
    expect('dry-run：示例迁移 1 → 2 列出全部文件、不写', len(r['migrated']) == 2 and
           json.load(open(os.path.join(root, 'data', 'unit', un + '.json'), encoding='utf-8'))['schema'] == 1, r)
    r = migrate.migrate(root, target=2, migrations={1: migrate._noop_example})
    expect('示例迁移落盘后 schema=2、其余字段不变',
           json.load(open(os.path.join(root, 'data', 'unit', un + '.json'), encoding='utf-8'))['schema'] == 2
           and json.load(open(os.path.join(root, 'space.json'), encoding='utf-8'))['schema'] == 2)
    before = snapshot_tree(root)
    code, j = cli_json('--space', root, 'migrate')
    expect('比当前版本新的 schema → SCHEMA_UNKNOWN 拒绝，一个字节都没改',
           code == 1 and {e['code'] for e in j['errors']} == {'SCHEMA_UNKNOWN'} and snapshot_tree(root) == before, j['errors'][:1])

with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un = mk(root, 'unit')
    p = os.path.join(root, 'data', 'unit', un + '.json')
    o = json.load(open(p, encoding='utf-8'))
    o['schema'] = 0
    store.write_json(p, o)
    before = snapshot_tree(root)
    expect('缺迁移路径的旧版本 → SCHEMA_UNKNOWN', refused(migrate.migrate, root) == ['SCHEMA_UNKNOWN'] and snapshot_tree(root) == before)
    o['schema'] = 'v1'
    store.write_json(p, o)
    expect('不是整数的 schema → SCHEMA_UNKNOWN', refused(migrate.migrate, root) == ['SCHEMA_UNKNOWN'])
    o['schema'] = 0
    store.write_json(p, o)
    r = migrate.migrate(root, migrations={0: migrate._noop_example})
    expect('登记 0 → 1 后迁到当前版本并通过校验', r['migrated'] == [{'path': f'data/unit/{un}.json', 'from': 0, 'to': 1}]
           and cli('--space', root, 'check')[0] == 0, r)
    o = json.load(open(p, encoding='utf-8'))
    o['schema'] = 0
    o['bogus'] = 1
    store.write_json(p, o)
    before = snapshot_tree(root)
    expect('迁移后过不了数据层校验 → 拒绝、不写', refused(migrate.migrate, root, migrations={0: migrate._noop_example})
           == ['FIELD_UNKNOWN'] and snapshot_tree(root) == before)

print('\n[7] --version 给字符串后续版仍能自增；数据被手改坏时 gate、close-check、health 照常运行')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    u1, _, _ = ready_unit(root, '甲')
    move(root, u1, '可交接')
    code, j = cli_json('--space', root, 'handoff', u1, '--version', 'rc1', '--now', NOW)
    expect('--version rc1 原样记为字符串', code == 0 and j['result']['object']['version'] == 'rc1', j)
    u2, _, _ = ready_unit(root, '乙')
    move(root, u2, '可交接')
    code, j = cli_json('--space', root, 'handoff', u1, u2, '--now', NOW)
    expect('上一版版本不是整数时按链长 +1（得 2），不报错', code == 0 and j['result']['object']['version'] == 2, j)
    u3, _, _ = ready_unit(root, '丙')
    move(root, u3, '可交接')
    code, j = cli_json('--space', root, 'handoff', u1, u2, u3, '--version', '7', '--now', NOW)
    expect('--version 7 记为整数 7', code == 0 and j['result']['object']['version'] == 7, j)
    code, out = cli('--space', root, 'handoff', u1, u2, u3, '--now', NOW)
    expect('全部已交接时再出一版也允许，版本接着 +1 为 8', code == 0 and '（版本 8）' in out, out)
    write(root, 'data/requirement/RQ-ZZZZ.json', '{坏')
    for args in (['gate', u1, '--now', NOW], ['close-check', '--now', NOW], ['health']):
        code, j = cli_json('--space', root, *args)
        expect(f'数据层坏了 {args[0]} 仍退出码 0，另给 DATA_INVALID 警告',
               code == 0 and 'DATA_INVALID' in [w['code'] for w in j['warnings']], j.get('warnings'))

print('\n[8] 有条件交接三项 conditions：字段校验、gate 规则、clock 同步、引用图（02 §15）')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un, rq, fa = ready_unit(root, '双依赖', maturity='实现中')
    fb = mk(root, 'fact', 'maturity=实现中', title='第二条实现中')
    fd = mk(root, 'fact', 'maturity=已实现', title='已实现的依赖')
    link(root, un, 'relies_on', fb)
    link(root, un, 'relies_on', fd)
    ok_item = lambda f, d='2027-01-10': {'fact': f, 'limit': '限制', 'recheck_at': d, 'fallback': '退路'}
    J = lambda items: 'conditions=' + json.dumps(items, ensure_ascii=False)

    def codes(items):
        return refused(ops.set_fields, load(root), un, [J(items)], now=NOW)

    expect('fact 不存在 → REF_BROKEN', codes([ok_item('FA-ZZZZ')]) == ['REF_BROKEN'], codes([ok_item('FA-ZZZZ')]))
    expect('fact 指向非事实（需求）→ REF_TYPE', 'REF_TYPE' in (codes([ok_item(rq)]) or []), codes([ok_item(rq)]))
    expect('limit 为空串 → FIELD_TYPE', codes([dict(ok_item(fa), limit='  ')]) == ['FIELD_TYPE'])
    expect('fallback 缺失 → FIELD_MISSING', codes([{k: v for k, v in ok_item(fa).items() if k != 'fallback'}]) == ['FIELD_MISSING'])
    expect('recheck_at 日期格式错 → FIELD_TYPE', codes([ok_item(fa, '2027/01/10')]) == ['FIELD_TYPE'])
    expect('recheck_at 非法日期 → FIELD_TYPE', codes([ok_item(fa, '2027-02-30')]) == ['FIELD_TYPE'])
    ops.WARNINGS.clear()
    expect('同一 fact 重复 → COND_DUP', codes([ok_item(fa), ok_item(fa, '2027-02-01')]) == ['COND_DUP'])
    expect('被拒的写入不报 CLOCK_SYNCED，clock 也没写', ops.WARNINGS == [] and 'clock' not in load(root).objects[un], ops.WARNINGS)
    expect('多余字段 → FIELD_UNKNOWN', codes([dict(ok_item(fa), owner='某人')]) == ['FIELD_UNKNOWN'])
    expect('conditions 不是数组 → FIELD_TYPE', codes({'fact': fa}) == ['FIELD_TYPE'])

    r = handoff.gate(load(root), un, NOW_DT)
    pr = cond(r, 6)['data']['conditions_check']['problems']
    expect('两条实现中依赖都没条目 → 不能交接，逐条列 COND_MISSING', r['verdict'] == '不能交接'
           and [(p['code'], fa in p['message'] or fb in p['message']) for p in pr] == [('COND_MISSING', True)] * 2, pr)
    ops.set_fields(load(root), un, [J([ok_item(fa, '2027-02-01')])], now=NOW)
    r = handoff.gate(load(root), un, NOW_DT)
    pr = cond(r, 6)['data']['conditions_check']['problems']
    expect('只补一条 → 仍不能交接，只剩另一条的 COND_MISSING', r['verdict'] == '不能交接'
           and len(pr) == 1 and fb in pr[0]['message'] and fa not in pr[0]['message'], pr)
    expect('写入 conditions 后 clock.deadline 同步为最早的 recheck_at', load(root).objects[un].get('clock') == {'deadline': '2027-02-01'},
           load(root).objects[un].get('clock'))

    ops.set_fields(load(root), un, ['clock={"deadline": "2027-03-01", "trigger": "平台 v2 发布", "on_expire": "按退路执行"}'], now=NOW)
    ops.WARNINGS.clear()
    ops.set_fields(load(root), un, [J([ok_item(fa, '2027-02-01'), ok_item(fb, '2027-01-20'), ok_item(fd, '2027-03-15')])], now=NOW)
    expect('clock 原 deadline 更晚 → 改成最早的 recheck_at，trigger / on_expire 原样保留',
           load(root).objects[un]['clock'] == {'deadline': '2027-01-20', 'trigger': '平台 v2 发布', 'on_expire': '按退路执行'},
           load(root).objects[un]['clock'])
    expect('同步时给 CLOCK_SYNCED 提示', [w['code'] for w in ops.WARNINGS] == ['CLOCK_SYNCED'], ops.WARNINGS)
    ops.set_fields(load(root), un, ['clock={"deadline": "2027-01-05", "trigger": "平台 v2 发布"}'], now=NOW)
    ops.set_fields(load(root), un, [J([ok_item(fa, '2027-02-01'), ok_item(fb, '2027-01-20'), ok_item(fd, '2027-03-15')])], now=NOW)
    expect('clock 已有更早的 deadline → 保留更早者', load(root).objects[un]['clock'] == {'deadline': '2027-01-05', 'trigger': '平台 v2 发布'},
           load(root).objects[un]['clock'])

    r = handoff.gate(load(root), un, NOW_DT)
    hints = [h['code'] for h in cond(r, 6)['data']['conditions_check']['hints']]
    expect('条目齐全 → 有条件通过', r['verdict'] == '有条件' and cond(r, 6)['result'] == '满足', cond(r, 6))
    expect('已实现事实的多余条目只提示 COND_EXTRA，不挡', hints == ['COND_EXTRA'] and any('COND_EXTRA' in w for w in r['warnings']), hints)

    ops.set_fields(load(root), un, ['clock={"deadline": "2027-06-01"}'], now=NOW)
    r = handoff.gate(load(root), un, NOW_DT)
    expect('事后把 clock 手改得比最早重核时点晚 → 提示 CLOCK_LATER，不挡', r['verdict'] == '有条件'
           and 'CLOCK_LATER' in [h['code'] for h in cond(r, 6)['data']['conditions_check']['hints']], r['warnings'])

    # 手改坏数据：limit 为空，写入层拦不到时 gate 报 COND_INCOMPLETE
    p = os.path.join(root, 'data', 'unit', un + '.json')
    with open(p, encoding='utf-8') as f:
        raw = json.load(f)
    raw['conditions'][1]['limit'] = ''
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(raw, f, ensure_ascii=False)
    r = handoff.gate(load(root), un, NOW_DT)
    pr = cond(r, 6)['data']['conditions_check']['problems']
    expect('手改出空的使用限制 → COND_INCOMPLETE，不能交接', r['verdict'] == '不能交接'
           and [p['code'] for p in pr] == ['COND_INCOMPLETE'] and '使用限制' in pr[0]['message'], pr)
    raw['conditions'][1]['limit'] = '限制'
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(raw, f, ensure_ascii=False)

    # 无条件单元带残留 conditions、以及 conditions 指向非依赖事实：只提示
    u2, _, fa2 = ready_unit(root, '全已实现')
    fx = mk(root, 'fact', 'maturity=实现中', title='没被依赖的事实')
    ops.set_fields(load(root), u2, [J([ok_item(fx)])], now=NOW)
    r = handoff.gate(load(root), u2, NOW_DT)
    hints = [h['code'] for h in cond(r, 6)['data']['conditions_check']['hints']]
    expect('无条件单元的残留 conditions 只提示 COND_UNUSED，结论仍无条件', r['verdict'] == '无条件' and hints == ['COND_UNUSED'], hints)
    expect('conditions 不让事实变成依赖（不进条件 6 的事实）', fx not in [f['id'] for f in cond(r, 6)['data']['facts']])

    # 引用图：只经 conditions 可达的事实 → impact 走到单元
    from dd.analysis import impact
    im = {x['id']: x for x in impact(load(root), fx)['affected']}
    expect('impact 从事实经 conditions 边走到单元', u2 in im and im[u2]['path'][0]['rel'] == 'conditions'
           and im[u2]['path'][0]['via'] == 'field:conditions', im.get(u2))

    # CLI：set 写列表 JSON、show 显示
    code, j = cli_json('--space', root, 'set', u2, 'conditions=' + json.dumps([ok_item(fx, '2026-12-31')]))
    expect('CLI set <UN> conditions=<JSON> 写入，回执带 CLOCK_SYNCED', code == 0
           and j['result']['object']['clock'] == {'deadline': '2026-12-31'}
           and 'CLOCK_SYNCED' in [w['code'] for w in j['warnings']], j)
    code, j = cli_json('--space', root, 'show', u2)
    expect('CLI show 显示 conditions 与 conditions 边', code == 0 and j['result']['object']['conditions'][0]['fact'] == fx
           and any(e['rel'] == 'conditions' and e['id'] == fx for e in j['result']['outgoing']), j.get('result', {}).get('outgoing'))
    code, out = cli('--space', root, 'gate', un, '--now', NOW)
    expect('gate 文本输出列出三项', '三项 ' + fb in out and '失败退路「退路」' in out, out)
    expect('check 全过', cli('--space', root, 'check')[0] == 0, cli('--space', root, 'check')[1])

finish()
