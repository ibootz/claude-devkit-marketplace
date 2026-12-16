#!/usr/bin/env python3
"""dd.py 数据层回归：ID 生成与重抽、16 类对象新建、非法字段拒写、状态机流转与终态、
引用两端类型、写入格式、命令行退出码与 --json。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_data.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (body_of, NOW, SeqRng, cli, cli_json, expect, finish, ids, init_space, load, ops,
                         refused, snapshot_tree, store, write)
from dd.schema import PREFIX  # noqa: E402  （_dd_helpers 负责把 scripts/ 放进 sys.path）


def mk(root, type_, *pairs, status=None, title=None, rng=None):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), rng=rng, now=NOW)


def mv(root, oid, to, note=None, *pairs):
    return ops.move(load(root), oid, to, note, None, list(pairs), now=NOW)


def lk(root, a, rel, b):
    return ops.link(load(root), a, rel, b, now=NOW)


print('\n[1] ID 生成：字母表、格式、撞号重抽')
expect('字母表 31 个字符且不含 0 O 1 I L',
       len(ids.ID_ALPHABET) == 31 and not set('0O1IL') & set(ids.ID_ALPHABET))
expect('IS-4M8D 合格，IS-4M0D / IS-4m8d / XX-4M8D / IS-4M8 不合格',
       ids.is_id('IS-4M8D') and not any(ids.is_id(x) for x in ('IS-4M0D', 'IS-4m8d', 'XX-4M8D', 'IS-4M8')))
rng = SeqRng('AAAA', 'AAAA', 'BBBB')
expect('撞号两次后第三次抽到 BBBB', ids.new_id('issue', {'IS-AAAA'}, rng) == 'IS-BBBB')
try:
    ids.new_id('issue', {'IS-AAAA'}, SeqRng('AAAA' * ids.MAX_DRAWS))
    expect('一直撞号时抛 IdExhausted', False)
except ids.IdExhausted:
    expect('一直撞号时抛 IdExhausted', True)

with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    first = mk(root, 'issue', rng=SeqRng('CCCC'))
    second = mk(root, 'issue', rng=SeqRng('CCCC', 'DDDD'))
    expect('new 遇到空间里已有的 IS-CCCC 时重抽', first['id'] == 'IS-CCCC' and second['id'] == 'IS-DDDD')
    codes = refused(mk, root, 'issue', rng=SeqRng('CCCC' * ids.MAX_DRAWS))
    expect('抽满上限仍撞号时拒绝 ID_EXHAUSTED', codes == ['ID_EXHAUSTED'], codes)

print('\n[2] 16 类对象：init 建 space，其余 15 类 new，check 全过，文件位置与写法')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    sp = init_space(root)
    expect('init 建出 data/ design/ records/ snapshots/ views/ 与 space.json',
           all(os.path.isdir(os.path.join(root, d)) for d in store.SUBDIRS)
           and sp.space_obj['id'].startswith('SP-'))
    us = mk(root, 'upstream', 'relation=供需')
    sn = mk(root, 'snapshot', f'upstream={us["id"]}', f'taken_at={NOW}')
    made = {
        'upstream': us, 'snapshot': sn,
        'fact': mk(root, 'fact', f'upstream={us["id"]}', f'snapshot={sn["id"]}', 'maturity=实现中',
                   'verified_at=2026-12-13'),
        'requirement': mk(root, 'requirement', f'upstream={us["id"]}', 'withdrawn=false'),
        'unit': mk(root, 'unit'),
        'contract': mk(root, 'contract', 'scope=单元间', 'level=红线', 'frozen=false'),
        'issue': mk(root, 'issue'),
        'decision': mk(root, 'decision', status='已定'),
        'assumption': mk(root, 'assumption', 'blocking=true'),
        'mismatch': mk(root, 'mismatch', 'parties={"平台": "定接口"}', 'owed=平台,产品'),
        'request': mk(root, 'request', 'target=平台', 'sent=false'),
        'workaround': mk(root, 'workaround', 'exit_condition=平台上线批量接口'),
        'record': mk(root, 'record', 'kind=拷问', title='第一轮 拷问/接口'),
        'handoff': mk(root, 'handoff', 'version=1', 'units=[]'),
        'term': mk(root, 'term', 'ours=人群要求模型'),
    }
    expect('15 类各自的 ID 前缀正确',
           all(o['id'][:2] == PREFIX[t] for t, o in made.items()))
    expect('每个对象都落在 data/<type>/<ID>.json',
           all(os.path.isfile(os.path.join(root, 'data', t, o['id'] + '.json')) for t, o in made.items()))
    expect('有状态机的五类取到初始状态',
           (made['unit']['status'], made['issue']['status'], made['assumption']['status'],
            made['record']['status'], made['decision']['status']) == ('探索中', '新事项', '未验证', '有效', '已定'))
    expect('没有状态机的类型不带 status', 'status' not in made['fact'] and 'status' not in made['term'])
    expect('unit 的 body 自动为 design/<ID>-<清洗后的标题>.md', made['unit']['body'] == f'design/{made["unit"]["id"]}-unit-样例.md',
           made['unit']['body'])
    expect('record 的 body 为 records/<日期>-<ID>-<标题>.md，标题里的斜杠与空格被替换',
           made['record']['body'] == f'records/20261213-{made["record"]["id"]}-第一轮-拷问-接口.md', made['record']['body'])
    with open(os.path.join(root, 'data', 'term', made['term']['id'] + '.json'), encoding='utf-8') as f:
        raw = f.read()
    expect('JSON 写法：中文原文、缩进 2、键排序、末尾换行',
           '人群要求模型' in raw and raw.endswith('}\n') and '\n  "created"' in raw
           and raw == store.dumps(json.loads(raw)), raw[:120])
    code, out = cli('check', '--space', root)
    expect('check 全过、退出码 0', code == 0 and '0 个错误' in out, out)

print('\n[3] 非法字段与取值：拒绝写入且不改任何文件')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    un0 = mk(root, 'unit')
    before = snapshot_tree(root)
    cases = [
        ('未知字段', lambda: mk(root, 'term', 'colour=红'), 'FIELD_UNKNOWN'),
        ('枚举取值不对', lambda: mk(root, 'upstream', 'relation=合作'), 'FIELD_TYPE'),
        ('布尔写成别的', lambda: mk(root, 'assumption', 'blocking=maybe'), 'FIELD_TYPE'),
        ('缺专有必填字段 blocking', lambda: mk(root, 'assumption'), 'FIELD_MISSING'),
        ('ID 字段指向不存在的对象', lambda: mk(root, 'fact', 'upstream=US-ZZZZ'), 'REF_BROKEN'),
        ('ID 字段前缀类型不对', lambda: mk(root, 'fact', f'upstream={us["id"]}', f'snapshot={us["id"]}'), 'FIELD_TYPE'),
        ('无状态机的类型带 --status', lambda: mk(root, 'term', status='有效'), 'STATUS_FORBIDDEN'),
        ('新建状态不是初始状态', lambda: mk(root, 'unit', status='收敛中'), 'STATUS_INITIAL'),
        ('拍板不给 --status', lambda: mk(root, 'decision'), 'STATUS_REQUIRED'),
        ('body 跑出 design/', lambda: mk(root, 'unit', 'body=../x.md'), 'BODY_PATH'),
        ('strength 取值不对', lambda: mk(root, 'unit', 'strength=猜测'), 'FIELD_TYPE'),
        ('clock 缺 deadline 与 trigger', lambda: mk(root, 'issue', 'clock={"on_expire": "升级"}'), 'FIELD_MISSING'),
        ('clock.deadline 不是日期', lambda: mk(root, 'issue', 'clock={"deadline": "下周"}'), 'FIELD_TYPE'),
        ('new space 走 init', lambda: mk(root, 'space'), 'USAGE'),
        ('set 改 status', lambda: ops.set_fields(load(root), us['id'], ['status=x']), 'FIELD_READONLY'),
        ('set 改 refs', lambda: ops.set_fields(load(root), us['id'], ['refs=[]']), 'FIELD_READONLY'),
        ('set 改 history', lambda: ops.set_fields(load(root), us['id'], ['history=[]']), 'FIELD_READONLY'),
        ('set 不存在的对象', lambda: ops.set_fields(load(root), 'US-ZZZZ', ['title=x']), 'NOT_FOUND'),
        ('basis 指向设计单元（只能是事实、拍板、过程记录）',
         lambda: mk(root, 'decision', f'basis={un0["id"]}', status='已定'), 'REF_TYPE'),
        ('basis 里的 ID 断链', lambda: mk(root, 'unit', 'basis=FA-ZZZZ,https://x/y.py:12'), 'REF_BROKEN'),
    ]
    for label, fn, code in cases:
        got = refused(fn)
        expect(f'{label} → {code}', got is not None and code in got, got)
    expect('以上全部被拒后空间一个字节都没变', snapshot_tree(root) == before)
    ok = ops.set_fields(load(root), us['id'], ['location=git@x/y', 'maturity_rules=["tag 即发布"]'], now=NOW)
    expect('set 合法字段成功，数组按 JSON 解析', ok['maturity_rules'] == ['tag 即发布'])
    ok = ops.set_fields(load(root), us['id'], [], ['location'], now=NOW)
    expect('--unset 删掉可选字段', 'location' not in ok)

print('\n[4] 设计单元状态机')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un = mk(root, 'unit')['id']
    expect('探索中 → 收敛中 无正文被拒 GUARD_BODY', refused(mv, root, un, '收敛中') == ['GUARD_BODY'])
    write(root, body_of(root, un), '# 单元\n\n〔判断〕先按批量接口设计。\n')
    o = mv(root, un, '收敛中')
    expect('有正文后 探索中 → 收敛中 成功并写 history',
           o['status'] == '收敛中' and o['history'] == [
               {'at': NOW, 'from': '探索中', 'to': '收敛中', 'by': '张强', 'note': ''}], o.get('history'))
    expect('收敛中 → 探索中 规格未定义被拒', refused(mv, root, un, '探索中') == ['TRANSITION_UNDEFINED'])
    expect('收敛中 → 已交接 跳步被拒', refused(mv, root, un, '已交接') == ['TRANSITION_UNDEFINED'])
    mv(root, un, '可交接')
    expect('可交接 → 已交接 不在任何交接包里被拒', refused(mv, root, un, '已交接') == ['INVARIANT'])
    mk(root, 'handoff', 'version=1', f'units={un}')
    expect('进了交接包后 可交接 → 已交接 成功', mv(root, un, '已交接')['status'] == '已交接')
    expect('已交接 → 收敛中 不写理由被拒', refused(mv, root, un, '收敛中') == ['GUARD_NOTE'])
    o = mv(root, un, '收敛中', '实施回流分诊为要改设计')
    expect('已交接 → 收敛中 带理由成功，history 共 4 条首尾相接',
           len(o['history']) == 4 and all(o['history'][i]['to'] == o['history'][i + 1]['from'] for i in range(3)))
    expect('收敛中 → 暂缓 不带 clock.deadline 被拒', refused(mv, root, un, '暂缓') == ['INVARIANT'])
    o = mv(root, un, '暂缓', None, 'clock={"deadline": "2027-01-10", "trigger": "平台发版"}')
    expect('move 带 --set clock 原子进入暂缓', o['status'] == '暂缓' and o['clock']['deadline'] == '2027-01-10')
    expect('暂缓 → 作废 不写理由被拒', refused(mv, root, un, '作废') == ['GUARD_NOTE'])
    mv(root, un, '作废', '需求撤回')
    expect('作废是终态，作废 → 收敛中 被拒 TRANSITION_TERMINAL',
           refused(mv, root, un, '收敛中', '复活') == ['TRANSITION_TERMINAL'])
    expect('不存在的状态名被拒', refused(mv, root, mk(root, 'unit')['id'], '完成') == ['STATUS_VALUE'])
    expect('没有状态机的类型不能 move', refused(mv, root, mk(root, 'term')['id'], '有效') == ['NO_MACHINE'])

print('\n[5] 事项状态机与分级')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    expect('默认项缺 default_value 被拒', refused(mk, root, 'issue', 'grade=默认项') == ['INVARIANT'])
    d = mk(root, 'issue', 'grade=默认项', 'default_value=按 v1 接口')
    expect('默认项新建即 已登记', d['status'] == '已登记')
    expect('已登记 → 待答 不改 grade 被拒（状态与分级不符）', refused(mv, root, d['id'], '待答') == ['INVARIANT'])
    o = mv(root, d['id'], '待答', '默认被推翻', 'grade=拍板级')
    expect('已登记 → 待答 同时 --set grade=拍板级 成功', o['status'] == '待答' and o['grade'] == '拍板级')
    mv(root, d['id'], '已答待吸收')
    expect('已答待吸收 → 已处置 不写 exit 被拒', refused(mv, root, d['id'], '已处置') == ['INVARIANT'])
    o = mv(root, d['id'], '已处置', None, 'exit=改设计')
    expect('带 exit 后进入 已处置', o['status'] == '已处置')
    expect('已处置 是终态', refused(mv, root, d['id'], '待答') == ['TRANSITION_TERMINAL'])
    impl = mk(root, 'issue', 'grade=留给实施期')
    expect('留给实施期 → 待答 被拒 GUARD_GRADE',
           'GUARD_GRADE' in (refused(mv, root, impl['id'], '待答', None, 'grade=拍板级') or []))
    n = mk(root, 'issue')
    expect('新事项 → 已登记 但 grade 仍为空被拒', refused(mv, root, n['id'], '已登记') == ['INVARIANT'])
    expect('新事项 → 待答 带 grade=拍板级 成功', mv(root, n['id'], '待答', None, 'grade=拍板级')['status'] == '待答')

print('\n[6] 拍板、关键假设、过程记录')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    old = mk(root, 'decision', status='已定')
    expect('已下放 缺 delegate 被拒', refused(mk, root, 'decision', status='已下放') == ['INVARIANT'])
    expect('没有 corrects 指向它时 已定 → 被修正 被拒', refused(mv, root, old['id'], '被修正') == ['INVARIANT'])
    new = mk(root, 'decision', status='已定')
    lk(root, new['id'], 'corrects', old['id'])
    expect('有新拍板 corrects 它之后 → 被修正 成功', mv(root, old['id'], '被修正')['status'] == '被修正')
    expect('被修正 是终态', refused(mv, root, old['id'], '已定') == ['TRANSITION_TERMINAL'])
    expect('已定 → 部分已定 规格未定义被拒', refused(mv, root, new['id'], '部分已定') == ['TRANSITION_UNDEFINED'])
    a = mk(root, 'assumption', 'blocking=false')
    mv(root, a['id'], '已证实')
    expect('关键假设 已证实 → 已推翻 规格未定义被拒', refused(mv, root, a['id'], '已推翻') == ['TRANSITION_UNDEFINED'])
    b = mk(root, 'assumption', 'blocking=true')
    mv(root, b['id'], '已推翻')
    expect('已推翻 是终态', refused(mv, root, b['id'], '未验证') == ['TRANSITION_TERMINAL'])
    r = mk(root, 'record', 'kind=调研')
    expect('过程记录 → 已吸收 没有 absorbed_into 被拒', refused(mv, root, r['id'], '已吸收') == ['INVARIANT'])
    lk(root, r['id'], 'absorbed_into', new['id'])
    mv(root, r['id'], '已吸收')
    expect('已吸收 是终态（不能再转已归档留证）', refused(mv, root, r['id'], '已归档留证') == ['TRANSITION_TERMINAL'])
    r2 = mk(root, 'record', 'kind=预演')
    mv(root, r2['id'], '部分失效')
    expect('部分失效 → 有效 规格未定义被拒', refused(mv, root, r2['id'], '有效') == ['TRANSITION_UNDEFINED'])
    expect('部分失效 → 已归档留证 成功', mv(root, r2['id'], '已归档留证')['status'] == '已归档留证')
    expect('拆掉 absorbed_into 会让 已吸收 失去依据，unlink 被拒',
           refused(ops.unlink, load(root), r['id'], 'absorbed_into', new['id']) == ['INVARIANT'])

print('\n[7] 引用：rel 取值与两端类型、断链、自引用、重复、unlink')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    sp = init_space(root)
    us = mk(root, 'upstream')
    un, rq = mk(root, 'unit'), mk(root, 'requirement', f'upstream={us["id"]}')
    fa, iss = mk(root, 'fact', f'upstream={us["id"]}'), mk(root, 'issue')
    ho, dc = mk(root, 'handoff'), mk(root, 'decision', status='已定')
    ok_cases = [(un, 'covers', rq), (dc, 'relies_on', fa), (iss, 'blocks', un),
                (iss, 'about', sp.space_obj), (un, 'raises', iss), (un, 'decided_by', dc)]
    for a, rel, b in ok_cases:
        lk(root, a['id'], rel, b['id'])
    expect('六条合法引用都写进 refs',
           len(load(root).objects[un['id']]['refs']) == 3 and len(load(root).objects[iss['id']]['refs']) == 2)
    bad_cases = [
        ('covers 反向 需求 → 单元', rq, 'covers', un, 'REF_TYPE'),
        ('supersedes 单元 → 交接包', un, 'supersedes', ho, 'REF_TYPE'),
        ('relies_on 指向事项', un, 'relies_on', iss, 'REF_TYPE'),
        ('about 从单元发出', un, 'about', iss, 'REF_TYPE'),
        ('rel 不在取值里', un, 'depends', fa, 'REF_REL'),
        ('重复引用', un, 'covers', rq, 'REF_DUP'),
    ]
    for label, a, rel, b, code in bad_cases:
        got = refused(lk, root, a['id'], rel, b['id'])
        expect(f'{label} → {code}', got == [code], got)
    expect('引用不存在的对象 → REF_BROKEN', refused(lk, root, un['id'], 'covers', 'RQ-ZZZZ') == ['REF_BROKEN'])
    expect('自引用 → REF_SELF', refused(lk, root, un['id'], 'supersedes', un['id']) == ['REF_SELF'])
    code, out = cli('link', un['id'], 'covers', ho['id'], '--space', root)
    expect('命令行报错写出该 rel 允许的两端类型', code == 1 and '设计单元 → 需求条目' in out, out)
    # amends：过程记录 → 过程记录（05 §14）
    pr_old, pr_new = mk(root, 'record', 'kind=讨论'), mk(root, 'record', 'kind=讨论')
    lk(root, pr_new['id'], 'amends', pr_old['id'])
    expect('amends 过程记录 → 过程记录：写进 refs',
           {'rel': 'amends', 'to': pr_old['id']} in load(root).objects[pr_new['id']]['refs'])
    for label, a, b in [('amends 过程记录 → 拍板', pr_new, dc), ('amends 单元 → 过程记录', un, pr_old)]:
        got = refused(lk, root, a['id'], 'amends', b['id'])
        expect(f'{label} → REF_TYPE', got == ['REF_TYPE'], got)
    got = refused(lk, root, pr_old['id'], 'amends', pr_old['id'])
    expect('amends 自指 → REF_SELF', got == ['REF_SELF'], got)
    o = ops.unlink(load(root), un['id'], 'covers', rq['id'], now=NOW)
    expect('unlink 删掉一条', [r['rel'] for r in o['refs']] == ['raises', 'decided_by'])
    expect('unlink 不存在的引用 → REF_NOT_FOUND',
           refused(ops.unlink, load(root), un['id'], 'covers', rq['id']) == ['REF_NOT_FOUND'])

print('\n[8] 命令行：退出码、--json 位置、向上找 space.json、init 拒绝重复与嵌套')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    code, out = cli('init', root, '--title', '空间', '--owner', '张强', '--kind', '方案交接')
    expect('init 退出码 0', code == 0, out)
    code, j = cli_json('init', root, '--title', '空间', '--owner', '张强', '--kind', '方案交接')
    expect('重复 init → 退出码 1、SPACE_EXISTS', code == 1 and j['errors'][0]['code'] == 'SPACE_EXISTS', j)
    code, j = cli_json('init', os.path.join(root, 'design', 'inner'), '--title', 'x', '--owner', 'y', '--kind', '方案交接')
    expect('在空间里嵌套 init → SPACE_NESTED', code == 1 and j['errors'][0]['code'] == 'SPACE_NESTED', j)
    code, j = cli_json('init', os.path.join(T, 'bad'), '--title', 'x', '--owner', 'y', '--kind', '随便')
    expect('kind 取值不对 → 拒绝且不建目录', code == 1 and not os.path.exists(os.path.join(T, 'bad')), j)
    sub = os.path.join(root, 'design')
    code, j = cli_json('new', 'issue', '--title', '要不要批量', '--owner', '张强', cwd=sub)
    expect('在子目录里不给 --space 也能找到空间；--json 放子命令后', code == 0 and j['ok']
           and j['result']['object']['status'] == '新事项', j)
    code, out = cli('--json', 'check', cwd=sub)
    expect('--json 放子命令前同样生效', code == 0 and json.loads(out)['ok'], out)
    code, out = cli('new', 'issue', '--title', 'x', cwd=T)
    expect('缺 --owner 是用法错误，退出码 2', code == 2, out)
    code, j = cli_json('check', cwd=T)
    expect('找不到空间 → SPACE_NOT_FOUND', code == 1 and j['errors'][0]['code'] == 'SPACE_NOT_FOUND', j)
    iid = load(root).entries[-1][1]['id']
    code, j = cli_json('move', iid, '待答', '--set', 'grade=拍板级', '--by', '陈靓', '--space', root)
    expect('move --by 写进 history', code == 0 and j['result']['object']['history'][-1]['by'] == '陈靓', j)
    code, out = cli('move', iid, '新事项', '--space', root)
    expect('文本输出列出当前状态能去哪', code == 1 and '从 待答 只能到：已答待吸收' in out, out)
    code, out = cli('new', 'record', '--title', '评审', '--owner', '张强', '--set', 'kind=评审', cwd=sub)
    expect('非 --json 的 new 回执打印 body 路径', code == 0 and '\nbody：records/' in out and '-评审.md' in out, out)
    code, out = cli('new', 'issue', '--title', '无正文', '--owner', '张强', cwd=sub)
    expect('没有 body 的类型不打印 body 行', code == 0 and 'body：' not in out, out)

print('\n[9] supersede：合并单元一次写入取代引用与作废（05 §20）')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    new, a, b = mk(root, 'unit')['id'], mk(root, 'unit')['id'], mk(root, 'unit')['id']
    dead = mk(root, 'unit')['id']
    mv(root, dead, '作废', '先停了')
    code, j = cli_json('supersede', new, a, b, dead, '--space', root)
    sp = load(root)
    refs = {r['to'] for r in sp.objects[new]['refs'] if r['rel'] == 'supersedes'}
    expect('退出码 0；新单元对三个旧单元都有 supersedes', code == 0 and refs == {a, b, dead}, j)
    expect('未作废的旧单元转作废，note 缺省「被 <新UN> 取代」',
           all(sp.objects[x]['status'] == '作废' and sp.objects[x]['history'][-1]['note'] == f'被 {new} 取代'
               for x in (a, b)), [sp.objects[x]['history'][-1] for x in (a, b)])
    expect('已作废的旧单元只补引用、不再追加 history', len(sp.objects[dead]['history']) == 1
           and [o['id'] for o in j['result']['voided']] == [a, b], sp.objects[dead]['history'])
    r = refused(ops.supersede, load(root), new, [a], now=NOW)
    expect('引用与作废都已齐 → SUPERSEDE_NOOP', r == ['SUPERSEDE_NOOP'], r)

    handed, c = mk(root, 'unit')['id'], mk(root, 'unit')['id']
    tree = snapshot_tree(root)
    r = refused(ops.supersede, load(root), new, [c, handed, 'UN-ZZZZ', new], now=NOW)
    expect('不存在的 ID、取代自己 → 整条拒绝', r is not None and {'NOT_FOUND', 'REF_SELF'} <= set(r), r)
    expect('被拒时一个字节都没改', snapshot_tree(root) == tree)
    us = mk(root, 'upstream')['id']
    r = refused(ops.supersede, load(root), us, [c], now=NOW)
    expect('取代方不是单元 → SUPERSEDE_TYPE', r == ['SUPERSEDE_TYPE'], r)

    ops.link(load(root), new, 'supersedes', c, now=NOW)
    ops.supersede(load(root), new, [c], note='并入新单元', now=NOW)
    sp = load(root)
    expect('已有引用只补作废，--note 写进 history', sp.objects[c]['status'] == '作废'
           and sp.objects[c]['history'][-1]['note'] == '并入新单元'
           and sum(1 for r in sp.objects[new]['refs'] if r['to'] == c) == 1, sp.objects[c])

finish()
