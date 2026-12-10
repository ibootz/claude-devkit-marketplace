#!/usr/bin/env python3
"""doc_check.py 的回归用例：每条机器可查的规则各一份必须报出的样例，外加一个必须全过的一事目录。

样例在临时目录里现造现删，不落盘进插件：违规样例要是放在插件里，插件自检就过不了。
最后一组拿检查脚本查本插件自己，要求零 FAIL、零 WARN。

跑法：python3 plugins/devkit-doc-layout/tests/doc_check.test.py（Windows 换成 python 或 py -3）
"""
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPT = os.path.join(PLUGIN, 'skills', 'doc-layout', 'scripts', 'doc_check.py')

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

FAILED = []


def write(root, rel, text, mtime=None):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    mode = 'wb' if isinstance(text, bytes) else 'w'
    with open(p, mode, **({} if mode == 'wb' else {'encoding': 'utf-8'})) as f:
        f.write(text)
    if mtime is not None:
        os.utime(p, (mtime, mtime))
    return p


def run(cwd, *args):
    r = subprocess.run([sys.executable, SCRIPT] + list(args), cwd=cwd,
                       capture_output=True, text=True, encoding='utf-8')
    rows = []
    for ln in r.stdout.splitlines():
        parts = ln.split('\t')
        if len(parts) == 4:
            rows.append(tuple(parts))
    return r.returncode, rows, r.stdout + r.stderr


def has(rows, level, rule, needle='', where=''):
    return any(r[0] == level and r[1] == rule and needle in r[3] and where in r[2] for r in rows)


def expect(label, ok, out=''):
    if ok:
        print(f'  PASS  {label}')
    else:
        print(f'  FAIL  {label}\n{out}')
        FAILED.append(label)


with tempfile.TemporaryDirectory() as T:
    old = time.time() - 3600

    print('\n[1] 必须全过的一事目录（--unit --shared --require-status --avoid-words）')
    write(T, 'good/README.md', '# 示例工作\n\n目标：写清接口。结束条件：评审通过。\n\n'
          '- [01-overview.md](01-overview.md)：现行文档，概览\n'
          '- [02-design.md](02-design.md)：现行文档，设计（HTML 版同名）\n'
          '- [GLOSSARY.md](GLOSSARY.md)：词表\n- [records/](records/)：记录\n')
    write(T, 'good/01-overview.md', '# 概览\n\n状态：定稿\n\n作用范围见 [设计](02-design.md#接口)，'
          '图 ![架构](figures/a.png)，<a href="02-design.md">链接</a>。\n')
    write(T, 'good/02-design.md', '# 设计\n\n状态：草稿\n\n## 接口\n\n正文。\n', mtime=old)
    write(T, 'good/02-design.html', '<html><body><p>源文件 02-design.md，源版本 abc123</p></body></html>')
    write(T, 'good/02-design.slides.html', '<html><body><p>源文件 02-design.md，源版本 abc123</p></body></html>')
    write(T, 'good/GLOSSARY.md', '# 词表\n\n**作用范围**：\n量词与条件管到的对象集合。\n_Avoid_: 范围（单用时有歧义）\n')
    write(T, 'good/records/20261201-meeting.md', '# 会议\n')
    write(T, 'good/figures/a.png', b'\x89PNG')
    code, rows, out = run(T, 'good', '--unit', 'good', '--shared', '--require-status', '--avoid-words')
    expect('退出码 0 且没有任何发现', code == 0 and not rows, out)

    print('\n[2] R20 体量')
    write(T, 'size/fail.md', '字' * 35001)
    write(T, 'size/warn.md', '字' * 20001)
    write(T, 'size/strip.md', '字' * 15000 + '<span style="color:red">x</span>' * 1000)
    write(T, 'size/code.md', '```\n' + 'a' * 36000 + '\n```\n')
    write(T, 'size/snapshots/20261201-up.md', '字' * 40000)
    write(T, 'size/废弃/old.md', '字' * 40000)
    write(T, 'size/vis.html', '<p>' + '字' * 36000 + '</p>')
    write(T, 'size/hidden.html', '<p>可见</p><details><summary>摘要</summary>' + '字' * 40000 +
          '</details><div hidden>' + '字' * 40000 + '</div><script>' + 'x' * 40000 + '</script>')
    code, rows, out = run(T, 'size')
    expect('超 3.5 万 FAIL', has(rows, 'FAIL', 'R20', where='fail.md'), out)
    expect('超 2 万 WARN', has(rows, 'WARN', 'R20', where='warn.md'), out)
    expect('内联标签不计入', not any('strip.md' in r[2] for r in rows), out)
    expect('围栏代码照计', has(rows, 'FAIL', 'R20', where='code.md'), out)
    expect('snapshots/ 与「废弃」不量', not any('snapshots' in r[2] or '废弃' in r[2] for r in rows), out)
    expect('HTML 可见文字超线 FAIL', has(rows, 'FAIL', 'R20', where='vis.html'), out)
    expect('HTML 默认不显示的内容不计入', not any('hidden.html' in r[2] for r in rows), out)
    expect('有 FAIL 时退出码 1', code == 1, out)

    print('\n[3] R5 死链与本机绝对路径')
    write(T, 'links/exists.md', '# 在\n\n## 节\n')
    abs_link = '/' + 'Users/alice/notes.md'
    abs_text = '/' + 'home/bob/proj/x'
    write(T, 'links/a.md', '[缺](missing.md)\n[在](exists.md#节)\n`[代码](nope.md)`\n'
          '[外](https://example.com/x)\n[占位](path/to/file.md)\n'
          f'[本机]({abs_link})\n路径在 {abs_text} 下。\n占位 /{"Users"}/<you>/x 不算。\n')
    code, rows, out = run(T, 'links')
    expect('死链 FAIL', has(rows, 'FAIL', 'R5', '死链：missing.md'), out)
    expect('存在的文件带存在的锚点不报', not any('exists.md' in r[3] for r in rows), out)
    expect('行内代码与外链与占位不报', not any(x in r[3] for r in rows for x in ('nope.md', 'example.com', 'path/to')), out)
    expect('非共享：本机绝对路径链接按死链报', has(rows, 'FAIL', 'R5', '死链：' + abs_link), out)
    expect('非共享：正文绝对路径不报', not has(rows, 'FAIL', 'R5', '正文写了'), out)
    code, rows, out = run(T, 'links', '--shared')
    expect('共享：绝对路径链接 FAIL', has(rows, 'FAIL', 'R5', '本机绝对路径：' + abs_link), out)
    expect('共享：正文绝对路径 FAIL', has(rows, 'FAIL', 'R5', '正文写了本机绝对路径'), out)
    expect('共享：占位用户名不报', not any('<you>' in r[3] for r in rows), out)

    print('\n[4] R12 按节号引用与派生物')
    write(T, 'refs/a.md', '详见 05 第三节。\n另见 §3。\n## 第三节 概述\nPython 3.12 节点不算。\n`第四节` 在代码里不算。\n')
    write(T, 'refs/d.html', '<p>没写源</p>', mtime=old)
    write(T, 'refs/d.md', '# 源\n')
    code, rows, out = run(T, 'refs')
    expect('「第三节」WARN', has(rows, 'WARN', 'R12', '第三节', where='a.md:1'), out)
    expect('「§3」WARN', has(rows, 'WARN', 'R12', '§3', where='a.md:2'), out)
    expect('标题、节点、代码不报', not any(r[2].endswith(x) for r in rows for x in (':3', ':4', ':5')), out)
    expect('源比派生物新 WARN', has(rows, 'WARN', 'R12', '比派生物新', where='d.html'), out)
    expect('派生物没写源 WARN', has(rows, 'WARN', 'R12', '没写源文件名', where='d.html'), out)

    print('\n[4b] 派生物种类后缀：源本身是 HTML、一份源多份派生物')
    write(T, 'kind/README.md', '# 示例\n\n目标：x。结束条件：y。\n\n- [01-plan.html](01-plan.html)：现行文档\n')
    write(T, 'kind/01-plan.slides.html', '<p>没写源</p>', mtime=old)
    write(T, 'kind/01-plan.html', '<p>完整版</p>')
    write(T, 'kind/tool.js', 'x')
    write(T, 'kind/tool.min.js', 'x', mtime=old)
    code, rows, out = run(T, 'kind', '--unit', 'kind')
    expect('HTML 源比带种类后缀的派生物新 WARN', has(rows, 'WARN', 'R12', '01-plan.html 比派生物新', where='01-plan.slides.html'), out)
    expect('带种类后缀的派生物没写源 WARN', has(rows, 'WARN', 'R12', '没写源文件名 01-plan.html', where='01-plan.slides.html'), out)
    expect('派生物与源同编号不算重复', not has(rows, 'FAIL', 'R2', '重复'), out)
    expect('源已登记则派生物不必另登', not has(rows, 'FAIL', 'R19', where='01-plan.slides.html'), out)
    expect('非文档文件不按派生物查', not any('tool.' in r[2] for r in rows), out)

    print('\n[5] R9 词表退役词（含 CONTEXT.md 回退）')
    write(T, 'gloss/CONTEXT.md', '**作用范围**：\n定义。\n_Avoid_: 范围（单用时有歧义）、scope\n')
    write(T, 'gloss/a.md', '作用范围要写清。\n这个范围很大。\nThe scope is wide.\n')
    code, rows, out = run(T, 'gloss')
    expect('不加 --avoid-words 不查', not any(r[1] == 'R9' for r in rows), out)
    code, rows, out = run(T, 'gloss', '--avoid-words')
    expect('单用退役词 WARN', has(rows, 'WARN', 'R9', '「范围」', where='a.md:2'), out)
    expect('英文退役词按词边界命中', has(rows, 'WARN', 'R9', '「scope」'), out)
    expect('首选词里的子串不报', not has(rows, 'WARN', 'R9', '「范围」', where='a.md:1'), out)

    print('\n[6] R5 旧路径残留（--moved）')
    write(T, 'moved/a.md', '见 old/path.md。\n')
    write(T, 'moved/README.md', '| 旧 | 新 |\n|---|---|\n| old/path.md | new/path.md |\n')
    code, rows, out = run(T, 'moved', '--moved', 'old/path.md')
    expect('正文残留 FAIL', has(rows, 'FAIL', 'R5', '旧路径残留', where='a.md:1'), out)
    expect('索引里的对照表不报', not any('README.md' in r[2] for r in rows), out)

    print('\n[7] 一事目录：R2 命名、R18 子目录、R21 状态、R7 删除线')
    files = ['01-方案-20261204.md', '02-a.md', '02-b.md', '20261201-x.md', 'notes.md',
             '03-t.md', '04-s.md', '05-p.md', '06-k.md', '07-n.md']
    write(T, 'u1/README.md', ''.join(f'- [{n}]({n})\n' for n in files) + '- [records/](records/)\n')
    write(T, 'u1/01-方案-20261204.md', '# 方案\n\n状态：定稿\n')
    write(T, 'u1/02-a.md', '# a\n\n状态：定稿\n')
    write(T, 'u1/02-b.md', '# b\n\n状态：定稿\n')
    write(T, 'u1/20261201-x.md', '# x\n')
    write(T, 'u1/notes.md', '# n\n')
    write(T, 'u1/03-t.md', '# 周报 2026-12-04\n\n状态：定稿\n')
    write(T, 'u1/04-s.md', '# s\n\n状态：已废弃\n')
    write(T, 'u1/05-p.md', '# p\n\n状态：定稿\n> 本文部分失效\n')
    write(T, 'u1/06-k.md', '# k\n\n状态：定稿\n\n~~旧说法~~ 新说法\n')
    write(T, 'u1/07-n.md', '# n\n\n没有状态行\n')
    write(T, 'u1/records/x.md', '# 没日期\n')
    write(T, 'u1/research/20261201-r.md', '# r\n')
    code, rows, out = run(T, 'u1', '--unit', 'u1', '--require-status')
    expect('文件名带日期 FAIL', has(rows, 'FAIL', 'R2', '文件名带日期', where='01-方案'), out)
    expect('编号重复 FAIL', has(rows, 'FAIL', 'R2', '编号 02 重复'), out)
    expect('标题带日期 FAIL', has(rows, 'FAIL', 'R2', '标题带日期', where='03-t.md'), out)
    expect('顶层日期前缀文件 FAIL', has(rows, 'FAIL', 'R18', where='20261201-x.md'), out)
    expect('看不出角色 UNSURE', has(rows, 'UNSURE', 'R2', where='notes.md'), out)
    expect('records/ 缺日期前缀 FAIL', has(rows, 'FAIL', 'R2', 'YYYYMMDD-', where='records'), out)
    expect('非规范子目录 WARN', has(rows, 'WARN', 'R18', 'records/', where='research'), out)
    expect('状态取值越界 FAIL', has(rows, 'FAIL', 'R21', '已废弃', where='04-s.md'), out)
    expect('「部分失效」FAIL', has(rows, 'FAIL', 'R21', '部分失效', where='05-p.md'), out)
    expect('删除线 WARN', has(rows, 'WARN', 'R7', where='06-k.md'), out)
    expect('缺状态行 FAIL', has(rows, 'FAIL', 'R21', '缺状态行', where='07-n.md'), out)
    expect('登记齐全时不报 R19', not any(r[1] == 'R19' for r in rows), out)

    print('\n[8] 一事目录：R19 索引')
    write(T, 'u2/01-a.md', '# a\n')
    write(T, 'u2/02-b.md', '# b\n')
    write(T, 'u3/README.md', '- [01-a.md](01-a.md)\n')
    write(T, 'u3/01-a.md', '# a\n')
    write(T, 'u3/02-b.md', '# b\n')
    write(T, 'u3/records/20261201-r.md', '# r\n')
    write(T, 'u4/README.md', '- [01-a.md](01-a.md)\n')
    write(T, 'u4/01-a.md', '# a\n')
    write(T, 'u4/child/01-c.md', '# c\n')
    write(T, 'u5/01-only.md', '# 只有一个文件\n')
    code, rows, out = run(T, 'u2', 'u3', 'u4', 'u5', '--unit', 'u2', '--unit', 'u3', '--unit', 'u4',
                          '--unit', 'u4/child', '--unit', 'u5')
    expect('两个文件缺索引 FAIL', has(rows, 'FAIL', 'R19', '缺索引', where='u2'), out)
    expect('索引漏登记 FAIL', has(rows, 'FAIL', 'R19', '没登记这个文件', where='02-b.md'), out)
    expect('records/ 文件与子目录都没登记 FAIL', has(rows, 'FAIL', 'R19', '子目录', where='20261201-r.md'), out)
    expect('子一事目录没登记 FAIL', has(rows, 'FAIL', 'R19', '子一事目录', where='child'), out)
    expect('只有一个文件不要求索引', not any('u5' in r[2] for r in rows), out)

    print('\n[10] 一事目录：R26 按需加载索引、R27 records/ 的 agent 约定、引用符状态行')
    write(T, 'ag/README.md', '# 示例\n\n目标：x。结束条件：y。给 AI 的入口见 INDEX.md。\n\n'
          '- [01-a.md](01-a.md)：现行文档\n- [02-b.md](02-b.md)：现行文档\n- [records/](records/)：记录\n')
    write(T, 'ag/INDEX.md', '| 什么时候读 | 文件 |\n|---|---|\n| 要查 a | [01-a.md](01-a.md) |\n'
          '| 找记录 | [records/INDEX.md](records/INDEX.md) |\n')
    write(T, 'ag/01-a.md', '# a\n\n> 状态：草稿\n')
    write(T, 'ag/02-b.md', '# b\n\n> **状态：**定稿\n')
    write(T, 'ag/records/INDEX.md', '| 什么时候读 | 文件 | 取代与效力 |\n|---|---|---|\n'
          '| 要看会议 | [20261201-m.md](20261201-m.md) | 被 01 取代 |\n')
    write(T, 'ag/records/AGENTS.md', '# 记录效力低于现行文档\n')
    write(T, 'ag/records/20261201-m.md', '# m\n')
    write(T, 'ag/records/20261202-n.md', '# n\n')
    write(T, 'ag/records/GLOSSARY.md', '# 词表\n')
    write(T, 'ag/figures/a.png', b'\x89PNG')
    write(T, 'ag/figures/a.json', '{}')
    code, rows, out = run(T, 'ag', '--unit', 'ag', '--require-status')
    expect('引用符开头的状态行照认', not has(rows, 'FAIL', 'R21'), out)
    expect('INDEX、AGENTS、CLAUDE 不要求日期前缀与 README 登记',
           not any(x in r[2] for r in rows for x in ('INDEX.md', 'AGENTS.md')) and not has(rows, 'FAIL', 'R19'), out)
    expect('顶层 INDEX.md 漏登记 FAIL', has(rows, 'FAIL', 'R26', 'INDEX.md 没登记', where='02-b.md'), out)
    expect('子目录 INDEX.md 漏登记 FAIL', has(rows, 'FAIL', 'R26', '子目录的 INDEX.md', where='20261202-n.md'), out)
    expect('子目录两个以上文件缺 INDEX.md WARN', has(rows, 'WARN', 'R26', where='figures'), out)
    expect('records/ 里非 agent 固定名仍要日期前缀', has(rows, 'FAIL', 'R2', 'YYYYMMDD-', where='GLOSSARY.md'), out)
    expect('records/ 缺 CLAUDE.md WARN', has(rows, 'WARN', 'R27', 'CLAUDE.md', where='records'), out)
    write(T, 'noag/README.md', '- [01-a.md](01-a.md)\n- [records/](records/)\n')
    write(T, 'noag/01-a.md', '# a\n')
    write(T, 'noag/records/20261201-m.md', '# m\n')
    code, rows, out = run(T, 'noag', '--unit', 'noag')
    expect('顶层没有 INDEX.md 时不查 R26、R27、R28', not any(r[1] in ('R26', 'R27', 'R28') for r in rows), out)

    print('\n[11] R28 一事目录顶层的 agent 约定')
    code, rows, out = run(T, 'ag', '--unit', 'ag')
    expect('顶层有 INDEX.md 缺 AGENTS.md WARN', has(rows, 'WARN', 'R28', 'AGENTS.md', where='ag'), out)
    write(T, 'ag/AGENTS.md', '# 先读 INDEX.md\n')
    code, rows, out = run(T, 'ag', '--unit', 'ag')
    expect('有 AGENTS.md 缺 CLAUDE.md WARN', has(rows, 'WARN', 'R28', 'CLAUDE.md', where='ag'), out)
    write(T, 'ag/CLAUDE.md', '@AGENTS.md\n')
    code, rows, out = run(T, 'ag', '--unit', 'ag')
    expect('两份都在不报 R28', not any(r[1] == 'R28' for r in rows), out)

    print('\n[12] R5 锚点')
    write(T, 'an/01-a.md', '# 总览\n\n## 3.14 词条链接：主线留在正文\n\n## 附录 A：对话样例\n\n## 重复\n\n## 重复\n\n'
          '<a id="自定义"></a>\n\n```\n## 代码里的标题\n```\n')
    write(T, 'an/02-b.html', '<html><body><h2 id="sec-1">x</h2></body></html>')
    write(T, 'an/03-c.md', '\n'.join([
        '[对](01-a.md#314-词条链接主线留在正文)',
        '[对](01-a.md#附录-a对话样例)',
        '[对](01-a.md#重复-1)',
        '[对](01-a.md#自定义)',
        '[对](02-b.html#sec-1)',
        '[行号](01-a.md#L12)',
        '[本文](#本文标题)',
        '[错1](01-a.md#314-词条链接旧标题)',
        '[错2](01-a.md#代码里的标题)',
        '[错3](02-b.html#sec-9)',
        '[错4](#没有这节)',
        '`[代码](01-a.md#不查)`',
        '',
        '# 本文标题',
    ]) + '\n')
    code, rows, out = run(T, 'an')
    bad = [r for r in rows if r[1] == 'R5' and '锚点' in r[3]]
    expect('只报四处错锚点', len(bad) == 4 and all(r[0] == 'FAIL' for r in bad), out)
    expect('改过的标题、代码块里的标题、HTML 缺 id、本文缺标题都报',
           all(any(k in r[3] for r in bad) for k in ('旧标题', '代码里的标题', 'sec-9', '没有这节')), out)

print('\n[9] 插件自检：本插件跑通用检查，零 FAIL、零 WARN')
code, rows, out = run(PLUGIN, '.', '--shared')
expect('插件自身通过', code == 0 and not rows, out)

print(f'\n{"全部通过" if not FAILED else f"失败 {len(FAILED)} 条"}')
sys.exit(1 if FAILED else 0)
