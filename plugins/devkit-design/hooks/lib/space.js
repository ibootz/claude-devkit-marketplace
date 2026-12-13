// space.js — guard-records.js 与 guard-snapshot.js 共用：读入参、定位设计空间、输出决定。
//
// 【定位口径】与 scripts/dd/store.py 的 find_root 一致：从目标文件所在目录向上找 space.json，
// 第一个解析得出且 type === 'space' 的就是空间根（嵌套时取最近的一层）。
// 目标路径相对时按入参 cwd 解析；对「最近的已存在祖先」取 realpath（native 版，大小写不敏感的卷上
// 会还原成磁盘上的真实大小写）再拼回剩余段，这样 macOS 的 /tmp → /private/tmp、经符号链接进入的路径、
// Records/ 这类大小写变体都与空间根同口径比较。段名预筛也在 realpath 之后做。
//
// 【区段判定】只看目标相对空间根的第一段（records / snapshots / handoffs），不做子串匹配，
// 所以 design/records/x.md 不算 records/。

'use strict'

const fs = require('fs')
const path = require('path')

const SPACE_FILE = 'space.json'
const PLUGIN_ROOT = path.resolve(__dirname, '..', '..')
const DD_PY = path.join(PLUGIN_ROOT, 'scripts', 'dd.py')

function isOff() {
  const v = (process.env.DEVKIT_DESIGN_GUARD || '').toLowerCase()
  return v === 'off' || v === '0' || v === 'false'
}

// 与本仓其它插件同一判据：PLUGIN_ROOT 非空或入参含 turn_id → Codex
function isCodex(payload) {
  return Boolean(process.env.PLUGIN_ROOT) ||
    Boolean(payload && Object.prototype.hasOwnProperty.call(payload, 'turn_id'))
}

// 故障放行：stderr 只写固定文案加原因类别，不转发异常原文（JSON.parse 的报错会带输入片段）
function failOpen(hook, reason) {
  process.stderr.write(`[devkit-design ${hook}] 放行：${reason}\n`)
  process.exit(0)
}

function readPayload(hook) {
  let raw
  try {
    raw = fs.readFileSync(0, 'utf8')
  } catch {
    failOpen(hook, '读不到 stdin')
  }
  let payload
  try {
    payload = JSON.parse(raw)
  } catch {
    failOpen(hook, '入参不是合法 JSON')
  }
  if (!payload || typeof payload !== 'object') failOpen(hook, '入参不是 JSON 对象')
  return payload
}

function targetPath(payload) {
  const input = payload.tool_input
  if (!input || typeof input !== 'object') return null
  const p = payload.tool_name === 'NotebookEdit' ? input.notebook_path : input.file_path
  if (typeof p !== 'string' || !p) return null
  const base = typeof payload.cwd === 'string' && payload.cwd ? payload.cwd : process.cwd()
  return path.resolve(base, p)
}

function realish(abs) {
  const rest = []
  let cur = abs
  for (;;) {
    try {
      return path.join(fs.realpathSync.native(cur), ...rest)
    } catch {
      const parent = path.dirname(cur)
      if (parent === cur) return abs
      rest.unshift(path.basename(cur))
      cur = parent
    }
  }
}

function isSpaceFile(p) {
  try {
    const obj = JSON.parse(fs.readFileSync(p, 'utf8'))
    return Boolean(obj) && obj.type === 'space'
  } catch {
    return false
  }
}

function findRoot(startDir) {
  let d = startDir
  for (;;) {
    if (isSpaceFile(path.join(d, SPACE_FILE))) return d
    const parent = path.dirname(d)
    if (parent === d) return null
    d = parent
  }
}

// 返回 { root, rel, parts, abs } 或 null（不在任何设计空间内）。
// sections：只关心的第一段名单；realpath 之后的路径里根本不含这些段名时直接返回 null，免得每次 Write 都向上读盘。
function locate(payload, sections) {
  const raw = targetPath(payload)
  if (!raw) return null
  const abs = realish(raw)
  if (!abs.split(path.sep).some((s) => sections.includes(s))) return null
  const root = findRoot(path.dirname(abs))
  if (!root) return null
  const rel = path.relative(root, abs)
  const parts = rel.split(path.sep)
  if (!sections.includes(parts[0])) return null
  return { root, rel: parts.join('/'), parts, abs }
}

function decide(decision, reason) {
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: 'PreToolUse',
      permissionDecision: decision,
      permissionDecisionReason: reason,
    },
  }) + '\n')
  process.exit(0)
}

module.exports = { DD_PY, isOff, isCodex, failOpen, readPayload, locate, decide }
