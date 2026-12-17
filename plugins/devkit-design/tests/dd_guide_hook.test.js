#!/usr/bin/env node
// dd_guide_hook.test.js — guide-entry.js（UserPromptSubmit 引导提示）的离线回归
//
// 守三件事：
//   1. Claude Code 宿主下注入的那一行逐字不变：tests/golden/guide-claude-*.txt（`--update-golden` 生成）。
//      改 Claude 侧措辞时先在 commit 里写清理由，再重跑 `node tests/dd_guide_hook.test.js --update-golden`。
//   2. Codex 宿主（PLUGIN_ROOT 非空或入参含 turn_id）下不点名 Skill 工具，仍带 design-guide 与档位。
//   3. 同一 session_id 只注入一次；不在空间、session_id 不合格式、开关关闭、坏入参时不输出、退出码 0。
// 子进程的 TMPDIR 指到 fixture 目录，标记文件不落到真实临时目录；env 去掉 PLUGIN_ROOT，Codex 用例再显式加回。
// 跑法：node tests/dd_guide_hook.test.js（工作目录任意）。退出码 0 全过，1 有失败。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const { spawnSync } = require('child_process')

const HOOK = path.join(__dirname, '..', 'hooks', 'guide-entry.js')
const GOLDEN = path.join(__dirname, 'golden')
const UPDATE = process.argv.includes('--update-golden')

const TMP = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'dd-guide-')))
const TMPDIR = path.join(TMP, 'tmpdir')
fs.mkdirSync(TMPDIR)
const MARKERS = path.join(TMPDIR, 'devkit-design-guide')

function put(p, content) {
  fs.mkdirSync(path.dirname(p), { recursive: true })
  fs.writeFileSync(p, content)
  return p
}
const spaceJson = (extra) => JSON.stringify({ schema: 1, id: 'SP-TEST', type: 'space', title: '测试空间', ...extra })
const PLAIN = path.join(TMP, 'plain')        // 未设档位
const FULL = path.join(TMP, 'full')          // 全自动
const BAD = path.join(TMP, 'bad')            // 档位取值无效
const OUTSIDE = path.join(TMP, 'outside')
const FAKE = path.join(TMP, 'fake')
put(path.join(PLAIN, 'space.json'), spaceJson())
put(path.join(PLAIN, 'design', 'sub', 'x.md'), 'x\n')
put(path.join(FULL, 'space.json'), spaceJson({ autonomy: '全自动' }))
put(path.join(BAD, 'space.json'), spaceJson({ autonomy: 'auto' }))
fs.mkdirSync(OUTSIDE, { recursive: true })
put(path.join(FAKE, 'space.json'), JSON.stringify({ type: 'unit' }))

const BASE_ENV = { ...process.env, TMPDIR }
delete BASE_ENV.PLUGIN_ROOT
delete BASE_ENV.DEVKIT_DESIGN_GUIDE

let seq = 0
const sid = () => `s-${process.pid}-${++seq}`

function run(payload, env) {
  const input = typeof payload === 'string' ? payload
    : JSON.stringify({ hook_event_name: 'UserPromptSubmit', prompt: '继续', ...payload })
  const r = spawnSync(process.execPath, [HOOK], { input, encoding: 'utf8', env: { ...BASE_ENV, ...(env || {}) } })
  let ctx = null
  if (r.stdout.trim()) {
    const out = JSON.parse(r.stdout)
    if (out.hookSpecificOutput.hookEventName !== 'UserPromptSubmit') throw new Error('事件名不是 UserPromptSubmit')
    ctx = out.hookSpecificOutput.additionalContext
  }
  return { code: r.status, ctx, stdout: r.stdout, stderr: r.stderr }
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
const silent = (label, r) => expect(label, r.code === 0 && r.ctx === null && !r.stderr, `code=${r.code} out=${r.stdout} err=${r.stderr}`)

// ---------- 1. Claude 侧 golden ----------
const SNAPSHOTS = {
  'guide-claude-unset.txt': PLAIN,
  'guide-claude-full.txt': FULL,
  'guide-claude-invalid.txt': BAD,
}
const snaps = {}
for (const [f, cwd] of Object.entries(SNAPSHOTS)) snaps[f] = run({ session_id: sid(), cwd }).ctx
if (UPDATE) {
  fs.mkdirSync(GOLDEN, { recursive: true })
  for (const [f, s] of Object.entries(snaps)) fs.writeFileSync(path.join(GOLDEN, f), s + '\n')
  fs.rmSync(TMP, { recursive: true, force: true })
  console.log(`golden 已写入 ${Object.keys(snaps).length} 份`)
  process.exit(0)
}
console.log('\n[1] Claude 宿主：注入行与 golden 逐字一致')
for (const [f, s] of Object.entries(snaps)) {
  const want = fs.readFileSync(path.join(GOLDEN, f), 'utf8').replace(/\n$/, '')
  expect(`golden ${f}`, s === want, `实际：${s}`)
}
expect('Claude 侧点名 Skill 工具与 devkit-design:design-guide',
  snaps['guide-claude-unset.txt'].includes('Skill 工具') && snaps['guide-claude-unset.txt'].includes('devkit-design:design-guide'))
expect('注入行不含绝对路径', Object.values(snaps).every((s) => !s.includes(TMP)))

// ---------- 2. Codex 侧 ----------
console.log('\n[2] Codex 宿主：不点名 Skill 工具，仍带入口与档位')
for (const [label, extra, env] of [
  ['PLUGIN_ROOT 非空', {}, { PLUGIN_ROOT: '/x/plugin' }],
  ['入参含 turn_id', { turn_id: 't-1' }, {}],
]) {
  const r = run({ session_id: sid(), cwd: FULL, ...extra }, env)
  expect(`Codex（${label}）注入一行`, r.code === 0 && typeof r.ctx === 'string', r.stdout)
  if (r.ctx) {
    expect(`Codex（${label}）不含 Skill 工具、Agent、AskUserQuestion`,
      !/Skill 工具|`Agent`|AskUserQuestion|devkit-design:design-guide/.test(r.ctx), r.ctx)
    expect(`Codex（${label}）带 design-guide 与档位`, r.ctx.includes('design-guide') && r.ctx.includes('自主档位：全自动'), r.ctx)
  }
}

// ---------- 3. 去重与不注入 ----------
console.log('\n[3] 会话去重与不注入的情形')
{
  const s = sid()
  const a = run({ session_id: s, cwd: PLAIN })
  const b = run({ session_id: s, cwd: PLAIN, prompt: '下一步' })
  expect('同一会话第一条注入', typeof a.ctx === 'string')
  silent('同一会话第二条不再注入', b)
  expect('标记文件在 TMPDIR 下、不在空间里', fs.existsSync(path.join(MARKERS, s)) &&
    !fs.readdirSync(PLAIN).some((f) => f.includes('devkit-design-guide')))
  expect('换一个会话重新注入', typeof run({ session_id: sid(), cwd: PLAIN }).ctx === 'string')
}
{
  const s = sid()
  silent('第一条消息不在空间里：不注入', run({ session_id: s, cwd: OUTSIDE }))
  expect('不在空间里不写标记', !fs.existsSync(path.join(MARKERS, s)))
  expect('同会话之后进了空间：那时注入', typeof run({ session_id: s, cwd: PLAIN }).ctx === 'string')
}
expect('从空间的子目录也能找到空间', typeof run({ session_id: sid(), cwd: path.join(PLAIN, 'design', 'sub') }).ctx === 'string')
{
  const s = sid()
  silent('用户这条消息已点名 design-guide：不注入', run({ session_id: s, cwd: PLAIN, prompt: '/devkit-design:design-guide' }))
  silent('点名过之后同会话也不再注入', run({ session_id: s, cwd: PLAIN }))
}
silent('space.json 的 type 不是 space：不注入', run({ session_id: sid(), cwd: FAKE }))
silent('缺 session_id：不注入', run({ cwd: PLAIN }))
silent('session_id 含路径分隔符：不注入', run({ session_id: '../evil', cwd: PLAIN }))
silent('DEVKIT_DESIGN_GUIDE=off：不注入', run({ session_id: sid(), cwd: PLAIN }, { DEVKIT_DESIGN_GUIDE: 'off' }))
silent('坏 JSON：不输出、退出码 0', run('{not json'))
{
  // 7 天前的旧标记在下次写标记时被清掉
  const old = path.join(MARKERS, 'old-session')
  put(old, 'x\n')
  const t = (Date.now() - 8 * 24 * 3600 * 1000) / 1000
  fs.utimesSync(old, t, t)
  run({ session_id: sid(), cwd: PLAIN })
  expect('超过 7 天的旧标记被清理', !fs.existsSync(old))
}

fs.rmSync(TMP, { recursive: true, force: true })
console.log(`\n通过 ${pass}，失败 ${failures.length}`)
process.exit(failures.length ? 1 : 0)
