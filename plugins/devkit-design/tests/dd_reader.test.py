#!/usr/bin/env python3
"""dd.py 读本回归（02 §19）：首两行、无裸 [[ID]]、被引对象有锚点、页内链接可解析、id 唯一、图片内嵌、
缺图占位与警告、render 与写命令后随数据更新、确定性、unit_order 排序与校验、--out 落点、md→HTML 基本块。

全部在 tempfile 临时空间里现造现删。跑法：python3 tests/dd_reader.test.py（Windows 换成 python 或 py -3）
"""
import base64
import collections
import os
import re
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import NOW, cli, cli_json, expect, finish, init_space, load, ops, refused, write  # noqa: E402
from dd import mdhtml, reader  # noqa: E402

NOTICE = '<!-- 本文件由脚本生成，勿手改；改数据后重新生成 -->'
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
BARE = re.compile(r'\[\[[A-Z]{2}-[0-9A-Z]{4}\]\]')


def mk(root, type_, *pairs, status=None, title=None, now=NOW):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), now=now)['id']


def html(root):
    with open(os.path.join(root, 'views', 'reader.html'), encoding='utf-8') as f:
        return f.read()


def visible(page):
    """去掉 style、script、pre、code 之后的文本：裸 [[ID]] 只在这里查（代码里的示例照原样）。"""
    t = re.sub(r'<(style|script)[^>]*>.*?</\1>', '', page, flags=re.S)
    return re.sub(r'<(pre|code)[^>]*>.*?</\1>', '', t, flags=re.S)


def anchors(page):
    return collections.Counter(re.findall(r'\sid="([^"]+)"', page))


def populate(root):
    fa = mk(root, 'fact', 'maturity=已实现', title='上游事实')
    iss = mk(root, 'issue', title='一条很长很长很长很长很长很长的事项标题用来测截断')
    dc = mk(root, 'decision', status='已定', title='拍板：先单条')
    a = mk(root, 'unit', title='甲单元')
    b = mk(root, 'unit', title='乙单元', now='2026-12-13T10:05:00+08:00')  # 兄弟按 created 排，免得随 ID 抖动
    c = mk(root, 'unit', f'parent={a}', title='甲的子单元', now='2026-12-13T10:10:00+08:00')
    rec = mk(root, 'record', 'kind=调研', title='调研记录')
    rec_body = load(root).objects[rec]['body']
    write(root, 'design/figures/ok.png', '')
    with open(os.path.join(root, 'design', 'figures', 'ok.png'), 'wb') as f:
        f.write(PNG)
    write(root, f'design/{a}.md', f'# 甲单元\n\n## 背景\n\n依据 [[{fa}]]，拍板见 [[{dc}]]，事项 [[{iss}]]。〔事实〕说明。\n\n'
          f'| 列一 | 列二 |\n|:--|--:|\n| a \\| b | [[{fa}]] |\n\n'
          f'```text\n示例 [[{dc}]] 留在代码里\n```\n\n'
          f'行内代码 `[[XX-ZZZZ]]` 也不改。见 [背景](#背景)、[乙]({b}.md)、[记录](../{rec_body})、'
          f'[外链](https://example.com)、[本地](../notes/x.md)。\n\n'
          f'![好图](figures/ok.png)\n\n![缺图](figures/none.png)\n\n![远程](https://example.com/a.png)\n\n'
          f'不存在的 [[FA-ZZZZ]] 显示为文字。\n\n- 一\n  - 一点一\n- 二\n')
    write(root, f'design/{b}.md', f'正文提到 [[{a}]]。\n')
    write(root, f'design/{c}.md', '子单元正文\n')
    return {'fa': fa, 'dc': dc, 'a': a, 'b': b, 'c': c, 'rec': rec, 'iss': iss}


print('\n[1] 写命令后不生成读本，render 后生成；首两行；结构自洽')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    ids = populate(root)
    expect('写命令后的自动渲染不生成读本', not os.path.exists(os.path.join(root, 'views', 'reader.html'))
           and os.path.isfile(os.path.join(root, 'views', 'units.md')))
    code, j = cli_json('check', '--space', root)
    expect('读本不存在时 check 不报 READER_STALE', not any(w['code'] == 'READER_STALE' for w in j['warnings']), j)
    cli('render', '--space', root)
    page = html(root)
    lines = page.split('\n')
    expect('render 后生成 views/reader.html', bool(page))
    expect('首行 <!DOCTYPE html>、第 2 行逐字为生成提示', lines[0] == '<!DOCTYPE html>' and lines[1] == NOTICE, lines[:2])
    expect('正文（去掉代码后）没有裸 [[ID]]', not BARE.search(visible(page)), BARE.findall(visible(page)))
    expect('代码块与行内代码里的 [[ID]] 原样保留', f'[[{ids["dc"]}]]' in page and '[[XX-ZZZZ]]' in page)
    got = anchors(page)
    expect('元素 id 无重复', all(v == 1 for v in got.values()), [k for k, v in got.items() if v > 1])
    hrefs = set(re.findall(r'href="#([^"]*)"', page))
    expect('每个页内链接都能解析到元素 id', all(h in got for h in hrefs), [h for h in hrefs if h not in got])
    expect('每个被正文引用的对象都有锚点', all(x in got for x in (ids['fa'], ids['dc'], ids['a'])),
           [x for x in (ids['fa'], ids['dc'], ids['a']) if x not in got])
    expect('引用改写成对象标题，悬停显示类型 · ID', f'href="#{ids["dc"]}" title="拍板 · {ids["dc"]} · 已定' in page
           and '拍板：先单条</a>' in page, re.findall(rf'<a class="ref" href="#{ids["dc"]}"[^>]*>', page)[:2])
    expect('长标题截到 20 字符加省略号', '一条很长很长很长很长很长很长的事项标题用…' in page)
    expect('不存在的 ID 显示为灰字「不存在」', 'FA-ZZZZ（不存在）' in page)
    expect('〔事实〕转成标记', 'class="mark m-事实"' in page)
    expect('表格包进可横向滚动的容器，\\| 还原成竖线', '<div class="table-wrap"><table>' in page and 'a | b' in page)
    expect('窄屏 CSS：表格与代码块横向滚动', '.table-wrap{' in page and 'overflow-x:auto' in page)
    expect('本单元标题锚点 #背景 转成页内链接', f'href="#{ids["a"]}-h' in page)
    expect('链到别的单元正文改成页内节', f'<a class="ref" href="#{ids["b"]}"' in page)
    expect('链到记录正文改成附录条目且条目存在', f'href="#{ids["rec"]}"' in page and ids['rec'] in got)
    expect('外链保留并新窗口打开', 'href="https://example.com" target="_blank"' in page)
    expect('空间里的其他本地路径降为文字并在悬停给路径', '本地文件，读本里打不开：../notes/x.md' in page)
    expect('本地图片以 base64 内嵌', 'src="data:image/png;base64,' in page)
    expect('没有指向文件的 <img>', not re.search(r'<img[^>]+src="(?!data:)', page))
    expect('缺图与远程图显示占位块', page.count('class="missing-img"') == 2, page.count('class="missing-img"'))
    expect('嵌套列表转成嵌套 <ul>', re.search(r'<li>一\s*<ul>\s*<li>一点一</li>', page) is not None)
    expect('与单元同名的首个 h1 不重复出现', page.count('>甲单元</h') == 1, page.count('>甲单元</h'))
    expect('封面写「数据截至」不写生成时刻', '数据截至' in page and '生成于' not in page)
    expect('缺省排序：parent 树深度优先（甲、甲的子单元、乙）',
           page.index(f'id="{ids["a"]}"') < page.index(f'id="{ids["c"]}"') < page.index(f'id="{ids["b"]}"'))

    print('\n[2] render / reader 命令：回执、缺图警告、确定性')
    code, j = cli_json('render', '--space', root)
    r = j['result']['reader']
    expect('render 回执带 reader 字段', code == 0 and r['file'] == 'views/reader.html' and r['units'] == 3, r)
    expect('数字口径：正文引用 4、内嵌图片 1、缺图 2',
           r['cited'] == 4 and r['images'] == 1 and len(r['missing_images']) == 2, r)
    expect('内容不变不重写', r['written'] is False, r)
    miss = [w for w in j['warnings'] if w['code'] == 'READER_IMAGE_MISSING']
    expect('缺图给 READER_IMAGE_MISSING 警告两条，指明路径', len(miss) == 2 and
           any('figures/none.png' in w['message'] for w in miss), j['warnings'])
    code, out = cli('render', '--space', root)
    expect('文本回执有读本一行', '读本：views/reader.html（未变；' in out and '缺图 2 处' in out, out)
    p1 = page
    code, j = cli_json('reader', '--space', root)
    expect('reader 命令：同样数据字节相同、未重写', code == 0 and j['result']['written'] is False and html(root) == p1, j)
    os.remove(os.path.join(root, 'views', 'reader.html'))
    cli('reader', '--space', root)
    expect('删掉重建后字节仍相同', html(root) == p1)

    print('\n[3] 落后检查 READER_STALE：写命令不碰读本，check 报落后，render 后消失')
    code, j = cli_json('check', '--space', root)
    expect('读本与数据一致时 check 不报 READER_STALE', 
           not any(w['code'] == 'READER_STALE' for w in j['warnings']), j['warnings'])
    before = html(root)
    ops.set_fields(load(root), ids['dc'], ['title=拍板：改成批量'], now='2026-12-14T09:00:00+08:00')
    expect('写命令后读本一个字节都没变', html(root) == before)
    code, j = cli_json('check', '--space', root)
    stale = [w for w in j['warnings'] if w['code'] == 'READER_STALE']
    expect('改数据后 check 报 READER_STALE，指向 views/reader.html，是警告不是错误',
           not any(x['code'] == 'READER_STALE' for x in j['errors']) and len(stale) == 1 and stale[0]['where'] == 'views/reader.html', j)
    cli('render', '--space', root)
    page = html(root)
    expect('render 后读本里的引用标签同步', '拍板：改成批量</a>' in page and '拍板：先单条' not in page)
    expect('「数据截至」跟着最新 updated 前移', '2026-12-14T09:00:00+08:00' in page)
    code, j = cli_json('check', '--space', root)
    expect('render 后 check 不再报 READER_STALE', not any(w['code'] == 'READER_STALE' for w in j['warnings']), j)
    write(root, f'design/{ids["b"]}.md', '乙的新正文\n')
    code, j = cli_json('check', '--space', root)
    expect('只改正文也报 READER_STALE', any(w['code'] == 'READER_STALE' for w in j['warnings']), j['warnings'])
    code, j = cli_json('render', '--space', root)
    expect('改正文后 render 重写读本', j['result']['reader']['written'] is True and '乙的新正文' in html(root), j['result'])

    print('\n[4] unit_order：指定顺序、校验')
    ops.set_fields(load(root), load(root).space_obj['id'], [f'unit_order={ids["b"]},{ids["c"]}'], now=NOW)
    cli('reader', '--space', root)
    page = html(root)
    expect('unit_order 列的在前，其余按缺省规则接在后面',
           page.index(f'id="{ids["b"]}"') < page.index(f'id="{ids["c"]}"') < page.index(f'id="{ids["a"]}"'))
    expect('全景里写明排序依据', '前 2 个按空间字段 unit_order 的顺序' in page)
    spid = load(root).space_obj['id']
    expect('unit_order 指向不存在的对象被拒 REF_BROKEN',
           'REF_BROKEN' in (refused(ops.set_fields, load(root), spid, ['unit_order=UN-ZZZZ'], now=NOW) or []))
    expect('unit_order 指向非单元被拒 REF_TYPE',
           'REF_TYPE' in (refused(ops.set_fields, load(root), spid, [f'unit_order={ids["fa"]}'], now=NOW) or []))
    expect('unit_order 重复被拒 FIELD_TYPE', 'FIELD_TYPE' in (refused(
        ops.set_fields, load(root), spid, [f'unit_order={ids["a"]},{ids["a"]}'], now=NOW) or []))

    print('\n[5] --out：空间外可写，空间里只准 views/reader.html')
    out_file = os.path.join(T, 'out', '读本.html')
    code, j = cli_json('reader', '--space', root, '--out', out_file)
    expect('--out 写到空间外', code == 0 and os.path.isfile(out_file), j)
    code, j = cli_json('reader', '--space', root, '--out', os.path.join(root, 'design', 'x.html'))
    expect('--out 指向空间里其他位置被拒 READER_OUT_IN_SPACE', code != 0 and
           any(p['code'] == 'READER_OUT_IN_SPACE' for p in j['errors']), j)
    expect('被拒时没写文件', not os.path.exists(os.path.join(root, 'design', 'x.html')))

    print('\n[6] 写命令后的自动渲染不碰读本、不报读本警告')
    before = html(root)
    code, j = cli_json('new', 'term', '--title', '另一个术语', '--owner', '张强', '--space', root)
    expect('自动渲染不报 READER_IMAGE_MISSING', code == 0 and
           not any(w['code'].startswith('READER_') for w in j['warnings']), j['warnings'])
    expect('自动渲染后读本字节不变', html(root) == before)

print('\n[7] 空空间也能生成；作废单元不进正文')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    code, j = cli_json('reader', '--space', root)
    expect('空空间生成读本，单元 0 个', code == 0 and j['result']['units'] == 0, j)
    u = mk(root, 'unit', title='将作废的单元')
    write(root, f'design/{u}.md', '正文\n')
    ops.move(load(root), u, '作废', note='测试', now='2026-12-14T09:00:00+08:00')
    seq, _ = reader.unit_sequence(load(root))
    expect('作废单元不进正文顺序', u not in [x['id'] for x in seq])

print('\n[7b] 多行字段按块转：列表成列表，标题降到 h5 以下且不带 id')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    u = mk(root, 'unit', title='单元')
    d = mk(root, 'decision', status='已定', title='多行拍板')
    write(root, f'design/{u}.md', f'见 [[{d}]]\n')
    ops.set_fields(load(root), d, ['content=# 小标题\n\n- 第一条\n- 第二条'], now=NOW)
    cli('reader', '--space', root)
    page = html(root)
    entry = page[page.index(f'id="{d}"'):]
    entry = entry[:entry.index('</section>')]
    expect('多行字段里的列表转成 <ul>', '<ul><li>第一条</li><li>第二条</li></ul>' in entry.replace('\n', ''), entry)
    expect('字段里的标题降为 h5、不带 id', '<h5>小标题</h5>' in entry and '<h1' not in entry, entry)

print('\n[9] 依据角标与拍板去重')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    fa = mk(root, 'fact', 'maturity=已实现', title='事实甲')
    asn = mk(root, 'assumption', 'blocking=false', title='假设乙')
    dq = mk(root, 'decision', status='已定', title='Q145 AOM 活动统一走插件')
    iq = mk(root, 'issue', title='Q143 某事项')
    rq = mk(root, 'request', title='EX-010 向平台要接口')
    mm = mk(root, 'mismatch', title='Q150 某错位')
    tm = mk(root, 'term', 'ours=单元', 'product=模块', title='Q151 某术语')
    u1 = mk(root, 'unit', title='一')
    u2 = mk(root, 'unit', title='二', now='2026-12-13T10:05:00+08:00')
    write(root, f'design/{u1}.md',
          f'甲 [[{fa}]] 乙 [[{asn}]] 再 [[{fa}]]。\n\n'
          f'紧跟 [Q145](../records/x.md#q145)[[{dq}]]，隔空格 [Q145](x.md) [[{dq}]]。\n\n'
          f'隔字 [Q145](x.md) 见 [[{dq}]]；编号不符 [Q14](x.md)[[{dq}]]；没有编号 [这里](x.md)[[{dq}]]。\n\n'
          f'跨行 [Q145](x.md)\n[[{dq}]]。事项 [Q143](x.md)[[{iq}]]。诉求 [EX-010](x.md) [[{rq}]]。\n\n'
          f'错位 [Q150](x.md)[[{mm}]]，术语 [Q151](x.md)[[{tm}]]。\n')
    write(root, f'design/{u2}.md', f'另一单元 [[{asn}]] 与 [[{fa}]]。\n')
    code, j = cli_json('render', '--space', root)
    r = j['result']['reader']
    page = html(root)
    body1 = page[page.index(f'id="{u1}"'):page.index(f'id="{u2}"')]
    body2 = page[page.index(f'id="{u2}"'):page.index('id="appendix-decisions"') if 'id="appendix-decisions"' in page else None]
    expect('事实、假设显示成角标，不内联标题', '>事实甲</a>' not in body1 and '>假设乙</a>' not in body1, body1)
    expect('同一单元按出现顺序编号：事实 1、假设 2', f'href="#{fa}"' in body1 and
           body1.index('事实<span class="cn">1</span>') < body1.index('假设<span class="cn">2</span>'), body1)
    expect('同一对象重复出现复用编号（事实¹ 两次）', body1.count('事实<span class="cn">1</span>') == 2, body1)
    expect('角标悬停显示类型 · ID（· 状态）与完整标题', f'<sup class="cite"><a href="#{fa}" title="上游事实 · {fa}\n事实甲"'
           in body1 and f'title="关键假设 · {asn} · 未验证\n假设乙"' in body1, body1)
    expect('链接后紧跟（含隔空格）且编号对得上的拍板显示成角标「拍板³」，两处同号',
           body1.count('拍板<span class="cn">3</span>') == 2, body1)
    expect('隔字、编号不符（Q14 对 Q145）、链接无编号、跨行的拍板照旧内联标题',
           body1.count('Q145 AOM 活动统一走插件</a>') == 4, body1.count('Q145 AOM 活动统一走插件</a>'))
    expect('事项紧跟编号对得上的链接时显示成角标「事项⁴」，不内联标题', 'Q143 某事项</a>' not in body1 and
           f'<sup class="cite"><a href="#{iq}"' in body1 and '事项<span class="cn">4</span>' in body1, body1)
    expect('对外诉求（隔空格、带连字符编号 EX-010）显示成角标「诉求⁵」', 'EX-010 向平台要接口</a>' not in body1 and
           '诉求<span class="cn">5</span>' in body1, body1)
    expect('错位、术语编号对得上也照旧内联标题', 'Q150 某错位</a>' in body1 and 'Q151 某术语</a>' in body1
           and f'<sup class="cite"><a href="#{mm}"' not in body1 and f'<sup class="cite"><a href="#{tm}"' not in body1, body1)
    expect('另一单元编号从 1 重新起：假设 1、事实 2', body2.index('假设<span class="cn">1</span>') <
           body2.index('事实<span class="cn">2</span>'), body2)
    expect('回执计数：角标 9 处（一单元 7、二单元 2），同编号去重 4 处：拍板 2、事项 1、诉求 1', r['cites'] == 9 and
           r['dedup'] == 4 and r['dedup_by'] == {'decision': 2, 'issue': 1, 'request': 1}, r)
    code, out = cli('reader', '--space', root)
    expect('文本回执按类型列去重数', '同编号去重 4 处：拍板 2、事项 1、诉求 1' in out, out)
    expect('角标指向的对象都有附录条目', all(f'id="{x}"' in page for x in (fa, asn, dq)))
    expect('same_number：Q145 对 Q145 AOM 命中', reader.same_number('Q145', 'Q145 AOM'))
    expect('same_number：Q14 不命中 Q145、Q145 不命中 XQ145、无编号不命中',
           not reader.same_number('Q14', 'Q145 x') and not reader.same_number('Q145', 'XQ145')
           and not reader.same_number('见这里', 'Q145'))
    expect('same_number：带连字符的 EX-010 命中', reader.same_number('EX-010', '改 EX-010 口径'))

print('\n[8] mdhtml：不透传 HTML、引用块、有序列表起始号')
h = mdhtml.convert('<script>x</script>\n\n> 引用\n\n3. 三\n4. 四\n', mdhtml.Hooks())
expect('原始 HTML 被转义', '&lt;script&gt;' in h and '<script>' not in h, h)
expect('引用块', '<blockquote>' in h, h)
expect('有序列表保留起始号', '<ol start="3">' in h, h)

finish()
