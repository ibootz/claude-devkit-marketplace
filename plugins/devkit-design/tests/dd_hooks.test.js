#!/usr/bin/env node
// dd_hooks.test.js — guard-records.js / guard-snapshot.js 的离线回归
//
// 用 spawnSync 把构造的 PreToolUse JSON 写进 hook 的 stdin，不经 shell（引号失衡会把测试数据当命令）。
// fixture 在 os.tmpdir() 下现造现删并取 realpath（macOS 的 /tmp 是符号链接）。
// 假密钥一律运行时拼接，仓库里没有完整的密钥字面量。子进程 env 去掉 PLUGIN_ROOT，Codex 用例再显式加回。
// 跑法：node tests/dd_hooks.test.js（工作目录任意）。退出码 0 全过，1 有失败。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const { spawnSync } = require('child_process')

const HOOKS = path.join(__dirname, '..', 'hooks')
const RECORDS = path.join(HOOKS, 'guard-records.js')
const SNAPSHOT = path.join(HOOKS, 'guard-snapshot.js')

const TMP = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'dd-hooks-')))
const SPACE = path.join(TMP, 'proj', 'space')
const OUTSIDE = path.join(TMP, 'outside')
const FAKE = path.join(TMP, 'fake-space')

function put(p, content) {
  fs.mkdirSync(path.dirname(p), { recursive: true })
  fs.writeFileSync(p, content)
  return p
}

put(path.join(SPACE, 'space.json'), JSON.stringify({ schema: 1, id: 'SP-TEST', type: 'space', title: 't' }))
const REC = put(path.join(SPACE, 'records', '20261213-PR-AB2C-评审.md'), '# 评审\n正文\n')
const REC_EMPTY = put(path.join(SPACE, 'records', '20261213-PR-ZZ9Y-空.md'), '')
const HO = put(path.join(SPACE, 'handoffs', 'HO-7K2Q.md'), '# 交接包 v1\n')
put(path.join(SPACE, 'design', 'records', 'note.md'), 'x\n')
put(path.join(SPACE, 'snapshots', 'US-AAAA', 'SN-BBBB', 'a.txt'), 'old\n')
put(path.join(OUTSIDE, 'records', 'old.md'), 'x\n')
put(path.join(OUTSIDE, 'snapshots', 'x.txt'), 'x\n')
put(path.join(FAKE, 'space.json'), JSON.stringify({ type: 'unit' }))
put(path.join(FAKE, 'records', 'old.md'), 'x\n')

const J = (parts) => parts.join('')
const SECRET = J(['gh', 'p_', 'R4nd0mT0k3nV4lu3', 'Abcdefghijklmnopqr5t'])
const PASSWORD = J(['hunter', '2', '-Zq'])

const BASE_ENV = { ...process.env }
delete BASE_ENV.PLUGIN_ROOT
delete BASE_ENV.DEVKIT_DESIGN_GUARD

function run(hook, payload, env) {
  const input = typeof payload === 'string' ? payload : JSON.stringify({
    session_id: 's1', hook_event_name: 'PreToolUse', cwd: TMP, ...payload,
  })
  const r = spawnSync(process.execPath, [hook], { input, encoding: 'utf8', env: { ...BASE_ENV, ...(env || {}) } })
  let decision = 'allow'
  let reason = ''
  if (r.stdout.trim()) {
    const out = JSON.parse(r.stdout)
    decision = out.hookSpecificOutput.permissionDecision
    reason = out.hookSpecificOutput.permissionDecisionReason
  }
  return { code: r.status, decision, reason, stdout: r.stdout, stderr: r.stderr }
}

let pass = 0
const failures = []
function expect(label, ok, detail) {
  if (ok) {
    pass++
    console.log(`  PASS  ${label}`)
  } else {
    failures.push(label)
    console.log(`  FAIL  ${label}\n        ${detail || ''}`)
  }
}
function expectDecision(label, r, want) {
  expect(label, r.code === 0 && r.decision === want, `code=${r.code} decision=${r.decision} stderr=${r.stderr}`)
}

const write = (file_path, content = 'x\n') => ({ tool_name: 'Write', tool_input: { file_path, content } })
const edit = (file_path, new_string = 'y') => ({ tool_name: 'Edit', tool_input: { file_path, old_string: 'x', new_string } })

console.log('guard-records')
expectDecision('空间外 records/ 已有文件：放行', run(RECORDS, edit(path.join(OUTSIDE, 'records', 'old.md'))), 'allow')
expectDecision('space.json 的 type 不是 space：放行', run(RECORDS, edit(path.join(FAKE, 'records', 'old.md'))), 'allow')
expectDecision('新建记录文件：放行', run(RECORDS, write(path.join(SPACE, 'records', '20261213-PR-NEW1-新.md'))), 'allow')
expectDecision('已存在但为空的记录：放行', run(RECORDS, write(REC_EMPTY)), 'allow')
expectDecision('design/records/ 不算 records/：放行', run(RECORDS, edit(path.join(SPACE, 'design', 'records', 'note.md'))), 'allow')
{
  const r = run(RECORDS, edit(REC))
  expectDecision('Edit 已有记录：拦', r, 'deny')
  expect('拦截文案给出原记录 ID 与 dd.py 命令', r.reason.includes('new record') &&
    r.reason.includes('move PR-AB2C 部分失效') && r.reason.includes(SPACE), r.reason)
  expect('拦截文案教用 amends 关联原记录，不再教正文写 [[ID]]',
    r.reason.includes('link <新记录ID> amends PR-AB2C') && !r.reason.includes('[[PR-AB2C]]'), r.reason)
}
expectDecision('Write 覆盖已有记录：拦', run(RECORDS, write(REC)), 'deny')
expectDecision('MultiEdit 已有记录：拦',
  run(RECORDS, { tool_name: 'MultiEdit', tool_input: { file_path: REC, edits: [{ old_string: 'a', new_string: 'b' }] } }), 'deny')
expectDecision('NotebookEdit 已有记录：拦',
  run(RECORDS, { tool_name: 'NotebookEdit', tool_input: { notebook_path: REC, new_source: 'b' } }), 'deny')
expectDecision('相对路径按 cwd 解析：拦',
  run(RECORDS, { ...edit(path.join('records', path.basename(REC))), cwd: SPACE }), 'deny')
expectDecision('design/../records/ 归一后：拦', run(RECORDS, edit(path.join(SPACE, 'design', '..', 'records', path.basename(REC)))), 'deny')
{
  const link = path.join(OUTSIDE, 'link-to-records')
  let made = false
  try {
    fs.symlinkSync(path.join(SPACE, 'records'), link, 'dir')
    made = true
  } catch {
    console.log('  SKIP  经符号链接从空间外进入 records/（本机建不了符号链接）')
  }
  if (made) expectDecision('经符号链接从空间外进入 records/：拦', run(RECORDS, edit(path.join(link, path.basename(REC)))), 'deny')
}
{
  // 大小写不敏感的卷上 Records/ 与 records/ 是同一目录，应拦；大小写敏感的卷上 Records/ 不存在，按新建放行
  const variant = path.join(SPACE, 'Records', path.basename(REC))
  const sameDir = fs.existsSync(variant)
  expectDecision(`Records/ 大小写变体（本卷${sameDir ? '不' : ''}区分大小写）：${sameDir ? '拦' : '放行'}`,
    run(RECORDS, edit(variant)), sameDir ? 'deny' : 'allow')
}
{
  const r = run(RECORDS, edit(HO))
  expectDecision('Edit 已有 handoffs/*.md：拦', r, 'deny')
  expect('交接包文案指向 handoff 出新版', r.reason.includes(' handoff ') && r.reason.includes('HO-7K2Q'), r.reason)
}
expectDecision('新建 handoffs/*.md：放行', run(RECORDS, write(path.join(SPACE, 'handoffs', 'HO-NEW1.md'))), 'allow')
expectDecision('DEVKIT_DESIGN_GUARD=off：放行', run(RECORDS, edit(REC), { DEVKIT_DESIGN_GUARD: 'off' }), 'allow')
{
  const bad = '{"tool_name":"Edit","tool_input":{"file_path":"' + REC + '", ' + PASSWORD
  const r = run(RECORDS, bad)
  expectDecision('坏 JSON：放行', r, 'allow')
  expect('坏 JSON：stderr 一行原因且不回显输入', /入参不是合法 JSON/.test(r.stderr) && !r.stderr.includes(PASSWORD) &&
    r.stderr.trim().split('\n').length === 1, r.stderr)
}

console.log('guard-snapshot')
// 只断言本组用例不新增 __pycache__；目录在跑之前就有（别的进程留下）不算本 hook 的问题
const PYCACHE = path.join(__dirname, '..', 'scripts', 'dd', '__pycache__')
const pycacheBefore = fs.existsSync(PYCACHE)
const SNAP = path.join(SPACE, 'snapshots', 'US-AAAA', 'SN-BBBB', 'config.yml')
expectDecision('空间外 snapshots/ 含密钥：放行', run(SNAPSHOT, write(path.join(OUTSIDE, 'snapshots', 'x.txt'), 'token: ' + SECRET)), 'allow')
expectDecision('写 snapshots/ 干净内容：放行', run(SNAPSHOT, write(SNAP, 'host: example\npassword: <SET_ME>\n')), 'allow')
{
  const r = run(SNAPSHOT, write(SNAP, 'host: example\nauth: ' + SECRET + '\npassword = ' + PASSWORD + '\n'))
  expectDecision('写 snapshots/ 含密钥：转询问', r, 'ask')
  expect('询问文案给行号与规则名', r.reason.includes('第 2 行 GITHUB_TOKEN') && r.reason.includes('第 3 行 SECRET_ASSIGNMENT'), r.reason)
  expect('输出不含原值（stdout 与 stderr）', ![SECRET, PASSWORD].some((s) => r.stdout.includes(s) || r.stderr.includes(s)),
    r.stdout + r.stderr)
}
{
  const r = run(SNAPSHOT, edit(SNAP, 'a\nauth: ' + SECRET))
  expectDecision('Edit 写 snapshots/ 含密钥：转询问', r, 'ask')
  expect('Edit 行号按替换文本计', r.reason.includes('本次替换文本第 2 行 GITHUB_TOKEN'), r.reason)
}
{
  const r = run(SNAPSHOT, { tool_name: 'MultiEdit', tool_input: { file_path: SNAP, edits: [
    { old_string: 'a', new_string: 'clean' }, { old_string: 'b', new_string: 'password = ' + PASSWORD }] } })
  expectDecision('MultiEdit 第二处含密钥：转询问', r, 'ask')
  expect('MultiEdit 标出第几处修改', r.reason.includes('第 2 处修改第 1 行 SECRET_ASSIGNMENT'), r.reason)
}
{
  const r = run(SNAPSHOT, { ...write(SNAP, 'auth: ' + SECRET), turn_id: 't1' })
  expectDecision('Codex 宿主含密钥：改 deny', r, 'deny')
  expect('Codex 文案给 snapshot add --confirm-clean 出路且不含原值',
    r.reason.includes('--confirm-clean') && !r.stdout.includes(SECRET), r.reason)
}
{
  const r = run(SNAPSHOT, write(SNAP, 'auth: ' + SECRET), { PATH: path.join(TMP, 'no-bin') })
  expectDecision('找不到 Python：放行', r, 'allow')
  expect('找不到 Python：stderr 留原因', /找不到可运行的 Python 3/.test(r.stderr), r.stderr)
}
expectDecision('坏 JSON：放行', run(SNAPSHOT, '{not json'), 'allow')
expectDecision('写 records/ 不归本 hook 管：放行', run(SNAPSHOT, write(path.join(SPACE, 'records', 'n.md'), 'auth: ' + SECRET)), 'allow')
if (!pycacheBefore) expect('扫描不在插件目录新增 __pycache__', !fs.existsSync(PYCACHE))

fs.rmSync(TMP, { recursive: true, force: true })
console.log(`\n通过 ${pass}，失败 ${failures.length}`)
process.exit(failures.length ? 1 : 0)
