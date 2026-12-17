#!/usr/bin/env python3
"""dd.py 自主档位与 AI 暂定拍板回归（08 §24 数据层，取值 08 §25）：autonomy 缺省与改档、非全自动拒写 AI 暂定、
确认与推翻的流转、档位改回后的警告、交接门禁拦暂定（含契约的 decided_by）、阻塞默认口径、
brief / 看板 / 拍板视图 / 单元视图单列、unanchored_reason 豁免。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_provisional.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (body_of, NOW, cli, cli_json, expect, finish, init_space, load, ops, refused,  # noqa: E402
                         snapshot_tree, write)
from dd import analysis, board, handoff  # noqa: E402
from dd.analysis import parse_now  # noqa: E402

NOW_DT = parse_now(NOW)
ADVICE = json.dumps({'source': '旗舰模型甲', 'confidence': '0.7', 'rationale': '按上游书面约定'}, ensure_ascii=False)


def mk(root, type_, *pairs, status=None, title=None):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), now=NOW)['id']


def link(root, a, rel, b):
    ops.link(load(root), a, rel, b, now=NOW)


def move(root, oid, to, note=None, pairs=None):
    return ops.move(load(root), oid, to, note, pairs=pairs, now=NOW)


def sp_id(root):
    return load(root).space_obj['id']


def set_autonomy(root, level):
    ops.set_fields(load(root), sp_id(root), [f'autonomy={level}'], now=NOW)


def prov(root, title='暂定拍板'):
    return mk(root, 'decision', f'advice={ADVICE}', 'decider=AI', status='AI 暂定', title=title)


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


def read(root, rel):
    with open(os.path.join(root, 'views', *rel.split('/')), encoding='utf-8') as f:
        return f.read()


print('[1] autonomy：缺省引导、可改、取值受限、brief 输出')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    code, j = cli_json('brief', '--space', root, '--now', NOW)
    expect('space.json 没写 autonomy：brief 输出档位「引导」', code == 0 and j['result']['autonomy'] == '引导', j)
    code, out = cli('brief', '--space', root, '--now', NOW)
    expect('brief 文字输出带「自主档位：引导」与 AI 暂定拍板栏', '自主档位：引导' in out and 'AI 暂定拍板（0' in out, out)
    expect('检查：缺省空间 check 无错误', cli_json('check', '--space', root)[0] == 0)
    sid = sp_id(root)
    code, j = cli_json('set', sid, 'autonomy=推进', '--space', root)
    expect('dd set <空间ID> autonomy=推进 成功', code == 0 and j['result']['object']['autonomy'] == '推进', j)
    code, j = cli_json('brief', '--space', root, '--now', NOW)
    expect('改档后 brief 输出「推进」', j['result']['autonomy'] == '推进', j)
    before = snapshot_tree(root)
    code, j = cli_json('set', sid, 'autonomy=随便', '--space', root)
    expect('非法取值被拒（FIELD_TYPE）、一个字节都没改',
           code == 1 and any(e['code'] == 'FIELD_TYPE' for e in j['errors']) and snapshot_tree(root) == before, j)
    code, j = cli_json('set', sid, '--unset', 'autonomy', '--space', root)
    expect('--unset autonomy 回到缺省引导', code == 0 and 'autonomy' not in j['result']['object'], j)
    code, j = cli_json('brief', '--space', root, '--now', NOW)
    expect('撤掉字段后 brief 又是「引导」', j['result']['autonomy'] == '引导', j)

print('\n[2] 非全自动拒写 AI 暂定；全自动要 advice')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    for level in (None, '引导', '推进'):
        if level:
            set_autonomy(root, level)
        before = snapshot_tree(root)
        got = refused(ops.new, load(root), 'decision', '暂定', '张强', 'AI 暂定', [f'advice={ADVICE}'], now=NOW)
        expect(f'档位 {level or "缺省"}：写 AI 暂定被拒 PROVISIONAL_NOT_ALLOWED，空间没变',
               got == ['PROVISIONAL_NOT_ALLOWED'] and snapshot_tree(root) == before, got)
    code, j = cli_json('new', 'decision', '--title', 'x', '--owner', '张强', '--status', 'AI 暂定',
                       '--set', f'advice={ADVICE}', '--space', root)
    expect('命令行同样被拒，退出码 1', code == 1 and j['errors'][0]['code'] == 'PROVISIONAL_NOT_ALLOWED', j)
    expect('已定等其他初始状态在非全自动档照常能写',
           refused(ops.new, load(root), 'decision', '正式', '张强', '已定', ['decider=张强'], now=NOW) is None)
    set_autonomy(root, '全自动')
    got = refused(ops.new, load(root), 'decision', '无建议', '张强', 'AI 暂定', ['decider=AI'], now=NOW)
    expect('全自动档：AI 暂定不带 advice 被拒（FIELD_MISSING）', got == ['FIELD_MISSING'], got)
    bad = json.dumps({'source': '甲', 'confidence': '0.5'}, ensure_ascii=False)
    got = refused(ops.new, load(root), 'decision', '缺项', '张强', 'AI 暂定', [f'advice={bad}'], now=NOW)
    expect('advice 缺 rationale 被拒', got == ['FIELD_MISSING'], got)
    bad = json.dumps({'source': '甲', 'confidence': '0.5', 'rationale': '乙', 'x': 1}, ensure_ascii=False)
    got = refused(ops.new, load(root), 'decision', '多项', '张强', 'AI 暂定', [f'advice={bad}'], now=NOW)
    expect('advice 多出字段被拒（FIELD_UNKNOWN）', got == ['FIELD_UNKNOWN'], got)
    d = prov(root)
    o = load(root).objects[d]
    expect('全自动档写入成功：状态 AI 暂定、advice 原样记下', o['status'] == 'AI 暂定' and o['advice']['source'] == '旗舰模型甲', o)
    expect('「AI 暂定」不能作为 move 的目标（没有入边）',
           refused(ops.move, load(root), mk(root, 'decision', 'decider=张强', status='已定'), 'AI 暂定', now=NOW) is not None)

print('\n[3] 确认与推翻')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    set_autonomy(root, '全自动')
    d1, d2, d3 = prov(root, '甲'), prov(root, '乙'), prov(root, '丙')
    got = refused(ops.move, load(root), d1, '已定', now=NOW)
    expect('move AI 暂定 → 已定 被拒 GUARD_CONFIRM（必须走 confirm）', got == ['GUARD_CONFIRM'], got)
    code, j = cli_json('confirm', d1, '--decider', '陈靓', '--space', root)
    o = load(root).objects[d1]
    expect('dd confirm：转已定，decider 改为负责人，history.by 是负责人',
           code == 0 and o['status'] == '已定' and o['decider'] == '陈靓'
           and o['history'][-1]['from'] == 'AI 暂定' and o['history'][-1]['by'] == '陈靓', j)
    expect('advice 留在已确认的拍板上作留痕', o['advice']['source'] == '旗舰模型甲')
    code, j = cli_json('confirm', d1, '--decider', '陈靓', '--space', root)
    expect('已确认的再确认：CONFIRM_STATE', code == 1 and j['errors'][0]['code'] == 'CONFIRM_STATE', j)
    code, j = cli_json('confirm', d2, '--space', root)
    expect('不给 --decider：用法错误，退出码 2', code == 2, (code, j))
    un = mk(root, 'unit', title='单元')
    expect('confirm 只用于拍板（CONFIRM_TYPE）', refused(ops.confirm, load(root), un, '陈靓', now=NOW) == ['CONFIRM_TYPE'])
    # 推翻一：新拍板 corrects 它，再 move 被修正
    new = mk(root, 'decision', 'decider=陈靓', status='已定', title='正式拍板')
    link(root, new, 'corrects', d2)
    move(root, d2, '被修正')
    expect('推翻：AI 暂定 → 被修正（新拍板 corrects 它）', load(root).objects[d2]['status'] == '被修正')
    # 推翻二：撤题
    move(root, d3, '已撤题', note='题目不成立')
    expect('推翻：AI 暂定 → 已撤题', load(root).objects[d3]['status'] == '已撤题')
    code, j = cli_json('check', '--space', root)
    expect('流转完后 check 无错误', code == 0 and not j['errors'], j)
    expect('被修正 / 已撤题是终态，不再回暂定', refused(ops.move, load(root), d3, '已定', now=NOW) == ['TRANSITION_TERMINAL'])

print('\n[4] 档位改回别的档：已有 AI 暂定保留，check 警告待确认')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    set_autonomy(root, '全自动')
    d = prov(root)
    code, j = cli_json('check', '--space', root)
    expect('全自动档下不警告', code == 0 and not [w for w in j['warnings'] if w['code'] == 'PROVISIONAL_PENDING_CONFIRM'], j)
    set_autonomy(root, '引导')
    expect('改回引导档后 AI 暂定拍板没被删', load(root).objects[d]['status'] == 'AI 暂定')
    code, j = cli_json('check', '--space', root)
    w = [x for x in j['warnings'] if x['code'] == 'PROVISIONAL_PENDING_CONFIRM']
    expect('check：PROVISIONAL_PENDING_CONFIRM 警告指向该拍板，仍只是警告（退出码 0）',
           code == 0 and [x['where'] for x in w] == [d] and not j['errors'], j)
    expect('改档、写别的对象都不被已有的暂定拦住', refused(ops.new, load(root), 'issue', '随便', '张强', None, None, now=NOW) is None)
    cli_json('confirm', d, '--decider', '陈靓', '--space', root)
    code, j = cli_json('check', '--space', root)
    expect('确认后警告消失', not [x for x in j['warnings'] if x['code'] == 'PROVISIONAL_PENDING_CONFIRM'], j)

print('\n[5] 交接门禁：依据里有 AI 暂定拍板不放行（含契约的 decided_by）')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    set_autonomy(root, '全自动')
    a = ready_unit(root, '甲单元')
    expect('没挂暂定时门禁照常放行（provisional 条满足）',
           [x for x in handoff.gate(load(root), a, NOW_DT)['extra'] if x['key'] == 'provisional'][0]['result'] == '满足'
           and handoff.gate(load(root), a, NOW_DT)['verdict'] == '无条件')
    d = prov(root)
    link(root, a, 'decided_by', d)
    move(root, a, '可交接')
    r = handoff.gate(load(root), a, NOW_DT)
    x = [e for e in r['extra'] if e['key'] == 'provisional'][0]
    expect('单元 decided_by 暂定拍板：门禁不满足，结论不能交接，理由写出拍板与确认办法',
           x['result'] == '不满足' and r['verdict'] == '不能交接' and d in x['reasons'][0] and 'dd confirm' in x['reasons'][0], r)
    code, out = cli('gate', a, '--space', root, '--now', NOW)
    expect('gate 文字输出有这一条附加项', '依据里没有 AI 暂定拍板' in out and '不满足' in out, out)
    expect('handoff 整体拒绝 GATE_FAILED', refused(handoff.handoff, load(root), [a], now=NOW) == ['GATE_FAILED'])
    ops.confirm(load(root), d, '陈靓', now=NOW)
    r = handoff.gate(load(root), a, NOW_DT)
    expect('确认后门禁放行', r['verdict'] == '无条件', r)
    # 契约的 decided_by
    b = ready_unit(root, '乙单元')
    ct = mk(root, 'contract', 'scope=单元间', 'level=可协商', 'producer=甲', 'consumer=乙', title='契约')
    link(root, ct, 'binds', b)
    d2 = prov(root, '契约依据')
    link(root, ct, 'decided_by', d2)
    r = handoff.gate(load(root), b, NOW_DT)
    x = [e for e in r['extra'] if e['key'] == 'provisional'][0]
    expect('约束本单元的契约 decided_by 暂定拍板：同样不放行', x['result'] == '不满足' and d2 in x['reasons'][0], r)
    move(root, d2, '已撤题', note='撤')
    expect('暂定被撤题后门禁放行', [e for e in handoff.gate(load(root), b, NOW_DT)['extra'] if e['key'] == 'provisional'][0]['result'] == '满足')

print('\n[6] 阻塞默认口径：AI 暂定不改变阻塞判定，单元挂「暂定 N」')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    set_autonomy(root, '全自动')
    un = mk(root, 'unit', title='被卡单元')
    iss = mk(root, 'issue', 'grade=拍板级', status='待答', title='卡点事项')
    link(root, iss, 'blocks', un)
    sp = load(root)
    expect('事项待答：单元直接被卡', analysis.unit_states(sp, analysis.Graph(sp))[un]['state'] == '直接被卡')
    d = prov(root)
    link(root, un, 'decided_by', d)
    sp = load(root)
    expect('落了 AI 暂定拍板、事项没处置：仍直接被卡（暂定拍板不解除阻塞）',
           analysis.unit_states(sp, analysis.Graph(sp))[un]['state'] == '直接被卡')
    move(root, iss, '已答待吸收')
    move(root, iss, '已处置', pairs=['exit=转拍板'])
    sp = load(root)
    g = analysis.Graph(sp)
    expect('事项按暂定拍板处置（已处置）后：不再卡，单元可推进',
           analysis.unit_states(sp, g)[un]['state'] == '可推进')
    expect('同一单元的依据里带 1 条暂定拍板（门禁兜底、看板标「暂定 1」）', analysis.unit_provisional(sp, g, un) == [d])

print('\n[7] 单列：brief、看板 json 与 html、拍板视图、单元视图')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    a, b = mk(root, 'unit', title='依赖暂定的单元'), mk(root, 'unit', title='干净单元')
    write(root, body_of(root, a), '正文\n')
    write(root, body_of(root, b), '正文\n')
    done = mk(root, 'decision', 'decider=张强', status='已定', title='正式拍板')
    link(root, b, 'decided_by', done)
    cli_json('render', '--space', root)
    expect('无暂定时拍板视图不出现暂定一节（与旧版输出一致）', 'AI 暂定拍板' not in read(root, 'decisions.md'))
    expect('无暂定时单元视图不出现暂定一节', 'AI 暂定拍板' not in read(root, f'units/{board.unit_files(load(root))[a]}'))
    set_autonomy(root, '全自动')
    d = prov(root, '暂定的拍板')
    link(root, a, 'decided_by', d)
    code, j = cli_json('brief', '--space', root, '--now', NOW)
    pd = j['result']['provisional_decisions']
    expect('brief：provisional_decisions 列出暂定拍板、建议来源、依赖它的单元',
           [x['id'] for x in pd] == [d] and pd[0]['advice']['source'] == '旗舰模型甲' and pd[0]['units'] == [a], pd)
    code, out = cli('brief', '--space', root, '--now', NOW)
    expect('brief 文字：AI 暂定拍板栏列出拍板与依赖单元', 'AI 暂定拍板（1' in out and d in out and a in out and '旗舰模型甲' in out, out)
    code, j = cli_json('board', '--format', 'json', '--space', root)
    r = j['result']
    un = {u['id']: u for u in r['units']}
    expect('board json：顶层 provisional 列表带建议来源与依赖单元；space.autonomy 为全自动',
           [x['id'] for x in r['provisional']] == [d] and r['provisional'][0]['units'] == [a]
           and r['provisional'][0]['advice']['confidence'] == '0.7' and r['space']['autonomy'] == '全自动', r)
    expect('board json：单元节点 provisional 只在依赖暂定的单元上有',
           [x['id'] for x in un[a]['provisional']] == [d] and un[b]['provisional'] == [], un)
    html = read(root, 'board.html')
    expect('board.html：节点上有「暂定 1」标记，页内有暂定表', '暂定 1' in html and 'AI 暂定拍板（待负责人确认或推翻）' in html)
    expect('board.html 内联数据与 json 一致（含 provisional）', '"provisional"' in html and d in html)
    dec = read(root, 'decisions.md')
    expect('拍板视图单列一节：AI 暂定拍板（1…）、列依赖它的单元；暂定的拍板不再出现在「其他拍板」表',
           '## AI 暂定拍板（1' in dec and '## 其他拍板' in dec and dec.index('## 其他拍板') > dec.index(d)
           and dec.count(f'({d})]') == 1 and f'({a})]' in dec, dec)
    pg = read(root, f'units/{board.unit_files(load(root))[a]}')
    expect('单元视图：「依据里的 AI 暂定拍板」一节与依据表里的状态', '## 依据里的 AI 暂定拍板' in pg and d in pg and 'AI 暂定' in pg and '旗舰模型甲' in pg, pg)
    expect('干净单元的视图没有暂定一节', '依据里的 AI 暂定拍板' not in read(root, f'units/{board.unit_files(load(root))[b]}'))
    cli_json('confirm', d, '--decider', '陈靓', '--space', root)
    code, j = cli_json('board', '--format', 'json', '--space', root)
    expect('确认后看板与 brief 不再列它', j['result']['provisional'] == []
           and cli_json('brief', '--space', root, '--now', NOW)[1]['result']['provisional_decisions'] == [])
    code, j = cli_json('render', '--space', root)
    expect('再 render：暂定一节消失', code == 0 and 'AI 暂定拍板' not in read(root, 'decisions.md'))

print('\n[8] unanchored_reason：写了就不报 BLOCKER_UNANCHORED')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    mk(root, 'unit', title='单元')
    iss = mk(root, 'issue', 'grade=拍板级', status='待答', title='不卡任何单元的事项')
    mm = mk(root, 'mismatch', title='不卡任何单元的错位')
    other = mk(root, 'issue', 'grade=拍板级', status='待答', title='没写理由的事项')
    code, j = cli_json('check', '--space', root)
    warns = {w['where'] for w in j['warnings'] if w['code'] == 'BLOCKER_UNANCHORED'}
    expect('起点：三条都报', warns == {iss, mm, other}, warns)
    code, j = cli_json('set', iss, 'unanchored_reason=只是背景讨论，不影响任何单元', '--space', root)
    expect('事项可写 unanchored_reason', code == 0, j)
    code, j = cli_json('set', mm, 'unanchored_reason=对方已口头认错，只留痕', '--space', root)
    expect('错位可写 unanchored_reason', code == 0, j)
    code, j = cli_json('check', '--space', root)
    warns = {w['where'] for w in j['warnings'] if w['code'] == 'BLOCKER_UNANCHORED'}
    expect('写了理由的两条不再报，没写的仍报', warns == {other}, warns)
    expect('警告文案给出豁免写法', 'unanchored_reason' in [w for w in j['warnings'] if w['where'] == other][0]['message'])
    code, j = cli_json('set', other, 'unanchored_reason=', '--space', root)
    expect('空串理由被拒（FIELD_TYPE），不算豁免', code == 1 and j['errors'][0]['code'] == 'FIELD_TYPE', j)
    expect('设计单元没有这个字段（FIELD_UNKNOWN）',
           refused(ops.set_fields, load(root), next(u for u, o in load(root).objects.items() if o['type'] == 'unit'),
                   ['unanchored_reason=x'], now=NOW) == ['FIELD_UNKNOWN'])
    code, out = cli('board', '--format', 'json', '--space', root)
    expect('未归属视图仍列出它们（豁免只管警告，不改归属口径）', iss in json.dumps(json.loads(out)['unattached'], ensure_ascii=False))

print('\n[9] close-check：留有 AI 暂定拍板给 PROVISIONAL_AT_CLOSE 警告，不改结论档位（0.14.0）')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    code, j = cli_json('close-check', '--space', root, '--now', NOW)
    expect('起点：没有暂定时无此警告、provisional 为空',
           code == 0 and j['result']['provisional'] == [] and
           not [w for w in j['warnings'] if w['code'] == 'PROVISIONAL_AT_CLOSE'], j['warnings'])
    set_autonomy(root, '全自动')
    d = prov(root, '收尾时的暂定')
    un = mk(root, 'unit', title='用暂定的单元')
    link(root, un, 'decided_by', d)
    code, j = cli_json('close-check', '--space', root, '--now', NOW)
    ws = [w for w in j['warnings'] if w['code'] == 'PROVISIONAL_AT_CLOSE']
    expect('全自动档：每条暂定一条警告，where 是拍板 ID', code == 0 and [w['where'] for w in ws] == [d], j['warnings'])
    expect('警告文案给出 confirm 与推翻两条路', ws and 'dd confirm' in ws[0]['message'] and 'corrects' in ws[0]['message'], ws)
    expect('result.provisional 列出依赖它的单元', j['result']['provisional'][0]['units'] == [un], j['result']['provisional'])
    with_prov = j['result']['verdict']
    set_autonomy(root, '引导')
    code, j = cli_json('close-check', '--space', root, '--now', NOW)
    expect('改回引导档仍报（任何档位都报）', [w['where'] for w in j['warnings'] if w['code'] == 'PROVISIONAL_AT_CLOSE'] == [d])
    code, out = cli('close-check', '--space', root, '--now', NOW)
    expect('文字输出单列「AI 暂定拍板」一栏', 'AI 暂定拍板（1' in out, out)
    cli_json('confirm', d, '--decider', '陈靓', '--space', root)
    code, j = cli_json('close-check', '--space', root, '--now', NOW)
    expect('确认后警告消失', not [w for w in j['warnings'] if w['code'] == 'PROVISIONAL_AT_CLOSE'], j['warnings'])
    expect('结论档位不因暂定改变（确认前后同一档）', j['result']['verdict'] == with_prov, (with_prov, j['result']['verdict']))

finish()
