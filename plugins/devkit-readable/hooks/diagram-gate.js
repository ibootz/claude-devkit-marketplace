// diagram-gate.js — 画图闸：调 svg-diagram / excalidraw-diagram 前要求本会话先定过图型
//
// 挂两处：
//   PreToolUse(Skill)   调 diagram-types 时记一个会话标记；调两个出图技能时查标记，
//                       没有标记、args 也没声明图型已定时拦下（exit 2，stderr 喂回 AI）。
//   UserPromptSubmit    用户自己敲 `/diagram-types` 时也记标记——斜杠命令不经过 PreToolUse。
//
// 【为什么要这道闸】
// 用户 2026-12-10 拍板（plugin-slim 决定记录 Q10=a）：diagram-types 从未被调用过，出图时
// 直接默认画成架构图 / 流程图，错过了更贴切的图型。show-me 正文里「先调 diagram-types」
// 是软约束，实测没人照做，所以在出图那一刻加一道机械检查。
//
// 【已实测的事实（Claude Code 2.1.340，2026-12-10，临时插件 + claude -p --plugin-dir）】
//   1. PreToolUse matcher "Skill" 会触发；tool_input 的字段是 `skill`（如 "probeplug:probe-skill"）
//      与 `args`（字符串；调用时没给参数则整个字段缺失）。
//   2. 用户敲 `/插件:技能 参数` 或 `/技能 参数` 只触发 UserPromptSubmit（prompt 字段是原文），
//      不经过 PreToolUse(Skill)。所以用户直接敲 `/svg-diagram` 不受本闸约束——用户点名出图，
//      不需要拦；而用户敲 `/diagram-types` 要在 UserPromptSubmit 里补记标记，否则之后 AI 调
//      出图技能会被误拦。
//   3. 子代理里的 PreToolUse 带的 session_id 与主会话相同（另带 agent_id），所以主会话定过
//      图型、子代理出图（或反过来）都认。
//   4. exit 2 时 stderr 原文作为工具错误回给模型（子代理里同样），模型能读到 hint。
//
// 【hook-restraint.md 六问】
//   0. 事件：PreToolUse 的 exit 2 能真正拦下这次 Skill 调用。
//   1. 确定字段：tool_input.skill 与闭合集合逐字比较；tool_input.args 是否以「图型已定：」开头；
//      会话标记文件是否存在（文件名取 session_id，锚定正则校验）。不读 transcript。
//   2. 假阳性：本会话定过图型但标记写失败（临时目录不可写）、或在本闸装上之前就调过
//      diagram-types。两者都由 args 出口一次绕过，hint 里给了可照抄的写法。
//   3. 假阴性：args 写「图型已定：」却没真的选过图型——这是声明式出口，有意留给「用户已点名
//      图型」「show-me 文本视图已对上」这类正当情形，不是漏洞。
//   4. 一次改对：hint 给出两条可照抄的出路（先调 diagram-types，或 args 带前缀重调）。
//   5. 失灵：payload 字段缺失、session_id 不合格式、Codex 宿主、开关关闭时一律放行（fail open）；
//      标记读写失败按「没有标记」处理，仍有 args 出口，不会永久拒绝。
//
// Opt-out: DEVKIT_DIAGRAM_GATE=off（或 0 / false）整道闸不查。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')

const TYPES_SKILLS = new Set(['devkit-readable:diagram-types', 'diagram-types'])
const DRAW_SKILLS = new Set([
  'devkit-readable:svg-diagram', 'svg-diagram',
  'devkit-readable:excalidraw-diagram', 'excalidraw-diagram',
])
const DECLARED_PREFIX = '图型已定：'
const SLASH_TYPES = /^\s*\/(devkit-readable:)?diagram-types(\s|$)/
const SESSION_ID = /^[A-Za-z0-9_-]{1,128}$/
const MARKER_DIR = path.join(os.tmpdir(), 'devkit-readable-diagram-gate')

function isOff(v) {
  const flag = (v || '').toLowerCase()
  return flag === 'off' || flag === '0' || flag === 'false'
}

// 与 clickable-paths.js 同一判据：Codex 下没有 Skill 工具这条路径，整道闸不查。
function isCodex(env, payload) {
  return Boolean(env.PLUGIN_ROOT) || Boolean(payload && Object.prototype.hasOwnProperty.call(payload, 'turn_id'))
}

function markerPath(sessionId) {
  return path.join(MARKER_DIR, sessionId)
}

function writeMarker(sessionId) {
  try {
    fs.mkdirSync(MARKER_DIR, { recursive: true })
    fs.writeFileSync(markerPath(sessionId), new Date().toISOString() + '\n')
  } catch {
    /* 写不了就算了：之后调出图技能时仍可走 args 出口 */
  }
}

function hasMarker(sessionId) {
  try {
    return fs.statSync(markerPath(sessionId)).isFile()
  } catch {
    return false
  }
}

function deny(skill) {
  process.stderr.write(
    `[L1-BLOCKER] tool=Skill check=diagram-gate ` +
      `finding="调 ${skill} 出图前，本会话还没调过 devkit-readable:diagram-types 定图型" ` +
      `hint="二选一后重调：① 先调 Skill devkit-readable:diagram-types 选定最贴切的图型，再原样重调 ${skill}；` +
      `② 图型已经定了（用户点名了图型，或定图型那一步在别的会话里做过），重调 ${skill} 时 args 以「${DECLARED_PREFIX}」开头、` +
      `后接图型名与要画的内容，如 args=\\"${DECLARED_PREFIX}时序图。登录流程的四个参与方……\\""\n`,
  )
  process.exit(2)
}

function main() {
  if (isOff(process.env.DEVKIT_DIAGRAM_GATE)) process.exit(0)

  let payload
  try {
    payload = JSON.parse(fs.readFileSync(0, 'utf8'))
  } catch {
    process.exit(0)
  }
  if (!payload || typeof payload !== 'object') process.exit(0)
  if (isCodex(process.env, payload)) process.exit(0)

  const sessionId = typeof payload.session_id === 'string' ? payload.session_id : ''
  if (!SESSION_ID.test(sessionId)) process.exit(0)

  if (payload.hook_event_name === 'UserPromptSubmit') {
    if (typeof payload.prompt === 'string' && SLASH_TYPES.test(payload.prompt)) writeMarker(sessionId)
    process.exit(0)
  }

  if (payload.hook_event_name !== 'PreToolUse' || payload.tool_name !== 'Skill') process.exit(0)
  const input = payload.tool_input || {}
  const skill = typeof input.skill === 'string' ? input.skill.trim() : ''

  if (TYPES_SKILLS.has(skill)) {
    writeMarker(sessionId)
    process.exit(0)
  }
  if (!DRAW_SKILLS.has(skill)) process.exit(0)

  const args = typeof input.args === 'string' ? input.args.trimStart() : ''
  if (args.startsWith(DECLARED_PREFIX)) process.exit(0)
  if (hasMarker(sessionId)) process.exit(0)
  deny(skill)
}

main()
