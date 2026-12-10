#!/usr/bin/env node
// devkit-readable 洞察框注入（hooks/insight.js）的回归用例。
//
// 守两件事：
//   1. 开关：DEVKIT_INSIGHT=0 / off / false 时不注入；未设置或设成别的值时照常注入
//      （并入前靠启停 devkit-insight 整个插件开关，用户本机原本启用，所以默认开）。
//   2. 事件名：只回声 SessionStart；入参是别的事件时静默退出，不回声来路不明的字符串。
//
// 用 spawnSync 直接把 JSON 喂给子进程 stdin，不经过 shell。
// 跑法：node plugins/devkit-readable/hooks/tests/insight.test.js

'use strict'

const { spawnSync } = require('child_process')
const path = require('path')

const HOOK = path.join(__dirname, '..', 'insight.js')

function run(payload, env = {}) {
  const base = { ...process.env }
  delete base.DEVKIT_INSIGHT
  const r = spawnSync(process.execPath, [HOOK], {
    input: typeof payload === 'string' ? payload : JSON.stringify(payload),
    encoding: 'utf8',
    env: { ...base, ...env },
  })
  return { status: r.status, stdout: (r.stdout || '').trim() }
}

const injected = (r) => {
  if (r.status !== 0) return `exit=${r.status}`
  const d = JSON.parse(r.stdout)
  if (d.hookSpecificOutput.hookEventName !== 'SessionStart') return '事件名不是 SessionStart'
  return d.hookSpecificOutput.additionalContext.includes('★ Insight') ? null : '注入正文缺洞察框格式'
}
const silent = (r) => (r.status === 0 && r.stdout === '' ? null : `exit=${r.status} stdout=${r.stdout}`)

const cases = [
  { name: '未设置 DEVKIT_INSIGHT：默认注入', run: () => run({ hook_event_name: 'SessionStart' }), check: injected },
  { name: 'DEVKIT_INSIGHT=1：注入', run: () => run({ hook_event_name: 'SessionStart' }, { DEVKIT_INSIGHT: '1' }), check: injected },
  { name: 'DEVKIT_INSIGHT=0：不注入', run: () => run({ hook_event_name: 'SessionStart' }, { DEVKIT_INSIGHT: '0' }), check: silent },
  { name: 'DEVKIT_INSIGHT=off：不注入', run: () => run({ hook_event_name: 'SessionStart' }, { DEVKIT_INSIGHT: 'off' }), check: silent },
  { name: 'DEVKIT_INSIGHT=FALSE：大小写不敏感，不注入', run: () => run({ hook_event_name: 'SessionStart' }, { DEVKIT_INSIGHT: 'FALSE' }), check: silent },
  { name: '空 stdin：按 SessionStart 处理并注入', run: () => run(''), check: injected },
  { name: '入参是别的事件：静默退出', run: () => run({ hook_event_name: 'UserPromptSubmit' }), check: silent },
]

let failed = 0
for (const c of cases) {
  const err = c.check(c.run())
  if (err) {
    failed += 1
    console.log(`FAIL  ${c.name}\n      ${err}`)
  } else {
    console.log(`ok    ${c.name}`)
  }
}
console.log(`\n${cases.length - failed}/${cases.length} passed`)
process.exit(failed === 0 ? 0 : 1)
