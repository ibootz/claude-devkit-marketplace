// hedge-markers.js — 回合末「没查清标记」机械核对（5.2.0）
// 5.3.0 起本文件只负责挑命中行：stop-audit.js 再交模型逐行语义复核、剔除误命中后才打回（见该文件 3g）。
//
// 【为什么有它】用户 2026-12-17 要求：回复里不许再出现「我未复核」「没核实」「推断」这类没查清的标记，
// 严格用代码判定。5.1.0 只用正则挑句子、交给出处那路的模型逐句判，实测 12-16～12-17 两天 113 轮里
// 66 轮的最后一条回复仍带标记：旧词表漏词 20 轮（我没有复核、没有核对、未证实、未实测……）、
// 模型判放行 26 轮（它认「转述，未复核」等出口）、打回后的重写不再审 21 轮、只在引号里 5 轮。
// 所以这里改为脚本直接判、直接打回，重写之后也再审（熔断见 MAX_BLOCKS）。
//
// 【判据】只认两类字面形态，都是闭集：
//   1. 否定或待办 + 核查动词：未 / 没 / 没有 / 还没 / 尚未 / 未经 / 无法 / 不能 …… + （逐条 / 亲手 / 重新 …）+
//      核实 / 复核 / 核对 / 确认 / 验证 / 证实 / 实测 / 查证 / 查清 / 复现 / 查；待核实 / 待验证 ……
//   2. 推测类词：推测、猜测、推断、大概率、不确定（「不确定性」「残余不确定」除外）。
// 「可能是 / 应该是 / 估计 / 待确认」这类软词误伤太多，仍交出处那路的模型判（stop-audit.js 的 HEDGE_RE）。
// 不收「审核 / 审查」：两天里「待审核」8 处全是业务状态名（如枚举「员工已填写待审核」），
// 「未经审查」是直发模式按规定写的披露。
//
// 【不算命中】
//   - 代码块、行内代码、「」“”"" 引号内、> 引用行里的词：讨论这些词本身时放进反引号；
//   - 主语是用户或第三方：你 / 您 / 用户 / 对方 / 他 / 她 / 们 紧挨在否定词前（「你没确认」）；
//   - 「查到 / 查出 / 查成 / 查询 / 查得 / 验证码 / 复现出」：查过了、没结果，是结论不是标记；
//   - 整行三种出口：含「【查不了】」且含「需要」（写明卡在哪、要谁做什么）；
//     含「【续查中】」且本轮确有 Agent 调用；含「错因 / 错在 / 写错 / 更正 / 原说 / 实为」（更正块里讲当初为什么错）；
//     含 devkit-design 的假设编号 AS-XXXX（「未验证」是登记假设的正式状态）。
//
// 【失灵时】transcript 读不到时只按回复判、不认【续查中】出口；本轮已被本核对打回 MAX_BLOCKS 次后放行。

'use strict'

const HEADER = '回合末标记核对'
const MAX_BLOCKS = 2
const MAX_LIST = 40
const CUT = 120

const NEG = '(?<![你您户方他她们])(?:未经|未曾|未能|没能|无法|没法|不能|还没有|还没|没有|尚未|并未|仍未|暂未|都没|均未|未|没)'
const ADV = '(?:逐条|逐行|逐一|逐个|一一|亲手|亲自|自己|重新|再|去|实际|真正|直接|当场|人工|经过|在环境里)?'
const VERB = '(?:核实|复核|核对|确认|验证(?!码)|证实|实测|亲测|查证|查清|细查|重查|复现(?!出)|查(?![到出成询得]))'
// 更正块里讲当初为什么错（3.13）：「错因」「错在」「写错」「更正」「原说 / 实为」
const RETRO_RE = /错因|错在|写错|更正|原说|实为/
// devkit-design 登记过的假设（AS-XXXX）：「未验证」是它的正式状态，不是没查清的结论
const ASSUMPTION_RE = /\bAS-[A-Z0-9]{4}\b/
const MARKER_RE = new RegExp(
  NEG + ADV + VERB +
  '|待(?:核实|复核|核对|验证|证实|实测|查证|查清)' +
  '|推测|猜测|推断|大概率|(?<!残余)不确定(?!性)',
  'g',
)

// 去掉不算命中的片段，保留行结构（行号对得上原文）。
function stripForScan(text) {
  return String(text || '')
    .replace(/```[\s\S]*?```/g, (m) => m.replace(/[^\n]/g, ' '))
    .replace(/`[^`\n]*`/g, ' ')
    .replace(/「[^」\n]*」|“[^”\n]*”|"[^"\n]*"/g, ' ')
    .split('\n')
    .map((l) => (/^\s*>/.test(l) ? '' : l))
}

function lineExempt(line, hasAgent) {
  if (line.includes('【查不了】') && line.includes('需要')) return true
  if (line.includes('【续查中】') && hasAgent) return true
  if (RETRO_RE.test(line)) return true
  return ASSUMPTION_RE.test(line)
}

// 返回 [{ line: 行号（从 1 起）, words: [命中词], text: 原行截断 }]
function scanMarkers(text, { hasAgent = false } = {}) {
  const orig = String(text || '').split('\n')
  const lines = stripForScan(text)
  const hits = []
  for (let i = 0; i < lines.length; i++) {
    if (lineExempt(orig[i] || '', hasAgent)) continue
    const words = lines[i].match(MARKER_RE)
    if (!words) continue
    const t = (orig[i] || '').replace(/^[\s\-*#>|]+/, '').trim()
    hits.push({ line: i + 1, words: [...new Set(words)], text: t.length <= CUT ? t : t.slice(0, CUT - 1) + '…' })
  }
  return hits
}

function userPromptRow(row) {
  if (row.type !== 'user' || row.isMeta || row.isSidechain || row.isCompactSummary || row.isVisibleInTranscriptOnly) return false
  const c = row.message && row.message.content
  if (typeof c === 'string') return !c.startsWith('<command-') && !c.startsWith('<local-command')
  if (Array.isArray(c)) return !c.some((b) => b && b.type === 'tool_result') && c.some((b) => b && b.type === 'text')
  return false
}

// 本轮（最后一条真实用户提问之后）有没有派子代理、本核对已打回几次。
// header：数哪一种打回，缺省数标记核对；引用式链接的重写复核（stop-audit.js）传自己的标题。
function turnState(raw, header = HEADER) {
  const rows = []
  for (const ln of String(raw || '').split('\n')) {
    if (!ln.trim()) continue
    try { rows.push(JSON.parse(ln)) } catch { /* 跳过损坏行 */ }
  }
  let start = -1
  for (let i = rows.length - 1; i >= 0; i--) if (userPromptRow(rows[i])) { start = i; break }
  let hasAgent = false
  let blocks = 0
  for (const row of rows.slice(start + 1)) {
    if (row.isSidechain) continue
    const c = row.message && row.message.content
    if (row.type === 'assistant' && Array.isArray(c) && c.some((b) => b && b.type === 'tool_use' && (b.name === 'Agent' || b.name === 'Task'))) hasAgent = true
    if (row.type === 'user' && typeof c === 'string' && c.startsWith('Stop hook feedback') && c.includes(header)) blocks += 1
  }
  return { hasAgent, blocks }
}

function markerReason(hits) {
  if (!hits.length) return ''
  const shown = hits.slice(0, MAX_LIST)
  const list = shown.map((h) => `- 第 ${h.line} 行「${h.words.join('、')}」：${h.text}`).join('\n')
  const more = hits.length > shown.length ? `\n- ……另有 ${hits.length - shown.length} 行，同样处理` : ''
  return `${HEADER}（脚本逐字匹配）：回复里有 ${hits.length} 行带「没查清」标记：
${list}${more}
每一行按顺序选第一个做得到的：
1. 现在就查：用会话里用过的工具查清，写结论并附出处（文件:行号、命令与输出），删掉标记。子代理回执已附出处的，摘出处写成结论；没附出处的，自己查一遍。
2. 已派子代理后台续查：整行以【续查中】开头，写派了谁（name）、查什么；本轮必须真有这次 Agent 调用。
3. 本轮查不了：整行以【查不了】开头，写卡在哪，并写「需要 <谁> <做什么>」。例：【查不了】本会话没有产线库的只读权限，需要 DBA 授权后再查该列默认值。
讨论这些词本身时把词放进反引号。只删标记、改成肯定语气等于编造。改完把整条回复完整重写：用户可能只看得到最后一条。`
}

module.exports = { HEADER, MAX_BLOCKS, MARKER_RE, scanMarkers, turnState, markerReason, stripForScan }
