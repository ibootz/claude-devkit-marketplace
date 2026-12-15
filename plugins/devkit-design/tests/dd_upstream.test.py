#!/usr/bin/env python3
"""dd.py 上游回归：scan 各规则正反例且输出不含命中原值；snapshot add 被拦与 --confirm-clean 放行；
snapshot diff 三类变更、移动候选、术语改名候选（含密钥行不出候选）。

夹具里的「密钥」一律运行时拼接，仓库里没有完整的密钥字面量。全部在 tempfile 临时目录里现造现删。
跑法：python3 tests/dd_upstream.test.py（Windows 换成 python 或 py -3）
"""
import json
import os
import sys
import tempfile

sys.dont_write_bytecode = True  # 先于导入 _dd_helpers，免得在插件里留 __pycache__

from _dd_helpers import (NOW, cli, cli_json, expect, finish, init_space, load, ops, refused,  # noqa: E402
                         snapshot_tree, write)
from dd import scan, upstream  # noqa: E402

J = ''.join
# 正例：(规则名, 行文本, 命中值)。命中值用于断言输出里不出现原值
SECRETS = {
    'PRIVATE_KEY': J(['-----BEGIN ', 'RSA PRIVATE', ' KEY-----']),
    'AWS_ACCESS_KEY_ID': J(['AKIA', 'Q7ZK3M9X', 'P2WR8T4V']),
    'AWS_SECRET_ACCESS_KEY': J(['wJalrXUtnFEMI', 'K7MDENGbPxRfi', 'CYzEXAMPLEKEY', 'Q']),
    'GCP_API_KEY': J(['AIza', 'SyD9x8w7v6u5t4s3r2q1', 'p0o9i8u7y6t5r4e']),
    'GCP_SERVICE_ACCOUNT_KEY': J(['3f9a', '0c1b2d3e4f5a6b7c8d9e', '0f1a2b3c4d5e6f7a']),
    'GITHUB_TOKEN': J(['gh', 'p_', 'R4nd0mT0k3nV4lu3', 'Abcdefghijklmnopqr5t']),
    'GITHUB_PAT': J(['github_', 'pat_', '11ABCDEFG0123456789_', 'abcdefXYZ']),
    'SLACK_TOKEN': J(['xo', 'xb-', '123456789012-', 'AbCdEfGhIjKl']),
    'SLACK_WEBHOOK': J(['https://hooks.slack.com/services/', 'T0AB12CD/', 'B0EF34GH/', 'q8ZrSecretPart']),
    'JWT': J(['eyJhbGciOiJIUzI1NiJ9', '.eyJzdWIiOiIxMjM0In0', '.SflKxwRJSMeKKF2QT4fw']),
    'SECRET_ASSIGNMENT': J(['hunter', '2', '-Zq']),
}
LINES = {
    'PRIVATE_KEY': SECRETS['PRIVATE_KEY'],
    'AWS_ACCESS_KEY_ID': 'aws_access_key_id = ' + SECRETS['AWS_ACCESS_KEY_ID'],
    'AWS_SECRET_ACCESS_KEY': 'aws_secret_access_key = ' + SECRETS['AWS_SECRET_ACCESS_KEY'],
    'GCP_API_KEY': 'key: ' + SECRETS['GCP_API_KEY'],
    'GCP_SERVICE_ACCOUNT_KEY': '"private_key_id": "' + SECRETS['GCP_SERVICE_ACCOUNT_KEY'] + '",',
    'GITHUB_TOKEN': 'Authorization: token ' + SECRETS['GITHUB_TOKEN'],
    'GITHUB_PAT': 'GH=' + SECRETS['GITHUB_PAT'],
    'SLACK_TOKEN': 'slack ' + SECRETS['SLACK_TOKEN'],
    'SLACK_WEBHOOK': 'url = ' + SECRETS['SLACK_WEBHOOK'],
    'JWT': 'Bearer ' + SECRETS['JWT'],
    'SECRET_ASSIGNMENT': 'db_password: ' + SECRETS['SECRET_ASSIGNMENT'],
}
# 反例：形似但不该命中
NEGATIVES = {
    'PRIVATE_KEY': '-----BEGIN PUBLIC KEY-----',
    'AWS_ACCESS_KEY_ID': 'AKIA 只有前缀没有 16 位',
    'AWS_SECRET_ACCESS_KEY': 'aws_secret_access_key = ${AWS_SECRET}',
    'GCP_API_KEY': 'AIza-too-short',
    'GCP_SERVICE_ACCOUNT_KEY': '"private_key_id": "<SET_ME>"',
    'GITHUB_TOKEN': 'ghp_short',
    'GITHUB_PAT': 'github_pat_short',
    'SLACK_TOKEN': 'xoxb-123',
    'SLACK_WEBHOOK': 'https://hooks.slack.com/',
    'JWT': 'eyJ 只有一段',
    'SECRET_ASSIGNMENT': 'password: <SET_ME>',
}
MORE_NEGATIVES = ['token = self.get_token()', 'password: string', 'password=password', 'secret=changeme',
                  'api_key = "${API_KEY}"', 'token: {{ vault_token }}', 'password: ***', 'tokens are good',
                  'token: 用户登录凭据', 'access_token = "<SET_ME>"', 'password: xxx']
MORE_POSITIVES = [('accessToken: "' + J(['Zx8', '1kq09']) + '"', 'SECRET_ASSIGNMENT'),
                  ('password=' + J(['mysql_root_', '2024']), 'SECRET_ASSIGNMENT'),
                  ('client_secret="' + J(['q8Zr', '-1x7']) + '"', 'SECRET_ASSIGNMENT')]

print('\n[1] scan 规则表：每条规则正反例')
expect('规则表与 SECRETS 夹具一一对应', set(scan.RULE_NAMES) == set(SECRETS), scan.RULE_NAMES)
for rule in scan.RULE_NAMES:
    hits = scan.scan_text(LINES[rule], 'f.txt')
    expect(f'{rule} 正例命中', rule in [h.rule for h in hits], hits)
    expect(f'{rule} 反例不命中', scan.scan_text(NEGATIVES[rule], 'f.txt') == [],
           scan.scan_text(NEGATIVES[rule], 'f.txt'))
for line in MORE_NEGATIVES:
    expect(f'占位符或代码表达式不命中：{line}', scan.scan_text(line) == [], scan.scan_text(line))
for line, rule in MORE_POSITIVES:
    expect(f'赋值类正例命中：{line.split("=")[0].split(":")[0]}', rule in [h.rule for h in scan.scan_text(line)])
h = scan.scan_text('a\n' + LINES['JWT'] + '\nb', 'x/y.md')[0]
expect('命中带文件名与行号，Hit 没有值字段', (h.path, h.line, h.rule) == ('x/y.md', 2, 'JWT')
       and 'value' not in h._fields, h)
high = J(['Q2x9', 'Lm4K', 'p8Vt', 'R3wZ', 'n7Yb', 'J5cH', 'd1Fs', 'G6eT'])
expect('高熵规则默认关', scan.scan_text('blob ' + high) == [])
expect('--entropy 开启后高熵长串命中', [x.rule for x in scan.scan_text('blob ' + high, entropy=True)] == ['HIGH_ENTROPY'])
expect('纯字母长串不算高熵', scan.scan_text('x ' + 'abcdefghijklmnopqrstuvwxyzabcdefgh', entropy=True) == [])

print('\n[2] scan_path 与 CLI：只给 文件:行号 与规则名，不回显原值')
with tempfile.TemporaryDirectory() as T:
    src = os.path.join(T, 'src')
    write(src, 'conf/app.yml', 'name: demo\n' + LINES['SECRET_ASSIGNMENT'] + '\n')
    write(src, 'keys.txt', '\n'.join(LINES[r] for r in scan.RULE_NAMES) + '\n')
    write(src, 'clean.md', 'password: <SET_ME>\n')
    with open(os.path.join(src, 'bin.dat'), 'wb') as f:
        f.write(b'\0\1\2' + SECRETS['GITHUB_TOKEN'].encode())
    os.makedirs(os.path.join(src, '.git'))
    write(src, '.git/config', LINES['GITHUB_TOKEN'] + '\n')
    r = scan.scan_path(src)
    rules = {(x.path, x.rule) for x in r['hits']}
    expect('目录扫描：每条规则在 keys.txt 都命中', all(('keys.txt', ru) in rules for ru in scan.RULE_NAMES), rules)
    expect('子目录文件命中带相对路径', ('conf/app.yml', 'SECRET_ASSIGNMENT') in rules, rules)
    expect('.git 目录与二进制文件跳过且列出', {s['path'] for s in r['skipped']} == {'.git/', 'bin.dat'}, r['skipped'])
    expect('占位符文件不命中', not any(x.path == 'clean.md' for x in r['hits']))
    code, out = cli('scan', src)
    expect('scan 有命中退出码 1', code == 1, out)
    expect('scan 文本输出不含任何命中原值', not any(v in out for v in SECRETS.values()), out)
    code, j = cli_json('scan', src)
    raw = json.dumps(j, ensure_ascii=False)
    expect('scan --json 回执 errors 逐条 SCAN_HIT 且不含原值',
           code == 1 and j['errors'] and all(e['code'] == 'SCAN_HIT' for e in j['errors'])
           and not any(v in raw for v in SECRETS.values()), raw[:300])
    expect('scan --json 的 where 是 路径:行号', all(':' in e['where'] and e['where'].rsplit(':', 1)[1].isdigit()
                                                  for e in j['errors']), j['errors'][:2])
    code, out = cli('scan', os.path.join(src, 'clean.md'))
    expect('干净文件退出码 0', code == 0, out)
    code, out = cli('scan', os.path.join(T, 'nope'))
    expect('路径不存在按用法错误（退出码 2）', code == 2, out)

print('\n[3] snapshot add：被拦、确认放行、落盘内容与 scan 字段')


def mk(root, type_, *pairs, status=None, title=None):
    return ops.new(load(root), type_, title or f'{type_} 样例', '张强', status, list(pairs), now=NOW)['id']


with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream', 'relation=供需', title='平台')
    src = os.path.join(T, 'src')
    write(src, 'docs/api.md', '# 接口\n批量下发不支持\n')
    write(src, 'conf.yml', LINES['SECRET_ASSIGNMENT'] + '\n')
    os.makedirs(os.path.join(src, '.git'))
    write(src, '.git/HEAD', 'ref: refs/heads/main\n')
    before = snapshot_tree(root)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, src, '--version', 'v1', '--now', NOW)
    raw = json.dumps(j, ensure_ascii=False)
    expect('命中疑似密钥默认拒绝，退出码 1', code == 1 and [e['code'] for e in j['errors']] == ['SCAN_HIT'], raw[:300])
    expect('拒绝回执给 文件:行号 与规则名、不回显原值',
           j['errors'][0]['where'] == 'conf.yml:1' and 'SECRET_ASSIGNMENT' in j['errors'][0]['message']
           and SECRETS['SECRET_ASSIGNMENT'] not in raw, j['errors'])
    expect('拒绝回执的 hint 说明 --confirm-clean', '--confirm-clean' in (j['hint'] or ''), j['hint'])
    expect('被拒时空间里一个字节都没改', snapshot_tree(root) == before)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, src, '--version', 'v1', '--confirm-clean',
                       '--by', '李四', '--now', NOW)
    expect('--confirm-clean 放行', code == 0, j)
    sn = j['result']['object']
    expect('快照对象：upstream、version、taken_at、path 相对空间根',
           (sn['upstream'], sn['version'], sn['taken_at'], sn['path']) == (us, 'v1', NOW, f'snapshots/{us}/{sn["id"]}'), sn)
    sc = sn['scan']
    expect('scan 字段记命中位置与确认人、无原值',
           sc['result'] == '命中，人工确认非敏感' and sc['hits'] == [{'path': 'conf.yml', 'line': 1, 'rule': 'SECRET_ASSIGNMENT'}]
           and sc['confirmed_by'] == '李四' and SECRETS['SECRET_ASSIGNMENT'] not in json.dumps(sn, ensure_ascii=False), sc)
    d = os.path.join(root, 'snapshots', us, sn['id'])
    files = sorted(os.path.relpath(os.path.join(a, f), d).replace(os.sep, '/') for a, _, fs in os.walk(d) for f in fs)
    expect('复制到 snapshots/<上游>/<快照>/，跳过 .git', files == ['conf.yml', 'docs/api.md'], files)
    expect('没留下临时目录', sorted(os.listdir(os.path.join(root, 'snapshots', us))) == [sn['id']])
    with open(os.path.join(root, 'data', 'snapshot', sn['id'] + '.json'), encoding='utf-8') as f:
        expect('快照对象里不写源路径的绝对路径', src not in f.read())
    with open(os.path.join(root, 'views', 'upstream', us + '.md'), encoding='utf-8') as f:
        expect('写后自动 render：upstream/<上游ID>.md 列出最新快照', sn['id'] in f.read())
    clean = os.path.join(T, 'clean')
    write(clean, 'a.md', 'token: <SET_ME>\n')
    code, j = cli_json('--space', root, 'snapshot', 'add', us, clean, '--version', 'v2', '--now', NOW)
    expect('干净材料不用确认直接落盘，scan.result=未命中、无 confirmed_by',
           code == 0 and j['result']['object']['scan']['result'] == '未命中'
           and 'confirmed_by' not in j['result']['object']['scan'], j)
    expect('上游 ID 不存在被拒', refused(upstream.snapshot_add, load(root), 'US-ZZZZ', clean, 'v3') == ['NOT_FOUND'])
    expect('上游 ID 是别的类型被拒', refused(upstream.snapshot_add, load(root), sn['id'], clean, 'v3') == ['NOT_FOUND'])
    expect('源路径不存在被拒', refused(upstream.snapshot_add, load(root), us, os.path.join(T, 'nope'), 'v3')
           == ['SOURCE_NOT_FOUND'])
    expect('源路径在空间里被拒', refused(upstream.snapshot_add, load(root), us, os.path.join(root, 'views'), 'v3')
           == ['SOURCE_OVERLAP'])
    expect('源路径包住空间被拒', refused(upstream.snapshot_add, load(root), us, T, 'v3') == ['SOURCE_OVERLAP'])
    os.makedirs(os.path.join(T, 'empty', '.git'))
    expect('源目录里只有 .git 被拒', refused(upstream.snapshot_add, load(root), us, os.path.join(T, 'empty'), 'v3')
           == ['SOURCE_EMPTY'])
    one = write(T, 'single.md', '单个文件\n')
    o = upstream.snapshot_add(load(root), us, one, 'v4', now=NOW)
    expect('源是单个文件时按文件名复制', os.path.isfile(os.path.join(root, o['path'], 'single.md')))

print('\n[4] snapshot diff：新增 / 修改 / 删除、移动候选、术语改名候选')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream', title='平台')
    a, b = os.path.join(T, 'a'), os.path.join(T, 'b')
    write(a, 'docs/api.md', '# 接口\n设计单元已交接给实施方\nThe UserName field is required.\n'
                            'Call getUserName to read UserName.\n不变的一行\n')
    write(a, 'old.md', '要删掉\n')
    write(a, 'move/me.md', '内容相同，只换了位置\n')
    write(a, 'conf.yml', 'api_key: ' + J(['abcd', '1234', 'efgh']) + '\n')
    write(a, 'same.md', '没变\n')
    write(b, 'docs/api.md', '# 接口\n设计模块已交接给实施方\nThe AccountName field is required.\n'
                            'Call getUserName to read AccountName.\n不变的一行\n新增一行\n')
    write(b, 'new.md', '新文件\n')
    write(b, 'moved/me.md', '内容相同，只换了位置\n')
    write(b, 'conf.yml', 'api_key: ' + J(['wxyz', '9876', 'mnop']) + '\n')
    write(b, 'same.md', '没变\n')
    s1 = upstream.snapshot_add(load(root), us, a, 'v1', confirm_clean=True, now='2026-12-01T10:00:00+08:00')
    s2 = upstream.snapshot_add(load(root), us, b, 'v2', confirm_clean=True, now='2026-12-05T10:00:00+08:00')
    tm = mk(root, 'term', 'ours=模块', 'renamed_from=单元', title='模块')
    r = upstream.diff(load(root), s1['id'], s2['id'])
    expect('新增：new.md 与 moved/me.md', r['added'] == ['moved/me.md', 'new.md'], r['added'])
    expect('删除：move/me.md 与 old.md', r['removed'] == ['move/me.md', 'old.md'], r['removed'])
    expect('修改：conf.yml 与 docs/api.md，未变 1 个',
           [m['path'] for m in r['modified']] == ['conf.yml', 'docs/api.md'] and r['unchanged'] == 1, r['modified'])
    api = [m for m in r['modified'] if m['path'] == 'docs/api.md'][0]
    expect('修改带增删行数', (api['added_lines'], api['removed_lines']) == (4, 3), api)
    expect('内容相同的删增对给出移动候选', r['moved_candidates'] == [{'from': 'move/me.md', 'to': 'moved/me.md'}],
           r['moved_candidates'])
    cands = {(c['old'], c['new']): c for c in r['rename_candidates']}
    expect('英文改名候选 UserName → AccountName', ('UserName', 'AccountName') in cands, cands.keys())
    expect('汉字词去公共前后缀后给出 单元 → 模块', ('单元', '模块') in cands, cands.keys())
    expect('单元 → 模块 已登记在术语对照里时标 known_term', cands.get(('单元', '模块'), {}).get('known_term') == [tm])
    un = cands.get(('UserName', 'AccountName'), {})
    expect('UserName 在新快照里仍出现（getUserName 不算，按词边界）→ consistent 为真',
           un.get('old_gone') is True and un.get('new_fresh') is True and un.get('consistent') is True, un)
    expect('成对出现 2 处，例子带文件与新旧行号',
           un.get('count') == 2 and un['examples'][0] == {'path': 'docs/api.md', 'old_line': 3, 'new_line': 3}, un)
    expect('命中密钥规则的行不出改名候选', not any('abcd' in c['old'] or 'wxyz' in c['new'] for c in r['rename_candidates']))
    raw = json.dumps(r, ensure_ascii=False)
    expect('diff 结果不含密钥原值', J(['abcd', '1234']) not in raw and J(['wxyz', '9876']) not in raw)
    r1 = upstream.diff(load(root), s2['id'])
    expect('只给新快照时自动取同一上游的前一份', r1['from']['id'] == s1['id'] and r1['counts'] == r['counts'], r1['from'])
    code, j = cli_json('--space', root, 'snapshot', 'diff', s1['id'])
    expect('最早的快照没有前一份 → NO_BASE，退出码 1', code == 1 and j['errors'][0]['code'] == 'NO_BASE', j)
    code, j = cli_json('--space', root, 'snapshot', 'diff', s1['id'], s2['id'])
    expect('CLI --json 回执 command=snapshot diff 且 counts 正确',
           code == 0 and j['command'] == 'snapshot diff' and j['result']['counts']['rename_candidates'] >= 2, j.get('command'))
    code, out = cli('--space', root, 'snapshot', 'diff', s1['id'], s2['id'])
    expect('文本输出标明候选需人确认', code == 0 and '需人确认' in out and 'UserName → AccountName' in out, out)
    code, j = cli_json('--space', root, 'snapshot', 'diff', 'SN-ZZZZ', s2['id'])
    expect('快照 ID 不存在 → NOT_FOUND', code == 1 and j['errors'][0]['code'] == 'NOT_FOUND', j)
    import shutil
    shutil.rmtree(os.path.join(root, s1['path']))
    code, j = cli_json('--space', root, 'snapshot', 'diff', s1['id'], s2['id'])
    expect('快照目录丢了 → SNAPSHOT_MISSING', code == 1 and j['errors'][0]['code'] == 'SNAPSHOT_MISSING', j)

print('\n[5] 改名启发式的保守边界')
oc = upstream._one_word_change
expect('两个词都变了不算', oc('a UserName b Foo', 'a AccountName b Bar') is None)
expect('词数不同不算', oc('a b c', 'a b c d') is None)
expect('分隔符变了不算', oc('a: Foo', 'a= Bar') is None)
expect('只改数字不算（不是词）', oc('version 12 ok', 'version 13 ok') is None)
expect('像随机串的长词不算', oc('id Ab12Cd34Ef56Gh78 x', 'id Zz98Yy76Xx54Ww32 x') is None)
expect('汉字只差一个字不算（去公共部分后两边都不足 2 字）', oc('已交接', '未交接') is None)
expect('正常英文改名', oc('use Foo here', 'use Bar here') == ('Foo', 'Bar'))

print('\n[6] snapshot add 提示没扫描的二进制文件；数据被手改坏时 snapshot diff 照常运行')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream', title='平台')
    src = os.path.join(T, 'src')
    write(src, 'a.md', '文本\n')
    with open(os.path.join(src, 'b.bin'), 'wb') as f:
        f.write(b'\0\1\2')
    code, out = cli('--space', root, 'snapshot', 'add', us, src, '--version', 'v1', '--now', '2026-12-01T10:00:00+08:00')
    expect('二进制文件照样复制，回执提示 1 个文件没扫描', code == 0 and '1 个文件按二进制或读不出而没扫描' in out, out)
    write(src, 'a.md', '文本改了\n')
    code, j = cli_json('--space', root, 'snapshot', 'add', us, src, '--version', 'v2', '--now', '2026-12-02T10:00:00+08:00')
    s2 = j['result']['object']['id']
    write(root, 'data/requirement/RQ-ZZZZ.json', '{坏')
    code, j = cli_json('--space', root, 'snapshot', 'diff', s2)
    expect('数据层坏了 snapshot diff 仍退出码 0，另给 DATA_INVALID 警告',
           code == 0 and 'DATA_INVALID' in [w['code'] for w in j['warnings']] and j['result']['counts']['modified'] == 1, j)

print('\n[7] 05 §17：snapshot add --stdin 先扫后写；手工登记的快照 check 报待核验')
with tempfile.TemporaryDirectory() as T:
    root = os.path.join(T, 'sp')
    init_space(root)
    us = mk(root, 'upstream', title='平台')
    before = snapshot_tree(root)
    dirty = '# 摘记\n' + LINES['SECRET_ASSIGNMENT'] + '\n'
    code, j = cli_json('--space', root, 'snapshot', 'add', us, '--stdin', '--name', '摘记.md', '--version', 'v1',
                       '--now', NOW, input=dirty)
    raw = json.dumps(j, ensure_ascii=False)
    expect('--stdin 命中密钥被拒 SCAN_HIT，给 文件名:行号、不回显原值', code == 1 and [e['code'] for e in j['errors']] == ['SCAN_HIT']
           and j['errors'][0]['where'] == '摘记.md:2' and SECRETS['SECRET_ASSIGNMENT'] not in raw, raw[:300])
    expect('--stdin 被拒时空间里一个字节都没写', snapshot_tree(root) == before)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, '--stdin', '--name', '摘记.md', '--version', 'v1',
                       '--confirm-clean', '--by', '李四', '--now', NOW, input=dirty)
    expect('--stdin 命中后 --confirm-clean 放行，记确认人与来源', code == 0 and j['result']['object']['scan']['confirmed_by'] == '李四'
           and j['result']['object']['scan']['source'] == 'stdin', j)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, '--stdin', '--name', 'clean.md', '--version', 'v2',
                       '--now', NOW, input='# 协议摘记\n写入时机：会话结束时\n')
    sn = j['result']['object'] if code == 0 else {}
    p = os.path.join(root, sn.get('path', 'x'), 'clean.md')
    ok = os.path.isfile(p) and open(p, encoding='utf-8').read() == '# 协议摘记\n写入时机：会话结束时\n'
    expect('--stdin 干净内容直接落盘为快照目录里的单个文件，scan.result=未命中', code == 0 and ok
           and sn['scan']['result'] == '未命中' and sn['scan']['files_copied'] == 1, j)
    expect('没留下临时目录', all(not x.startswith('.tmp-') for x in os.listdir(os.path.join(root, 'snapshots', us))))
    for bad in ('../x.md', 'a/b.md', '/abs.md', '..', ''):
        code, j = cli_json('--space', root, 'snapshot', 'add', us, '--stdin', '--name', bad, '--version', 'v3', input='x\n')
        expect(f'--name {bad!r} 被拒（USAGE，退出码 2）', code == 2 and j['errors'][0]['code'] == 'USAGE', j)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, '--stdin', '--version', 'v3', input='x\n')
    expect('--stdin 不给 --name 被拒 USAGE', code == 2, j)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, os.path.join(T, 'whatever'), '--stdin', '--name', 'a.md',
                       '--version', 'v3', input='x\n')
    expect('源路径与 --stdin 同时给被拒 USAGE', code == 2 and j['errors'][0]['code'] == 'USAGE', j)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, '--version', 'v3')
    expect('源路径与 --stdin 都不给被拒 USAGE', code == 2, j)
    code, j = cli_json('--space', root, 'snapshot', 'add', us, '--stdin', '--name', 'e.md', '--version', 'v3', input='')
    expect('标准输入为空被拒 SOURCE_EMPTY', code == 1 and j['errors'][0]['code'] == 'SOURCE_EMPTY', j)
    expect('标准输入像二进制被拒 STDIN_BINARY', refused(upstream.snapshot_add, load(root), us, None, 'v3',
                                                    stdin_data=b'\0\1', name='b.bin') == ['STDIN_BINARY'])

    code, j = cli_json('--space', root, 'check')
    expect('经 snapshot add 落盘的快照 check 不报待核验', 'SNAPSHOT_UNVERIFIED' not in [w['code'] for w in j['warnings']], j)
    m1 = mk(root, 'snapshot', f'upstream={us}', 'version=v9', f'taken_at={NOW}', title='手工登记无 path')
    m2 = mk(root, 'snapshot', f'upstream={us}', 'version=v9', f'taken_at={NOW}', f'path=snapshots/{us}/不存在',
            title='手工登记目录不在')
    os.makedirs(os.path.join(root, 'snapshots', us, '手放'))
    m3 = mk(root, 'snapshot', f'upstream={us}', 'version=v9', f'taken_at={NOW}', f'path=snapshots/{us}/手放',
            title='目录在但没扫描')
    code, j = cli_json('--space', root, 'check')
    w = sorted(x['where'] for x in j['warnings'] if x['code'] == 'SNAPSHOT_UNVERIFIED')
    expect('手工 new snapshot：没 path、目录不在、没 scan 记录都报 SNAPSHOT_UNVERIFIED 警告（不改退出码）',
           code == 0 and w == sorted([m1, m2, m3]), j['warnings'])

finish()
