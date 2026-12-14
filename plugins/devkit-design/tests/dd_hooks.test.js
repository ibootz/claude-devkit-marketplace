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
// Codex 的 apply_patch 形态照 codex-cli 0.177.4 实测 payload 构造：tool_input.command 是补丁正文，带 turn_id，路径相对 cwd
const patch = (body, cwd = SPACE) => ({
  tool_name: 'apply_patch', turn_id: 't1', cwd, tool_input: { command: `*** Begin Patch\n${body}\n*** End Patch` },
})
const REC_REL = path.join('records', path.basename(REC)).split(path.sep).join('/')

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

console.log('guard-records · Codex apply_patch')
{
  const r = run(RECORDS, patch(`*** Update File: ${REC_REL}\n@@\n-正文\n+改过的正文`))
  expectDecision('apply_patch 改写非空记录：拦', r, 'deny')
  expect('apply_patch 拦截文案点名文件并说明整个补丁未应用', r.reason.includes(`改写 ${REC_REL}`) &&
    r.reason.includes('整个补丁未应用') && r.reason.includes('move PR-AB2C 部分失效'), r.reason)
}
expectDecision('apply_patch 新建记录：放行',
  run(RECORDS, patch('*** Add File: records/20261213-PR-NEW2-新.md\n+# 新记录\n+正文')), 'allow')
expectDecision('apply_patch 写已存在但为空的记录：放行',
  run(RECORDS, patch(`*** Update File: records/${path.basename(REC_EMPTY)}\n@@\n+正文`)), 'allow')
expectDecision('apply_patch 多文件补丁其中一个命中：拦', run(RECORDS, patch([
  '*** Add File: design/notes.md', '+x', `*** Update File: ${REC_REL}`, '@@', '-正文', '+改', '*** Add File: records/20261213-PR-NEW3-新.md', '+y',
].join('\n'))), 'deny')
expectDecision('apply_patch 绝对路径改写已有 handoffs/*.md：拦',
  run(RECORDS, patch(`*** Update File: ${HO}\n@@\n-# 交接包 v1\n+# 改`, TMP)), 'deny')
expectDecision('apply_patch 删除非空记录：拦', run(RECORDS, patch(`*** Delete File: ${REC_REL}`)), 'deny')
expectDecision('apply_patch 用 Move to 把非空记录移走：拦',
  run(RECORDS, patch(`*** Update File: ${REC_REL}\n*** Move to: design/moved.md\n@@\n-正文\n+正文`)), 'deny')
expectDecision('apply_patch 用 Move to 覆盖到非空记录上：拦',
  run(RECORDS, patch(`*** Update File: design/records/note.md\n*** Move to: ${REC_REL}\n@@\n-x\n+x`)), 'deny')
expectDecision('apply_patch 只改空间外文件：放行',
  run(RECORDS, patch('*** Update File: records/old.md\n@@\n-x\n+y', OUTSIDE)), 'allow')
{
  const r = run(RECORDS, { tool_name: 'apply_patch', turn_id: 't1', cwd: SPACE, tool_input: { command: 'not a patch ' + PASSWORD } })
  expectDecision('apply_patch 补丁解析不出文件头：放行', r, 'allow')
  expect('补丁解析失败：stderr 一行原因且不回显输入', /补丁解析不出文件头/.test(r.stderr) && !r.stderr.includes(PASSWORD) &&
    r.stderr.trim().split('\n').length === 1, r.stderr)
}
expectDecision('apply_patch 下 DEVKIT_DESIGN_GUARD=off：放行',
  run(RECORDS, patch(`*** Delete File: ${REC_REL}`), { DEVKIT_DESIGN_GUARD: 'off' }), 'allow')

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
console.log('guard-snapshot · Codex apply_patch')
const SNAP_DIR = 'snapshots/US-AAAA/SN-BBBB'
{
  const r = run(SNAPSHOT, patch(`*** Add File: ${SNAP_DIR}/new.txt\n+host: example\n+password = ${PASSWORD}`))
  expectDecision('apply_patch 往 snapshots/ 新建含密钥文件：拦', r, 'deny')
  expect('apply_patch 文案给文件与行号、--confirm-clean 出路且不含原值',
    r.reason.includes(`${SNAP_DIR}/new.txt 第 2 行 SECRET_ASSIGNMENT`) && r.reason.includes('--confirm-clean') &&
    !r.stdout.includes(PASSWORD) && !r.stderr.includes(PASSWORD), r.reason)
}
{
  const r = run(SNAPSHOT, patch(`*** Update File: ${SNAP_DIR}/a.txt\n@@\n-old\n+ok\n+auth: ${SECRET}`))
  expectDecision('apply_patch 更新 snapshots/ 文件新增行含密钥：拦', r, 'deny')
  expect('Update 行号按新增文本计', r.reason.includes(`${SNAP_DIR}/a.txt 本次新增文本第 2 行 GITHUB_TOKEN`), r.reason)
}
expectDecision('apply_patch 往 snapshots/ 写干净内容：放行',
  run(SNAPSHOT, patch(`*** Add File: ${SNAP_DIR}/clean.txt\n+host: example\n+password: <SET_ME>`)), 'allow')
expectDecision('apply_patch 删除行里的密钥不算写入：放行',
  run(SNAPSHOT, patch(`*** Update File: ${SNAP_DIR}/a.txt\n@@\n-auth: ${SECRET}\n+auth: <SET_ME>`)), 'allow')
expectDecision('apply_patch 多文件补丁只有 snapshots/ 那个含密钥：拦', run(SNAPSHOT, patch([
  '*** Add File: design/x.md', '+clean', `*** Add File: ${SNAP_DIR}/b.txt`, '+token: ' + SECRET,
].join('\n'))), 'deny')
expectDecision('apply_patch 密钥写在 snapshots/ 之外：放行',
  run(SNAPSHOT, patch('*** Add File: design/y.md\n+token: ' + SECRET)), 'allow')
expectDecision('apply_patch 用 Move to 挪进 snapshots/ 且新增行含密钥：拦',
  run(SNAPSHOT, patch(`*** Update File: design/records/note.md\n*** Move to: ${SNAP_DIR}/m.txt\n@@\n-x\n+token: ${SECRET}`)), 'deny')
expectDecision('apply_patch 补丁解析不出文件头：放行',
  run(SNAPSHOT, { tool_name: 'apply_patch', turn_id: 't1', cwd: SPACE, tool_input: { command: 'garbage' } }), 'allow')
expectDecision('坏 JSON：放行', run(SNAPSHOT, '{not json'), 'allow')
expectDecision('写 records/ 不归本 hook 管：放行', run(SNAPSHOT, write(path.join(SPACE, 'records', 'n.md'), 'auth: ' + SECRET)), 'allow')
if (!pycacheBefore) expect('扫描不在插件目录新增 __pycache__', !fs.existsSync(PYCACHE))

fs.rmSync(TMP, { recursive: true, force: true })
console.log(`\n通过 ${pass}，失败 ${failures.length}`)
process.exit(failures.length ? 1 : 0)
