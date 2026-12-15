#!/usr/bin/env node
// devkit-tool session-start.js 的宿主分流用例（加 Codex 分支时加）。
//
// 守两件事：
//   1. Claude Code 宿主下：context/session-start.md 与 context/doc-format.md 各去首尾空白、
//      空一行拼接，整段作为 additionalContext，事件名回声 SessionStart。
//   2. Codex 宿主（环境变量 PLUGIN_ROOT 非空，或入参含 turn_id）下只注入 doc-format.md——
//      session-start.md 讲的是 ListAgents / SendMessage 跨会话通信，Codex 没有这些工具。
// 跑法：node plugins/devkit-tool/hooks/tests/session-start-host.js

'use strict'

const { spawnSync } = require('child_process')
const fs = require('fs')
const path = require('path')

const HOOK = path.join(__dirname, '..', 'session-start.js')
const ctx = (n) => fs.readFileSync(path.join(__dirname, '..', '..', 'context', n), 'utf8').trim()
const COMMS = ctx('session-start.md')
const DOC = ctx('doc-format.md')
const BODY = `${COMMS}\n\n${DOC}`

function run(input, env = {}) {
  const base = { ...process.env }
  delete base.PLUGIN_ROOT
  const r = spawnSync(process.execPath, [HOOK], { input, encoding: 'utf8', env: { ...base, ...env } })
  return { status: r.status, stdout: r.stdout || '' }
}

const out = (text) => JSON.stringify({ hookSpecificOutput: { hookEventName: 'SessionStart', additionalContext: text } }) + '\n'
const WANT = out(BODY)
const WANT_CODEX = out(DOC)

const cases = [
  ['Claude · 入参 SessionStart：整段注入，逐字节一致', () => run('{"hook_event_name":"SessionStart","source":"startup"}').stdout === WANT],
  ['Claude · 入参为空：按 SessionStart 注入', () => run('').stdout === WANT],
  ['Claude · 入参是别的事件：静默', () => run('{"hook_event_name":"UserPromptSubmit"}').stdout === ''],
  ['Claude · CLAUDE_PLUGIN_ROOT 单独存在不算 Codex', () => run('{"hook_event_name":"SessionStart"}', { CLAUDE_PLUGIN_ROOT: '/x' }).stdout === WANT],
  ['Codex · PLUGIN_ROOT 非空：只注入文档格式', () => { const r = run('{"hook_event_name":"SessionStart"}', { PLUGIN_ROOT: '/x' }); return r.status === 0 && r.stdout === WANT_CODEX }],
  ['Codex · 入参含 turn_id：只注入文档格式', () => { const r = run('{"hook_event_name":"SessionStart","turn_id":"t-1"}'); return r.status === 0 && r.stdout === WANT_CODEX && !r.stdout.includes('ListAgents') }],
  ['两个宿主都能读到网页设计入口', () => DOC.includes('references/web.md') && DOC.includes('公开发布的互动式网页')],
  ['Claude · 注入里含文档格式规则', () => run('{"hook_event_name":"SessionStart"}').stdout.includes('单文件 HTML')],
]

let failed = 0
for (const [name, check] of cases) {
  const ok = check()
  if (!ok) failed += 1
  console.log(`${ok ? 'ok  ' : 'FAIL'}  ${name}`)
}
console.log(`\n${cases.length - failed}/${cases.length} passed`)
process.exit(failed === 0 ? 0 : 1)
