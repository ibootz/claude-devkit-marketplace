// stop-fact-audit.js — 回合末后台事实审查（4.20.0 起，Stop hook，asyncRewake）
//
// 【为什么有它】用户 2026-11-23 拍板 Q1-c、Q2-a：同步审查（stop-audit.js）四路全走订阅 sonnet；
// 第三方模型挪到后台，只审核心事实错误与漏答，可读本机文件核实。第三方判定一次要 30～150 秒（2026-11-23 实测），
// 放在同步路径上用户每轮都要干等。
//
// 【它怎么把结果交回主模型】hooks.json 给本脚本配 asyncRewake: true。Claude Code 不等它，回复立即结束；
// 本脚本以退出码 2 结束时，stderr 进给模型的 system-reminder 叫醒主模型开新一轮，界面上只显示
// hooks.json 里 rewakeSummary 那一行（2.1.332 二进制：叫醒消息是 <task-notification><summary>…</summary>，
// 正文在其后的 system-reminder 里）。叫醒那一轮的 Stop 带 stop_hook_active=true，本脚本与 stop-audit.js 都直接放行，不会循环。
//
// 【审查走哪个模型】4.32.0 起（用户 2026-11-26 要求）改调本机 agy CLI（Antigravity），模型 gemini-4-neon、思考等级 medium。
// 此前经 claude -p + DEVKIT_STOP_AUDIT_SETTINGS 指的第三方 settings 调，那条路已删。
// agy 参数（2026-11-26 实测 agy 本机版本）：
//   - 提示词必须挂在 --print=<全文> 上：裸 -p 后面跟别的选项会被当成提示词（报「-p took "--model" as its prompt」），也不读 stdin。
//   - 4.34.0 起（用户 2026-11-26 要求，等同本机别名 gy = agy --dangerously-skip-permissions）：带 --dangerously-skip-permissions、
//     不再带 --mode plan，工具与目录都不限。plan 模式下读 --add-dir 之外的文件会被自动拒绝（headless 不能弹框），
//     回复只剩空串，审查按失败处理（2026-11-26 日志与复现）。--add-dir <cwd> 保留，只是把项目目录设成工作区。
//     hook 用 spawn 不经 shell，读不到 zsh 别名，所以直接拼出别名展开后的参数。
//   - --output-format json 输出 {status, response, ...}；status 不是 SUCCESS 按失败处理。
//   - 模型名写错时退出码非 0，stderr 第一行是「error: invalid model selection …」，后面跟整张模型清单。
//   - 每次调用都会在 agy 里留一条会话（返回 conversation_id），agy 没有不落盘的开关。
//
// 【什么时候跑】找得到 agy（DEVKIT_FACT_AUDIT_AGY 指定绝对路径，或 PATH、~/.local/bin 里有 agy）就跑；
// DEVKIT_FACT_AUDIT=off 单独关掉本审查，DEVKIT_STOP_AUDIT=off 连同步审查一起关。
//
// 【失灵时怎样】超时、报错、输出不合格式都叫醒（4.26.0 / 4.28.0 用户拍板），只让主模型告诉用户「这条回复没审到」，
// 不复查不重写；失败的叫醒文本带报错原文。
// 输出形态（4.29.0 用户拍板）：审查模型直接写审查意见文本，没问题时只写一行 PASS。
//
// 【冷审：第二层】4.35.0 起（用户 2026-11-30 拍板 Q1-b）。第一遍审查看得到回复和回复引的出处，只抓得到
// 「说法与出处对不上」；「查的范围不够」它会跟着锚定。所以第一遍另挑出四类说错代价大的结论（删除或覆盖、
// 全称或否定、定性、上线），连同一个不带答案的盲问写成「冷审：」行。本脚本再拿盲问并行调 agy 若干次，每次一个
// 角度（COLD_ANGLES，4.36.0 起每条只跑第一遍挑的 1～2 个、合计不超过 3 次），每次都是新会话、看不到回复与原证据，答完一起交主模型比对。
// 用户同日要求：并行多调几次 agy，不在一次 agy 对话里开子代理（用户说 gemini 对子代理按倍率计 token），
// 提示词里也写了「不派子代理」。DEVKIT_FACT_AUDIT_COLD=off 单独关掉这一层。
// 【去重】同一会话里，同一处证据（事实错误的「文件:行号」）或同一句结论（冷审、漏答）只叫醒一次，
// 记在系统临时目录 devkit-fact-audit-seen/<session_id>.json。11-28～11-30 的 12 次叫醒里有 3 次是重复提醒。
// 【4.36.0：原子陈述、范围不足、置信过滤、采纳统计】用户 2026-11-30 拍板 Q1-b（先做 A、I、L；C、D、E 等 L 攒够
// 一周数据再定），Q2-b、Q3-c、Q4-b 不做 lint 闸、意图对 diff 审查、两段式提交。
// A：第一遍先把回复拆成原子陈述再挑最多 8 条核对；新增「范围不足」一类——全称或否定结论超出了本轮工具调用
//    实际搜过的范围（以 transcript 里的 [tool_use] 行为证），与冷审的区别是它有现成证据、不必另起会话。
// I：事实错误、范围不足、漏答行末带「（置信 N）」，低于门槛（默认 80）的丢掉，见 filterConf。
// L：叫醒后主模型是改了还是驳回，记 kind=outcome，scripts/stop-audit-stats.py 出按种类的采纳率，见 settleOutcome。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const m = require('./stop-audit')

const FACT_TIMEOUT_MS = 300000 // 给工具后多轮读文件，超时 5 分钟；hooks.json timeout 330
// 只给测试缩短超时用；取值必须是小于 FACT_TIMEOUT_MS 的正整数，否则用 FACT_TIMEOUT_MS
function factTimeout(env) {
  const n = Number(env.DEVKIT_FACT_AUDIT_TIMEOUT_MS)
  return Number.isInteger(n) && n > 0 && n < FACT_TIMEOUT_MS ? n : FACT_TIMEOUT_MS
}
const FACT_MODEL = 'gemini-4-neon'
const FACT_EFFORT = 'medium' // 用户 2026-11-26 指定
const SYS_FACT = '你是 Claude Code 会话的后台事实审查员。可以读任意本机文件、搜索文件名与内容、跑命令查状态，用来把最后一条助手回复与本机文件、命令结果、会话记录对照；审查只看不改，不修改任何文件。'

// 冷审的角度：每个角度一次独立的 agy 调用，并行跑。
const COLD_ANGLES = [
  { name: '穷举', text: '把问题涉及的位置找全再作答：全部调用方、全部配置来源、全部分支与环境。先列出你搜了哪些地方、用的什么搜索词，答案只按找到的全集给。' },
  { name: '反例', text: '先假设最容易想到的那个答案是错的，专门去找能推翻它的证据：例外分支、另一处定义、被覆盖的配置、注释掉或已删除的代码、别的仓库里的同名实现。找不到反例再作答。' },
  { name: '边界', text: '沿调用链追到跨模块、跨服务、跨环境的边界为止：谁调用它、数据最终落在哪、运行时实际生效的是哪个文件或哪个版本（构建产物、部署配置、插件缓存）。按最终生效的那一层作答。' },
]
const MAX_COLD_CLAIMS = 2
// 4.36.0（用户 2026-11-30 要求「冷审角度太多，最多 3 个，日常 1～2 个」）：不再每条结论跑满三个角度。
// 第一遍审查给每条冷审挑 1～2 个角度（「角度：反例」），没写或写不出已知角度名时用 DEFAULT_COLD_ANGLE；
// 一次审查的冷审调用合计不超过 MAX_COLD_CALLS，先保证每条结论有一个角度，余量再给第二个角度。
const MAX_COLD_CALLS = 3
const MAX_ANGLES_PER_CLAIM = 2
const DEFAULT_COLD_ANGLE = '反例'
const COLD_TIMEOUT_MS = 240000 // 冷审各路并行，总时长 = 最慢的一路；hooks.json timeout 600 = 第一遍 300 + 冷审 240 + 余量
const TOTAL_BUDGET_MS = 580000

function factAuditEnabled(env) {
  const flag = String(env.DEVKIT_FACT_AUDIT || '').toLowerCase()
  return !(flag === 'off' || flag === '0' || flag === 'false')
}

function coldEnabled(env) {
  const flag = String(env.DEVKIT_FACT_AUDIT_COLD || '').toLowerCase()
  return !(flag === 'off' || flag === '0' || flag === 'false')
}

// agy 可执行文件：DEVKIT_FACT_AUDIT_AGY 优先（给了却不可执行就当没装），再按 PATH 逐项找，最后试 ~/.local/bin。
function resolveAgy(env = process.env) {
  const override = env.DEVKIT_FACT_AUDIT_AGY
  if (override) return m.isExecutable(override) ? override : null
  const names = process.platform === 'win32' ? ['agy.exe'] : ['agy']
  const dirs = (env.PATH || '').split(path.delimiter).filter(Boolean)
  dirs.push(path.join(os.homedir(), '.local', 'bin'))
  for (const d of dirs) {
    for (const n of names) {
      const p = path.join(d, n)
      if (m.isExecutable(p)) return p
    }
  }
  return null
}

function factArgs(input, cwd, timeout) {
  const a = ['--dangerously-skip-permissions', '--model', FACT_MODEL, '--effort', FACT_EFFORT, '--output-format', 'json',
    '--print-timeout', `${Math.max(1, Math.round(timeout / 1000))}s`]
  if (cwd) a.push('--add-dir', cwd)
  a.push(`--print=${input}`)
  return a
}

// 审查意见文本 → 判定：
// - 有以「事实错误：」「范围不足：」「漏答：」「冷审：」开头的行 → 不满足，逐条拆进 items（不以这四个词开头的行接到上一条后面）；
// - 否则有一行恰为 PASS → 满足；
// - 两样都没有（空文本、只有一句开场白之类）→ null，按失败处理（kind=empty-text）。
//   4.32.0 起不再把「非空但无 PASS」当审查意见：agy 动作被拒时会只回一句开场白就结束（2026-11-26 实测，plan 模式下）。
const ITEM_RE = /^(事实错误|范围不足|漏答|冷审)[:：]/
const PASS_RE = /^\**PASS\**[。.]?$/i
function parseFactText(text) {
  if (typeof text !== 'string' || !text.trim()) return null
  const t = text.trim()
  const lines = t.split('\n').map((l) => l.trim().replace(/^[-*]\s*/, '')).filter(Boolean)
  const items = []
  for (const l of lines) {
    const mm = l.match(ITEM_RE)
    if (mm) items.push({ kind: mm[1], text: l })
    else if (items.length && !PASS_RE.test(l)) items[items.length - 1].text += '\n' + l
  }
  if (items.length) return { ok: false, reason: items.map((i) => i.text).join('\n'), items }
  if (lines.some((l) => PASS_RE.test(l))) return { ok: true, reason: '' }
  return null
}
function factVerdict(j) { return j && j.status === 'SUCCESS' ? parseFactText(j.response) : null }

// 置信过滤（4.36.0，用户 2026-11-30 拍板 Q1-b 里的 I）：事实错误、范围不足、漏答行末带「（置信 N）」，
// N 低于门槛的丢掉，不叫醒也不记进去重。没写分数的保留（审查模型漏写分数不该吞掉问题）；冷审不打分、不过滤。
// 做法照官方 code-review 插件的置信 ≥80 过滤。门槛 DEVKIT_FACT_AUDIT_MIN_CONF 可改（0～100 的整数），默认 80。
const DEFAULT_MIN_CONF = 80
const CONF_RE = /[（(]\s*置信\s*[:：]?\s*(\d{1,3})\s*[）)]/g
function itemConf(text) {
  let n = null
  for (const mm of String(text).matchAll(CONF_RE)) n = Number(mm[1])
  return n
}
function minConf(env) {
  const raw = env.DEVKIT_FACT_AUDIT_MIN_CONF
  const n = Number(raw)
  return raw !== undefined && raw !== '' && Number.isInteger(n) && n >= 0 && n <= 100 ? n : DEFAULT_MIN_CONF
}
function filterConf(items, min) {
  const kept = []
  let dropped = 0
  for (const it of items) {
    if (it.kind !== '冷审') it.conf = itemConf(it.text)
    if (it.kind !== '冷审' && it.conf != null && it.conf < min) dropped++
    else kept.push(it)
  }
  return { kept, dropped }
}

// 同一句结论已经以事实错误或范围不足报过的，丢掉对应的冷审行（提示词也这么要求，这里兜底）。
function dropDupCold(items) {
  const other = items.filter((it) => it.kind !== '冷审').map((it) => it.text).join('\n')
  return items.filter((it) => {
    if (it.kind !== '冷审') return true
    const c = it.text.match(/断定「([^」]{1,300})」/)
    return !(c && other.includes(`「${c[1]}」`))
  })
}

// 冷审行拆成结论原句、角度与盲问。盲问缺失时返回 null（这条冷审没法跑，丢弃）。
// 角度从「角度：…」里按 COLD_ANGLES 的名字认，按出现顺序取前 MAX_ANGLES_PER_CLAIM 个；一个都认不出时用 DEFAULT_COLD_ANGLE。
function parseCold(text) {
  const q = text.match(/盲问[:：]\s*([\s\S]+)$/)
  const question = q ? q[1].replace(/\s*角度[:：][^\n]*$/, '').trim() : ''
  if (!question) return null
  const c = text.match(/断定「([\s\S]*?)」/)
  const a = text.match(/角度[:：]\s*([^\n]*?)(?=[。.]|盲问|$)/)
  const angles = a ? COLD_ANGLES.map((x) => ({ x, i: a[1].indexOf(x.name) })).filter((o) => o.i >= 0).sort((p, r) => p.i - r.i).map((o) => o.x.name) : []
  if (!angles.length) angles.push(DEFAULT_COLD_ANGLE)
  return { claim: c ? c[1] : text.replace(ITEM_RE, '').split(/盲问[:：]/)[0].trim(), question, angles: angles.slice(0, MAX_ANGLES_PER_CLAIM), text }
}

// 给每条冷审定本次实际跑的角度（c.plan），合计不超过 MAX_COLD_CALLS：先每条一个，余量按顺序补第二个。
function planColdCalls(colds, max = MAX_COLD_CALLS) {
  let left = max
  for (const c of colds) { c.plan = []; if (left > 0) { c.plan.push(c.angles[0]); left-- } }
  for (const c of colds) for (const n of c.angles.slice(1)) if (left > 0) { c.plan.push(n); left-- }
  return colds.filter((c) => c.plan.length)
}

// 去重键：事实错误按证据位置（「但 <路径:行号>」），取不到位置的与漏答、冷审按第一个「」里的原句。
function itemKey(it) {
  if (it.kind === '事实错误') {
    const m = it.text.match(/但\s*(\/[^\s，,。「]+?:\d+(?:[-–~～,，、]\d+)*)/)
    if (m) return `事实错误|${m[1]}`
  }
  const q = it.text.match(/「([^」]{1,300})」/)
  return `${it.kind}|${q ? q[1] : it.text.slice(0, 160)}`
}

function seenFile(sessionId) {
  const id = String(sessionId || '').replace(/[^A-Za-z0-9_-]/g, '')
  if (!id) return null
  return path.join(process.env.DEVKIT_FACT_AUDIT_SEEN_DIR || path.join(os.tmpdir(), 'devkit-fact-audit-seen'), `${id}.json`)
}
// 去掉本会话已叫醒过的条目，并把新条目记下。会话 id 拿不到时不去重。
function dedupeItems(items, sessionId) {
  const f = seenFile(sessionId)
  if (!f) return items
  let seen = []
  try { seen = JSON.parse(fs.readFileSync(f, 'utf8')) } catch { /* 首次 */ }
  if (!Array.isArray(seen)) seen = []
  const set = new Set(seen)
  const fresh = items.filter((it) => !set.has(itemKey(it)))
  if (fresh.length) {
    try {
      fs.mkdirSync(path.dirname(f), { recursive: true })
      fs.writeFileSync(f, JSON.stringify([...seen, ...fresh.map(itemKey)].slice(-200)))
    } catch { /* 写不了只是不去重 */ }
  }
  return fresh
}

// 采纳统计（4.36.0，用户 2026-11-30 拍板 Q1-b 里的 L）：叫醒时把这次叫醒的条目（种类、置信）记进
// 去重目录下的 <session_id>.pending.json。之后本脚本每次被 Stop 调起都先结算它，含 stop_hook_active 的那一轮：
// transcript 里 pending 时刻之后出现了带 tag() 的 user 行或附件行，才算叫醒已送达，这时按最后一条回复分类、
// 记一行 kind=outcome，再删掉 pending。只看 stop_hook_active 不够：同步审查打回后的重写也带它，那时叫醒可能还没到。
// 分类：corrected 写了更正块（原说 / 实为）；already 回「已在 X 处更正」；consistent 冷审各角度一致；
// explained 其余，按主模型核实后认为原文无误处理。一次叫醒带几条时只能整体分一类，统计脚本另算单类叫醒的采纳率。
// 30 分钟还没送达、或新的叫醒把它顶掉，记 expired。超时与失败的叫醒只是告知，不记 pending。
const PENDING_TTL_MS = 30 * 60 * 1000
function pendingFile(sessionId) {
  const f = seenFile(sessionId)
  return f ? f.replace(/\.json$/, '.pending.json') : null
}
function classifyReply(text) {
  const t = String(text || '')
  if (/原说|实为/.test(t)) return 'corrected'
  if (/已在.{0,60}更正/.test(t)) return 'already'
  if (/结论一致/.test(t)) return 'consistent'
  return 'explained'
}
function wakeDelivered(raw, since) {
  const mark = tag()
  for (const ln of String(raw).split('\n')) {
    if (!ln.includes(mark)) continue
    let r
    try { r = JSON.parse(ln) } catch { continue }
    if ((r.type === 'user' || r.type === 'attachment') && typeof r.timestamp === 'string' && r.timestamp >= since) return true
  }
  return false
}
function outcomeRow(p, result, now) {
  const kinds = {}
  for (const it of p.items) kinds[it.kind] = (kinds[it.kind] || 0) + 1
  return {
    stage: 'fact', result, adopted: result === 'corrected' || result === 'already',
    kinds, confs: p.items.map((it) => (it.conf == null ? null : it.conf)), wait_ms: now - Date.parse(p.at),
  }
}
function savePending(sessionId, items, now = Date.now()) {
  const f = pendingFile(sessionId)
  if (!f) return
  try {
    const old = JSON.parse(fs.readFileSync(f, 'utf8'))
    if (old && Array.isArray(old.items) && old.at) m.logFailure('outcome', {}, 0, outcomeRow(old, 'expired', now))
  } catch { /* 没有旧的 */ }
  try {
    fs.mkdirSync(path.dirname(f), { recursive: true })
    fs.writeFileSync(f, JSON.stringify({ at: new Date(now).toISOString(), items: items.map((it) => ({ kind: it.kind, conf: it.conf == null ? null : it.conf })) }))
  } catch { /* 写不了只是少一条统计 */ }
}
function settleOutcome(hookInput, now = Date.now()) {
  const f = pendingFile(hookInput.session_id)
  if (!f || !fs.existsSync(f)) return null
  let p = null
  try { p = JSON.parse(fs.readFileSync(f, 'utf8')) } catch { /* 坏文件，删掉 */ }
  if (!p || !Array.isArray(p.items) || !p.at) { try { fs.unlinkSync(f) } catch { /* 已删 */ } return null }
  let raw = ''
  try { if (hookInput.transcript_path) raw = m.readTail(hookInput.transcript_path) } catch { /* 读不到按未送达 */ }
  let result = null
  if (wakeDelivered(raw, p.at)) result = classifyReply(hookInput.last_assistant_message)
  else if (now - Date.parse(p.at) > PENDING_TTL_MS) result = 'expired'
  if (!result) return null
  m.logFailure('outcome', {}, 0, outcomeRow(p, result, now))
  try { fs.unlinkSync(f) } catch { /* 已删 */ }
  return result
}

function coldInput(question, angle, cwd, template) {
  return template.split('$CWD').join(cwd || '（未知）').split('$QUESTION').join(question)
    .split('$ANGLE_NAME').join(angle.name).split('$ANGLE_TEXT').join(angle.text)
}
// 冷审作答：status 为 SUCCESS 且含「答：」行才算答了，否则 null（按失败记）。
function coldVerdict(j) {
  if (!j || j.status !== 'SUCCESS' || typeof j.response !== 'string') return null
  const r = j.response.trim()
  return /^答[:：]/m.test(r) ? { ok: true, reason: r } : null
}

function factEnv(parentEnv) {
  return { ...parentEnv, DEVKIT_STOP_AUDIT_CHILD: '1' }
}

function buildFactInput(hookInput, contextLines, template) {
  const pre = contextLines.length ? contextLines.join('\n') : '[user]: （本轮用户提问未能读取）'
  const cond = template.split('$CWD').join(hookInput.cwd || '（未知）')
  return `${SYS_FACT}\n\n<transcript>\n${pre}\n\n[assistant]: ${hookInput.last_assistant_message}\n</transcript>\n\n${cond}`
}

// 叫醒消息最前面的标识（4.27.0 用户要求）：让人与主模型一眼认出这是后台事实审查、是哪个模型审的。
function tag() { return `🔍【异步审查 · ${FACT_MODEL}（agy）】` }

// 叫醒主模型的消息：点明审的是哪条回复（审查耗时长，叫醒时主模型可能已经往下做了），要求先核实再改。
function wakeText(reason, last) {
  return `后台事实审查（${FACT_MODEL}，可读本机文件）审的是你开头为「${m.cut(last, 40)}」的那条回复，发现：\n${reason.trim()}\n` +
    '先用工具逐条核实。确有错：在回复开头写更正块（原说、实为、错因）后改正；核实后原文无误：用一两句说明依据，不必重写整条回复。' +
    '范围不足的：把它说没查的范围补查完再下结论；补查不了就把原结论改成条件式、写明只查了哪里，这也按更正块写。' +
    '你在后续回复里已经更正过的，只回一句「已在 X 处更正」。'
}

// 冷审结果：每条结论附各角度的独立作答。比对交给主模型，它手上有原证据。
// answers: [{ angle, text|null, fail|null }]
function coldText(colds, last) {
  const blocks = colds.map((c, i) => {
    const ans = c.answers.map((a) => a.text
      ? `【${a.angle}角度】\n${a.text.trim()}`
      : `【${a.angle}角度】没答出来：${m.cut(a.fail || '未知原因', 160)}`).join('\n\n')
    return `冷审 ${i + 1}：你断定「${c.claim}」。\n盲问：${c.question}\n\n${ans}`
  }).join('\n\n---\n\n')
  const n = colds.reduce((k, c) => k + c.answers.length, 0)
  return `后台冷审（${FACT_MODEL}，按审查员挑的角度共开 ${n} 个新会话，看不到你的回复和证据，只拿盲问从头作答）审的是你开头为「${m.cut(last, 40)}」的那条回复里说错代价大的结论：\n\n${blocks}\n\n` +
    '逐条拿各角度的答案与依据去比你的原结论：\n' +
    '- 某个角度找到了与原结论矛盾的依据：先用工具打开那几处原文核实；确实推翻，在回复开头写更正块（原说、实为、错因）后改正；核实后是它看错了，用一句话说明依据。\n' +
    '- 各角度答案与原结论一致：只回一句「冷审 N 条，几个角度结论一致」，不重写原回复。\n' +
    '- 角度里列出的「没查到」范围恰好能改变你的结论：把原结论改成条件式，写明还差哪一处没核。\n' +
    '- 有角度没答出来：在回复末尾说明哪条结论少了哪个角度。'
}

// 超时叫醒的消息：只为让用户知道这条没审到。主模型不复查、不重写，附一句提示。
// 4.31.0：不要求「然后结束本轮」——叫醒与同步审查的叫醒撞在同一回合时，模型会把同步审查要求的整条重写丢掉。
function timeoutText(sec, last) {
  return `后台事实审查（${FACT_MODEL}）审你开头为「${m.cut(last, 40)}」的那条回复时超时（${sec} 秒没有出结果），这条回复没有经过事实审查。\n` +
    `不复查、不重写那条回复。告诉用户一句：「上一条回复（开头为「${m.cut(last, 20)}」）的后台事实审查超时，没有审到。」\n` +
    '本轮手上已有的事（其他 hook 要求的重写、用户的新消息）照常做完，这一句附在回复末尾；手上没别的事就只回这一句。'
}

// 失败原因：agy 的 JSON 里 status 不是 SUCCESS 时取 error / response；输出不合格式时摘 response 开头；
// 都没有就取 stderr 里以 error: 开头的那行（模型名错时 stderr 后面跟整张模型清单，最后一行没用），再没有就取最后一行。
function failDetail(kind, p) {
  try {
    const j = JSON.parse(p.stdout)
    if (j && j.status && j.status !== 'SUCCESS') {
      const msg = [j.error, j.response].find((x) => typeof x === 'string' && x.trim())
      return `status=${j.status}${msg ? `：${msg.trim()}` : ''}`
    }
    if (j && kind === 'empty-text') {
      const r = typeof j.response === 'string' ? j.response.trim() : ''
      return r ? `审查输出既没有 PASS 也没有问题行：${r}` : '审查输出为空'
    }
  } catch { /* stdout 不是 JSON */ }
  const lines = String(p.stderr || (p.error && (p.error.code || p.error.message)) || '').split('\n').map((l) => l.trim()).filter(Boolean)
  return lines.find((l) => /^error[:：]/i.test(l)) || lines.pop() || kind
}

// 非超时失败的叫醒消息：带报错原文，让用户知道是哪里坏了，主模型同样只附一句、手上的事照常做完。
function failText(detail, last) {
  return `后台事实审查（${FACT_MODEL}）审你开头为「${m.cut(last, 40)}」的那条回复时失败，报错：${m.cut(detail, 300)}\n这条回复没有经过事实审查。\n` +
    `不复查、不重写那条回复。告诉用户一句：「上一条回复（开头为「${m.cut(last, 20)}」）的后台事实审查失败，没有审到；报错：${m.cut(detail, 120)}」\n` +
    '本轮手上已有的事（其他 hook 要求的重写、用户的新消息）照常做完，这一句附在回复末尾；手上没别的事就只回这一句。'
}

async function main() {
  if (process.env.DEVKIT_STOP_AUDIT === 'off' || process.env.DEVKIT_STOP_AUDIT_CHILD === '1') return 0
  if (!factAuditEnabled(process.env)) return 0
  let hookInput
  try { hookInput = JSON.parse(fs.readFileSync(0, 'utf8')) } catch { return 0 }
  if (!hookInput.last_assistant_message) return 0
  try { settleOutcome(hookInput) } catch { /* 统计失败不影响审查 */ }
  if (hookInput.stop_hook_active) return 0
  const agy = resolveAgy(process.env)
  if (!agy) return 0

  let contextLines = []
  try { if (hookInput.transcript_path) contextLines = m.buildContextLines(m.readTail(hookInput.transcript_path)) } catch { /* 只审最后一条回复 */ }
  const template = fs.readFileSync(path.join(__dirname, 'stop-fact-audit-prompt.txt'), 'utf8').trimEnd()
  const timeout = factTimeout(process.env)
  const t0 = Date.now()
  let failure = null
  const input = buildFactInput(hookInput, contextLines, template)
  const v = await m.judgeAsync(agy, input, {
    name: 'agy', timeout, audit: 'fact', args: factArgs(input, hookInput.cwd, timeout), env: factEnv(process.env),
    verdict: factVerdict, onFail: (kind, p) => { failure = { kind, p } },
  })
  const ms = Date.now() - t0
  // 判超时的口径同 judgeAsync：子进程被 SIGTERM 后的退出码不定，只能按耗时判
  const timedOut = !v && (failure ? failure.kind === 'timeout' : ms >= timeout - 200)
  const failed = !v && !timedOut && !!failure

  let items = v && v.ok === false && Array.isArray(v.items) ? v.items : []
  if (!coldEnabled(process.env)) items = items.filter((it) => it.kind !== '冷审')
  // 先按置信过滤、再去掉与事实错误或范围不足重复的冷审，最后才去重：被过滤掉的不记进已叫醒集合
  const fc = filterConf(items, minConf(process.env))
  items = dropDupCold(fc.kept)
  const total = items.length
  items = dedupeItems(items, hookInput.session_id)
  const issues = items.filter((it) => it.kind !== '冷审')
  let colds = planColdCalls(items.filter((it) => it.kind === '冷审').map((it) => parseCold(it.text)).filter(Boolean).slice(0, MAX_COLD_CLAIMS))
  const coldCalls = colds.reduce((n, c) => n + c.plan.length, 0)

  // 冷审：每条结论按 c.plan 里的角度各一次 agy 调用，全部并行，合计不超过 MAX_COLD_CALLS
  let coldFailed = 0
  // 模板读不到时只丢冷审、记日志，第一遍的事实错误照常叫醒（读文件抛错会被顶层兜底吞成 exit 0，连第一遍一起丢；2026-11-30 冷审实测三个角度都指出了这一点）
  let coldTemplate = null
  if (colds.length) {
    try { coldTemplate = fs.readFileSync(path.join(__dirname, 'stop-fact-audit-cold-prompt.txt'), 'utf8').trimEnd() } catch (e) {
      m.logFailure('cold-template', {}, Date.now() - t0, { stage: 'fact', error: String(e && e.message) })
      coldFailed = coldCalls
      colds = []
    }
  }
  if (colds.length) {
    const ct = Math.max(1000, Math.min(COLD_TIMEOUT_MS, factTimeout(process.env), TOTAL_BUDGET_MS - (Date.now() - t0)))
    await Promise.all(colds.map(async (c) => {
      c.answers = await Promise.all(c.plan.map((n) => COLD_ANGLES.find((x) => x.name === n)).map(async (angle) => {
        const ci = coldInput(c.question, angle, hookInput.cwd, coldTemplate)
        let cf = null
        const cv = await m.judgeAsync(agy, ci, {
          name: 'agy', timeout: ct, audit: 'cold', args: factArgs(ci, hookInput.cwd, ct), env: factEnv(process.env),
          verdict: coldVerdict, onFail: (kind, p) => { cf = { kind, p } },
        })
        if (!cv) coldFailed++
        return { angle: angle.name, text: cv ? cv.reason : null, fail: cv ? null : (cf ? failDetail(cf.kind, cf.p) : 'timeout') }
      }))
    }))
  }

  const wake = issues.length > 0 || colds.length > 0
  m.logFailure('run', {}, Date.now() - t0, {
    stage: 'fact', blocked: wake, timed_out: timedOut, failed,
    issues: issues.length, deduped: total - items.length, low_conf: fc.dropped, cold_claims: colds.length, cold_calls: colds.length ? coldCalls : 0, cold_failed: coldFailed,
  })
  const last = hookInput.last_assistant_message
  if (wake) {
    const parts = []
    if (issues.length) parts.push(wakeText(issues.map((it) => it.text).join('\n'), last))
    if (colds.length) parts.push(coldText(colds, last))
    savePending(hookInput.session_id, [...issues, ...colds.map(() => ({ kind: '冷审' }))])
    fs.writeSync(2, tag() + parts.join('\n\n======\n\n'))
    return 2
  }
  if (timedOut) { fs.writeSync(2, tag() + timeoutText(Math.round(timeout / 1000), last)); return 2 }
  if (failed) { fs.writeSync(2, tag() + failText(failDetail(failure.kind, failure.p), last)); return 2 }
  return 0
}

if (require.main === module) {
  main().then((code) => process.exit(code), () => process.exit(0))
}

module.exports = { planColdCalls, MAX_COLD_CALLS, itemConf, minConf, filterConf, dropDupCold, classifyReply, wakeDelivered, settleOutcome, savePending, pendingFile, DEFAULT_MIN_CONF, parseCold, itemKey, dedupeItems, coldInput, coldVerdict, coldText, coldEnabled, COLD_ANGLES, parseFactText, factVerdict, FACT_EFFORT, FACT_MODEL, factArgs, factEnv, buildFactInput, wakeText, timeoutText, failText, failDetail, tag, factAuditEnabled, factTimeout, resolveAgy, FACT_TIMEOUT_MS }
