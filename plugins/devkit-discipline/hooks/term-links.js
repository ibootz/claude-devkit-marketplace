// term-links.js — 回合末链接核对：挂过链接的词每次出现都要挂（4.19.0，由 stop-audit.js 调用）
//
// 【核什么】用户 2026-11-21 原话：「不要只在第一次出现时添加编号 而应该是像wiki网页一样 所有出现
// 这个词的地方都可以点击」。最后一条回复里，凡是某个词已经以本机链接（file:// 或 vscode://file）的
// 标签出现过，它在同一条回复别处裸写的次数就要是 0。全程机械比对、不经模型：
// 1. 词表 = 本机链接的标签；标签形如「文件名:行号」时，去掉行号的文件名也算；形如「A · B」时 A 也算。
// 2. 扫描范围 = 去掉围栏代码块、全部 markdown 链接、裸 URL 后的正文。行内代码整段恰好等于某个词时
//    算一次裸写（点不动），行内代码里的命令或更长的串不算。
// 3. 词首 / 词尾是 ASCII 字母数字时，相邻字符不能是 [A-Za-z0-9_./-]（避免 a.md 命中 data.md、路径中段）。
//    词至少 2 个字符，纯数字与纯标点不算。
//
// 4. 链接后紧跟的括注原文（「…」）要能在链接处逐字找到：带行号的按行号附近比，词条文件比全文。
// 5. 4.22.0：括注的出处是 claude-sources/ 下的远端快照、且本轮被 Write / Edit / MultiEdit 过 → 打回。
//    本轮写过哪些文件由 stop-audit.js 用 wiki-check 的 turnWrites 从 transcript 取，取不到就不查这一条。
//
// 6. 4.33.0：href 是相对路径的链接（`[README.md](docs/README.md)`、`[x](file://docs/x.md)`）→ 打回。
//    终端里它照样画下划线，点了打不开；最常见的来路是汇报刚写完的 md 时，把文档里落盘那一轨的相对
//    链接照抄进回复。判据只看 href 的形态（无 scheme、不以 # 或 / 开头；或 file:// 后不是 /），
//    按 Stop 入参的 cwd 解析，解析得到就在 reason 里给出可照抄的绝对链接。
//    这一路不跟 CLICKABLE_PATHS：那个开关关的是「必须挂链接」的要求，链接写了却点不开在任何终端
//    宿主里都是错。只在两个宿主跳过（由 stop-audit.js 判）：VS Code 侧边栏 webview（相对路径正是
//    那里的规定形态）与 Codex（不用 markdown 链接）。
//
// 7. 5.4.0：引用式链接（正文 `[文字][标签]`、另起一行 `[标签]: 链接`）→ 打回。Claude Code 终端不渲染
//    引用式：正文标记与定义行原样露出、点不动（2.1.346 / 2.1.350 / 2.1.356 用本机假接口抓屏实测）。
//    判据是代码块与行内代码之外有定义行；只有 `[a][b]` 而没有定义行的不判，那多是下标或普通方括号。
//    开关与宿主门控同第 6 条（relativeAudit）。打回后的重写也再核这一条（stop-audit.js 调
//    referenceLinksReason）。命中时先换算成行内式再跑第 1～5 条，一次报全。
//
// 【不核什么】从没挂过链接的词（该不该挂要猜语义，归模型那路与注入）；跨回复的一致性。
// 【失灵时怎样】任何异常返回 ''，不打回。

'use strict'

const fs = require('fs')
const path = require('path')
const { checkExcerpt, norm } = require('./wiki-check')

const LINK_RE = /\[([^\]\n]+)\]\(([^)\s]+)\)/g
const LOCAL_URL = /^(?:file:\/\/|vscode:\/\/file)/

function stripFences(text) {
  return text.replace(/^[ \t]*(```|~~~)[^\n]*\n[\s\S]*?^[ \t]*\1[^\n]*$/gm, ' ')
}

function cleanLabel(s) {
  return s.replace(/\*\*|__|`/g, '').trim()
}

function termsOf(label) {
  const out = new Set([label])
  const dot = label.split(/\s+·\s+/)[0]
  if (dot && dot !== label) out.add(dot.trim())
  const m = /^(.+?):\d+(?:[-–]\d+)?$/.exec(label)
  if (m) out.add(m[1].trim())
  return [...out].filter((t) => [...t].length >= 2 && /[\p{L}]/u.test(t))
}

const ASCII_WORD = /[A-Za-z0-9]/
const ASCII_EDGE = /[A-Za-z0-9_./-]/

function countBare(hay, term) {
  let n = 0
  let i = hay.indexOf(term)
  while (i >= 0) {
    const before = hay[i - 1]
    const after = hay[i + term.length]
    const okL = !ASCII_WORD.test(term[0]) || !before || !ASCII_EDGE.test(before)
    // 词尾后紧跟「.」再接空白或行尾（句号）不算粘连
    const okR = !ASCII_WORD.test(term[term.length - 1]) || !after || !ASCII_EDGE.test(after) ||
      (after === '.' && !/[A-Za-z0-9_/-]/.test(hay[i + term.length + 1] || ''))
    if (okL && okR) n += 1
    i = hay.indexOf(term, i + term.length)
  }
  return n
}

// 返回 [{ term, count }]：挂过链接、别处又裸写的词。
function bareRepeats(message) {
  const text = stripFences(String(message || ''))
  const terms = new Set()
  for (const m of text.matchAll(LINK_RE)) {
    if (!LOCAL_URL.test(m[2])) continue
    for (const t of termsOf(cleanLabel(m[1]))) terms.add(t)
  }
  if (!terms.size) return []
  let hay = text
    .replace(LINK_RE, ' ')
    .replace(/<(?:file|vscode|https?):\/\/[^>\s]*>/g, ' ')
    .replace(/(?:file|vscode|https?):\/\/\S+/g, ' ')
  // 行内代码：恰好等于某个词的留下（算裸写），其余整段去掉
  hay = hay.replace(/`([^`\n]+)`/g, (_, code) => (terms.has(code.trim()) ? ` ${code.trim()} ` : ' '))
  const out = []
  // 长词先数，数完从文本里挖掉，避免「README.md:12」与「README.md」重复计数
  for (const t of [...terms].sort((a, b) => b.length - a.length)) {
    const c = countBare(hay, t)
    if (c > 0) {
      out.push({ term: t, count: c })
      hay = hay.split(t).join(' ')
    }
  }
  return out
}

// 链接后紧跟的括注原文：[词](本机链接)（「原文」）。带 #行号 的按行号附近逐字比对；不带 # 的
// （词条文件）在整个文件里逐字比对——词条里装的就是摘录。返回 [{ label, quote, problem }]。
const QUOTE_RE = /\[([^\]\n]+)\]\(((?:file:\/\/|vscode:\/\/file)[^)\s]+)\)\s*[（(]\s*「([^」\n]+)」[^）)\n]{0,40}[）)]/g

// 4.21.0（用户 2026-11-23 拍板 a）：出处是远端内容的快照（路径含 claude-sources 目录段）且本轮被
// Write / Edit / MultiEdit 过 → 打回：快照只能由读取命令直接落盘，手写的不是原文。只认这个目录，
// 引用本轮刚改过的项目文件不受影响。Bash heredoc 手写的快照认不出，只靠注入。
const SNAPSHOT_DIR_RE = /[\\/]claude-sources[\\/]/

function urlFile(url) {
  const m = /^(?:file:\/\/|vscode:\/\/file)(\/[^#]+?)(?:#L?\d+|:\d+(?::\d+)?)?$/.exec(url)
  if (!m) return null
  let f = m[1]
  try { f = decodeURIComponent(f) } catch { /* 原样 */ }
  if (/^\/[A-Za-z]:/.test(f)) f = f.slice(1)
  return f
}

function quoteProblems(message, writtenThisTurn) {
  const text = stripFences(String(message || ''))
  const out = []
  for (const m of text.matchAll(QUOTE_RE)) {
    const label = cleanLabel(m[1])
    const url = m[2]
    const quote = m[3]
    let problem = null
    const file = urlFile(url)
    if (file && writtenThisTurn && SNAPSHOT_DIR_RE.test(file) && writtenThisTurn.has(path.resolve(file))) {
      problem = `出处快照 ${path.basename(file)} 本轮被你用 Write / Edit 写过，不算原文；快照只能由读取命令直接重定向落盘`
    } else if (/^file:\/\/\/.+#L?\d+$/.test(url) || /^vscode:\/\/file\/.+:\d+(?::\d+)?$/.test(url)) {
      problem = checkExcerpt([quote], url, '/nonexistent/claude-wiki-reply.md', null)
      if (problem && /词条目录/.test(problem)) problem = null
    } else if (/^file:\/\/\/[^#]+$/.test(url)) {
      let file = url.slice('file://'.length)
      try { file = decodeURIComponent(file) } catch { /* 原样 */ }
      let body
      try { body = fs.readFileSync(file, 'utf8') } catch { problem = `链接的文件读不到：${file}` }
      if (body != null) {
        const whole = norm(body)
        const frags = quote.split(/……|…|\.\.\./).map(norm).filter(Boolean)
        const bad = frags.find((f) => !whole.includes(f))
        if (bad) problem = `括注「${bad.length > 20 ? bad.slice(0, 19) + '…' : bad}」在链接的文件里找不到逐字原文`
      }
    }
    if (problem) out.push({ label, quote, problem })
  }
  return out
}

// 相对 href：没有 scheme、不以 # 或 / 开头；或 file:// 后面不是 /（file://docs/a.md）。
// 无 scheme 的 /abs/path 没实测过点不点得开，不拦。
const SCHEME_RE = /^[A-Za-z][A-Za-z0-9+.-]*:/

function isRelativeHref(href) {
  if (/^file:\/\/(?!\/)/i.test(href)) return true
  if (SCHEME_RE.test(href)) return false
  return !/^[#/]/.test(href)
}

function absLinkFor(abs, isDir, frag) {
  const u = abs.replace(/\\/g, '/').replace(/^\/?/, '/').replace(/ /g, '%20').replace(/\(/g, '%28').replace(/\)/g, '%29')
  if (isDir) return `vscode://file${u.replace(/\/?$/, '/')}`
  const line = /^L?(\d+)$/.exec(frag || '')
  return `file://${u}#${line ? line[1] : 1}`
}

// 返回 [{ label, href, fix }]：fix 是按 cwd 解析出的绝对链接，解析不到为 null。
function relativeLinks(message, cwd) {
  const text = stripFences(String(message || '')).replace(/`[^`\n]+`/g, ' ')
  const out = []
  const seen = new Set()
  for (const m of text.matchAll(LINK_RE)) {
    const href = m[2]
    const key = `${m[1]}\u0000${href}`
    if (!isRelativeHref(href) || seen.has(key)) continue
    seen.add(key)
    let rel = href.replace(/^file:\/\//i, '')
    const hash = rel.indexOf('#')
    const frag = hash >= 0 ? rel.slice(hash + 1) : ''
    if (hash >= 0) rel = rel.slice(0, hash)
    try { rel = decodeURIComponent(rel) } catch { /* 原样 */ }
    let fix = null
    if (cwd && rel) {
      const abs = path.resolve(cwd, rel)
      try { fix = absLinkFor(abs, fs.statSync(abs).isDirectory(), frag) } catch { /* 解析不到 */ }
    }
    out.push({ label: cleanLabel(m[1]), href, fix })
  }
  return out
}

// 围栏与行内代码换成等长占位，下标与原文对齐：标签里的反引号（[`x`][id]）要能从原文取回。
function maskCode(text) {
  const blank = (m) => m.replace(/[^\n]/g, '\u0001')
  return text
    .replace(/^[ \t]*(```|~~~)[^\n]*\n[\s\S]*?^[ \t]*\1[^\n]*$/gm, blank)
    .replace(/(`+)[^`\n]+\1/g, blank)
}

// 定义行：`[标签]: 链接`，后面至多跟一个带引号的标题。链接要像地址（有 scheme，或含 / # .），
// 免得把「[注意]: 先备份」当成定义；[^1] 是脚注。
const REF_DEF_RE = /^ {0,3}\[([^\]\n]+)\]:[ \t]*(<[^>\n]+>|\S+)(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?[ \t]*$/gm
const REF_USE_RE = /\[([^\[\]\n]+)\]\[([^\[\]\n]*)\]/g
const refKey = (s) => s.trim().replace(/\s+/g, ' ').toLowerCase()

// 返回 { defs: [{ id, href }], uses: [{ raw, fix }], inlined }；inlined 是换算成行内式后的全文。
function referenceLinks(message, cwd) {
  const text = String(message || '')
  const masked = maskCode(text)
  const defs = new Map()
  const edits = []
  for (const m of masked.matchAll(REF_DEF_RE)) {
    const href = m[2].replace(/^<|>$/g, '')
    if (m[1].startsWith('^') || !(SCHEME_RE.test(href) || /[/#.]/.test(href))) continue
    edits.push([m.index, m[0].length, ''])
    const key = refKey(m[1])
    if (defs.has(key)) continue
    const rel = relativeLinks(`[x](${href})`, cwd)[0]
    defs.set(key, {
      id: m[1],
      href: ((rel && rel.fix) || href).replace(/ /g, '%20').replace(/\(/g, '%28').replace(/\)/g, '%29'),
    })
  }
  const uses = new Map()
  if (defs.size) {
    for (const m of masked.matchAll(REF_USE_RE)) {
      const raw = text.slice(m.index, m.index + m[0].length)
      const label = text.slice(m.index + 1, m.index + 1 + m[1].length)
      const def = defs.get(refKey(m[2] || label))
      if (!def) continue
      const fix = `[${label}](${def.href})`
      uses.set(raw, fix)
      edits.push([m.index, m[0].length, fix])
    }
  }
  let inlined = text
  for (const [at, len, to] of edits.sort((a, b) => b[0] - a[0])) {
    inlined = inlined.slice(0, at) + to + inlined.slice(at + len)
  }
  return { defs: [...defs.values()], uses: [...uses].map(([raw, fix]) => ({ raw, fix })), inlined }
}

const REF_HEADER = '用了引用式链接'

function referenceLines(refs) {
  if (!refs.defs.length) return []
  return [
    `- ${REF_HEADER}，终端不渲染：正文的方括号标记和另起一行的网址定义都原样露出、点不动。每一处都写成行内式（方括号后紧跟圆括号和完整链接，同一链接出现几次就写几次），并删掉这些定义行：` +
      refs.defs.map((d) => `「[${d.id}]:」`).join(''),
    ...refs.uses.map((u) => `  - ${u.raw} → 改成 ${u.fix}`),
  ]
}

// 打回后的重写只再核引用式这一条：判据确定、改法现成，漏掉的话错误形态就成了最终回复。
function referenceLinksReason(message, cwd) {
  const lines = referenceLines(referenceLinks(message, cwd))
  return lines.length ? ['回合末链接核对（机械比对，不经模型）：', ...lines, '改完把整条回复完整重写一遍；只有链接问题时不写更正块。'].join('\n') : ''
}

function termLinksReason(original, writtenThisTurn, opts = {}) {
  const linkOn = opts.linkAudit !== false
  const refs = opts.relativeAudit ? referenceLinks(original, opts.cwd) : { defs: [], uses: [], inlined: original }
  const message = refs.defs.length ? refs.inlined : original
  const hits = linkOn ? bareRepeats(message) : []
  const quotes = linkOn ? quoteProblems(message, writtenThisTurn) : []
  const rels = opts.relativeAudit ? relativeLinks(original, opts.cwd) : []
  if (!hits.length && !quotes.length && !rels.length && !refs.defs.length) return ''
  const lines = ['回合末链接核对（机械比对，不经模型）：', ...referenceLines(refs)]
  if (rels.length) {
    lines.push('- 链接的圆括号里是相对路径，终端里点了打不开。对话正文的链接圆括号必须以 `file:///`（文件）或 `vscode://file/`（目录）开头；落盘 md 里的相对链接不能照抄进回复：')
    for (const r of rels) {
      lines.push(r.fix
        ? `  - [${r.label}](${r.href}) → 改成 [${r.label}](${r.fix})`
        : `  - [${r.label}](${r.href}) → 按当前目录解析不到，先用 ls 找到它的绝对路径再写；它若是从某份 md 里抄来的，相对的是那份 md 所在目录`)
    }
  }
  if (hits.length) {
    const shown = hits.map((h) => `「${h.term}」${h.count} 处`).join('、')
    lines.push(`- 挂过链接的词别处又裸写：${shown}。像 wiki 一样，本条回复里挂过链接的词每次出现都挂同一个链接；行内代码里单独写这个词也算，改成链接；围栏代码块与命令内部不算。`)
  }
  for (const q of quotes) {
    lines.push(`- 「${q.label}」后的括注原文对不上：${q.problem}。加「」的括注只放从链接处逐字摘的原文；摘不到就改成「（AI 理解：……）」（20 字以内、不加「」）。`)
  }
  lines.push('改完把整条回复完整重写一遍；只有链接问题时不写更正块。')
  return lines.join('\n')
}

module.exports = { REF_HEADER, termLinksReason, referenceLinks, referenceLinksReason, relativeLinks, isRelativeHref, quoteProblems, bareRepeats, termsOf, countBare }
