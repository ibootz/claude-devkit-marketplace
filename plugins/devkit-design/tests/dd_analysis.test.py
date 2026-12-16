#!/usr/bin/env python3
"""dd.py 分析命令回归：stale 五类（各有正反例）、impact 多层与环、clock 边界与时区、
coverage、brief 各栏。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_analysis.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import body_of, NOW, cli_json, expect, finish, init_space, load, ops, write  # noqa: E402
from dd import analysis  # noqa: E402


def mk(root, type_, *pairs, status=None, title=None):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), now=NOW)['id']


def link(root, a, rel, b):
    ops.link(load(root), a, rel, b, now=NOW)


def move(root, oid, to, note=None, at=NOW):
    ops.move(load(root), oid, to, note, now=at)


def put_body(root, uid, text):
    write(root, load(root).objects[uid]['body'], text)


def stale_items(root, code):
    return {(x['id'], x['target']) for x in analysis.stale(load(root))['items'] if x['code'] == code}


def tamper(root, oid, **changes):
    o = load(root).objects[oid]
    p = os.path.join(root, 'data', o['type'], oid + '.json')
    with open(p, encoding='utf-8') as f:
        d = json.load(f)
    d.update(changes)
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)


print('\n[1] stale · 依据过时：快照被同一上游更新的快照取代且事实未重核')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us, us2 = mk(root, 'upstream'), mk(root, 'upstream')
    s1 = mk(root, 'snapshot', f'upstream={us}', 'taken_at=2026-12-01T10:00:00+08:00')
    s2 = mk(root, 'snapshot', f'upstream={us}', 'taken_at=2026-12-10T10:00:00+08:00')
    mk(root, 'snapshot', f'upstream={us2}', 'taken_at=2026-12-12T10:00:00+08:00')  # 别的上游，不取代 s2
    old = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}', 'verified_at=2026-12-01')
    sameday = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}', 'verified_at=2026-12-10')
    rechecked = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}', 'verified_at=2026-12-10T11:00:00+08:00')
    fresh = mk(root, 'fact', f'upstream={us}', f'snapshot={s2}')
    un = mk(root, 'unit')
    link(root, un, 'relies_on', old)
    link(root, un, 'relies_on', fresh)
    got = stale_items(root, 'BASIS_OUTDATED')
    expect('事实本身报过时，target 是取代它的新快照', (old, s2) in got, got)
    expect('依赖它的单元也报，target 是过时的事实', (un, old) in got, got)
    expect('纯日期 verified_at 与新快照同日：按当日 00:00 算，仍报过时', (sameday, s2) in got, got)
    expect('verified_at 晚于新快照：不报', not any(i == rechecked for i, _ in got), got)
    expect('事实挂的就是最新快照：不报；别的上游的更新快照不算取代', not any(fresh in p for p in got), got)

print('\n[2] stale · 依据失效、状态矛盾')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    rq = mk(root, 'requirement', f'upstream={us}', 'withdrawn=true')
    rq_ok = mk(root, 'requirement', f'upstream={us}')
    a_bad, a_ok = mk(root, 'assumption', 'blocking=false'), mk(root, 'assumption', 'blocking=false')
    dc_old, dc_new = mk(root, 'decision', status='已定'), mk(root, 'decision', status='已定')
    link(root, dc_new, 'corrects', dc_old)
    un, dead = mk(root, 'unit'), mk(root, 'unit')
    for a, rel, b in [(un, 'covers', rq), (un, 'covers', rq_ok), (un, 'assumes', a_bad), (un, 'assumes', a_ok),
                      (un, 'decided_by', dc_old), (dead, 'assumes', a_bad)]:
        link(root, a, rel, b)
    move(root, a_bad, '已推翻')
    move(root, a_ok, '已证实')
    move(root, dead, '作废', note='拆走了')
    got = stale_items(root, 'BASIS_INVALID')
    expect('依赖已推翻的假设 → 依据失效', (un, a_bad) in got, got)
    expect('依赖已撤回的需求 → 依据失效', (un, rq) in got, got)
    expect('依赖被 corrects 但状态未改的拍板 → 依据失效', (un, dc_old) in got, got)
    expect('依赖已证实的假设、有效需求：不报', (un, a_ok) not in got and (un, rq_ok) not in got, got)
    expect('作废单元自身的依赖不报', not any(i == dead for i, _ in got), got)
    expect('新拍板 corrects 旧拍板这条血统边不算失效', (dc_new, dc_old) not in got, got)
    conf = stale_items(root, 'STATE_CONFLICT')
    expect('被 corrects 却仍是「已定」→ 状态矛盾', (dc_old, dc_new) in conf, conf)
    move(root, dc_old, '被修正')
    conf = stale_items(root, 'STATE_CONFLICT')
    expect('改成被修正后不再矛盾', (dc_old, dc_new) not in conf, conf)

    # 单元已到可交接，阻塞方仍未处置
    u2 = mk(root, 'unit')
    put_body(root, u2, '正文\n')
    blk_open, blk_done = mk(root, 'assumption', 'blocking=true'), mk(root, 'assumption', 'blocking=true')
    mm_open = mk(root, 'mismatch')                     # 没写 owed：按仍欠确认
    mm_done = mk(root, 'mismatch', 'owed=[]')          # owed 为空：已处置
    for b in (blk_open, blk_done, mm_open, mm_done):
        link(root, b, 'blocks', u2)
    move(root, blk_done, '已证实')
    move(root, u2, '收敛中')
    move(root, u2, '可交接')
    conf = stale_items(root, 'STATE_CONFLICT')
    expect('可交接的单元仍被未验证假设阻塞 → 状态矛盾', (u2, blk_open) in conf, conf)
    expect('没写 owed 的错位按未处置 → 状态矛盾', (u2, mm_open) in conf, conf)
    expect('已证实的假设、owed=[] 的错位不算', (u2, blk_done) not in conf and (u2, mm_done) not in conf, conf)

print('\n[3] stale · 断链（数据层与正文 [[ID]]）、孤儿')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    rq_cov, rq_bare, rq_dead_only, rq_wd = (mk(root, 'requirement', f'upstream={us}') for _ in range(4))
    tamper(root, rq_wd, withdrawn=True)
    un, un_bare, un_dead = mk(root, 'unit'), mk(root, 'unit'), mk(root, 'unit')
    link(root, un, 'covers', rq_cov)
    link(root, un_dead, 'covers', rq_dead_only)
    move(root, un_dead, '作废', note='不做了')
    fa = mk(root, 'fact', f'upstream={us}')
    put_body(root, un, f'〔事实〕已有 [[{fa}]]。\n引用不存在的 [[FA-ZZZZ]]\n')
    pr = mk(root, 'record', 'kind=调研')
    dc_bare, dc_ok = mk(root, 'decision', status='已定'), mk(root, 'decision', f'basis={pr}', status='已定')
    dc_gone = mk(root, 'decision', status='已撤题')
    st_judged = mk(root, 'issue', 'strength=判断')
    un2 = mk(root, 'unit')
    tamper(root, un2, refs=[{'rel': 'covers', 'to': 'RQ-ZZZZ'}])  # 手改出的数据层断链
    got = analysis.stale(load(root))
    broken = {(x['id'], x['target']): x['via'] for x in got['items'] if x['code'] == 'BROKEN_LINK'}
    expect('正文 [[FA-ZZZZ]] → 断链，via 带正文路径与行号', broken.get((un, 'FA-ZZZZ')) == f'{body_of(root, un)}:2', broken)
    expect('手改 refs 指向不存在的 ID → 断链', broken.get((un2, 'RQ-ZZZZ')) == 'refs', broken)
    expect('正文里存在的 [[ID]] 不报断链', (un, fa) not in broken, broken)
    orph = {x['id'] for x in got['items'] if x['code'] == 'ORPHAN'}
    expect('没有单元承接的需求 → 孤儿', rq_bare in orph, orph)
    expect('只被作废单元承接的需求 → 孤儿', rq_dead_only in orph, orph)
    expect('已覆盖、已撤回的需求不算孤儿', rq_cov not in orph and rq_wd not in orph, orph)
    expect('没有 covers 的单元 → 孤儿；作废单元不算', un_bare in orph and un_dead not in orph, orph)
    expect('拍板无 basis → 孤儿；有 basis、已撤题的不算', dc_bare in orph and dc_ok not in orph and dc_gone not in orph, orph)
    expect('标了 strength 却无 basis 的条目 → 孤儿', st_judged in orph, orph)
    code, j = cli_json('stale', '--space', root)
    expect('数据层坏了 stale 照常出结果，退出码 0，counts 五类齐', code == 0 and set(j['result']['counts']) ==
           {'BASIS_OUTDATED', 'BASIS_INVALID', 'BROKEN_LINK', 'ORPHAN', 'STATE_CONFLICT'}, j)

print('\n[4] impact：多层、层级与路径、环、假设推翻经 blocks 波及单元再到交接包')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    fa = mk(root, 'fact', f'upstream={us}')
    un = mk(root, 'unit')
    link(root, un, 'relies_on', fa)
    ct = mk(root, 'contract')
    link(root, ct, 'binds', un)
    ho = mk(root, 'handoff', f'units={un}')
    r = analysis.impact(load(root), fa)
    lv = {x['id']: x['level'] for x in r['affected']}
    expect('事实变了：单元第 1 层，契约与交接包第 2 层', lv == {un: 1, ct: 2, ho: 2}, lv)
    hp = next(x for x in r['affected'] if x['id'] == ho)
    expect('路径逐跳带 rel 与来源', [(s['rel'], s['via']) for s in hp['path']] ==
           [('relies_on', 'refs'), ('units', 'field:units')], hp['path'])
    asn = mk(root, 'assumption', 'blocking=true')
    link(root, asn, 'blocks', un)
    lv = {x['id']: x['level'] for x in analysis.impact(load(root), asn)['affected']}
    expect('假设变了：经 blocks 到单元（第 1 层），再到交接包（第 2 层）', lv.get(un) == 1 and lv.get(ho) == 2, lv)
    i1, i2, i3 = mk(root, 'issue'), mk(root, 'issue'), mk(root, 'issue')
    link(root, i1, 'about', i2)
    link(root, i2, 'about', i3)
    link(root, i3, 'about', i1)
    r = analysis.impact(load(root), i1)
    lv = {x['id']: x['level'] for x in r['affected']}
    expect('三个事项互相 about 成环：遍历终止，每个只出现一次，不含起点', lv == {i3: 1, i2: 2}, lv)
    expect('环上回访被跳过并计数', r['revisits_skipped'] >= 1, r)
    pr_old, pr_new = mk(root, 'record', 'kind=讨论'), mk(root, 'record', 'kind=讨论')
    link(root, pr_new, 'amends', pr_old)
    r = analysis.impact(load(root), pr_old)
    lv = {x['id']: x['level'] for x in r['affected']}
    expect('旧记录变了：经 amends 波及补充它的新记录（第 1 层）', lv == {pr_new: 1}, lv)
    expect('新记录变了不波及旧记录', not analysis.impact(load(root), pr_new)['affected'])
    move(root, pr_old, '部分失效', note=f'{pr_new} 更正了')
    got = stale_items(root, 'BASIS_INVALID')
    expect('旧记录部分失效后，amends 这条血统边不报依据失效', (pr_new, pr_old) not in got, got)
    code, j = cli_json('impact', 'UN-ZZZZ', '--space', root)
    expect('不存在的 ID：退出码 1，code=NOT_FOUND', code == 1 and j['errors'][0]['code'] == 'NOT_FOUND', j)

print('\n[5] clock：恰好到期、时区不同、纯日期、窗口边界、已结不计、--now 校验')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)

    def clk(title, **c):
        return mk(root, 'issue', 'clock=' + json.dumps(c), title=title)
    exact = clk('恰好到期', deadline='2026-12-13T10:00:00+08:00')
    utc_same = clk('换时区同一时刻', deadline='2026-12-13T02:00:00+00:00')
    utc_later = clk('换时区晚一秒', deadline='2026-12-13T02:00:01Z')
    edge_in = clk('窗口末端', deadline='2026-12-20T10:00:00+08:00')
    edge_out = clk('窗口外一秒', deadline='2026-12-20T10:00:01+08:00')
    today = clk('纯日期今天', deadline='2026-12-13')
    yday = clk('纯日期昨天', deadline='2026-12-12')
    wait = clk('只有触发信号', trigger='平台发版')
    closed = mk(root, 'assumption', 'blocking=false', 'clock={"deadline": "2026-12-01"}')
    move(root, closed, '已证实')
    r = analysis.clock(load(root), analysis.parse_now(NOW), 7)
    ex = [x['id'] for x in r['expired']]
    so = [x['id'] for x in r['due_soon']]
    expect('恰好到期算到期', exact in ex, ex)
    expect('+00:00 表示的同一时刻也算到期', utc_same in ex, ex)
    expect('晚一秒（Z 时区）算临近', utc_later in so and utc_later not in ex, (ex, so))
    expect('恰在 now+7 天：临近；再晚一秒不列', edge_in in so and edge_out not in so + ex, so)
    expect('纯日期今天：当天内未到期，算临近；昨天：到期', today in so and yday in ex, (ex, so))
    expect('只有 trigger 的进 waiting', [x['id'] for x in r['waiting']] == [wait], r['waiting'])
    expect('已证实的假设上的时钟不计', closed not in ex + so, ex)
    expect('到期项按到期时刻排序', ex.index(yday) < ex.index(exact), ex)
    code, j = cli_json('clock', '--space', root, '--now', '2026-12-13T10:00:00+08:00', '--days', '1')
    so1 = [x['id'] for x in j['result']['due_soon']]
    expect('--days 1 缩小窗口', code == 0 and edge_in not in so1 and utc_later in so1, so1)
    code, j = cli_json('clock', '--space', root, '--now', '2026-12-13T10:00:00')
    expect('--now 不带时区 → 退出码 2，code=USAGE', code == 2 and j['errors'][0]['code'] == 'USAGE', j)

print('\n[6] coverage 与 brief')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    r1, r2, r3 = (mk(root, 'requirement', f'upstream={us}') for _ in range(3))
    tamper(root, r3, withdrawn=True)
    u1, u2, u3 = mk(root, 'unit'), mk(root, 'unit'), mk(root, 'unit')
    link(root, u1, 'covers', r1)
    link(root, u2, 'covers', r3)
    cov = analysis.coverage(load(root))
    expect('coverage：有效 2 条、已承接 1 条', cov['summary'] == {'active': 2, 'covered': 1}, cov['summary'])
    expect('coverage 缺口三栏', cov['gaps'] == {'uncovered': [r2], 'withdrawn_but_covered': [r3],
                                               'units_without_requirement': [u3]}, cov['gaps'])

    big = mk(root, 'mismatch', title='卡两个单元')
    small = mk(root, 'issue', title='卡一个单元')
    for a, b in ((big, u1), (big, u2), (small, u3)):
        link(root, a, 'blocks', b)
    asn = mk(root, 'assumption', 'blocking=false')
    link(root, u1, 'assumes', asn)
    move(root, asn, '条件失效', at='2026-12-13T11:00:00+08:00')
    early = mk(root, 'assumption', 'blocking=false')
    move(root, early, '已证实', at='2026-12-13T10:30:00+08:00')
    u4 = mk(root, 'unit', title='无阻塞')
    mk(root, 'issue', 'clock={"deadline": "2026-12-12"}', title='已过期')
    b = analysis.brief(load(root), analysis.parse_now('2026-12-13T12:00:00+08:00'), recent=1)
    expect('高杠杆卡点：阻塞 2 个单元的排第一', [(x['id'], x['count']) for x in b['leverage']] == [(big, 2), (small, 1)],
           b['leverage'])
    expect('零阻塞单元只含没有未处置阻塞的', [x['id'] for x in b['zero_block_units']] == [u4], b['zero_block_units'])
    expect('失效假设带仍依赖它的对象', b['invalid_assumptions'] and b['invalid_assumptions'][0]['dependents'] == [u1],
           b['invalid_assumptions'])
    expect('到期栏取 clock', len(b['clock']['expired']) == 1, b['clock'])
    expect('--recent 1 只取最新一条', [x['id'] for x in b['recent_changes']] == [asn], b['recent_changes'])
    b2 = analysis.brief(load(root), analysis.parse_now('2026-12-13T12:00:00+08:00'))
    expect('最近变化按 history 时刻倒序', [x['id'] for x in b2['recent_changes']] == [asn, early], b2['recent_changes'])
    expect('快照比对栏留空并注明第 3 步', b['snapshot_diff'] is None and '第 3 步' in b['snapshot_diff_note'], b)
    for flag in ('--days', '--recent'):
        code, j = cli_json('brief', '--space', root, flag, '-1')
        expect(f'brief {flag} -1 → 退出码 2，code=USAGE', code == 2 and j['errors'][0]['code'] == 'USAGE', j)
    code, j = cli_json('brief', '--space', root, '--now', '2026-12-13T12:00:00+08:00')
    expect('brief --json 退出码 0、各栏齐全', code == 0 and {'clock', 'invalid_assumptions', 'zero_block_units',
           'leverage', 'recent_changes', 'stale_counts', 'snapshot_diff'} <= set(j['result']), j)

print('\n[7] stale · 依据过时按 snapshot_file 比内容（05 §20）')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    s1 = mk(root, 'snapshot', f'upstream={us}', 'taken_at=2026-12-01T10:00:00+08:00', f'path=snapshots/{us}/v1')
    s2 = mk(root, 'snapshot', f'upstream={us}', 'taken_at=2026-12-10T10:00:00+08:00', f'path=snapshots/{us}/v2')
    write(root, f'snapshots/{us}/v1/api/a.md', '接口甲\n')
    write(root, f'snapshots/{us}/v2/api/a.md', '接口甲\n')
    write(root, f'snapshots/{us}/v1/api/b.md', '接口乙 v1\n')
    write(root, f'snapshots/{us}/v2/api/b.md', '接口乙 v2\n')
    write(root, f'snapshots/{us}/v1/api/c.md', '接口丙\n')
    same = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}', 'snapshot_file=api/a.md')
    changed = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}', 'snapshot_file=api/b.md')
    gone = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}', 'snapshot_file=api/c.md')
    missing = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}', 'snapshot_file=api/none.md')
    plain = mk(root, 'fact', f'upstream={us}', f'snapshot={s1}')
    un = mk(root, 'unit')
    link(root, un, 'relies_on', same)
    r = analysis.stale(load(root))
    got = {(x['id'], x['target']) for x in r['items'] if x['code'] == 'BASIS_OUTDATED'}
    msg = {x['id']: x['message'] for x in r['items'] if x['code'] == 'BASIS_OUTDATED'}
    expect('文件新旧快照逐字节相同：事实不报过时，依赖它的单元也不报', not any(same in p or un == p[0] for p in got), got)
    expect('内容相同的列进 result.unchanged', [x['id'] for x in r['unchanged']] == [same]
           and r['unchanged'][0]['newer'] == s2, r['unchanged'])
    expect('文件内容变了：报过时，说明写「内容已变」', (changed, s2) in got and '内容已变' in msg[changed], msg)
    expect('新快照里没有这个文件：报过时，说明写「不存在」', (gone, s2) in got and '不存在' in msg[gone], msg)
    expect('旧快照里读不到文件：退回按时间判并说明', (missing, s2) in got and '按时间判' in msg[missing], msg)
    expect('没写 snapshot_file：仍按时间判', (plain, s2) in got, got)
    code, j = cli_json('stale', '--space', root)
    expect('stale --json 带 unchanged', code == 0 and [x['id'] for x in j['result']['unchanged']] == [same], j)
    from dd import textout
    expect('文本输出有「内容未变」一栏并列出该事实', '内容未变' in textout.stale(r) and same in textout.stale(r), textout.stale(r))
    with open(os.path.join(root, 'views', 'upstream', us + '.md'), encoding='utf-8') as f:
        view = f.read()
    expect('上游视图事实表的快照列后接 snapshot_file', ' · api/a.md' in view, view[:400])
    tamper(root, s1, path='../外面')
    r = analysis.stale(load(root))
    expect('快照 path 越出空间：不读文件，退回按时间判、不抛异常',
           any(x['id'] == same and x['code'] == 'BASIS_OUTDATED' for x in r['items']), r['items'])

finish()
