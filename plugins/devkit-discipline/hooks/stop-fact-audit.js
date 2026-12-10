// stop-fact-audit.js — 回合末后台事实审查（4.20.0 起，Stop hook，asyncRewake）
//
// 【为什么有它】用户 2026-11-23 拍板 Q1-c、Q2-a：同步审查（stop-audit.js）四路只核出处、链接、卡点、释义，
// 不开文件；本脚本在后台把回复里的事实陈述与本机文件对照，只审事实错误、范围不足、漏答。放在后台是因为
// 带工具读文件一次要几十秒到几分钟，放在同步路径上用户每轮都要干等。
//
// 【它怎么把结果交回主模型】hooks.json 给本脚本配 asyncRewake: true。Claude Code 不等它，回复立即结束；
// 本脚本以退出码 2 结束时，stderr 进给模型的 system-reminder 叫醒主模型开新一轮，界面上只显示
// hooks.json 里 rewakeSummary 那一行（2.1.332 二进制：叫醒消息是 <task-notification><summary>…</summary>，
// 正文在其后的 system-reminder 里）。叫醒那一轮的 Stop 带 stop_hook_active=true，本脚本与 stop-audit.js 都直接放行，不会循环。
//
// 【审查走哪个模型】4.39.0 起（用户 2026-12-04 拍板 Q2-b）走本机 claude -p、订阅额度，默认 claude-sonnet-5-5、
// 思考等级 medium，DEVKIT_FACT_AUDIT_MODEL / DEVKIT_FACT_AUDIT_EFFORT 可改。工具只开 Read、Grep、Glob，
// 不能跑命令、不能改文件、不能派子代理。4.32.0～4.38.0 调的是 agy（gemini-4-neon），那条路已删：
// 第二层冷审一次审查最多再起 3 个 agy 进程，费 agy 额度，且多数跑满超时被杀（用户 2026-12-04 拍板 Q1-b 删掉冷审，
// 要冷审时用 `devkit-second-opinion:second-opinion` 的证伪模式）。
// claude -p 的参数（2026-12-04 本机实测）：
//   - --allowedTools Read,Grep,Glob 预先放行这三个工具，读 --add-dir 之外的文件（插件缓存、~/.claude）也不弹框；
//   - --max-turns 是隐藏参数，到上限时退出码 1，stdout 的 JSON 为 subtype=error_max_turns、errors=["Reached maximum number of turns (N)"]；
//   - 模型名写错时退出码 1，stdout 的 JSON 为 is_error=true、result 是报错原文，stderr 是 [claude-code:unrecognized_model]。
// 子进程不在会话 cwd 里跑（cwd 是系统临时目录），--setting-sources project 因此读不到任何项目设置与项目 hook；
// 会话 cwd 经 --add-dir 给它。
//
// 【什么时候跑】找得到 claude（DEVKIT_STOP_AUDIT_CLAUDE 指定绝对路径，或 PATH、~/.local/bin 里有）就跑。
// DEVKIT_FACT_AUDIT=off 单独关掉本审查，DEVKIT_STOP_AUDIT=off 连同步审查一起关。
// 4.39.0 起先过一道机械闸（用户同日拍板）：回复短于 DEVKIT_FACT_AUDIT_MIN_CHARS 字（默认 200），或者没有
// 反引号、路径、文件名、数字、状态词中的任何一样，就不审，记 kind=skip。代价是短回复里的漏答不再审。
//
// 【失灵时怎样】超时、报错、输出不合格式都叫醒（4.26.0 / 4.28.0 用户拍板），只让主模型告诉用户「这条回复没审到」，
// 不复查不重写；失败的叫醒文本带报错原文。
// 输出形态（4.29.0 用户拍板）：审查模型直接写审查意见文本，没问题时只写一行 PASS。
//
// 【去重】同一会话里，同一处证据（事实错误的「文件:行号」）或同一句结论（范围不足、漏答）只叫醒一次，
// 记在系统临时目录 devkit-fact-audit-seen/<session_id>.json。
// 【4.36.0：原子陈述、范围不足、置信过滤、采纳统计】用户 2026-11-30 拍板。
// A：先把回复拆成原子陈述再挑最多 8 条核对；「范围不足」= 全称或否定结论超出了本轮工具调用实际搜过的范围。
// I：每条行末带「（置信 N）」，低于门槛（默认 80）的丢掉，见 filterConf。
// L：叫醒后主模型是改了还是驳回，记 kind=outcome，scripts/stop-audit-stats.py 出按种类的采纳率，见 settleOutcome。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const m = require('./stop-audit')

const FACT_TIMEOUT_MS = 300000 // 带工具多轮读文件，超时 5 分钟；hooks.json timeout 330
// 只给测试缩短超时用；取值必须是小于 FACT_TIMEOUT_MS 的正整数，否则用 FACT_TIMEOUT_MS
function factTimeout(env) {
  const n = Number(env.DEVKIT_FACT_AUDIT_TIMEOUT_MS)
  return Number.isInteger(n) && n > 0 && n < FACT_TIMEOUT_MS ? n : FACT_TIMEOUT_MS
}
// 单次 API 请求的超时：子进程不继承用户 settings 的 API_TIMEOUT_MS（同步路是 85 秒，这里带工具、输出长，给 150 秒）
const FACT_API_TIMEOUT_MS = 150000
const FACT_MAX_TURNS = 30
const DEFAULT_FACT_MODEL = 'claude-sonnet-5-5'
const DEFAULT_FACT_EFFORT = 'medium'
const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']
const FACT_TOOLS = 'Read,Grep,Glob'
const FACT_DISALLOWED = 'Bash,Write,Edit,NotebookEdit,WebFetch,WebSearch,Agent'
const SYS_FACT = '你是 Claude Code 会话的后台事实审查员。用 Read、Grep、Glob 读本机文件、按文件名与内容搜索，把最后一条助手回复与本机文件、会话记录对照；只看不改。'

// 模型名只收字母、数字与 . _ - [ ]（如 claude-sonnet-5-5、claude-opus-5-5[1m]），其它写法回默认
function factModel(env) {
  const v = String(env.DEVKIT_FACT_AUDIT_MODEL || '').trim()
  return /^[A-Za-z0-9._\[\]-]{1,80}$/.test(v) ? v : DEFAULT_FACT_MODEL
}
function factEffort(env) {
  const v = String(env.DEVKIT_FACT_AUDIT_EFFORT || '').trim().toLowerCase()
  return EFFORTS.includes(v) ? v : DEFAULT_FACT_EFFORT
}

function factAuditEnabled(env) {
  const flag = String(env.DEVKIT_FACT_AUDIT || '').toLowerCase()
  return !(flag === 'off' || flag === '0' || flag === 'false')
}

// 机械闸（4.39.0）：太短，或没有一样可核对的锚点，就不审。锚点：反引号、目录路径、带常见扩展名的文件名、
// 数字、几个状态词。只看字面，不判断语义；闸只决定审不审，不拦任何操作。
const DEFAULT_MIN_CHARS = 200
const ANCHOR_RE = /`|\/[\w.@-]+\/[\w.@-]|\b[\w-]+\.(?:js|ts|tsx|py|md|json|sh|ya?ml|java|go|rs|txt|sql|toml|xml|html|css)\b|\d|已(?:提交|推送|合并|上线|部署|删除|修复|生效|安装|发布|改)|没有|不存在|全部|都已/
function minChars(env) {
  const raw = env.DEVKIT_FACT_AUDIT_MIN_CHARS
  const n = Number(raw)
  return raw !== undefined && raw !== '' && Number.isInteger(n) && n >= 0 ? n : DEFAULT_MIN_CHARS
}
// 返回不审的原因（short / no-anchor），要审时返回 null
function skipReason(text, env) {
  const t = String(text || '').trim()
  if (t.length < minChars(env)) return 'short'
  if (!ANCHOR_RE.test(t)) return 'no-anchor'
  return null
}

function factArgs(env, cwd) {
  const a = ['-p', '--model', factModel(env), '--system-prompt', SYS_FACT,
    '--setting-sources', 'project', '--effort', factEffort(env),
    '--strict-mcp-config', '--disable-slash-commands',
    '--allowedTools', FACT_TOOLS, '--disallowedTools', FACT_DISALLOWED]
  if (cwd) a.push('--add-dir', cwd)
  a.push('--max-turns', String(FACT_MAX_TURNS), '--no-session-persistence', '--output-format', 'json')
  return a
}

// 子进程环境：沿用同步路的 childEnv（防递归标记、主会话走第三方端点时剥掉端点与凭据），再改三处：
// 推理强度与 --effort 一致；单次请求超时放宽到 150 秒；剥掉 CLAUDE_CODE_RETRY_WATCHDOG、重试上限 2 次——
// 上游硬错误（模型下架、额度用完）几秒内失败，不在 watchdog 里重试到 300 秒被杀（4.28.0 实测，那时也走 claude -p）。
function factEnv(parentEnv) {
  const env = { ...m.childEnv(parentEnv), CLAUDE_CODE_EFFORT_LEVEL: factEffort(parentEnv), API_TIMEOUT_MS: String(FACT_API_TIMEOUT_MS), CLAUDE_CODE_MAX_RETRIES: '2' }
  delete env.CLAUDE_CODE_RETRY_WATCHDOG
  return env
}

// 审查意见文本 → 判定：
// - 有以「事实错误：」「范围不足：」「漏答：」开头的行 → 不满足，逐条拆进 items（不以这三个词开头的行接到上一条后面）；
// - 否则有一行恰为 PASS → 满足；
// - 两样都没有（空文本、只有一句开场白之类）→ null，按失败处理（kind=empty-text）。
const ITEM_RE = /^(事实错误|范围不足|漏答)[:：]/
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
// claude -p --output-format json：成功时 is_error=false、result 是审查意见文本
function factVerdict(j) { return j && !j.is_error && typeof j.result === 'string' ? parseFactText(j.result) : null }

// 置信过滤（4.36.0，用户 2026-11-30 拍板 Q1-b 里的 I）：每条行末带「（置信 N）」，
// N 低于门槛的丢掉，不叫醒也不记进去重。没写分数的保留（审查模型漏写分数不该吞掉问题）。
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
    it.conf = itemConf(it.text)
    if (it.conf != null && it.conf < min) dropped++
    else kept.push(it)
  }
  return { kept, dropped }
}

// 去重键：事实错误按证据位置（「但 <路径:行号>」），取不到位置的与范围不足、漏答按第一个「」里的原句。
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
// transcript 里 pending 时刻之后出现了带叫醒标识（TAG_PREFIX）的 user 行或附件行，才算叫醒已送达，这时按最后一条回复分类、
// 记一行 kind=outcome，再删掉 pending。只看 stop_hook_active 不够：同步审查打回后的重写也带它，那时叫醒可能还没到。
// 分类：corrected 写了更正块（原说 / 实为）；already 回「已在 X 处更正」；explained 其余，按主模型核实后认为原文无误处理。
// 一次叫醒带几条时只能整体分一类，统计脚本另算单类叫醒的采纳率。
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
  return 'explained'
}
function wakeDelivered(raw, since) {
  for (const ln of String(raw).split('\n')) {
    if (!ln.includes(TAG_PREFIX)) continue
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

function buildFactInput(hookInput, contextLines, template) {
  const pre = contextLines.length ? contextLines.join('\n') : '[user]: （本轮用户提问未能读取）'
  const cond = template.split('$CWD').join(hookInput.cwd || '（未知）')
  return `<transcript>\n${pre}\n\n[assistant]: ${hookInput.last_assistant_message}\n</transcript>\n\n${cond}`
}

// 叫醒消息最前面的标识（4.27.0 用户要求）：让人与主模型一眼认出这是后台事实审查、是哪个模型审的。
// 采纳统计按 TAG_PREFIX 认叫醒是否送达：模型可配以后完整标识会变，4.38.0 之前的「· gemini-4-neon（agy）」也要认得出。
const TAG_PREFIX = '🔍【异步审查'
function tag(env = process.env) { return `${TAG_PREFIX} · ${factModel(env)}】` }

// 叫醒主模型的消息：点明审的是哪条回复（审查耗时长，叫醒时主模型可能已经往下做了），要求先核实再改。
function wakeText(reason, last) {
  return `后台事实审查（可读本机文件）审的是你开头为「${m.cut(last, 40)}」的那条回复，发现：\n${reason.trim()}\n` +
    '先用工具逐条核实。确有错：在回复开头写更正块（原说、实为、错因）后改正；核实后原文无误：用一两句说明依据，不必重写整条回复。' +
    '范围不足的：把它说没查的范围补查完再下结论；补查不了就把原结论改成条件式、写明只查了哪里，这也按更正块写。' +
    '你在后续回复里已经更正过的，只回一句「已在 X 处更正」。'
}

// 超时叫醒的消息：只为让用户知道这条没审到。主模型不复查、不重写，附一句提示。
// 4.31.0：不要求「然后结束本轮」——叫醒与同步审查的叫醒撞在同一回合时，模型会把同步审查要求的整条重写丢掉。
function timeoutText(sec, last) {
  return `后台事实审查审你开头为「${m.cut(last, 40)}」的那条回复时超时（${sec} 秒没有出结果），这条回复没有经过事实审查。\n` +
    `不复查、不重写那条回复。告诉用户一句：「上一条回复（开头为「${m.cut(last, 20)}」）的后台事实审查超时，没有审到。」\n` +
    '本轮手上已有的事（其他 hook 要求的重写、用户的新消息）照常做完，这一句附在回复末尾；手上没别的事就只回这一句。'
}

// 失败原因：claude -p 的 JSON 里 is_error 或 subtype 不是 success 时取 subtype 与 errors / result；
// 输出不合格式时摘 result 开头；都没有就取 stderr（模型名错时是 [claude-code:unrecognized_model] 那行），再没有就取失败类别。
function failDetail(kind, p) {
  try {
    const j = JSON.parse(p.stdout)
    if (j && (j.is_error || (j.subtype && j.subtype !== 'success'))) {
      const msg = [Array.isArray(j.errors) ? j.errors.join('；') : null, j.result].find((x) => typeof x === 'string' && x.trim())
      return `${j.subtype || 'error'}${msg ? `：${msg.trim()}` : ''}`
    }
    if (j && kind === 'empty-text') {
      const r = typeof j.result === 'string' ? j.result.trim() : ''
      return r ? `审查输出既没有 PASS 也没有问题行：${r}` : '审查输出为空'
    }
  } catch { /* stdout 不是 JSON */ }
  const lines = String(p.stderr || (p.error && (p.error.code || p.error.message)) || '').split('\n').map((l) => l.trim()).filter(Boolean)
  return lines.find((l) => /^(error[:：]|\[claude-code:)/i.test(l)) || lines.pop() || kind
}

// 非超时失败的叫醒消息：带报错原文，让用户知道是哪里坏了，主模型同样只附一句、手上的事照常做完。
function failText(detail, last) {
  return `后台事实审查审你开头为「${m.cut(last, 40)}」的那条回复时失败，报错：${m.cut(detail, 300)}\n这条回复没有经过事实审查。\n` +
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
  const skip = skipReason(hookInput.last_assistant_message, process.env)
  if (skip) { m.logFailure('skip', {}, 0, { stage: 'fact', reason: skip, chars: String(hookInput.last_assistant_message).trim().length }); return 0 }
  const claude = m.resolveClaude()
  if (!claude) return 0

  let contextLines = []
  try { if (hookInput.transcript_path) contextLines = m.buildContextLines(m.readTail(hookInput.transcript_path)) } catch { /* 只审最后一条回复 */ }
  const template = fs.readFileSync(path.join(__dirname, 'stop-fact-audit-prompt.txt'), 'utf8').trimEnd()
  const timeout = factTimeout(process.env)
  const t0 = Date.now()
  let failure = null
  const input = buildFactInput(hookInput, contextLines, template)
  const v = await m.judgeAsync(claude, input, {
    name: 'claude', timeout, audit: 'fact', args: factArgs(process.env, hookInput.cwd), env: factEnv(process.env),
    verdict: factVerdict, onFail: (kind, p) => { failure = { kind, p } },
  })
  const ms = Date.now() - t0
  // 判超时的口径同 judgeAsync：子进程被 SIGTERM 后的退出码不定，只能按耗时判
  const timedOut = !v && (failure ? failure.kind === 'timeout' : ms >= timeout - 200)
  const failed = !v && !timedOut && !!failure

  let items = v && v.ok === false && Array.isArray(v.items) ? v.items : []
  // 先按置信过滤再去重：被过滤掉的不记进已叫醒集合
  const fc = filterConf(items, minConf(process.env))
  items = fc.kept
  const total = items.length
  items = dedupeItems(items, hookInput.session_id)

  const wake = items.length > 0
  m.logFailure('run', {}, ms, {
    stage: 'fact', model: factModel(process.env), blocked: wake, timed_out: timedOut, failed,
    issues: items.length, deduped: total - items.length, low_conf: fc.dropped,
  })
  const last = hookInput.last_assistant_message
  if (wake) {
    savePending(hookInput.session_id, items)
    fs.writeSync(2, tag() + wakeText(items.map((it) => it.text).join('\n'), last))
    return 2
  }
  if (timedOut) { fs.writeSync(2, tag() + timeoutText(Math.round(timeout / 1000), last)); return 2 }
  if (failed) { fs.writeSync(2, tag() + failText(failDetail(failure.kind, failure.p), last)); return 2 }
  return 0
}

if (require.main === module) {
  main().then((code) => process.exit(code), () => process.exit(0))
}

module.exports = {
  itemConf, minConf, filterConf, classifyReply, wakeDelivered, settleOutcome, savePending, pendingFile, DEFAULT_MIN_CONF,
  itemKey, dedupeItems, parseFactText, factVerdict, factArgs, factEnv, factModel, factEffort, buildFactInput,
  wakeText, timeoutText, failText, failDetail, tag, TAG_PREFIX, factAuditEnabled, factTimeout, skipReason, minChars,
  DEFAULT_FACT_MODEL, DEFAULT_FACT_EFFORT, DEFAULT_MIN_CHARS, FACT_TIMEOUT_MS, FACT_API_TIMEOUT_MS, FACT_MAX_TURNS, SYS_FACT,
}
