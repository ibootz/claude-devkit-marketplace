// guide-entry.js — UserPromptSubmit：会话第一条用户消息落在设计空间里时，注入一行「先进入 design-guide」（07 §21 Q3-a、08 §24 Q7-a）
//
// 【做什么】从入参 cwd（缺省用进程 cwd）向上找 type=space 的 space.json（口径同 lib/space.js 的 findRoot：取最近的一层）。
// 找到且本会话还没注入过，就输出一条 additionalContext：空间标题与 ID、当前自主档位、先进入 design-guide。
// 档位直接读 space.json 的 autonomy，取值不在「引导 / 推进 / 全自动」里（含没写、写坏）按「引导」算，
// 与 scripts/dd/validate.py 的 autonomy_of 同口径；不起 Python 子进程，免得每条消息多等几百毫秒。
//
// 【会话去重】标记文件 <os.tmpdir()>/devkit-design-guide/<session_id>，只在真正注入（或用户这条消息已经点名 design-guide）时写；
// 之后同一 session_id 一律不再注入。session_id 不合 /^[A-Za-z0-9_-]{1,128}$/（含缺失）时不注入：没法去重，宁可不提示，
// 也不每条消息都提示（skill 的 when_to_use 仍覆盖会话开始）。不用 turn_id：它每轮都变。标记写在临时目录，不写进设计空间。
// 第一条消息不在设计空间里时不写标记：同一会话之后进了空间，那时的第一条消息再提示。
// 写标记时顺手删掉 7 天以前的旧标记（失败就算了）。
//
// 【宿主分流】判据与本插件其它 hook 相同（lib/space.js 的 isCodex：环境变量 PLUGIN_ROOT 非空或入参含 turn_id → Codex）。
// Claude Code 侧点名「用 Skill 工具调 devkit-design:design-guide」，逐字由 tests/golden/ 下的快照钉住；
// Codex 侧不点名 Skill 工具，只写「先按 design-guide 这个 skill 执行」（仓库 Agents.md「注入类 hook」一条）。
//
// 【失灵】入参读不到、不是 JSON、找不到空间、标记目录写不了：一律不输出、退出码 0，不打断用户提交。
// Opt-out：DEVKIT_DESIGN_GUIDE=off（或 0 / false）。与两道闸的 DEVKIT_DESIGN_GUARD 分开：关提示不该连带关掉记录与快照保护。
// 输入：stdin 的 UserPromptSubmit JSON（session_id、cwd、prompt，Codex 另有 turn_id）。
// 输出：要注入时 stdout 一条 {"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"…"}}。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const { findRoot, realish, isCodex, SPACE_FILE } = require('./lib/space')

const SESSION_ID = /^[A-Za-z0-9_-]{1,128}$/
const LEVELS = ['引导', '推进', '全自动']
const DEFAULT_LEVEL = '引导'
const MARKER_TTL_MS = 7 * 24 * 3600 * 1000
const TITLE_MAX = 60

function quit() {
  process.exit(0)
}

function isOff() {
  const v = (process.env.DEVKIT_DESIGN_GUIDE || '').toLowerCase()
  return v === 'off' || v === '0' || v === 'false'
}

function markerDir() {
  return path.join(os.tmpdir(), 'devkit-design-guide')
}

function hasMarker(sid) {
  try {
    return fs.statSync(path.join(markerDir(), sid)).isFile()
  } catch {
    return false
  }
}

function writeMarker(sid) {
  const dir = markerDir()
  try {
    fs.mkdirSync(dir, { recursive: true })
    fs.writeFileSync(path.join(dir, sid), new Date().toISOString() + '\n')
  } catch {
    return false
  }
  try {
    const now = Date.now()
    for (const f of fs.readdirSync(dir)) {
      const p = path.join(dir, f)
      try {
        if (now - fs.statSync(p).mtimeMs > MARKER_TTL_MS) fs.unlinkSync(p)
      } catch { /* 别的会话正在写或已删，跳过 */ }
    }
  } catch { /* 清理失败不影响本次 */ }
  return true
}

function readSpace(root) {
  try {
    return JSON.parse(fs.readFileSync(path.join(root, SPACE_FILE), 'utf8'))
  } catch {
    return null
  }
}

function oneLine(s, max) {
  const t = String(s || '').replace(/\s+/g, ' ').trim()
  return t.length > max ? t.slice(0, max) + '…' : t
}

function buildLine(sp, codex) {
  const title = oneLine(sp.title, TITLE_MAX) || '未命名'
  const id = oneLine(sp.id, 20) || '名称未查到'
  const raw = sp.autonomy
  const level = LEVELS.includes(raw) ? raw : DEFAULT_LEVEL
  const note = raw === undefined ? '（space.json 未设，按缺省）' : (LEVELS.includes(raw) ? '' : '（取值无效，按缺省）')
  const head = `[devkit-design] 当前目录在设计空间「${title}」(${id}) 内，自主档位：${level}${note}。`
  const act = codex
    ? '先按 design-guide 这个 skill 进入引导入口，再按它处理用户这条消息。'
    : '先用 Skill 工具调 devkit-design:design-guide 进入引导入口，再按它处理用户这条消息。'
  return head + act
}

function main() {
  if (isOff()) quit()
  let payload
  try {
    payload = JSON.parse(fs.readFileSync(0, 'utf8'))
  } catch {
    quit()
  }
  if (!payload || typeof payload !== 'object') quit()
  const sid = typeof payload.session_id === 'string' ? payload.session_id : ''
  if (!SESSION_ID.test(sid)) quit()
  if (hasMarker(sid)) quit()

  const cwd = typeof payload.cwd === 'string' && payload.cwd ? payload.cwd : process.cwd()
  const root = findRoot(realish(path.resolve(cwd)))
  if (!root) quit()
  const sp = readSpace(root)
  if (!sp) quit()

  const prompt = typeof payload.prompt === 'string' ? payload.prompt : ''
  if (/design-guide/.test(prompt)) {
    writeMarker(sid)
    quit()
  }
  if (!writeMarker(sid)) quit()  // 记不住就不注入，免得之后每条消息都注入
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: { hookEventName: 'UserPromptSubmit', additionalContext: buildLine(sp, isCodex(payload)) },
  }) + '\n')
  quit()
}

main()
