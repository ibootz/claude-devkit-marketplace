#!/usr/bin/env python3
"""dd.py 视图与查询回归：render 各视图的首行提示、链接、转义、确定性；上游视图一个上游一份与旧文件清理；
超长警告；写命令后自动 render；render 失败转警告；show / list 过滤；graph 的 json 与 dot。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_views.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import re
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import body_of, NOW, cli, cli_json, expect, finish, init_space, load, ops, write  # noqa: E402
from dd import views  # noqa: E402

FIRST_LINE = '本文件由脚本生成，勿手改；改数据后重新生成'


def mk(root, type_, *pairs, status=None, title=None, owner='张强'):
    return ops.new(load(root), type_, title or f'{type_} 样例', owner, status, list(pairs), now=NOW)['id']


def read(root, name):
    with open(os.path.join(root, 'views', *name.split('/')), 'rb') as f:
        return f.read()


def all_views(root):
    """views/ 下全部文件（含子目录），键是相对 views/ 的路径。"""
    d = os.path.join(root, 'views')
    out = {}
    for a, _, fs in os.walk(d):
        for fn in fs:
            rel = os.path.relpath(os.path.join(a, fn), d).replace(os.sep, '/')
            out[rel] = read(root, rel)
    return out


def dead_links(root, got):
    """逐个 ](<路径>) 按视图文件所在目录解析，返回目标不存在的 (视图, 路径)。"""
    bad = []
    for name, data in got.items():
        base = os.path.dirname(os.path.join(root, 'views', *name.split('/')))
        for m in re.finditer(r'\]\(<?([^)>]+)>?\)', data.decode('utf-8')):
            if not os.path.exists(os.path.normpath(os.path.join(base, m.group(1).split('#')[0]))):
                bad.append((name, m.group(1)))
    return bad


def populate(root):
    us = mk(root, 'upstream', 'relation=供需')
    sn = mk(root, 'snapshot', f'upstream={us}', 'version=v1', 'taken_at=2026-12-01T10:00:00+08:00')
    fa = mk(root, 'fact', f'upstream={us}', f'snapshot={sn}', 'maturity=已实现')
    rq = mk(root, 'requirement', f'upstream={us}')
    un = mk(root, 'unit', title='含 | 竖线与 [方括号] 的单元')
    write(root, body_of(root, un), '正文\n')
    ops.link(load(root), un, 'covers', rq, now=NOW)
    ops.link(load(root), un, 'relies_on', fa, now=NOW)
    asn = mk(root, 'assumption', 'blocking=true', 'clock={"deadline": "2026-12-20"}')
    ops.link(load(root), asn, 'blocks', un, now=NOW)
    old, new = mk(root, 'decision', status='已定'), mk(root, 'decision', status='已定')
    ops.link(load(root), new, 'corrects', old, now=NOW)
    ops.move(load(root), old, '被修正', now='2026-12-13T11:00:00+08:00')
    mk(root, 'mismatch', 'owed=["平台组"]')
    mk(root, 'request', 'sent=true')
    mk(root, 'workaround')
    mk(root, 'issue', 'grade=默认项', 'default_value=先单条')
    pr = mk(root, 'record', 'kind=调研')
    ho = mk(root, 'handoff', 'version=1', f'units={un}')
    mk(root, 'term', 'ours=单元', 'product=模块')
    return {'us': us, 'fa': fa, 'rq': rq, 'un': un, 'asn': asn, 'old': old, 'new': new, 'pr': pr, 'ho': ho}


print('\n[1] render：八个视图、首行提示、「标题(ID)」链接与转义')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    ids = populate(root)
    got = all_views(root)
    expect('写命令后固定视图与每个上游一份都已自动生成',
           sorted(got) == sorted(views.VIEW_FILES + [f'upstream/{ids["us"]}.md', 'board.html', 'units/未归属.md',
                                                      f'units/{os.path.basename(body_of(root, ids["un"]))}']), sorted(got))
    expect('不再生成单文件 upstream.md', 'upstream.md' not in got)
    expect('所有视图里的相对链接（含 views/upstream/ 下）都指向存在的文件', not dead_links(root, got),
           dead_links(root, got))
    firsts = {n: t.decode('utf-8').split('\n', 1)[0] for n, t in got.items() if n.endswith('.md')}
    expect('每个视图首行逐字等于生成提示', all(l == FIRST_LINE for l in firsts.values()), firsts)
    units = got['units.md'].decode('utf-8')
    un = ids['un']
    expect('单元链到 design/ 正文，标题里的 | [ ] 已转义',
           f'[含 \\| 竖线与 \\[方括号\\] 的单元({un})](<../{body_of(root, un)}>)' in units, units)
    ledger = got['ledger.md'].decode('utf-8')
    expect('台账条目链到 data/ 下 JSON', f'(<../data/assumption/{ids["asn"]}.json>)' in ledger, ledger)
    expect('错位按 owed 分组、对外诉求按 sent 分组', '### 仍欠确认（1）' in ledger and '### 已发出待答复（1）' in ledger, ledger)
    dec = got['decisions.md'].decode('utf-8')
    expect('拍板视图写出修正关系', f'decision 样例({ids["new"]})' in dec and '被修正' in dec, dec)
    up = got[f'upstream/{ids["us"]}.md'].decode('utf-8')
    expect('上游视图列最新快照与按成熟度分组的事实', '最新快照：[' in up and '### 事实 · 已实现（1）' in up, up)
    expect('上游视图在子目录里，链接多退一层', f'(<../../data/fact/{ids["fa"]}.json>)' in up, up)
    idx = got['upstream/README.md'].decode('utf-8')
    expect('上游索引链到各上游文件并计事实数', f'[{ids["us"]}.md]({ids["us"]}.md)' in idx and '已实现 1' in idx, idx)
    expect('总览链到上游索引', '[upstream/README.md](upstream/README.md)' in got['README.md'].decode('utf-8'))
    readme = got['README.md'].decode('utf-8')
    expect('总览有时钟项、未处置阻塞、最近变化', ids['asn'] in readme.split('## 时钟项')[1]
           and '## 最近变化' in readme and '已定 → 被修正' in readme, readme)
    rec_rel = load(root).objects[ids['pr']]['body']
    expect('views.target：record 链 records/ 正文、其余链 data/',
           views.target(load(root).objects[ids['pr']]) == '../' + rec_rel
           and views.target(load(root).objects[ids['ho']]) == f'../data/handoff/{ids["ho"]}.json')
    expect('views.target：单元正文文件不存在时改链 data/ 下 JSON，免得死链',
           views.target({'type': 'unit', 'id': 'UN-ZZZZ', 'body': 'design/UN-ZZZZ.md'}, root)
           == '../data/unit/UN-ZZZZ.json')
    cov = got['coverage.md'].decode('utf-8')
    expect('覆盖视图标出已覆盖', '已覆盖' in cov, cov)

    print('\n[2] 确定性：同样数据 render 两次字节相同；内容不变不重写')
    before = all_views(root)
    code, j = cli_json('render', '--space', root)
    expect('再 render 一次：0 个改动，字节完全相同',
           code == 0 and j['result']['written'] == [] and all_views(root) == before, j)
    shutil.rmtree(os.path.join(root, 'views'))
    os.makedirs(os.path.join(root, 'views'))
    cli('render', '--space', root)
    expect('删光重建后字节仍相同', all_views(root) == before)

    print('\n[2b] 旧视图清理：旧版 upstream.md、已不对应上游的文件；手写文件不删')
    fact2 = mk(root, 'fact', 'maturity=蓝图', title='未挂上游的事实')
    write(root, 'views/upstream.md', views.NOTICE + '\n\n旧版单文件\n')
    write(root, 'views/upstream/US-ZZZZ.md', views.NOTICE + '\n\n已不存在的上游\n')
    write(root, 'views/upstream/note.md', '手写的笔记，首行不是生成提示\n')
    code, j = cli_json('render', '--space', root)
    expect('render 删掉旧 upstream.md 与无主的上游文件，回执列出', code == 0 and
           sorted(j['result']['removed']) == ['views/upstream.md', 'views/upstream/US-ZZZZ.md'], j['result'])
    expect('首行不是生成提示的文件不删', os.path.isfile(os.path.join(root, 'views', 'upstream', 'note.md')))
    expect('旧文件确已删除', not os.path.exists(os.path.join(root, 'views', 'upstream.md'))
           and not os.path.exists(os.path.join(root, 'views', 'upstream', 'US-ZZZZ.md')))
    loose = read(root, 'upstream/unattached.md').decode('utf-8')
    expect('未挂上游的事实进 upstream/unattached.md，索引有这一行', fact2 in loose
           and '[unattached.md](unattached.md)' in read(root, 'upstream/README.md').decode('utf-8'), loose)
    os.remove(os.path.join(root, 'views', 'upstream', 'note.md'))
    code, j = cli_json('render', '--space', root)
    expect('再 render：written 与 removed 都为空', j['result']['written'] == [] and j['result']['removed'] == [], j['result'])
    write(root, 'views/reader.html', f'<!DOCTYPE html>\n<!-- {views.NOTICE} -->\n<html></html>\n')
    code, j = cli_json('render', '--space', root)
    expect('0.8.1 遗留的 views/reader.html（第 2 行是生成提示）render 时删掉',
           j['result']['removed'] == ['views/reader.html'] and not os.path.exists(os.path.join(root, 'views', 'reader.html')),
           j['result'])
    write(root, 'views/reader.html', '<!DOCTYPE html>\n<html>手写的</html>\n')
    code, j = cli_json('render', '--space', root)
    expect('手写的 views/reader.html 不删', j['result']['removed'] == []
           and os.path.isfile(os.path.join(root, 'views', 'reader.html')), j['result'])
    os.remove(os.path.join(root, 'views', 'reader.html'))

    print('\n[2c] 超长警告：单个视图超 2 万字符给 VIEW_TOO_LONG')
    expect('views.oversize 按字符数分提醒拆与必须拆',
           views.oversize({'a.md': '字' * 20001, 'b.md': 'x' * 35001, 'c.md': 'x' * 20000})
           == [{'file': 'a.md', 'chars': 20001, 'level': '提醒拆'}, {'file': 'b.md', 'chars': 35001, 'level': '必须拆'}])
    mk(root, 'term', title='长' * 20100)
    code, j = cli_json('render', '--space', root)
    expect('render 回执 oversize 列出 terms.md，warnings 有 VIEW_TOO_LONG',
           code == 0 and [x['file'] for x in j['result']['oversize']] == ['views/terms.md']
           and [w['code'] for w in j['warnings']] == ['VIEW_TOO_LONG'], j)
    code, j = cli_json('new', 'term', '--title', '写命令不刷超长警告', '--owner', '张强', '--space', root)
    expect('写命令自动 render 不报 VIEW_TOO_LONG', code == 0 and j['warnings'] == [], j['warnings'])

    print('\n[3] after_write：写命令成功后自动 render；render 失败转警告、数据照写')
    mk(root, 'unit', title='新加的单元')
    expect('new 之后 units.md 自动出现新单元', '新加的单元' in read(root, 'units.md').decode('utf-8'))
    shutil.rmtree(os.path.join(root, 'views'))
    write(root, 'views', '占位：views 被换成了文件')
    code, j = cli_json('new', 'term', '--title', '渲染失败也要落盘', '--owner', '张强', '--space', root)
    expect('视图写不出：退出码 0，warnings 里有 RENDER_FAILED',
           code == 0 and j['ok'] and [w['code'] for w in j['warnings']] == ['RENDER_FAILED'], j)
    expect('数据已落盘', any(o.get('title') == '渲染失败也要落盘' for o in load(root).objects.values()))
    os.remove(os.path.join(root, 'views'))

print('\n[4] render 遇数据层错误拒绝')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    un = mk(root, 'unit')
    p = os.path.join(root, 'data', 'unit', un + '.json')
    with open(p, encoding='utf-8') as f:
        d = json.load(f)
    d['status'] = '已完成'
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    code, j = cli_json('render', '--space', root)
    expect('数据层有错：render 退出码 1，回执带 STATUS_VALUE 与修复提示',
           code == 1 and 'STATUS_VALUE' in [e['code'] for e in j['errors']] and '手改修好' in j['hint'], j)

print('\n[5] show / list / graph')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    ids = populate(root)
    mk(root, 'unit', title='别人的单元', owner='李四')
    code, j = cli_json('show', ids['un'], '--space', root)
    r = j['result']
    expect('show：它引用的含 covers、relies_on', code == 0 and {('covers', ids['rq']), ('relies_on', ids['fa'])}
           <= {(x['rel'], x['id']) for x in r['outgoing']}, r)
    expect('show：引用它的含 blocks、units', {('blocks', ids['asn']), ('units', ids['ho'])}
           <= {(x['rel'], x['id']) for x in r['incoming']}, r)
    expect('show：直接波及交接包', ids['ho'] in r['affects'], r['affects'])
    code, j = cli_json('show', 'UN-ZZZZ', '--space', root)
    expect('show 不存在的 ID → 退出码 1、NOT_FOUND', code == 1 and j['errors'][0]['code'] == 'NOT_FOUND', j)

    def lst(*a):
        code, j = cli_json('list', '--space', root, *a)
        return code, [x['id'] for x in j.get('result') or []]
    _, us = lst('--type', 'unit')
    expect('list --type unit 列出两个单元', len(us) == 2 and ids['un'] in us, us)
    _, us = lst('--type', 'unit', '--owner', '李四')
    expect('list --owner 过滤', len(us) == 1 and ids['un'] not in us, us)
    _, xs = lst('--type', 'decision,assumption', '--status', '被修正')
    expect('list 逗号分隔多类型 + --status', xs == [ids['old']], xs)
    _, xs = lst('--grep', '竖线')
    expect('list --grep 按标题', xs == [ids['un']], xs)
    code, _ = lst('--type', 'units')
    expect('list --type 取值不对 → 退出码 2', code == 2)

    code, j = cli_json('graph', '--space', root)
    g = j['result']
    expect('graph json：节点含全部对象、边带 rel/via/flow',
           code == 0 and len(g['nodes']) == len(load(root).objects)
           and {'from': ids['asn'], 'to': ids['un'], 'rel': 'blocks', 'via': 'refs', 'flow': 'fwd',
                'missing': False} in g['edges'], g['edges'][:3])
    write(root, load(root).objects[ids['un']]['body'], '提到不存在的 [[FA-ZZZZ]]\n')
    mk(root, 'term', title='带"引号"的术语')
    code, out = cli('graph', '--space', root, '--format', 'dot')
    expect('graph dot：纯文本 digraph，含边与正文断链节点', code == 0 and out.startswith('digraph dd {')
           and f'"{ids["asn"]}" -> "{ids["un"]}" [label="blocks"];' in out
           and '"FA-ZZZZ" [label="不存在 FA-ZZZZ", style=dashed, color=red];' in out, out[:400])
    expect('graph dot：标题里的引号已转义', '带\\"引号\\"的术语' in out, out)
    code2, out2 = cli('graph', '--space', root, '--format', 'dot')
    expect('graph dot 两次输出相同', out == out2)
    write(root, 'data/term/bad.json', '{"id": ')
    code, j = cli_json('stale', '--space', root)
    expect('数据层坏了：只读命令退出码 0，warnings 带 DATA_INVALID 提示先 check',
           code == 0 and [w['code'] for w in j['warnings']] == ['DATA_INVALID'], j.get('warnings'))

finish()
