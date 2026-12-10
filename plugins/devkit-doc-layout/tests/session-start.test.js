#!/usr/bin/env node
// session-start.js 的回归用例：两个宿主都注入同一份短规则；别的事件名静默退出。
// 跑法：node plugins/devkit-doc-layout/tests/session-start.test.js

'use strict'

const fs = require('fs')
const path = require('path')
const { spawnSync } = require('child_process')

const HOOK = path.join(__dirname, '..', 'hooks', 'session-start.js')
const BODY = fs.readFileSync(path.join(__dirname, '..', 'context', 'session-start.md'), 'utf8').trim()
let failed = 0

function run(input, env) {
  const r = spawnSync(process.execPath, [HOOK], {
    input,
    env: Object.assign({}, process.env, { PLUGIN_ROOT: '' }, env || {}),
    encoding: 'utf8',
  })
  return r
}

function expect(label, ok, detail) {
  if (ok) {
    console.log(`  PASS  ${label}`)
  } else {
    console.log(`  FAIL  ${label}\n${detail || ''}`)
    failed++
  }
}

function injected(r) {
  try {
    const o = JSON.parse(r.stdout)
    return o.hookSpecificOutput.hookEventName === 'SessionStart' && o.hookSpecificOutput.additionalContext === BODY
  } catch (_) {
    return false
  }
}

let r = run(JSON.stringify({ hook_event_name: 'SessionStart', source: 'startup' }))
expect('Claude Code：注入短规则全文', r.status === 0 && injected(r), r.stdout + r.stderr)

r = run(JSON.stringify({ hook_event_name: 'SessionStart', turn_id: 't1' }), { PLUGIN_ROOT: '/x' })
expect('Codex：同样注入', r.status === 0 && injected(r), r.stdout + r.stderr)

r = run('not json')
expect('入参读不出：按 SessionStart 注入', r.status === 0 && injected(r), r.stdout + r.stderr)

r = run(JSON.stringify({ hook_event_name: 'UserPromptSubmit' }))
expect('别的事件：静默退出', r.status === 0 && r.stdout === '', r.stdout + r.stderr)

console.log(failed ? `\n失败 ${failed} 条` : '\n全部通过')
process.exit(failed ? 1 : 0)
