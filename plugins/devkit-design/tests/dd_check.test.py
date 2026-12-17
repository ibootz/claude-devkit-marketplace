#!/usr/bin/env python3
"""dd.py check 回归：手改坏的数据文件逐类报出、现存数据错误挡住写命令、
正文 [[ID]] 解析与断链、〔事实〕〔假设〕断言缺引用、存量空间的旧字段 budget 静默忽略。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_check.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (NOW, cli, cli_json, expect, finish, init_space, load, ops, refused, snapshot_tree,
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

print('\n[5] 估算挂验证项、取代未作废、snapshot_file 形状（05 §20）')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream')['id']
    sn = mk(root, 'snapshot', f'upstream={us}')['id']
    as_open = mk(root, 'assumption', 'blocking=false')
    as_ok = mk(root, 'assumption', 'blocking=false', 'verify_by=压测 1000 并发')
    rec = mk(root, 'record', 'kind=预演')
    rec_talk = mk(root, 'record', 'kind=讨论')
    un = mk(root, 'unit')
    write(root, un['body'], '\n'.join([
        f'- 〔假设〕平台单次最多返回 500 条 [[{as_open["id"]}]]',
        f'- 〔假设〕峰值 200 QPS [[{as_ok["id"]}]]',
        f'- 〔假设〕回调延迟 3 秒内 [[{rec["id"]}]]',
        f'- 〔假设〕重试 5 次够用 [[{rec_talk["id"]}]]',
        f'- 〔假设〕走 OAuth2 的 v2 接口 [[{as_open["id"]}]]',
        f'- 〔假设〕2026-12-20 前上线 [[{as_open["id"]}]]',
        f'- 〔事实〕单页 100 条 [[{as_open["id"]}]]',
        f'- 〔假设〕P99延迟200ms内 [[{as_open["id"]}]]',
        f'- 〔假设〕调用API最多500次 [[{as_open["id"]}]]',
        f'- 〔假设〕走OAuth2接口 [[{as_open["id"]}]]',
    ]) + '\n')
    errs, warns = validate_prose(load(root))
    est = sorted(int(p['where'].rsplit(':', 1)[1]) for p in warns if p['code'] == 'ESTIMATE_UNVERIFIED')
    expect('含数字的〔假设〕只挂了无 verify_by 的假设或讨论记录 → ESTIMATE_UNVERIFIED（第 1、4 行；'
           '中文与字母数字不隔空格的第 8、9 行也认得出，第 10 行 OAuth2 不算）', est == [1, 4, 8, 9], warns)
    expect('估算缺验证只是警告，不进 errors', 'ESTIMATE_UNVERIFIED' not in codes(errs), errs)
    expect('verify_by 非空的假设、kind=预演 的记录算验证项；标识符与日期里的数字不算估算；〔事实〕不查',
           not any(n in est for n in (2, 3, 5, 6, 7)), est)

    old, dead, new = mk(root, 'unit'), mk(root, 'unit'), mk(root, 'unit')
    ops.move(load(root), dead['id'], '作废', '不做了', now=NOW)
    ops.link(load(root), new['id'], 'supersedes', old['id'], now=NOW)
    ops.link(load(root), new['id'], 'supersedes', dead['id'], now=NOW)
    errs, warns = validate_prose(load(root))
    expect('被 supersedes 取代的单元未作废 → 警告 SUPERSEDED_ALIVE', 'SUPERSEDED_ALIVE' in codes(warns, old['id']), warns)
    expect('被取代且已作废的不报', 'SUPERSEDED_ALIVE' not in codes(warns, dead['id']), warns)

    fa = mk(root, 'fact', f'upstream={us}', f'snapshot={sn}', 'snapshot_file=docs/api.md')
    expect('snapshot_file 是快照内相对路径 → 合格', not validate_data(load(root)), validate_data(load(root)))
    for bad in ('../x.md', '/etc/x.md', 'a\\b.md'):
        r = refused(ops.set_fields, load(root), fa['id'], [f'snapshot_file={bad}'], now=NOW)
        expect(f'snapshot_file={bad!r} → SNAPSHOT_FILE_PATH', r is not None and 'SNAPSHOT_FILE_PATH' in r, r)
    tamper(root, load(root).objects[sn], path=f'snapshots/{us}/v1')
    write(root, f'snapshots/{us}/v1/docs/other.md', 'x\n')
    errs, warns = validate_prose(load(root))
    expect('snapshot_file 在快照目录里不存在 → 警告 SNAPSHOT_FILE_MISSING', 'SNAPSHOT_FILE_MISSING' in codes(warns, fa['id']), warns)
    write(root, f'snapshots/{us}/v1/docs/api.md', 'y\n')
    errs, warns = validate_prose(load(root))
    expect('文件补上后不再报', 'SNAPSHOT_FILE_MISSING' not in codes(warns), warns)
    r = refused(ops.new, load(root), 'fact', '缺快照', '张强', None, [f'upstream={us}', 'snapshot_file=a.md'], now=NOW)
    expect('只写 snapshot_file 不写 snapshot → FIELD_MISSING', r is not None and 'FIELD_MISSING' in r, r)

print('\n[6] 存量空间带旧字段 budget（0.15.0 删投入上限，08 §28）：静默忽略、不展示、不再可写')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    sp_file = os.path.join(root, 'space.json')
    with open(sp_file, encoding='utf-8') as f:
        sp = json.load(f)
    sp['budget'] = '旧上限-8 轮会话'
    with open(sp_file, 'w', encoding='utf-8') as f:
        json.dump(sp, f, ensure_ascii=False)
    code, j = cli_json('--space', root, 'check')
    expect('带旧 budget 的空间 check 0 错误、退出码 0', code == 0 and not j.get('errors'), j)
    expect('check 也不为它报警告', not any('budget' in json.dumps(w, ensure_ascii=False) for w in j.get('warnings', [])), j)
    code, j = cli_json('--space', root, 'set', sp['id'], 'autonomy=推进')
    expect('旧空间照常执行写命令（set autonomy）', code == 0, j)
    with open(sp_file, encoding='utf-8') as f:
        after = json.load(f)
    expect('写命令不改动旧字段：budget 原样留在 space.json', after.get('budget') == '旧上限-8 轮会话', after)
    r = refused(ops.set_fields, load(root), sp['id'], ['budget=5 轮会话'], now=NOW)
    expect('set budget=… 被拒 → FIELD_UNKNOWN', r is not None and 'FIELD_UNKNOWN' in r, r)
    code, j = cli_json('--space', root, 'health')
    expect('health 结果里没有 budget 键', code == 0 and 'budget' not in j.get('result', {}), j)
    code, out = cli('--space', root, 'health')
    expect('health 文字输出不含旧值与「投入上限」', '旧上限' not in out and '投入上限' not in out, out)
    def tree_text(top):
        text = ''
        for d, _, fs in os.walk(top):
            for fn in fs:
                with open(os.path.join(d, fn), encoding='utf-8', errors='replace') as f:
                    text += f.read()
        return text

    def leaks(text):
        return [k for k in ('旧上限', 'budget', '投入上限') if k in text]

    cli('--space', root, 'render')
    views_text = tree_text(os.path.join(root, 'views'))
    expect('views/ 全部文件（含 board.html、units/）不含旧值、budget 与「投入上限」', views_text and not leaks(views_text),
           leaks(views_text))
    for args in (('brief',), ('board', '--format', 'json')):
        code, out = cli('--space', root, *args, '--json') if args == ('brief',) else cli('--space', root, *args)
        expect(f'{" ".join(args)} 输出不含旧值与 budget', code == 0 and not leaks(out), leaks(out))
    pack = os.path.join(T, 'pack')
    code, j = cli_json('--space', root, 'doc-pack', pack)
    pack_text = tree_text(pack)
    expect('doc-pack 素材包（含 objects.json）不含旧值、budget 与「投入上限」', code == 0 and pack_text and not leaks(pack_text),
           (code, leaks(pack_text), j if code else ''))
    out_dir = os.path.join(T, 'exp')
    code, j = cli_json('--space', root, 'export', out_dir)
    exported = tree_text(out_dir)
    expect('export 成功，导出的全部 md 不含旧值、budget 与「投入上限」', code == 0 and exported and not leaks(exported),
           (leaks(exported), j))
    code, j = cli_json('--space', root, 'set', sp['id'], '--unset', 'budget')
    with open(sp_file, encoding='utf-8') as f:
        after = json.load(f)
    expect('--unset budget 可清掉旧字段', code == 0 and 'budget' not in after, j)

finish()
