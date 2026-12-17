#!/usr/bin/env python3
"""dd.py 单元依赖与间接阻塞回归（07 §21 Q1-a）：depends_on 成环拒绝与 check 报错、阻塞状态四档与卡点链、
多跳传递、作废 / 暂缓 / 已交接的传递口径、brief 三栏与高杠杆计数、交接门禁的依赖条、BLOCKER_UNANCHORED 警告。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_deps.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (body_of, NOW, cli, cli_json, expect, finish, init_space, load, ops, refused,  # noqa: E402
                         snapshot_tree, write)
from dd import analysis, handoff  # noqa: E402
from dd.analysis import parse_now  # noqa: E402

NOW_DT = parse_now(NOW)


def mk(root, type_, *pairs, status=None, title=None):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), now=NOW)['id']


def link(root, a, rel, b):
    ops.link(load(root), a, rel, b, now=NOW)


def move(root, oid, to, note=None):
    return ops.move(load(root), oid, to, note, now=NOW)


def states(root):
    sp = load(root)
    return analysis.unit_states(sp, analysis.Graph(sp))


def ready_unit(root, title):
    """过机械门禁的收敛中单元（承接需求、依赖已实现事实、正文存在）。"""
    rq = mk(root, 'requirement', title=f'{title}的需求')
    fa = mk(root, 'fact', 'maturity=已实现', title=f'{title}的事实')
    un = mk(root, 'unit', title=title)
    write(root, body_of(root, un), '正文\n')
    link(root, un, 'covers', rq)
    link(root, un, 'relies_on', fa)
    move(root, un, '收敛中')
    return un


print('\n[1] depends_on：关系取值、成环拒绝（含自依赖、多跳环）、check 报存量环')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    a, b, c = (mk(root, 'unit', title=t) for t in ('甲', '乙', '丙'))
    iss = mk(root, 'issue')
    link(root, a, 'depends_on', b)
    expect('单元 → 单元的 depends_on 写入成功', any(r['rel'] == 'depends_on' and r['to'] == b
                                              for r in load(root).objects[a]['refs']))
    expect('depends_on 不能从事项发出（REF_TYPE）',
           refused(ops.link, load(root), iss, 'depends_on', a, now=NOW) == ['REF_TYPE'])
    expect('depends_on 不能指向事项（REF_TYPE）',
           refused(ops.link, load(root), a, 'depends_on', iss, now=NOW) == ['REF_TYPE'])
    link(root, b, 'depends_on', c)
    before = snapshot_tree(root)
    got = refused(ops.link, load(root), c, 'depends_on', c, now=NOW)
    expect('自依赖被拒，错误码含 DEPENDS_CYCLE（同时报 REF_SELF）', got is not None and 'DEPENDS_CYCLE' in got, got)
    expect('两单元互依赖被拒', refused(ops.link, load(root), b, 'depends_on', a, now=NOW) == ['DEPENDS_CYCLE'])
    expect('三跳环（丙→甲→乙→丙）被拒', refused(ops.link, load(root), c, 'depends_on', a, now=NOW) == ['DEPENDS_CYCLE'])
    expect('被拒时一个字节都没改', snapshot_tree(root) == before)
    code, j = cli_json('link', c, 'depends_on', a, '--space', root)
    expect('命令行 link 成环 → 退出码 1、错误码 DEPENDS_CYCLE',
           code == 1 and any(e['code'] == 'DEPENDS_CYCLE' for e in j.get('errors', [])), j)
    expect('错误信息列出环路径', any('甲' in e['message'] and '丙' in e['message']
                                    for e in j.get('errors', []) if e['code'] == 'DEPENDS_CYCLE'), j)
    # 手改数据造存量环，check 要报同名错误
    p = os.path.join(root, 'data', 'unit', c + '.json')
    o = json.load(open(p, encoding='utf-8'))
    o['refs'] = [{'rel': 'depends_on', 'to': a}]
    json.dump(o, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    code, j = cli_json('check', '--space', root)
    cyc = [e for e in j['errors'] if e['code'] == 'DEPENDS_CYCLE'] if code else []
    expect('check 对存量环报 DEPENDS_CYCLE，一个环只报一次', code == 1 and len(cyc) == 1, j)
    # 手改自依赖
    o['refs'] = [{'rel': 'depends_on', 'to': c}]
    json.dump(o, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    code, j = cli_json('check', '--space', root)
    expect('check 对存量自依赖也报 DEPENDS_CYCLE',
           any(e['code'] == 'DEPENDS_CYCLE' for e in j['errors']), j)

print('\n[2] 阻塞状态四档与多跳传递')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    # 链：d1 → d2 → d3 → d4（箭头为 depends_on）；卡点只卡 d4
    d1, d2, d3, d4 = (mk(root, 'unit', title=f'链{i}') for i in range(1, 5))
    for x, y in ((d1, d2), (d2, d3), (d3, d4)):
        link(root, x, 'depends_on', y)
    blk = mk(root, 'issue', 'grade=拍板级', status='待答', title='卡点')
    link(root, blk, 'blocks', d4)
    free = mk(root, 'unit', title='独立单元')
    st = states(root)
    expect('d4 直接被卡，blockers=卡点', st[d4]['state'] == '直接被卡' and st[d4]['blockers'] == [blk], st[d4])
    expect('d3 间接被卡（一跳）', st[d3]['state'] == '间接被卡', st[d3])
    expect('d1 间接被卡（三跳），卡点链是 d1→d2→d3→d4', st[d1]['state'] == '间接被卡'
           and st[d1]['via'] == [{'path': [d1, d2, d3, d4], 'blockers': [blk]}], st[d1])
    expect('无依赖无卡点的单元可推进', st[free]['state'] == '可推进', st[free])
    # 等待上游：e 依赖未到可交接的 f，f 自己没卡点
    e, f = mk(root, 'unit', title='依赖方'), mk(root, 'unit', title='上游单元')
    link(root, e, 'depends_on', f)
    st = states(root)
    expect('上游单元没卡点也没到可交接 → 依赖方等待上游单元，waiting_on 指向它',
           st[e]['state'] == '等待上游单元' and st[e]['waiting_on'] == [f] and st[f]['state'] == '可推进', (st[e], st[f]))
    # 卡点处置后整条链解除
    sp = load(root)
    o = sp.objects[blk]
    o['status'] = '已处置'
    o['exit'] = '采纳'
    json.dump(o, open(os.path.join(root, 'data', 'issue', blk + '.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    st = states(root)
    expect('卡点处置后，d4 退为可推进、d3 等待上游、d1 等待上游',
           (st[d4]['state'], st[d3]['state'], st[d1]['state']) == ('可推进', '等待上游单元', '等待上游单元'), st)

print('\n[3] 作废 / 暂缓 / 已交接参与传递的口径；上游到可交接后依赖方可推进')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    top, mid, low = (mk(root, 'unit', title=t) for t in ('顶', '中', '底'))
    link(root, top, 'depends_on', mid)
    link(root, mid, 'depends_on', low)
    blk = mk(root, 'mismatch', title='卡底')
    link(root, blk, 'blocks', low)
    expect('基线：顶间接被卡', states(root)[top]['state'] == '间接被卡')
    move(root, mid, '作废', note='废')
    st = states(root)
    expect('中间单元作废：它自己写「作废」，顶不再被卡（作废的依赖视为已撤销，不穿过）',
           st[mid]['state'] == '作废' and st[top]['state'] == '可推进', st)
    # 暂缓：另建一条链
    t2, m2, l2 = (mk(root, 'unit', title=t) for t in ('顶二', '中二', '底二'))
    link(root, t2, 'depends_on', m2)
    link(root, m2, 'depends_on', l2)
    link(root, blk, 'blocks', l2)
    ops.set_fields(load(root), m2, ['clock={"deadline": "2027-01-01"}'], now=NOW)
    move(root, m2, '暂缓', note='搁置')
    st = states(root)
    expect('中间单元暂缓：自己写「暂缓」；顶二没被卡，但暂缓不是可交接 → 等待上游单元',
           st[m2]['state'] == '暂缓' and st[t2]['state'] == '等待上游单元' and st[t2]['waiting_on'] == [m2], st)
    # 上游到可交接 → 依赖方可推进
    up, down = ready_unit(root, '上游'), mk(root, 'unit', title='下游')
    link(root, down, 'depends_on', up)
    expect('上游收敛中：下游等待上游单元', states(root)[down]['state'] == '等待上游单元')
    move(root, up, '可交接')
    expect('上游可交接：下游可推进（子单元回流，不写数据）', states(root)[down]['state'] == '可推进')

print('\n[4] brief：零阻塞只收可推进；间接被卡栏；等待上游栏；高杠杆计直接加间接并降序')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    low, mid, top = (mk(root, 'unit', title=t) for t in ('底', '中', '顶'))
    link(root, mid, 'depends_on', low)
    link(root, top, 'depends_on', mid)
    wait_on, waiter = mk(root, 'unit', title='被等'), mk(root, 'unit', title='等的人')
    link(root, waiter, 'depends_on', wait_on)
    solo = mk(root, 'unit', title='独立')
    big = mk(root, 'mismatch', title='大卡点')
    small = mk(root, 'issue', 'grade=拍板级', status='待答', title='小卡点')
    link(root, big, 'blocks', low)
    link(root, small, 'blocks', solo)
    b = analysis.brief(load(root), NOW_DT)
    zero = {x['id'] for x in b['zero_block_units']}
    expect('零阻塞单元只收可推进的（被等的单元），直接被卡、间接被卡、等待上游的都不收', zero == {wait_on}, zero)
    expect('间接被卡栏：中、顶，带卡点链', {x['id'] for x in b['indirect_blocked_units']} == {mid, top}
           and [x for x in b['indirect_blocked_units'] if x['id'] == top][0]['via'][0]['path'] == [top, mid, low],
           b['indirect_blocked_units'])
    expect('等待上游栏收等的人，写 waiting_on', [(x['id'], x['waiting_on']) for x in b['waiting_units']] == [(waiter, [wait_on])], b)
    expect('大卡点：直接 1 + 间接 2 = 3，排第一', (b['leverage'][0]['id'], b['leverage'][0]['count']) == (big, 3)
           and b['leverage'][0]['indirect'] == sorted([mid, top]), b['leverage'])
    expect('小卡点：直接 1、间接 0，排第二', (b['leverage'][1]['id'], b['leverage'][1]['count']) == (small, 1)
           and b['leverage'][1]['indirect'] == [], b['leverage'])
    code, out = cli('brief', '--space', root, '--now', NOW)
    expect('brief 文字输出含间接被卡与等待上游栏、高杠杆口径说明', code == 0 and '间接被卡单元（' in out
           and '等待上游单元（' in out and '直接加间接' in out, out)
    # 等待上游栏：被等的单元没卡点
    root2 = os.path.join(T, 'sp2')
    init_space(root2)
    u1, u2 = mk(root2, 'unit', title='甲'), mk(root2, 'unit', title='乙')
    link(root2, u2, 'depends_on', u1)
    b2 = analysis.brief(load(root2), NOW_DT)
    expect('甲可推进、乙等待上游单元：零阻塞栏只收甲，等待栏收乙并写 waiting_on',
           [x['id'] for x in b2['zero_block_units']] == [u1]
           and [(x['id'], x['waiting_on']) for x in b2['waiting_units']] == [(u2, [u1])], b2)
    code, j = cli_json('brief', '--space', root, '--now', NOW)
    expect('brief --json 含 indirect_blocked_units、waiting_units',
           code == 0 and {'indirect_blocked_units', 'waiting_units'} <= set(j['result']), j)

print('\n[5] 交接门禁：依赖的单元要已可交接 / 已交接，或同包交出')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    a, b = ready_unit(root, '依赖方'), ready_unit(root, '被依赖方')
    link(root, a, 'depends_on', b)
    r = handoff.gate(load(root), a, NOW_DT)
    x = [e for e in r['extra'] if e['key'] == 'depends_on'][0]
    expect('被依赖方还是收敛中：gate 的依赖条不满足，结论不能交接',
           x['result'] == '不满足' and r['verdict'] == '不能交接' and b in x['reasons'][0], r)
    move(root, a, '可交接')
    move(root, b, '可交接')
    r = handoff.gate(load(root), a, NOW_DT)
    expect('被依赖方可交接：依赖条满足', [e for e in r['extra'] if e['key'] == 'depends_on'][0]['result'] == '满足'
           and r['verdict'] == '无条件', r)
    move(root, b, '收敛中', note='退回')
    r = handoff.gate(load(root), a, NOW_DT, package={b})
    expect('同包交出：被依赖方虽是收敛中，依赖条也满足', [e for e in r['extra'] if e['key'] == 'depends_on'][0]['result'] == '满足')
    move(root, b, '可交接')
    code, out = cli('gate', a, '--space', root, '--now', NOW)
    expect('gate 文字输出有依赖条', '依赖的单元已可交接、已交接，或同包交出：满足' in out, out)
    # 单独交依赖方：被依赖方也是可交接，通过；再造一个未到可交接的被依赖方，单独交失败、同包交（要求其自身过门禁）
    c = ready_unit(root, '第三方')
    link(root, a, 'depends_on', c)
    got = refused(handoff.handoff, load(root), [a], now=NOW)
    expect('只交依赖方、第三方还是收敛中：handoff 被门禁拒，GATE_FAILED', got == ['GATE_FAILED'], got)
    move(root, c, '可交接')
    h = handoff.handoff(load(root), [a, b, c], now=NOW)
    expect('三个一起交：成功', len(h['object']['units']) == 3, h['object'])
    # 作废的依赖不拦
    d, e = ready_unit(root, '依赖作废者'), mk(root, 'unit', title='将作废')
    link(root, d, 'depends_on', e)
    move(root, e, '作废', note='废')
    move(root, d, '可交接')
    r = handoff.gate(load(root), d, NOW_DT)
    expect('依赖的单元已作废：依赖条不拦', [x for x in r['extra'] if x['key'] == 'depends_on'][0]['result'] == '满足', r)

print('\n[6] check 警告 BLOCKER_UNANCHORED（只警告，不报错）')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un = mk(root, 'unit', title='单元')
    iss_open = mk(root, 'issue', 'grade=拍板级', status='待答', title='待答没挂')
    iss_ok = mk(root, 'issue', 'grade=拍板级', status='待答', title='待答已挂')
    iss_def = mk(root, 'issue', 'grade=默认项', 'default_value=x', status='已登记', title='默认项')
    mm_open = mk(root, 'mismatch', title='错位没挂')
    mm_done = mk(root, 'mismatch', 'owed=[]', title='错位已处置')
    mm_about = mk(root, 'mismatch', title='错位只 about')
    link(root, iss_ok, 'blocks', un)
    link(root, mm_about, 'about', un)
    code, j = cli_json('check', '--space', root)
    warns = {w['where'] for w in j['warnings'] if w['code'] == 'BLOCKER_UNANCHORED'}
    expect('报：待答没挂、错位没挂、错位只 about；不报：已挂 blocks、默认项、已处置错位',
           warns == {iss_open, mm_open, mm_about}, warns)
    expect('只是警告：退出码 0，errors 为空', code == 0 and not j['errors'], j)
    link(root, mm_open, 'blocks', un)
    code, j = cli_json('check', '--space', root)
    warns = {w['where'] for w in j['warnings'] if w['code'] == 'BLOCKER_UNANCHORED'}
    expect('补上 blocks 后该条警告消失', mm_open not in warns and iss_open in warns, warns)

print('\n[7] 子单元：parent 写原单元，原单元 depends_on 子单元')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    parent = mk(root, 'unit', title='原单元')
    child = mk(root, 'unit', f'parent={parent}', title='子单元')
    link(root, parent, 'depends_on', child)
    blk = mk(root, 'issue', 'grade=拍板级', status='待答', title='子单元的堵点')
    link(root, blk, 'blocks', child)
    st = states(root)
    expect('子单元直接被卡、原单元间接被卡', (st[child]['state'], st[parent]['state']) == ('直接被卡', '间接被卡'), st)
    expect('parent 与 depends_on 方向不成环', refused(ops.link, load(root), child, 'depends_on', parent, now=NOW) == ['DEPENDS_CYCLE'])
    code, j = cli_json('check', '--space', root)
    expect('check 无 DEPENDS_CYCLE 错误', not any(e['code'] == 'DEPENDS_CYCLE' for e in j['errors']), j)

finish()
