#!/usr/bin/env python3
"""0.9.0 回归：文件名清洗、单元正文改名与链接改写（set 改标题、rename-bodies）、
check 的 BODY_NAME_OUTDATED 与 DOC_STALE、人读文档素材包 doc-pack 与核对 doc-check。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_humandoc.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import NOW, cli, cli_json, expect, finish, init_space, load, ops, snapshot_tree, write  # noqa: E402
from dd import humandoc, naming, rename  # noqa: E402


def mk(root, type_, title, *pairs, status=None):
    return ops.new(load(root), type_, title, '张强', status, list(pairs), now=NOW)['id']


def read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def codes(j, key='warnings'):
    return [w['code'] for w in j.get(key) or []]


print('[1] 文件名清洗规则（06 §2）')
cases = {
    '工作现场：全景与数据落点': '工作现场全景与数据落点',
    '人发：模块划分与命令清单（含外部依赖与待核边界）': '人发模块划分与命令清单（含外部依赖与待核边界）',
    '工作现场：跨现场事件（T1、T5、T6）': '工作现场跨现场事件（T1、T5、T6）',
    'a/b\\c*d?e"f<g>h|i#j[k]l(m)n`o': 'a-b-c-d-e-f-g-h-i-j-k-l-m-n-o',
    '  前后空白\t与　全角空格\n换行  ': '前后空白-与-全角空格-换行',
    '--..点与横线..--': '点与横线',
    'x: y': 'x-y',
    '：：': '',
    '': '',
}
for src, want in cases.items():
    expect(f'slug({src!r}) == {want!r}', naming.slug(src) == want, naming.slug(src))
long = '长' * 39 + '-' + '尾' * 10
expect('截到 40 字后再去掉尾部的 - 与 .', naming.slug(long) == '长' * 39, naming.slug(long))
expect('分解形的 e+重音 先 NFC 合成', naming.slug('café') == 'café')
expect('单元正文：design/<ID>-<标题>.md；标题清洗后为空只写 ID',
       naming.unit_body('UN-PC3D', '工作现场：全景与数据落点') == 'design/UN-PC3D-工作现场全景与数据落点.md'
       and naming.unit_body('UN-AAAA', '：') == 'design/UN-AAAA.md')
expect('过程记录：records/<日期>-<ID>-<标题>.md；标题为空不再补 record',
       naming.record_body('20261215', 'PR-AAAA', '拷问：接口') == 'records/20261215-PR-AAAA-拷问接口.md'
       and naming.record_body('20261215', 'PR-AAAA', '') == 'records/20261215-PR-AAAA.md')
expect('人读文档：<空间标题>.html；标题清洗后为空用空间 ID',
       naming.doc_file({'id': 'SP-CU7Q', 'title': '表现差距评估一期设计'}) == '表现差距评估一期设计.html'
       and naming.doc_file({'id': 'SP-CU7Q', 'title': '?'}) == 'SP-CU7Q.html')
expect('只有 design/ 直接子级、<ID>.md 或 <ID>-….md 归脚本管名',
       naming.follows_unit_convention('UN-AAAA', 'design/UN-AAAA.md')
       and naming.follows_unit_convention('UN-AAAA', 'design/UN-AAAA-旧标题.md')
       and not naming.follows_unit_convention('UN-AAAA', 'design/sub/UN-AAAA.md')
       and not naming.follows_unit_convention('UN-AAAA', 'design/总览.md')
       and not naming.follows_unit_convention('UN-AAAA', 'design/UN-AAAAB.md'))

print('\n[2] 链接改写：按「解析后等于旧路径」匹配，锚点保留，代码里不改')
with tempfile.TemporaryDirectory() as T:
    old = os.path.join(T, 'design', 'UN-AAAA.md')
    new = os.path.join(T, 'design', 'UN-AAAA-新 标题(一).md')
    mapping = {rename._key(old): new}
    src = ('同目录 [a](UN-AAAA.md#八外部依赖) 与 [b](<UN-AAAA.md>)\n'
           '上一层 [c](../design/UN-AAAA.md) 和 [d](design/UN-AAAA.md)\n'
           '行内 `[e](UN-AAAA.md)` 不改\n'
           '```\n[f](UN-AAAA.md)\n```\n'
           '[ref]: UN-AAAA.md\n'
           '别处同名 [g](other/UN-AAAA.md)、外链 [h](https://x/UN-AAAA.md)\n')
    out, n = rename.rewrite_text(src, os.path.join(T, 'design'), mapping)
    expect('同目录与尖括号形式都改，新名含空格括号时写成 <…>，锚点保留',
           '[a](<UN-AAAA-新 标题(一).md#八外部依赖>)' in out and '[b](<UN-AAAA-新 标题(一).md>)' in out, out)
    expect('../design/ 形式按解析结果改', '[c](<../design/UN-AAAA-新 标题(一).md>)' in out, out)
    expect('解析不到旧路径的（design/design/…、别处同名、外链）不改',
           '[d](design/UN-AAAA.md)' in out and '[g](other/UN-AAAA.md)' in out and '[h](https://x/UN-AAAA.md)' in out, out)
    expect('行内 code 与代码块里不改', '`[e](UN-AAAA.md)`' in out and '```\n[f](UN-AAAA.md)\n```' in out, out)
    expect('引用式定义也改', '[ref]: <UN-AAAA-新 标题(一).md>' in out, out)
    expect('改写处数 = 4（a、b、c、引用式定义）', n == 4, n)
    out2, n2 = rename.rewrite_text('[x](%E5%8D%95%E5%85%83.md)', T, {rename._key(os.path.join(T, '单元.md')): os.path.join(T, '新.md')})
    expect('百分号编码的目标先解码再比', out2 == '[x](新.md)' and n2 == 1, out2)

print('\n[3] rename-bodies：dry-run 不写、执行改名改链、冻结目录列为残留、BODY_NAME_OUTDATED')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    a = mk(root, 'unit', '工作现场：全景')
    b = mk(root, 'unit', '人发：命令')
    c = mk(root, 'unit', '还没写正文')
    d = mk(root, 'unit', '手工指定', 'body=design/总览.md')
    # 模拟 0.8.1 及以前的命名：body 改回 design/<ID>.md
    for oid in (a, b, c):
        p = os.path.join(root, 'data', 'unit', oid + '.json')
        o = json.loads(read(p))
        o['body'] = f'design/{oid}.md'
        with open(p, 'w', encoding='utf-8') as f:
            f.write(json.dumps(o, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    write(root, f'design/{a}.md', f'# A\n\n见 [B]({b}.md#二) 与 `{b}.md`\n')
    write(root, f'design/{b}.md', f'# B\n\n回到 [A](./{a}.md)\n')
    write(root, 'design/总览.md', f'# 总览\n\n[A]({a}.md)\n')
    write(root, 'figures/INDEX.md', f'[A](../design/{a}.md)\n')
    write(root, f'records/20261201-旧记录.md', f'[A](../design/{a}.md)\n')
    write(root, 'handoffs/v1/README.md', f'[A](../../design/{a}.md)\n')
    outside = os.path.join(T, 'docs')
    write(outside, '上手指南.md', f'[A](<../sp/design/{a}.md#一>)\n[空间外不相干](design/{a}.md)\n')
    code, j = cli_json('check', '--space', root)
    outdated = [w['where'] for w in j['warnings'] if w['code'] == 'BODY_NAME_OUTDATED']
    expect('check 对旧命名的三个单元报 BODY_NAME_OUTDATED，手工指定的不报', sorted(outdated) == sorted([a, b, c]), j['warnings'])
    expect('BODY_NAME_OUTDATED 只是警告：不进 errors，check 退出码 0', code == 0 and 'BODY_NAME_OUTDATED' not in codes(j, 'errors'), j)

    ro = write(outside, '只读.md', f'[A](../sp/design/{a}.md)\n')
    os.chmod(ro, 0o444)
    if not os.access(ro, os.W_OK):  # root 跑测试时只读不生效，跳过
        before = snapshot_tree(root), snapshot_tree(outside)
        code, j = cli_json('rename-bodies', '--space', root, '--also', outside)
        expect('改写链接中途失败：RENAME_FAILED，退出码 1，空间与空间外目录一个字节都没变',
               code == 1 and 'RENAME_FAILED' in codes(j, 'errors')
               and (snapshot_tree(root), snapshot_tree(outside)) == before, j)
    os.chmod(ro, 0o644)
    os.remove(ro)

    before = snapshot_tree(root), snapshot_tree(outside)
    code, j = cli_json('rename-bodies', '--space', root, '--dry-run', '--also', outside)
    r = j['result']
    expect('dry-run：退出码 0，三个单元在清单里，c 标为只改 body',
           code == 0 and sorted(x['id'] for x in r['renames']) == sorted([a, b, c])
           and [x['file'] for x in r['renames'] if x['id'] == c] == [False], j)
    expect('dry-run：一个字节都没改', (snapshot_tree(root), snapshot_tree(outside)) == before)
    expect('dry-run：手工指定的单元列在 skipped', [s['id'] for s in r['skipped']] == [d], r['skipped'])
    files = {x['file']: x['count'] for x in r['links']}
    expect('dry-run：链接清单含 design 正文、总览、figures 与 --also 目录，不含 records、handoffs',
           files.get(f'design/{a}.md') == 1 and files.get(f'design/{b}.md') == 1 and files.get('design/总览.md') == 1
           and files.get('figures/INDEX.md') == 1 and files.get(os.path.join(outside, '上手指南.md')) == 1
           and not any(k.startswith(('records/', 'handoffs/')) for k in files), files)
    left = {(x['file'], x['name']) for x in r['left']}
    expect('残留清单：records/、handoffs/ 里的旧链接与行内代码里的旧文件名',
           ('records/20261201-旧记录.md', f'{a}.md') in left and ('handoffs/v1/README.md', f'{a}.md') in left
           and (f'design/{a}.md', f'{b}.md') in left, r['left'])
    code, out = cli('rename-bodies', '--space', root, '--dry-run', '--also', outside)
    expect('文本输出以「将改名 2 个文件」开头', out.startswith('将改名 2 个文件，另有 1 个单元只改 body'), out)

    code, j = cli_json('rename-bodies', '--space', root, '--also', outside)
    sp = load(root)
    na, nb = sp.objects[a]['body'], sp.objects[b]['body']
    expect('执行：body 改为 design/<ID>-<标题>.md', na == f'design/{a}-工作现场全景.md' and nb == f'design/{b}-人发命令.md'
           and sp.objects[c]['body'] == f'design/{c}-还没写正文.md', (na, nb))
    expect('执行：文件已移动，旧文件不在', os.path.isfile(os.path.join(root, na)) and not os.path.exists(os.path.join(root, 'design', a + '.md')))
    expect('执行：被改名的正文里的链接也改了（写到新路径）',
           f'[B]({b}-人发命令.md#二)' in read(os.path.join(root, na)) and f'[A](./{a}-工作现场全景.md)' in read(os.path.join(root, nb)))
    expect('执行：总览、figures、空间外文档的链接改了，锚点保留',
           f'[A]({a}-工作现场全景.md)' in read(os.path.join(root, 'design', '总览.md'))
           and f'[A](../design/{a}-工作现场全景.md)' in read(os.path.join(root, 'figures', 'INDEX.md'))
           and f'[A](<../sp/design/{a}-工作现场全景.md#一>)' in read(os.path.join(outside, '上手指南.md')))
    expect('执行：空间外指向别处的同名链接与 records、handoffs 不动',
           f'[空间外不相干](design/{a}.md)' in read(os.path.join(outside, '上手指南.md'))
           and f'(../design/{a}.md)' in read(os.path.join(root, 'records', '20261201-旧记录.md'))
           and f'(../../design/{a}.md)' in read(os.path.join(root, 'handoffs', 'v1', 'README.md')))
    expect('执行后 views/units.md 已链到新文件名', f'design/{a}-工作现场全景.md' in read(os.path.join(root, 'views', 'units.md')))
    code, j = cli_json('check', '--space', root)
    expect('执行后 check 不再报 BODY_NAME_OUTDATED', 'BODY_NAME_OUTDATED' not in codes(j), j['warnings'])
    code, j = cli_json('rename-bodies', '--space', root)
    expect('再跑一次：无需改名', code == 0 and j['result']['renames'] == [], j)

    print('\n[4] set 改标题：正文与链接跟着改名；撞名整条拒绝')
    code, j = cli_json('set', '--space', root, a, 'title=工作现场：全景与数据落点', '--also', outside)
    na2 = load(root).objects[a]['body']
    expect('set title：body 与文件改名，警告里有 BODY_RENAMED 清单',
           code == 0 and na2 == f'design/{a}-工作现场全景与数据落点.md' and os.path.isfile(os.path.join(root, na2))
           and 'BODY_RENAMED' in codes(j), j)
    expect('set title：链接跟着改', f'[A]({a}-工作现场全景与数据落点.md)' in read(os.path.join(root, 'design', '总览.md'))
           and f'#一>' in read(os.path.join(outside, '上手指南.md'))
           and f'{a}-工作现场全景与数据落点.md#一' in read(os.path.join(outside, '上手指南.md')))
    write(root, f'design/{b}-占用.md', '别人的文件\n')
    before = snapshot_tree(root)
    code, j = cli_json('set', '--space', root, b, 'title=占用')
    expect('目标文件名已被占用：BODY_TARGET_EXISTS，退出码 1，一个字节都没改',
           code == 1 and 'BODY_TARGET_EXISTS' in codes(j, 'errors') and snapshot_tree(root) == before, j)
    code, j = cli_json('set', '--space', root, b, 'title=另一个', f'body=design/{b}-人发命令.md')
    expect('同时给 body 时按给的 body，不改名', code == 0 and load(root).objects[b]['body'] == f'design/{b}-人发命令.md', j)
    code, j = cli_json('set', '--space', root, d, 'title=手工指定改名')
    expect('手工指定 body 的单元改标题不改名', code == 0 and load(root).objects[d]['body'] == 'design/总览.md', j)

    print('\n[5] git 里用 git mv')
    git = shutil.which('git')
    if git:
        g = os.path.join(T, 'g')
        init_space(g)
        e = mk(g, 'unit', '在 git 里')
        write(g, load(g).objects[e]['body'], '正文\n')
        subprocess.run([git, '-C', g, 'init', '-q'], check=True)
        subprocess.run([git, '-C', g, 'add', '-A'], check=True)
        subprocess.run([git, '-C', g, '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'init'], check=True)
        code, j = cli_json('set', '--space', g, e, 'title=改过的标题')
        st = subprocess.run([git, '-C', g, '-c', 'core.quotepath=false', 'status', '--porcelain'], capture_output=True, text=True).stdout
        expect('被跟踪的正文用 git mv：暂存区里是重命名', f'R  design/{e}-在-git-里.md -> design/{e}-改过的标题.md' in st, st)
    else:
        expect('本机没有 git，跳过（视为通过）', True)

print('\n[6] doc-pack：素材包落在空间外，含全部 ID、单元顺序与指纹')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    sp = init_space(root)
    u1 = mk(root, 'unit', '第二个写')
    u2 = mk(root, 'unit', '第一个写')
    u3 = mk(root, 'unit', '子单元', f'parent={u1}')
    fa = mk(root, 'fact', '一条事实')
    write(root, load(root).objects[u1]['body'], f'# 一\n\n〔事实〕见 [[{fa}]]\n')
    sid = load(root).space_obj['id']
    code, j = cli_json('set', '--space', root, sid, f'unit_order=["{u2}"]')
    code, j = cli_json('doc-pack', '--space', root, os.path.join(root, 'pack'))
    expect('素材包放进空间：PACK_IN_SPACE，退出码 1', code == 1 and 'PACK_IN_SPACE' in codes(j, 'errors'), j)
    out = os.path.join(T, 'pack')
    code, j = cli_json('doc-pack', '--space', root, out)
    expect('导出成功：退出码 0', code == 0, j)
    m = json.loads(read(os.path.join(out, 'manifest.json')))
    ids = {r['id'] for r in m['required_ids']}
    expect('应出现的 ID 含全部对象与空间本身', ids == set(load(root).objects), (ids, set(load(root).objects)))
    expect('单元顺序：unit_order 在前，其余按上下级', [u['id'] for u in m['units']] == [u2, u1, u3], m['units'])
    expect('目标文件是空间根 <空间标题>.html', m['doc_file'] == os.path.join(root, '测试空间.html'), m['doc_file'])
    expect('指纹形如 dd1-<16 位>，meta 行原样给出', m['fingerprint'].startswith('dd1-') and len(m['fingerprint']) == 20
           and m['meta'] == f'<meta name="dd-data-fingerprint" content="{m["fingerprint"]}">')
    expect('units/ 按序号命名并带正文；没写正文的标出', os.path.isfile(os.path.join(out, 'units', f'02-{u1}-第二个写.md'))
           and f'[[{fa}]]' in read(os.path.join(out, 'units', f'02-{u1}-第二个写.md'))
           and '（正文还没写）' in read(os.path.join(out, 'units', f'01-{u2}-第一个写.md')))
    expect('export/ 子目录有对象与视图，README 有写作须知', os.path.isfile(os.path.join(out, 'export', 'objects', 'fact.md'))
           and os.path.isfile(os.path.join(out, 'export', 'views', 'units.md'))
           and '名称(ID)' in read(os.path.join(out, 'README.md')))
    code, j = cli_json('doc-pack', '--space', root, out)
    expect('目标非空：PACK_NOT_EMPTY', code == 1 and 'PACK_NOT_EMPTY' in codes(j, 'errors'), j)
    code, j = cli_json('doc-pack', '--space', root)
    tmp_out = j['result']['out']
    expect('不给目录：建临时目录', code == 0 and os.path.isfile(os.path.join(tmp_out, 'manifest.json')), j)
    shutil.rmtree(tmp_out, ignore_errors=True)

    print('\n[7] doc-check 与 DOC_STALE')
    code, j = cli_json('check', '--space', root)
    expect('人读文档不存在：check 不报 DOC_STALE', 'DOC_STALE' not in codes(j), j['warnings'])
    doc = m['doc_file']
    sp = load(root)
    vis = ''.join(f'<p>{o.get("title")}({oid})</p>' for oid, o in sp.objects.items() if oid != fa)
    write(root, '测试空间.html', '<!DOCTYPE html><html><head><title>t</title></head><body>'
          f'<details><summary>细节</summary>{vis}</details>'
          f'<script type="application/json">{{"x": "{fa}"}}</script><div data-id="{fa}"></div>'
          f'<p>{fa}X 与 X{fa} 不算</p></body></html>')
    code, j = cli_json('doc-check', '--space', root)
    r = j['result']
    expect('script 与属性里的、粘连的 ID 不算出现：缺 1 个；details 里的算出现',
           code == 1 and [x['id'] for x in r['missing']] == [fa] and r['present'] == len(sp.objects) - 1, r)
    expect('缺指纹：DOC_FINGERPRINT_MISSING', 'DOC_FINGERPRINT_MISSING' in codes(j, 'errors'), j['errors'])
    code, j = cli_json('check', '--space', root)
    expect('人读文档存在但缺指纹：check 报 DOC_STALE，只是警告，退出码 0', 'DOC_STALE' in codes(j) and code == 0, j)
    code, j = cli_json('doc-check', '--space', root, '--stamp')
    expect('--stamp 缺 --pack：用法错误，退出码 2', code == 2 and codes(j, 'errors') == ['USAGE'], j)
    code, j = cli_json('doc-check', '--space', root, '--stamp', '--pack', out)
    expect('还缺 ID 时不盖章', code == 1 and 'DOC_MISSING_ID' in codes(j, 'errors')
           and 'dd-data-fingerprint' not in read(doc), j)
    html = read(doc).replace('不算</p>', f'不算</p><p>一条事实({fa})</p>')
    with open(doc, 'w', encoding='utf-8') as f:
        f.write(html)
    code, j = cli_json('doc-check', '--space', root, '--stamp', '--pack', out)
    expect('0 缺失、素材包指纹一致：盖章成功，指纹写进 <head>', code == 0 and j['result']['stamped']
           and f'<meta name="dd-data-fingerprint" content="{m["fingerprint"]}">' in read(doc), j)
    code, j = cli_json('doc-check', '--space', root)
    expect('盖章后 doc-check：退出码 0，指纹一致', code == 0 and j['result']['fingerprint']['status'] == '一致', j)
    code, j = cli_json('check', '--space', root)
    expect('盖章后 check 不报 DOC_STALE', 'DOC_STALE' not in codes(j), j['warnings'])
    code, j = cli_json('doc-check', '--space', root, '--stamp', '--pack', out)
    expect('再盖一次：只留一条指纹 meta', code == 0 and read(doc).count('dd-data-fingerprint') == 1)
    with open(os.path.join(root, load(root).objects[u1]['body']), 'a', encoding='utf-8') as f:
        f.write('\n补一句。\n')
    code, j = cli_json('check', '--space', root)
    expect('改了单元正文：check 报 DOC_STALE', 'DOC_STALE' in codes(j), j['warnings'])
    code, j = cli_json('doc-check', '--space', root)
    expect('doc-check 报 DOC_FINGERPRINT_MISMATCH，退出码 1', code == 1 and 'DOC_FINGERPRINT_MISMATCH' in codes(j, 'errors'), j)
    code, j = cli_json('doc-check', '--space', root, '--stamp', '--pack', out)
    expect('素材包导出后数据变了：DOC_DATA_CHANGED，不盖章', code == 1 and 'DOC_DATA_CHANGED' in codes(j, 'errors'), j)
    fp1 = humandoc.fingerprint(load(root))
    mk(root, 'term', '新术语', 'ours=x')
    expect('新增对象也改变指纹', humandoc.fingerprint(load(root)) != fp1)
    code, j = cli_json('doc-check', '--space', root, os.path.join(T, 'nope.html'))
    expect('文件不存在：DOC_NOT_FOUND', code == 1 and 'DOC_NOT_FOUND' in codes(j, 'errors'), j)

print('\n[9] link_roots：登记的空间外目录自动一并改写，别的设计空间跳过，冻结目录照旧')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'docs', 'sp')
    init_space(root)
    sid = load(root).space_obj['id']
    a = mk(root, 'unit', '甲')
    write(root, load(root).objects[a]['body'], '# 甲\n')
    old = os.path.basename(load(root).objects[a]['body'])
    docs = os.path.join(T, 'docs')
    write(docs, '索引.md', f'[甲](sp/design/{old})\n')
    other = os.path.join(docs, 'other')
    init_space(other)
    write(other, 'design/引用.md', f'[甲](../../sp/design/{old})\n')
    write(root, 'records/20261201-记录.md', f'[甲](../design/{old})\n')
    code, j = cli_json('set', '--space', root, sid, 'link_roots=["/abs/docs"]')
    expect('link_roots 写绝对路径：FIELD_TYPE 拒绝', code == 1 and 'FIELD_TYPE' in codes(j, 'errors'), j)
    code, j = cli_json('set', '--space', root, sid, 'link_roots=["../nope"]')
    expect('link_roots 指向不存在的目录：写得进去（不挡写命令）', code == 0, j)
    code, j = cli_json('check', '--space', root)
    expect('check 报 LINK_ROOT_MISSING，只是警告，退出码 0', code == 0 and 'LINK_ROOT_MISSING' in codes(j), j)
    code, j = cli_json('set', '--space', root, sid, 'link_roots=[".."]')
    code, j = cli_json('check', '--space', root)
    expect('目录存在：check 不报 LINK_ROOT_MISSING', 'LINK_ROOT_MISSING' not in codes(j), j['warnings'])
    before = snapshot_tree(docs)
    code, j = cli_json('set', '--space', root, a, 'title=甲乙')
    new = os.path.basename(load(root).objects[a]['body'])
    expect('set 改标题不带 --also：link_roots 里的 md 自动改写', code == 0 and f'[甲](sp/design/{new})' in read(os.path.join(docs, '索引.md')), j)
    expect('link_roots 包住本空间：records/ 仍按冻结处理不改', f'(../design/{old})' in read(os.path.join(root, 'records', '20261201-记录.md')))
    expect('link_roots 里的别的设计空间整个跳过：其中的链接不改',
           f'(../../sp/design/{old})' in read(os.path.join(other, 'design', '引用.md')))
    code, j = cli_json('set', '--space', root, a, 'title=甲乙丙', '--also', other)
    expect('--also 直接给别的设计空间：跳过并列进 BODY_RENAMED', code == 0 and '另一个设计空间' in json.dumps(j, ensure_ascii=False)
           and f'(../../sp/design/{old})' in read(os.path.join(other, 'design', '引用.md')), j)
    code, j = cli_json('rename-bodies', '--space', root, '--dry-run')
    expect('rename-bodies 回执带 link_roots 与 roots_skipped 字段',
           'link_roots' in j['result'] and any(os.path.realpath(x['dir']) == os.path.realpath(other) for x in j['result']['roots_skipped']), j)

print('\n[10] doc-check 正文覆盖：附录区（data-dd-appendix）、导航里的不算正文')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    u1 = mk(root, 'unit', '单元一')
    fa = mk(root, 'fact', '被正文引用的事实')
    tm = mk(root, 'term', '只进附录的术语', 'ours=x')
    write(root, load(root).objects[u1]['body'], f'# 一\n\n〔事实〕见 [[{fa}]]\n')
    sp = load(root)
    own = humandoc.ownership(sp)
    expect('归属：单元自己、空间文首、一跳引用进正文、其余可进附录',
           own[u1]['where'] == 'unit' and own[sp.space_obj['id']]['where'] == 'space'
           and own[fa] == {'units': [u1], 'where': 'body'} and own[tm]['where'] == 'appendix', own)
    out = os.path.join(T, 'pack')
    cli_json('doc-pack', '--space', root, out)
    sp_vis = f'<h1>测试空间({sp.space_obj["id"]})</h1><p>单元一({u1})</p>'

    def page(main, appendix):
        return ('<!DOCTYPE html><html><head><title>t</title></head><body><nav><a>导航 ' + fa + '</a></nav><main>'
                f'<section data-nav="主线"><h2>主线</h2>{main}</section>'
                f'<section data-nav="附录" data-dd-appendix=""><h2>附录</h2><p>{appendix}</p><p>附录内没闭合的 <b>粗体</p></section>'
                '<section><p>附录之后的正文</p></section></main><footer>页脚</footer></body></html>')
    write(root, '测试空间.html', page(sp_vis + '<details><summary>细节</summary>术语在可展开区</details>',
                                     f'事实({fa}) 术语({tm})'))
    code, j = cli_json('doc-check', '--space', root)
    b = j['result']['body']
    expect('事实只在附录与导航：DOC_BODY_MISSING_ID，全文不缺', code == 1 and 'DOC_BODY_MISSING_ID' in codes(j, 'errors')
           and 'DOC_MISSING_ID' not in codes(j, 'errors') and [m['id'] for m in b['missing']] == [fa]
           and b['missing'][0]['units'] == [u1], j)
    expect('正文覆盖计数：空间与单元在正文，事实与术语不在 → 2/4；附录标记 1 处',
           b['coverage'] == 2 and b['total'] == 4 and b['required'] == 3 and b['present'] == 2 and b['appendix_marks'] == 1, b)
    code, out_text = cli('doc-check', '--space', root)
    expect('文本回执有「正文覆盖 2/4」与正文缺的所属单元', '正文覆盖 2/4' in out_text and f'正文缺 {fa}' in out_text
           and f'← {u1}' in out_text, out_text)
    code, j = cli_json('doc-check', '--space', root, '--stamp', '--pack', out)
    expect('正文缺 ID 时不盖章', code == 1 and 'DOC_BODY_MISSING_ID' in codes(j, 'errors')
           and 'dd-data-fingerprint' not in read(os.path.join(root, '测试空间.html')), j)
    write(root, '测试空间.html', page(sp_vis + f'<details><summary>细节</summary>依据 事实({fa})</details>', f'术语({tm})'))
    code, j = cli_json('doc-check', '--space', root, '--stamp', '--pack', out)
    expect('事实写进正文的可展开区：正文 0 缺失，术语只在附录也算通过，盖章成功', code == 0 and j['result']['stamped']
           and j['result']['body']['missing'] == [], j)
    write(root, '测试空间.html', '<html><head></head><body>' + sp_vis + f'<p>{fa} {tm}</p></body></html>')
    code, j = cli_json('doc-check', '--space', root)
    expect('没有附录标记：整篇算正文', j['result']['body']['coverage'] == 4 and j['result']['body']['appendix_marks'] == 0, j)

print('\n[11] doc-pack：图与源稿、链接改写、objects.json、ownership.tsv、review-source.md、可读的字段')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'docs', 'sp')
    init_space(root)
    u1 = mk(root, 'unit', '单元一')
    u2 = mk(root, 'unit', '单元二')
    mm = mk(root, 'mismatch', '一处错位', 'parties={"产品": "要 A", "平台": "只给 B"}')
    b2 = os.path.basename(load(root).objects[u2]['body'])
    write(root, 'figures/图1.png', 'png')
    write(root, 'figures/图1.json', '{}')
    write(root, 'figures/图2.png', 'png')
    write(root, 'records/附件.html', '<p>x</p>')
    write(os.path.join(T, 'docs'), '登记表.md', '# 表\n')
    write(root, load(root).objects[u1]['body'],
          f'# 一\n\n![图 1](../figures/图1.png)\n\n见 [单元二]({b2}#二)、[登记表](../../登记表.md#nb-1)、'
          f'[附件](../records/附件.html)、[总览](../views/units.md)、[外链](https://x.y/z)\n\n`[代码](../../登记表.md)` 不改\n')
    write(root, load(root).objects[u2]['body'], f'# 二\n\n[[{mm}]] 有 3 方\n')
    out = os.path.join(T, 'pack')
    code, j = cli_json('doc-pack', '--space', root, out)
    r = j['result']
    expect('导出成功：图片连同同名源稿进 figures/，不相干的图不带', code == 0 and r['figures'] == ['figures/图1.json', 'figures/图1.png']
           and os.path.isfile(os.path.join(out, 'figures', '图1.json')) and not os.path.exists(os.path.join(out, 'figures', '图2.png')), r)
    pf = {u['id']: u['pack_file'] for u in json.loads(read(os.path.join(out, 'manifest.json')))['units']}
    t1 = read(os.path.join(out, *pf[u1].split('/')))
    expect('units/ 里的图片链接指向包内 figures/', '![图 1](../figures/图1.png)' in t1, t1)
    expect('指向别的单元的链接改指包内 units/ 文件，锚点保留', f'[单元二]({os.path.basename(pf[u2])}#二)' in t1, t1)
    expect('指向 views/ 的改指包内 export/views/', '[总览](../export/views/units.md)' in t1, t1)
    expect('空间外文档、未收的文件改写成说明文字，外链与代码里的不动',
           '登记表〔空间外：../登记表.md#nb-1〕' in t1 and '附件〔空间内未收：records/附件.html〕' in t1
           and '[外链](https://x.y/z)' in t1 and '`[代码](../../登记表.md)`' in t1, t1)
    from dd import docpack  # noqa: E402
    expect('包内全部 md 的相对链接都解析到包内文件', docpack.unresolved_links(out) == [], docpack.unresolved_links(out)[:5])
    objs = json.loads(read(os.path.join(out, 'objects.json')))
    expect('objects.json 是全部对象的原样 JSON', {o['id']: o for o in objs} == load(root).objects)
    own = read(os.path.join(out, 'ownership.tsv')).splitlines()
    row = {x.split('\t')[0]: x.split('\t') for x in own[1:]}
    expect('ownership.tsv：错位归单元二，单元归自己，空间归文首',
           own[0] == 'ID\t类型\t标题\t归属\t归属名称\t另见单元' and row[mm][3] == u2 and row[mm][4] == '单元二'
           and row[u1][3] == u1 and row[load(root).space_obj['id']][3] == '文首', own)
    rs = read(os.path.join(out, 'review-source.md'))
    expect('review-source.md 开头写明用途=导读、读完=了解，链接只留文字', rs.startswith(docpack.REVIEW_NOTE)
           and '用途=导读，读完=了解' in rs and '](' not in rs, rs[:300])
    mmd = read(os.path.join(out, 'export', 'objects', 'mismatch.md'))
    expect('素材包里错位的对象字段写成可读文字，不是反引号 JSON', '产品：要 A；平台：只给 B' in mmd and '`{' not in mmd, mmd)
    exp = os.path.join(T, 'exp')
    cli_json('export', '--space', root, exp)
    expect('dd export 的写法不变（仍是 JSON 原文）', '`{"产品": "要 A", "平台": "只给 B"}`' in read(os.path.join(exp, 'objects', 'mismatch.md')))
    rd = read(os.path.join(out, 'README.md'))
    expect('README 目录按实际导出生成：列出 figures/、objects.json、ownership.tsv、review-source.md',
           all(x in rd for x in ('`figures/`', '`objects.json`', '`ownership.tsv`', '`review-source.md`')), rd)
    with tempfile.TemporaryDirectory() as T2:
        r0 = os.path.join(T2, 'sp')
        init_space(r0)
        mk(r0, 'unit', '无图')
        o2 = os.path.join(T2, 'p')
        cli_json('doc-pack', '--space', r0, o2)
        expect('正文没引用图：README 不写 figures/', '`figures/`' not in read(os.path.join(o2, 'README.md'))
               and not os.path.exists(os.path.join(o2, 'figures')))


print('\n[8] 读本命令已删除')
code, out = cli('reader', '--help')
expect('dd reader 不再是命令：退出码 2', code == 2, out)

finish()
