#!/usr/bin/env node
// devkit-readable 画图闸（hooks/diagram-gate.js）的回归用例。
//
// 判据两侧都钉住（hook-restraint.md「已存在的 hook 怎么办」第 5 条）：
//   该拦：本会话没调过 diagram-types、args 也没以「图型已定：」开头时调两个出图技能。
//   该放：调过 diagram-types（经 Skill 工具或用户敲 /diagram-types）、args 带前缀、
//         别的技能、别的工具、字段缺失、session_id 不合格式、Codex 宿主、开关关闭。
//
// 每个用例用独立的 TMPDIR，标记文件互不串；用 spawnSync 喂 stdin，不经过 shell。
// 跑法：node plugins/devkit-readable/hooks/tests/diagram-gate.test.js

'use strict'

const { spawnSync } = require('child_process')
const fs = require('fs')
const os = require('os')
const path = require('path')

const HOOK = path.join(__dirname, '..', 'diagram-gate.js')

function sandbox() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'diagram-gate-test-'))
}

function run(payload, tmp, env = {}) {
  const base = { ...process.env }
  delete base.DEVKIT_DIAGRAM_GATE
  delete base.PLUGIN_ROOT
  const r = spawnSync(process.execPath, [HOOK], {
    input: typeof payload === 'string' ? payload : JSON.stringify(payload),
    encoding: 'utf8',
    env: { ...base, TMPDIR: tmp, ...env },
  })
  return { status: r.status, stdout: r.stdout || '', stderr: r.stderr || '' }
}

const SID = 'sess-123'
const skill = (name, args, sid = SID) => ({
  hook_event_name: 'PreToolUse',
  session_id: sid,
  tool_name: 'Skill',
  tool_input: args === undefined ? { skill: name } : { skill: name, args },
})

const passed = (r) => (r.status === 0 && r.stderr === '' ? null : `exit=${r.status} stderr=${r.stderr}`)
const blocked = (r) => {
  if (r.status !== 2) return `exit=${r.status}，期望 2`
  if (!r.stderr.includes('check=diagram-gate')) return 'stderr 缺 check=diagram-gate'
  if (!r.stderr.includes('devkit-readable:diagram-types')) return 'hint 缺第一条出路'
  if (!r.stderr.includes('图型已定：')) return 'hint 缺第二条出路'
  return null
}

const cases = [
  {
    name: '没调过 diagram-types、args 空：拦 svg-diagram',
    run: (t) => run(skill('devkit-readable:svg-diagram'), t),
    check: blocked,
  },
  {
    name: '没调过 diagram-types：拦 excalidraw-diagram（裸名也认）',
    run: (t) => run(skill('excalidraw-diagram', '画一张白板图'), t),
    check: blocked,
  },
  {
    name: 'args 以「图型已定：」开头：放行',
    run: (t) => run(skill('devkit-readable:svg-diagram', '图型已定：时序图。登录流程'), t),
    check: passed,
  },
  {
    name: 'args 前导空白后接前缀：放行',
    run: (t) => run(skill('svg-diagram', '  图型已定：泳道图'), t),
    check: passed,
  },
  {
    name: '前缀不在开头：照拦',
    run: (t) => run(skill('svg-diagram', '画个图，图型已定：泳道图'), t),
    check: blocked,
  },
  {
    name: '先调 diagram-types 再出图：放行',
    run: (t) => {
      const a = run(skill('devkit-readable:diagram-types'), t)
      if (a.status !== 0) return a
      return run(skill('devkit-readable:svg-diagram'), t)
    },
    check: passed,
  },
  {
    name: '标记按会话隔离：别的会话调过不算',
    run: (t) => {
      run(skill('diagram-types', undefined, 'other-session'), t)
      return run(skill('devkit-readable:svg-diagram'), t)
    },
    check: blocked,
  },
  {
    name: '用户敲 /diagram-types（斜杠命令不经 PreToolUse）：补记标记后放行',
    run: (t) => {
      run({ hook_event_name: 'UserPromptSubmit', session_id: SID, prompt: '/devkit-readable:diagram-types 讲审批流程' }, t)
      return run(skill('devkit-readable:excalidraw-diagram'), t)
    },
    check: passed,
  },
  {
    name: '用户提示里只是提到 diagram-types（不在开头）：不记标记',
    run: (t) => {
      run({ hook_event_name: 'UserPromptSubmit', session_id: SID, prompt: '为什么没调 /diagram-types' }, t)
      return run(skill('devkit-readable:svg-diagram'), t)
    },
    check: blocked,
  },
  {
    name: '用户提示事件不输出任何东西',
    run: (t) => run({ hook_event_name: 'UserPromptSubmit', session_id: SID, prompt: '/diagram-types' }, t),
    check: (r) => (r.status === 0 && r.stdout === '' && r.stderr === '' ? null : `exit=${r.status} stdout=${r.stdout}`),
  },
  {
    name: '别的技能：放行',
    run: (t) => run(skill('devkit-readable:show-me'), t),
    check: passed,
  },
  {
    name: '别的工具：放行',
    run: (t) => run({ hook_event_name: 'PreToolUse', session_id: SID, tool_name: 'Bash', tool_input: { command: 'ls' } }, t),
    check: passed,
  },
  {
    name: 'session_id 缺失或含路径字符：放行（fail open）',
    run: (t) => {
      const a = run(skill('svg-diagram', undefined, ''), t)
      if (a.status !== 0) return a
      return run(skill('svg-diagram', undefined, '../etc'), t)
    },
    check: passed,
  },
  {
    name: 'tool_input 缺失：放行',
    run: (t) => run({ hook_event_name: 'PreToolUse', session_id: SID, tool_name: 'Skill' }, t),
    check: passed,
  },
  {
    name: '畸形 JSON：放行',
    run: (t) => run('{not json', t),
    check: passed,
  },
  {
    name: 'Codex 宿主（PLUGIN_ROOT 非空）：放行',
    run: (t) => run(skill('svg-diagram'), t, { PLUGIN_ROOT: '/x' }),
    check: passed,
  },
  {
    name: '开关 DEVKIT_DIAGRAM_GATE=off：放行',
    run: (t) => run(skill('svg-diagram'), t, { DEVKIT_DIAGRAM_GATE: 'off' }),
    check: passed,
  },
]

let failed = 0
for (const c of cases) {
  const err = c.check(c.run(sandbox()))
  if (err) {
    failed += 1
    console.log(`FAIL  ${c.name}\n      ${err}`)
  } else {
    console.log(`ok    ${c.name}`)
  }
}
console.log(`\n${cases.length - failed}/${cases.length} passed`)
process.exit(failed === 0 ? 0 : 1)
