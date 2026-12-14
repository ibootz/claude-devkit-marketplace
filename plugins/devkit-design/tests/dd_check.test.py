#!/usr/bin/env python3
"""dd.py check 回归：手改坏的数据文件逐类报出、现存数据错误挡住写命令、
正文 [[ID]] 解析与断链、〔事实〕〔假设〕断言缺引用。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_check.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (NOW, cli_json, expect, finish, init_space, load, ops, refused, snapshot_tree,
                         validate_data, validate_prose, write)


def mk(root, type_, *pairs, status=None):
    return ops.new(load(root), type_, f'{type_} 样例', '张强', status, list(pairs), now=NOW)


def codes(problems, where=''):
    return sorted(p['code'] for p in problems if where in p['where'])


def data_path(root, o):
    return os.path.join(root, 'data', o['type'], o['id'] + '.json')


def tamper(root, o, **changes):
    """模拟手改数据文件：改字段后原样写回（不经脚本）。值为 None 表示删字段。"""
    p = data_path(root, o)
    with open(p, encoding='utf-8') as f:
        d = json.load(f)
    for k, v in changes.items():
        if v is None:
            d.pop(k, None)
        else:
            d[k] = v
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    return p


print('\n[1] 手改坏的数据文件：check 逐类报出')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    objs = {k: mk(root, t, *pairs) for k, t, pairs in [
        ('status', 'unit', ()), ('history', 'unit', ()), ('rel', 'unit', ()), ('reltype', 'unit', ()),
        ('broken', 'unit', ()), ('forbid', 'term', ()), ('tz', 'term', ()), ('missing', 'term', ()),
        ('enum', 'fact', (f'upstream={us["id"]}',)), ('dupsrc', 'term', ()),
    ]}
    tamper(root, objs['status'], status='已完成')
    tamper(root, objs['history'], status='已交接',
           history=[{'at': NOW, 'from': '探索中', 'to': '已交接', 'by': '张强', 'note': ''}])
    tamper(root, objs['rel'], refs=[{'rel': 'depends', 'to': us['id']}])
    tamper(root, objs['reltype'], refs=[{'rel': 'covers', 'to': us['id']}])
    tamper(root, objs['broken'], refs=[{'rel': 'covers', 'to': 'RQ-ZZZZ'}])
    tamper(root, objs['forbid'], status='有效')
    tamper(root, objs['tz'], created='2026-12-13T10:00:00')
    tamper(root, objs['missing'], owner=None)
    tamper(root, objs['enum'], maturity='差不多')
    # 同一 ID 复制到第二个文件、放错目录、坏 JSON、ID 格式不对
    with open(data_path(root, objs['dupsrc']), encoding='utf-8') as f:
        dup = f.read()
    write(root, 'data/unit/' + objs['dupsrc']['id'] + '.json', dup)
    write(root, 'data/term/bad.json', '{"id": ')
    write(root, 'data/term/TM-OOOO.json', json.dumps(dict(json.loads(dup), id='TM-OOOO')))
    errs = validate_data(load(root))
    expected = [
        ('status 取值不在状态机里', objs['status']['id'], 'STATUS_VALUE'),
        ('history 里有非法流转 探索中 → 已交接', objs['history']['id'], 'HISTORY'),
        ('refs 的 rel 不在取值里', objs['rel']['id'], 'REF_REL'),
        ('covers 指向上游来源（两端类型不符）', objs['reltype']['id'], 'REF_TYPE'),
        ('refs 断链', objs['broken']['id'], 'REF_BROKEN'),
        ('无状态机的类型带 status', objs['forbid']['id'], 'STATUS_FORBIDDEN'),
        ('created 不带时区', objs['tz']['id'], 'FIELD_TYPE'),
        ('缺 owner', objs['missing']['id'], 'FIELD_MISSING'),
        ('maturity 不在五级里', objs['enum']['id'], 'FIELD_TYPE'),
        ('同一 ID 出现在两个文件', objs['dupsrc']['id'], 'ID_DUP'),
        ('术语文件放在 data/unit/ 下', 'data/unit/', 'FILE_PLACE'),
        ('坏 JSON', 'data/term/bad.json', 'FILE_UNREADABLE'),
        ('ID 里含易混字符 O', 'TM-OOOO', 'ID_FORMAT'),
    ]
    for label, where, code in expected:
        expect(f'{label} → {code}', code in codes(errs, where), [e for e in errs if where in e['where']])

    print('\n[2] 现存数据错误挡住所有写命令，且不改文件')
    before = snapshot_tree(root)
    got = refused(mk, root, 'issue')
    expect('new 被拒，回执列出现存问题', got is not None and 'STATUS_VALUE' in got, got)
    code, j = cli_json('new', 'issue', '--title', 'x', '--owner', 'y', '--space', root)
    expect('命令行退出码 1，hint 说明先手改修好再重试', code == 1 and '手改修好' in (j.get('hint') or ''), j)
    expect('被拒后空间一个字节都没变', snapshot_tree(root) == before)

print('\n[2b] 被引用对象的 type 被手改成错别字：check 与各写命令都给回执、不崩')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')
    un, rq = mk(root, 'unit'), mk(root, 'requirement', f'upstream={us["id"]}')
    ops.link(load(root), un['id'], 'covers', rq['id'], now=NOW)
    tamper(root, rq, type='requirment')
    before = snapshot_tree(root)
    code, j = cli_json('check', '--space', root)
    expect('check 报 TYPE_VALUE，退出码 1', code == 1 and 'TYPE_VALUE' in [e['code'] for e in j.get('errors', [])], j)
    for args in (['move', un['id'], '暂缓'], ['set', un['id'], 'title=新标题'],
                 ['link', un['id'], 'covers', rq['id']], ['unlink', un['id'], 'covers', rq['id']],
                 ['new', 'issue', '--title', 'x', '--owner', 'y']):
        code, j = cli_json(*args, '--space', root)
        expect(f'{args[0]} 被拒：退出码 1、JSON 回执、带修复提示',
               code == 1 and 'raw' not in j and '手改修好' in (j.get('hint') or ''), j)
    expect('以上全部被拒后空间一个字节都没变', snapshot_tree(root) == before)

print('\n[3] 正文：[[ID]] 断链与格式、〔事实〕〔假设〕缺引用；正文错误不挡写命令')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un = mk(root, 'unit')
    us = mk(root, 'upstream')
    fa = mk(root, 'fact', f'upstream={us["id"]}')
    F = fa['id']
    write(root, un['body'], '\n'.join([
        '# 单元正文',                                                    # 1
        '',                                                              # 2
        f'〔事实〕平台不支持批量下发 [[{F}]]。',                            # 3 合格
        '〔事实〕平台限流每秒 10 次。',                                     # 4 缺引用
        '〔假设〕上游下月发版，',                                            # 5 同段续行带引用，合格
        f'届时接口不变 [[{F}]]。',                                         # 6
        '',                                                              # 7
        '〔判断〕先按单条接口做。',                                          # 8 判断不要求引用
        f'〔假设〕产品会接受延迟〔事实〕接口已冻结 [[{F}]]',                   # 9 前一条假设缺引用
        '',                                                              # 10
        '| 项 | 说明 |',                                                  # 11
        '| 限额 | 〔事实〕单次 500 条 |',                                    # 12 表格行缺引用
        '',                                                              # 13
        '- 〔假设〕上游会补字段',                                            # 14 列表项缺引用
        f'- 依据 [[{F}]]',                                                # 15 另一列表项，不算给上一条
        '',                                                              # 16
        '`〔事实〕行内代码里不算`',                                          # 17
        '```',                                                           # 18
        '〔事实〕代码块里不算 [[XX-NOPE]]',                                  # 19
        '```',                                                           # 20
        '断链 [[UN-ZZZZ]] 与格式错 [[随便写]]',                              # 21
        '〔事实〕引用放到下一段不算。',                                       # 22
        '',                                                              # 23
        f'[[{F}]]',                                                      # 24
    ]) + '\n')
    write(root, 'records/20261213-PR-AAAA-会议.md',
          '〔事实〕过程记录不强制带引用。\n断链也要报 [[DC-ZZZZ]]\n')
    errs, warns = validate_prose(load(root))
    rel = un['body']
    lines = lambda code: sorted(int(e['where'].rsplit(':', 1)[1]) for e in errs
                                if e['code'] == code and e['where'].startswith(rel))
    expect('〔事实〕〔假设〕缺引用报在第 4、9、12、14、22 行', lines('ASSERT_NO_REF') == [4, 9, 12, 14, 22],
           lines('ASSERT_NO_REF'))
    expect('正文断链 [[UN-ZZZZ]] 报在第 21 行，代码块里的不报', lines('BODY_REF_BROKEN') == [21], lines('BODY_REF_BROKEN'))
    expect('[[随便写]] 报格式错', lines('BODY_REF_FORMAT') == [21], lines('BODY_REF_FORMAT'))
    expect('records/ 断链要报', 'BODY_REF_BROKEN' in codes(errs, 'records/'))
    expect('records/ 不强制断言带引用', 'ASSERT_NO_REF' not in codes(errs, 'records/'))
    expect('records/ 里没有对应过程记录对象的正文不算错', validate_data(load(root)) == [])
    expect('正文有错时写命令照常放行', mk(root, 'issue')['status'] == '新事项')
    code, j = cli_json('check', '--space', root)
    expect('check 有正文错误 → 退出码 1，ok=false', code == 1 and j['ok'] is False
           and 'ASSERT_NO_REF' in [e['code'] for e in j['errors']], j)

print('\n[4] 单元正文缺失与孤儿正文、corrects 未跟进')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un = mk(root, 'unit')
    write(root, un['body'], '正文\n')
    ops.move(load(root), un['id'], '收敛中', now=NOW)
    os.remove(os.path.join(root, un['body']))
    write(root, 'design/孤儿.md', '没人认领\n')
    old, new = mk(root, 'decision', status='已定'), mk(root, 'decision', status='已定')
    ops.link(load(root), new['id'], 'corrects', old['id'], now=NOW)
    errs, warns = validate_prose(load(root))
    expect('收敛中的单元正文被删 → BODY_MISSING', 'BODY_MISSING' in codes(errs, un['id']), errs)
    expect('design/ 下没人认领的正文 → 警告 BODY_ORPHAN', 'BODY_ORPHAN' in codes(warns, 'design/孤儿.md'), warns)
    expect('被 corrects 但状态未改 → 警告 CORRECTS_PENDING', 'CORRECTS_PENDING' in codes(warns, old['id']), warns)
    code, j = cli_json('check', '--space', root)
    expect('警告出现在 --json 的 warnings 里', len(j['warnings']) == 2, j)

finish()
