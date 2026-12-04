// bare-values.js — 回合末裸值审查（4.40.0）的输入准备：取本轮写出的文档与发出的消息
//
// 裸值审查（stop-audit-bare-prompt.txt）覆盖三个面：最后一条回复、本轮写出的文档、本轮发出的消息。
// 其余四路判定输入里，工具调用只剩 300 字摘要，Write 只剩 file_path，看不到文档正文；本模块把
// 后两个面的正文拼成一段文本，只填进裸值那一路提示词的 $TURN_OUTPUTS，不动四路共用的判定输入形态
// （离线评测数据依赖那个形态）。
//
// 文档：本轮 Write / Edit / MultiEdit 过、扩展名属于 DOC_EXT 的文件。Write 过的读磁盘当前内容；只 Edit 过的
//       只取本轮写入的片段（new_string），不读全文——改长文档中段一行时，全文截断会把本轮写的那行截掉，
//       审查反而去挑本轮没碰过的旧段落。
// 消息：本轮 Bash 调用里经 dws 发出消息、邮件、DING 的命令原文（isSendCommand）。消息在 Stop 时已经发出，
//       审查只能报告，不能拦下；提示词据此要求助手告诉用户哪条消息有裸值、由用户决定要不要补发更正。
//       子代理（isSidechain）写的文档与发的消息不在这里，审不到。
// 两类合计不超过 BUDGET 字，单个文档不超过 DOC_CUT 字；超出的截断并标注。

'use strict'

const fs = require('fs')
const path = require('path')

const DOC_EXT = /\.(md|markdown|txt|html?)$/i
// dws 里真正发出内容的子命令（2026-12-04 按 dws chat / chat message / mail message / ding 的 --help 核对）。
// 读命令（list、search、+chat-messages 等）不算；带 --dry-run 的不算。
const SEND_VERB = /^\+?(send[\w-]*|messages-send[\w-]*|messages-reply|dm|broadcast|reply|reply-all|forward|combine-forward|edit)$/
const DOC_CUT = 3000
const MSG_CUT = 1500
const BUDGET = 9000

function rowsOf(raw) {
  const rows = []
  for (const ln of raw.split('\n')) {
    if (!ln.trim()) continue
    try { rows.push(JSON.parse(ln)) } catch { /* 跳过损坏行 */ }
  }
  return rows
}

// 一条 Bash 命令里，是否有某个以 dws 开头的命令片段带发送子命令。先去掉引号里的文字（消息正文里的
// 「send」不算），再按 && || ; | 换行切片段。
function isSendCommand(cmd) {
  const bare = cmd.replace(/'[^']*'|"(?:[^"\\]|\\.)*"/g, ' ')
  for (const seg of bare.split(/&&|\|\||[;|\n]/)) {
    const t = seg.trim().split(/\s+/)
    const i = t.indexOf('dws')
    if (i < 0 || t.includes('--dry-run')) continue
    if (t.slice(i + 1).some((x) => SEND_VERB.test(x))) return true
  }
  return false
}

function clip(s, n) {
  return s.length <= n ? s : s.slice(0, n) + `\n[…后面 ${s.length - n} 字已截断…]`
}

// 返回 { docs: [{ file, text }], messages: [string] }。轮起点判定与 stop-audit.js 的 userPromptText 一致。
function turnOutputs(raw, userPromptText) {
  const rows = rowsOf(raw)
  let start = -1
  for (let i = rows.length - 1; i >= 0; i--) {
    if (userPromptText(rows[i]) != null) { start = i; break }
  }
  const docs = []
  const messages = []
  if (start < 0) return { docs, messages }
  const files = [] // [{ file, whole, edits: [] }]，按首次出现排序
  const entry = (p) => {
    let e = files.find((x) => x.file === p)
    if (!e) { e = { file: p, whole: false, edits: [] }; files.push(e) }
    return e
  }
  for (const row of rows.slice(start + 1)) {
    if (row.isSidechain || row.type !== 'assistant') continue
    const c = row.message && row.message.content
    if (!Array.isArray(c)) continue
    for (const b of c) {
      if (!b || b.type !== 'tool_use') continue
      const inp = b.input || {}
      if (/^(Write|Edit|MultiEdit)$/.test(b.name) && typeof inp.file_path === 'string' && DOC_EXT.test(inp.file_path)) {
        const e = entry(path.resolve(inp.file_path))
        if (b.name === 'Write') e.whole = true
        else if (b.name === 'Edit' && typeof inp.new_string === 'string') e.edits.push(inp.new_string)
        else if (b.name === 'MultiEdit' && Array.isArray(inp.edits)) for (const x of inp.edits) if (x && typeof x.new_string === 'string') e.edits.push(x.new_string)
      } else if (b.name === 'Bash' && typeof inp.command === 'string' && isSendCommand(inp.command)) {
        messages.push(clip(inp.command, MSG_CUT))
      }
    }
  }
  for (const f of files) {
    if (f.whole) {
      let text
      try { text = fs.readFileSync(f.file, 'utf8') } catch { continue }
      docs.push({ file: f.file, part: '全文', text: clip(text, DOC_CUT) })
    } else if (f.edits.length) {
      docs.push({ file: f.file, part: '本轮改动片段', text: clip(f.edits.join('\n[…]\n'), DOC_CUT) })
    }
  }
  return { docs, messages }
}

// 拼成填进 $TURN_OUTPUTS 的文本；两类都没有时返回固定的一句。
function turnOutputsText(out) {
  if (!out || (!out.docs.length && !out.messages.length)) return '（本轮没有写文档，也没有发消息）'
  const parts = []
  let budget = BUDGET
  for (const d of out.docs) {
    const s = `[本轮写出的文档 ${d.file}（${d.part}）]\n${d.text}`
    if (budget - s.length < 0) { parts.push(`[…其余文档超出 ${BUDGET} 字预算，未审…]`); break }
    budget -= s.length
    parts.push(s)
  }
  for (const m of out.messages) {
    const s = `[本轮发出的消息（命令原文）]\n${m}`
    if (budget - s.length < 0) { parts.push(`[…其余消息超出 ${BUDGET} 字预算，未审…]`); break }
    budget -= s.length
    parts.push(s)
  }
  return parts.join('\n\n')
}

module.exports = { turnOutputs, turnOutputsText, isSendCommand, DOC_EXT, SEND_VERB }
