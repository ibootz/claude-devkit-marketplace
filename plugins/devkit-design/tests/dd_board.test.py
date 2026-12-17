#!/usr/bin/env python3
"""dd.py 看板与单元汇总视图回归（07 §21 Q2-a、Q4-a；取值 07 §23）：board json 结构、拓扑分层、颜色映射、
卡点表、确定性、无依赖空间、board.html 可解析且内联数据与 json 一致、单元视图各区块、未归属视图、旧文件清理。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_board.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile
from html.parser import HTMLParser

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (body_of, NOW, cli, cli_json, expect, finish, init_space, load, ops, write)  # noqa: E402
from dd import board, views  # noqa: E402


def mk(root, type_, *pairs, status=None, title=None):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), now=NOW)['id']


def link(root, a, rel, b):
    ops.link(load(root), a, rel, b, now=NOW)


def unit(root, title):
    u = mk(root, 'unit', title=title)
    write(root, body_of(root, u), '正文\n')
    return u


def read(root, rel):
    with open(os.path.join(root, 'views', *rel.split('/')), encoding='utf-8') as f:
        return f.read()


def tree(root):
    d = os.path.join(root, 'views')
    out = {}
    for a, _, fs in os.walk(d):
        for fn in fs:
            p = os.path.join(a, fn)
            with open(p, 'rb') as f:
                out[os.path.relpath(p, d).replace(os.sep, '/')] = f.read()
    return out


class Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.data = [], {}

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == 'script' and dict(attrs).get('id') == 'board-data':
            self.cur = 'board-data'

    def handle_data(self, data):
        if getattr(self, 'cur', None):
            self.data[self.cur] = self.data.get(self.cur, '') + data

    def handle_endtag(self, tag):
        if tag == 'script':
            self.cur = None


def populate(root):
    """甲（被乙依赖，被错位直接卡）→ 乙（间接）→ 丙（间接，两跳）；丁可推进；戊依赖丁（等待上游）；
    己、壬被待答拍板级事项直接卡（橙）；庚已交接、辛暂缓。"""
    ids = {}
    for k, t in (('a', '甲'), ('b', '乙'), ('c', '丙'), ('d', '丁'), ('w', '戊'), ('o', '己'), ('h', '庚'), ('p', '辛'), ('e', '壬')):
        ids[k] = unit(root, t + '单元')
    link(root, ids['b'], 'depends_on', ids['a'])
    link(root, ids['c'], 'depends_on', ids['b'])
    link(root, ids['w'], 'depends_on', ids['d'])
    ids['mm'] = mk(root, 'mismatch', 'owed=["平台组"]', title='平台字段错位')
    link(root, ids['mm'], 'blocks', ids['a'])
    ids['iss'] = mk(root, 'issue', 'grade=拍板级', status='待答', title='要不要拆分')
    link(root, ids['iss'], 'blocks', ids['o'])
    link(root, ids['iss'], 'blocks', ids['e'])
    link(root, ids['iss'], 'blocks', ids['b'])  # 乙自己也被它直接卡：乙是橙，不再是黄
    ids['ab'] = mk(root, 'issue', 'grade=拍板级', status='待答', title='只是关联的事项')
    link(root, ids['ab'], 'about', ids['a'])
    ids['fa'] = mk(root, 'fact', 'maturity=已实现', title='甲依据的事实')
    link(root, ids['a'], 'relies_on', ids['fa'])
    ids['dc'] = mk(root, 'decision', status='已定', title='甲依据的拍板')
    link(root, ids['a'], 'decided_by', ids['dc'])
    ids['as'] = mk(root, 'assumption', 'blocking=false', title='甲的假设')
    link(root, ids['a'], 'assumes', ids['as'])
    ids['pr'] = mk(root, 'record', 'kind=调研', title='吸收进甲的记录')
    write(root, body_of(root, ids['pr']), '记录\n')
    link(root, ids['pr'], 'absorbed_into', ids['a'])
    ids['loose_i'] = mk(root, 'issue', 'grade=默认项', 'default_value=先单条', title='没挂单元的事项')
    ids['loose_m'] = mk(root, 'mismatch', 'owed=["产品"]', title='没挂单元的错位')
    ids['loose_r'] = mk(root, 'request', 'sent=true', 'target=平台', title='没挂单元的诉求')
    ids['loose_a'] = mk(root, 'assumption', 'blocking=true', title='没挂单元的假设')
    ids['att_r'] = mk(root, 'request', 'sent=true', 'target=产品', title='挂了丁的诉求')
    link(root, ids['att_r'], 'about', ids['d'])
    # 状态：庚已交接（经收敛中、可交接）、辛暂缓
    mk(root, 'handoff', 'version=1', f'units={ids["h"]}')
    for to in ('收敛中', '可交接', '已交接'):
        ops.move(load(root), ids['h'], to, now=NOW)
    ops.move(load(root), ids['p'], '暂缓', pairs=['clock={"deadline": "2027-01-01"}'], now=NOW)
    return ids


print('\n[1] board json：结构、分层、颜色、卡点表')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    ids = populate(root)
    code, j = cli_json('board', '--format', 'json', '--space', root)
    r = j['result']
    expect('board --format json 退出码 0，键齐全',
           code == 0 and sorted(r) == ['blockers', 'edges', 'layers', 'legend', 'provisional', 'space', 'unattached', 'units'], (code, sorted(r)))
    un = {u['id']: u for u in r['units']}
    expect('单元节点数 = 单元数', len(un) == 9, len(un))
    expect('边：乙→甲、丙→乙、戊→丁（from 依赖 to）',
           sorted((e['from'], e['to']) for e in r['edges']) ==
           sorted([(ids['b'], ids['a']), (ids['c'], ids['b']), (ids['w'], ids['d'])]), r['edges'])
    lay = {u: n['layer'] for u, n in un.items()}
    expect('拓扑分层：被依赖的在上（甲 0、乙 1、丙 2、丁 0、戊 1）',
           (lay[ids['a']], lay[ids['b']], lay[ids['c']], lay[ids['d']], lay[ids['w']]) == (0, 1, 2, 0, 1), lay)
    expect('layers 按层、层内按 ID 排序', r['layers'][0] == sorted(r['layers'][0]) and
           set(r['layers'][0]) >= {ids['a'], ids['d']} and r['layers'][2] == [ids['c']], r['layers'])
    col = {u: n['color'] for u, n in un.items()}
    expect('甲：被错位直接卡 → 红', col[ids['a']] == 'red', col)
    expect('己：只被待答拍板级事项卡 → 橙', col[ids['o']] == 'orange', col)
    expect('乙：被待答拍板级事项直接卡 → 橙（直接被卡优先于间接）', col[ids['b']] == 'orange', col)
    expect('丙：沿依赖链间接被卡 → 黄', col[ids['c']] == 'yellow', col)
    expect('丁：可推进 → 绿', col[ids['d']] == 'green', col)
    expect('戊：等待上游单元（丁未可交接）→ 浅蓝', col[ids['w']] == 'blue', col)
    expect('辛：暂缓 → 浅灰虚线', col[ids['p']] == 'dashed', col)
    expect('颜色与 analysis.unit_states 的状态一致（不另算）',
           un[ids['a']]['state'] == '直接被卡' and un[ids['c']]['state'] == '间接被卡'
           and un[ids['w']]['state'] == '等待上游单元' and un[ids['d']]['state'] == '可推进', {k: v['state'] for k, v in un.items()})
    c = un[ids['c']]
    expect('丙的卡点链 via：丙→乙（乙被拍板事项直接卡，最短路径止于乙）',
           c['via'] and c['via'][0]['path'] == [ids['c'], ids['b']] and c['via'][0]['blockers'][0]['id'] == ids['iss'], c['via'])
    expect('图例七色齐全，计数合计 = 单元数', [x['color'] for x in r['legend']] ==
           ['red', 'orange', 'yellow', 'blue', 'green', 'gray', 'dashed'] and sum(x['count'] for x in r['legend']) == 9, r['legend'])
    bl = r['blockers']
    expect('卡点表按卡住单元数降序（拍板事项 4（直接乙己壬、间接丙）在前，错位 3（直接甲、间接乙丙）在后）',
           [b['count'] for b in bl] == sorted((b['count'] for b in bl), reverse=True) and bl[0]['id'] == ids['iss'], bl)
    expect('卡点行含 类型/状态/待谁处理/直接/间接',
           bl[0]['type_label'] == '事项' and bl[0]['status'] == '待答' and bl[0]['who'] == '张强'
           and sorted(bl[0]['direct']) == sorted([ids['o'], ids['b'], ids['e']]) and bl[0]['indirect'] == [ids['c']], bl[0])
    mm = [b for b in bl if b['id'] == ids['mm']][0]
    expect('错位待谁处理取 owed', mm['who'] == '平台组' and mm['direct'] == [ids['a']] and sorted(mm['indirect']) == sorted([ids['b'], ids['c']]), mm)
    a = un[ids['a']]
    expect('单元挂的对象：依据三类、指向它的（blocks 与 about 分开标）、过程记录',
           sorted(x['id'] for x in a['basis']) == sorted([ids['fa'], ids['dc'], ids['as']])
           and {x['id']: x['rel'] for x in a['pointing']} == {ids['mm']: '直接卡住', ids['ab']: '关联'}
           and [x['id'] for x in a['records']] == [ids['pr']] and [x['id'] for x in a['depended_by']] == [ids['b']], a)
    expect('unattached 四类各有条目，挂了单元的不在内',
           [x['id'] for x in r['unattached']['issues']] == [ids['loose_i']]
           and [x['id'] for x in r['unattached']['mismatches']] == [ids['loose_m']]
           and [x['id'] for x in r['unattached']['requests']] == [ids['loose_r']]
           and ids['loose_a'] in [x['id'] for x in r['unattached']['assumptions']]
           and ids['as'] not in [x['id'] for x in r['unattached']['assumptions']], r['unattached'])
    code2, out2 = cli('board', '--format', 'json', '--space', root)
    code3, out3 = cli('board', '--format', 'json', '--space', root)
    expect('board --format json 两次字节一致', code2 == 0 and out2 == out3)

print('\n[2] board.html：随 render 重生、确定性、可解析、内联数据与 json 一致')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    ids = populate(root)
    expect('写命令后 views/board.html 已自动生成', os.path.isfile(os.path.join(root, 'views', 'board.html')))
    t1 = tree(root)
    code, j = cli_json('render', '--space', root)
    expect('再 render：0 个改动、字节完全相同（含 board.html 与 units/）', code == 0 and j['result']['written'] == [] and tree(root) == t1, j)
    os.remove(os.path.join(root, 'views', 'board.html'))
    code, j = cli_json('board', '--space', root)
    expect('dd board 缺省重写 board.html，回执 written 为真',
           code == 0 and j['result']['written'] is True and tree(root)['board.html'] == t1['board.html'], j)
    html = read(root, 'board.html')
    lines = html.split('\n')
    expect('首行 doctype、第 2 行逐字是生成提示注释', lines[0] == '<!DOCTYPE html>' and lines[1] == f'<!-- {views.NOTICE} -->', lines[:2])
    p = Collect()
    p.feed(html)
    p.close()
    expect('html.parser 解析无异常，含 svg 与每个单元一个节点', 'svg' in p.tags and html.count('class="node"') == 9, p.tags[:10])
    data = json.loads(p.data['board-data'])
    code, j = cli_json('board', '--format', 'json', '--space', root)
    expect('内联 JSON 与 board --format json 是同一份数据', data == j['result'])
    expect('无外部依赖：不含 http(s) 引用、外链脚本与样式', 'http://' not in html.replace('http://www.w3.org/2000/svg', '')
           and 'https://' not in html and '<script src' not in html and '<link ' not in html)
    expect('颜色映射写进节点（红、橙都出现）', '#fbbcbc' in html and '#fdd9a0' in html)
    expect('卡点表列头', all(h in html for h in ('卡点', '类型', '状态', '待谁处理', '卡住的单元')))
    expect('README 链到 board.html 与 units/', '(board.html)' in read(root, 'README.md') and '(units/)' in read(root, 'README.md'))
    expect('单元总表每行链到单元视图',
           f'(<units/{os.path.basename(body_of(root, ids["a"]))}>)' in read(root, 'units.md'))
    old = os.path.basename(body_of(root, ids['a']))
    cli('set', ids['a'], 'title=甲单元改名后', '--space', root)
    cli('rename-bodies', '--space', root)
    now_name = os.path.basename(body_of(root, ids['a']))
    got = sorted(os.listdir(os.path.join(root, 'views', 'units')))
    expect('改名后 units/ 下旧文件被清掉、新文件在，文件数不变（9 个单元加未归属）',
           old != now_name and old not in got and now_name in got and len(got) == 10, (old, now_name, got))

print('\n[3] 单元视图各区块与未归属视图')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    ids = populate(root)
    fn = lambda k: os.path.basename(body_of(root, ids[k]))
    va = read(root, f'units/{fn("a")}')
    expect('文件名沿用单元正文同名（design/<ID>-<标题>.md 取末段）', fn('a').startswith(ids['a'] + '-'), fn('a'))
    expect('首行是生成提示、标题含「标题(ID)」', va.split('\n', 1)[0] == views.NOTICE and f'# 单元 甲单元({ids["a"]})' in va, va[:200])
    expect('阻塞区：直接被卡并列出卡点', '直接被卡，卡点：' in va and f'平台字段错位({ids["mm"]})' in va, va)
    expect('依据区列出事实、拍板、假设', all(f'({ids[k]})' in va.split('## 依据的事实、拍板、关键假设')[1].split('## 指向')[0] for k in ('fa', 'dc', 'as')), va)
    ptr = va.split('## 指向它的事项、错位、对外诉求、关键假设')[1].split('## 吸收进')[0]
    row = lambda oid: [l for l in ptr.split('\n') if f'({oid})' in l][0]
    expect('指向它的：blocks 标「直接卡住」「是」，about 标「关联」「—」',
           '直接卡住' in row(ids['mm']) and row(ids['mm']).rstrip().endswith('是 |')
           and '关联' in row(ids['ab']) and row(ids['ab']).rstrip().endswith('— |'), ptr)
    expect('错位待谁处理取 owed', '平台组' in row(ids['mm']), ptr)
    expect('吸收进它的过程记录', f'吸收进甲的记录({ids["pr"]})' in va.split('## 吸收进它的过程记录')[1].split('## 依赖关系')[0], va)
    dep = va.split('## 依赖关系')[1]
    expect('依赖双向：甲没有依赖、被乙依赖', f'乙单元({ids["b"]})' in dep.split('### 依赖它的单元')[1]
           and '（无）' in dep.split('### 依赖它的单元')[0], dep)
    vc = read(root, f'units/{fn("c")}')
    expect('丙的视图：间接被卡，卡点链写出路径与卡点', '间接被卡，卡点链' in vc and f'丙单元({ids["c"]})' in vc
           and f'乙单元({ids["b"]})' in vc.split('间接被卡，卡点链')[1] and f'要不要拆分({ids["iss"]})' in vc, vc)
    vw = read(root, f'units/{fn("w")}')
    expect('戊的视图：等待上游单元并列出依赖', '等待上游单元，还没到可交接的依赖' in vw and f'丁单元({ids["d"]})' in vw, vw)
    vd = read(root, f'units/{fn("d")}')
    expect('丁的视图：关联的诉求出现、没有卡点', f'挂了丁的诉求({ids["att_r"]})' in vd and '可推进；没有卡点。' in vd, vd)
    un_ = read(root, 'units/未归属.md')
    expect('未归属视图：四类各有标题与条数', all(h in un_ for h in ('## 事项（1）', '## 错位（1）', '## 对外诉求（1）')) and '## 关键假设（' in un_, un_)
    expect('未归属视图列出没挂单元的对象，挂了的不在',
           all(f'({ids[k]})' in un_ for k in ('loose_i', 'loose_m', 'loose_r', 'loose_a'))
           and f'({ids["att_r"]})' not in un_ and f'({ids["ab"]})' not in un_ and f'({ids["as"]})' not in un_, un_)
    expect('所有单元视图里的相对链接都指向存在的文件', not [
        (n, m) for n, t in tree(root).items() if n.startswith('units/') for m in
        __import__('re').findall(r'\]\(<?([^)>]+)>?\)', t.decode('utf-8'))
        if not os.path.exists(os.path.normpath(os.path.join(root, 'views', 'units', m.split('#')[0])))])

print('\n[4] 旧文件清理：units/ 下生成过的旧视图删掉，手写的保留；无依赖空间照常显示')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    u1, u2 = unit(root, '甲'), unit(root, '乙')
    write(root, 'views/units/旧单元.md', views.NOTICE + '\n\n已不存在的单元\n')
    write(root, 'views/units/手写.md', '手写的笔记\n')
    code, j = cli_json('render', '--space', root)
    expect('旧的生成视图被删、手写的留下',
           'views/units/旧单元.md' in j['result']['removed'] and not os.path.exists(os.path.join(root, 'views/units/旧单元.md'))
           and os.path.exists(os.path.join(root, 'views/units/手写.md')), j['result'])
    code, j = cli_json('board', '--format', 'json', '--space', root)
    r = j['result']
    expect('无 depends_on：全部单元一层平铺，无边，全是绿或基础色',
           r['layers'] == [sorted([u1, u2])] and r['edges'] == [] and {n['color'] for n in r['units']} == {'green'}, r)
    p = Collect()
    p.feed(read(root, 'board.html'))
    p.close()
    expect('无依赖空间的 board.html 可解析、含卡点表空提示', 'svg' in p.tags and '没有未处置' in read(root, 'board.html'))
    root2 = os.path.join(T, 'empty')
    init_space(root2)
    code, j = cli_json('board', '--format', 'json', '--space', root2)
    expect('没有任何单元的空间：board 正常，layers 为空', code == 0 and j['result']['units'] == [] and j['result']['layers'] == [], j)
    expect('没有单元时 board.html 给出提示', '无设计单元' in read(root2, 'board.html'))

finish()
