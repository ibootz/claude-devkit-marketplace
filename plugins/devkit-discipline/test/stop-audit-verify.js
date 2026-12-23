#!/usr/bin/env node
// stop-audit-verify.js — stop-audit.js 的回归套件
//
// 用法：node plugins/devkit-discipline/test/stop-audit-verify.js
// 退出码 0 = 全绿，1 = 有用例失败。
//
// 判定模型用桩代替（DEVKIT_STOP_AUDIT_CLAUDE 指向一个按环境变量吐固定 structured_output 的
// node 脚本），只测本脚本自己的分支：放行条件、打回输出形态、fail-open、轮起点与摘录。
// 判定质量不在这里测，见 README 4.9.0 的离线评测。用 spawnSync 喂 stdin，不经 shell。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const { spawnSync } = require('child_process')

const HOOK = path.join(__dirname, '..', 'hooks', 'stop-audit.js')
const { buildContextLines, buildJudgeInput } = require(HOOK)
const DIR = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'wd-stop-audit-test-')))

let pass = 0
let fail = 0

function check(name, cond, detail) {
  if (cond) {
    pass += 1
  } else {
    fail += 1
    console.log(`FAIL ${name}${detail ? `\n     ${detail}` : ''}`)
  }
}

// 桩：STUB_MODE=block 吐 ok=false，pass 吐 ok=true，garbage 吐非 JSON，exit1 以退出码 1 结束，
// badtext 吐合法外层 JSON 但 result 里没有判定；带 --json-schema 时吐 structured_output，否则吐 result 文本；
// 每次被调用都在 STUB_LOG 追加一行，用来断言「没调模型」。
const STUB = path.join(DIR, 'stub-claude')
fs.writeFileSync(STUB, `#!/usr/bin/env node
const fs = require('fs')
const inp = fs.readFileSync(0, 'utf8')
const kind = inp.includes('回合末标记复核') ? 'hedge' : inp.includes('回合末后台事实审查') ? 'fact' : inp.includes('回合末裸值审查') ? 'bare' : inp.includes('回合末链接审查') ? 'link' : inp.includes('回合末卡点审查') ? 'stuck' : inp.includes('回合末释义审查') ? 'gloss' : 'source'
const argv = process.argv.slice(2)
const third = argv.includes('--settings')
if (process.env.STUB_ROUTE_LOG) fs.appendFileSync(process.env.STUB_ROUTE_LOG, kind + ':' + (third ? 'third:' + argv[argv.indexOf('--model') + 1] : 'sub:' + argv[argv.indexOf('--model') + 1]) + ':' + (process.env.ANTHROPIC_BASE_URL || '-') + '\\n')
if (process.env.STUB_LOG) fs.appendFileSync(process.env.STUB_LOG, kind + '\\n')
if (kind === 'hedge') {
  // STUB_HEDGE=keep（默认）全判真命中，drop 全剔除，garbage 吐解析不了的文本，exit1 退出码 1
  const hm = process.env.STUB_HEDGE || 'keep'
  if (hm === 'exit1') process.exit(1)
  const lines = [...inp.matchAll(/^第 (\\d+) 行（命中/gm)].map((x) => Number(x[1]))
  const v = hm === 'drop' ? { keep: [], drop: lines.map((n) => ({ line: n, why: '业务状态' })) } : { keep: lines, drop: [] }
  process.stdout.write(JSON.stringify({ result: hm === 'garbage' ? '我看都没问题' : JSON.stringify(v) }))
  process.exit(0)
}
if (process.env.STUB_ARGV_LOG) fs.appendFileSync(process.env.STUB_ARGV_LOG, JSON.stringify({ kind, argv, apiTimeout: process.env.API_TIMEOUT_MS, base: process.env.ANTHROPIC_BASE_URL || null, child: process.env.DEVKIT_STOP_AUDIT_CHILD, watchdog: process.env.CLAUDE_CODE_RETRY_WATCHDOG || null, maxRetries: process.env.CLAUDE_CODE_MAX_RETRIES || null, input: inp }) + '\\n')
if (third && process.env.STUB_THIRD) { const t = process.env.STUB_THIRD; if (t === 'exit1') process.exit(1); if (t === 'garbage') { process.stdout.write('not json'); process.exit(0) } }
const m = kind === 'source' ? process.env.STUB_MODE : (process.env['STUB_' + kind.toUpperCase()] || 'pass')
if (m === 'exit1') process.exit(1)
if (m === 'apierr') { process.stdout.write(JSON.stringify({ type: 'result', is_error: true, result: 'API Error: 503 No available channel for model gemini-4-neon under group default (distributor)' })); process.exit(1) }
if (m === 'sleep') Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 10000)
if (m === 'garbage') { process.stdout.write('not json'); process.exit(0) }
const R = { fact: '事实错误：回复说「X 不存在」，但 /tmp/a.js:3 写的是「function X」', source: '回合末出处审查：\\n- 测试', link: '回合末链接审查：\\n- 链接', stuck: '回合末卡点审查：\\n- 卡点', gloss: '回合末释义审查：\\n- 释义', bare: '回合末裸值审查：\\n- 裸值' }
const so = m === 'block' ? { ok: false, reason: R[kind] } : { ok: true, reason: '' }
if (process.env.STUB_TAIL_LOG) fs.appendFileSync(process.env.STUB_TAIL_LOG, (inp.includes('只输出一行 JSON') ? 'tail' : 'notail') + ':' + (argv.includes('--json-schema') ? 'schema' : 'text') + '\\n')
if (m === 'badtext') { process.stdout.write(JSON.stringify({ result: '我认为满足条件。' })); process.exit(0) }
if (kind === 'fact' && !argv.includes('--json-schema')) { process.stdout.write(JSON.stringify({ result: m === 'empty' ? '' : m === 'block' ? R.fact : 'PASS' })); process.exit(0) }
if (argv.includes('--json-schema')) process.stdout.write(JSON.stringify({ structured_output: so }))
else process.stdout.write(JSON.stringify({ result: '\\u0060\\u0060\\u0060json\\n' + JSON.stringify(so) + '\\n\\u0060\\u0060\\u0060' }))
`)
fs.chmodSync(STUB, 0o755)

function run(input, env = {}) {
  const log = path.join(DIR, `log-${pass + fail}`)
  const r = spawnSync('node', [HOOK], {
    input: typeof input === 'string' ? input : JSON.stringify(input),
    encoding: 'utf8',
    env: { ...process.env, DEVKIT_STOP_AUDIT: '', DEVKIT_STOP_AUDIT_CHILD: '', DEVKIT_STOP_AUDIT_CLAUDE: STUB, DEVKIT_STOP_AUDIT_LOG: path.join(DIR, 'default-audit.log'), STUB_LOG: log, ...env },
  })
  return { status: r.status, stdout: r.stdout, called: fs.existsSync(log) }
}

const base = { hook_event_name: 'Stop', stop_hook_active: false, last_assistant_message: '结论：X 不存在。' }

// ---- 放行与打回 ----
{
  const r = run(base, { STUB_MODE: 'block' })
  let j = null
  try { j = JSON.parse(r.stdout) } catch { /* 下面断言会报 */ }
  check('判不满足 → stdout 输出 decision=block', r.status === 0 && j && j.decision === 'block', r.stdout)
  check('打回 reason 原样取自判定结果', j && j.reason === '回合末出处审查：\n- 测试', r.stdout)
  check('打回输出里没有提示词原文', !r.stdout.includes('要判定的条件'), r.stdout)
}
{
  const r = run(base, { STUB_MODE: 'pass' })
  check('判满足 → 无输出放行', r.status === 0 && r.stdout === '' && r.called, r.stdout)
}
{
  const r = run({ ...base, stop_hook_active: true }, { STUB_MODE: 'block' })
  check('stop_hook_active=true → 不调模型直接放行', r.stdout === '' && !r.called)
  const r2 = run({ ...base, stop_hook_active: true, last_assistant_message: '重写后：这个默认值我没核实。' }, { STUB_MODE: 'pass' })
  check('stop_hook_active=true 仍核没查清标记、复核判真命中 → 打回', r2.stdout.includes('回合末标记核对'), r2.stdout)
  const kinds = fs.readFileSync(path.join(DIR, 'log-' + (pass + fail - 1)), 'utf8').trim().split('\n')
  check('stop_hook_active=true 只调标记复核一路', kinds.join() === 'hedge', kinds.join())
}
{
  const r = run(base, { STUB_MODE: 'block', DEVKIT_STOP_AUDIT: 'off' })
  check('DEVKIT_STOP_AUDIT=off → 不调模型直接放行', r.stdout === '' && !r.called)
}
{
  const r = run(base, { STUB_MODE: 'block', DEVKIT_STOP_AUDIT_CHILD: '1' })
  check('判定子进程里 → 不递归', r.stdout === '' && !r.called)
}
{
  const r = run({ ...base, last_assistant_message: '' }, { STUB_MODE: 'block' })
  check('没有 last_assistant_message → 放行', r.stdout === '' && !r.called)
}

// ---- fail-open ----
for (const [name, input, env] of [
  ['stdin 不是 JSON', 'oops', { STUB_MODE: 'block' }],
  ['判定输出不是 JSON', base, { STUB_MODE: 'garbage' }],
  ['判定进程退出码非 0', base, { STUB_MODE: 'exit1' }],
  ['claude 路径不存在', base, { STUB_MODE: 'block', DEVKIT_STOP_AUDIT_CLAUDE: path.join(DIR, 'nope') }],
  ['transcript_path 不存在', { ...base, transcript_path: path.join(DIR, 'nope.jsonl') }, { STUB_MODE: 'pass' }],
]) {
  const r = run(input, env)
  check(`fail-open：${name} → 退出码 0 且不打回`, r.status === 0 && !r.stdout.includes('"block"'), `${r.status} ${r.stdout}`)
}

// ---- 轮起点与摘录 ----
const user = (content, extra = {}) => ({ type: 'user', message: { role: 'user', content }, ...extra })
const toolUse = (name, input) => ({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'tool_use', id: 't', name, input }] } })
const toolResult = (content) => user([{ type: 'tool_result', tool_use_id: 't', content }])
const jsonl = (rows) => rows.map((r) => JSON.stringify(r)).join('\n') + '\n'
{
  const L = buildContextLines(jsonl([
    user('上一轮的问题'),
    toolUse('Bash', { command: 'ls old' }),
    toolResult('old'),
    user('本轮的问题'),
    toolUse('Bash', { command: 'ls /tmp' }),
    toolResult([{ type: 'text', text: 'a\nb' }]),
    user('<system-reminder>注入</system-reminder>', { isMeta: true }),
    toolUse('Agent', { description: '查 X', prompt: '去查' }),
    toolResult('done'),
  ]))
  const cur = L.slice(L.indexOf('[…以下是本轮…]') + 1)
  check('轮起点取最后一条真实用户提问', cur[0] === '[user]: 本轮的问题', L.join(' | '))
  check('tool_result 行与 isMeta 行不当轮起点', !cur.join('\n').includes('上一轮') && !L.join('\n').includes('注入'), L.join(' | '))
  check('上一轮的工具调用不进摘录', !L.join('\n').includes('ls old'), L.join(' | '))
  check('tool_use 摘录命令', L.includes('[tool_use Bash]: ls /tmp'), L.join(' | '))
  check('tool_result 数组形态拼成文本、换行转 ⏎', L.includes('[tool_result]: a ⏎ b'), L.join(' | '))
  check('Agent 摘录 description | prompt', L.includes('[tool_use Agent]: 查 X | 去查'), L.join(' | '))
}
{
  const L = buildContextLines(jsonl([user([{ type: 'text', text: '带图的提问' }, { type: 'image', source: {} }])]))
  check('数组形态的用户提问（带图）可作轮起点', L[0] === '[user]: 带图的提问', L.join(' | '))
}
{
  const rows = [user('问')]
  for (let i = 0; i < 200; i++) rows.push(toolUse('Bash', { command: `cmd-${i} ${'x'.repeat(200)}` }))
  const L = buildContextLines(jsonl(rows))
  check('超出预算时保留最近的、标出省略条数', L[1].startsWith('[…本轮更早的') && L[L.length - 1].includes('cmd-199'), L[1])
  check('摘录总量不超过预算', L.join('\n').length <= 12000 + 40, String(L.join('\n').length))
}
{
  // 4.35.0：干活途中补发的用户消息（queued_command 附件）进摘录，且不被预算挤掉
  const qc = (prompt, kind = 'human') => ({ type: 'attachment', attachment: { type: 'queued_command', prompt, origin: { kind } } })
  const rows = [user('问'), toolUse('Bash', { command: 'a' }), qc('改成从 tc 库导出')]
  for (let i = 0; i < 200; i++) rows.push(toolUse('Bash', { command: `cmd-${i} ${'x'.repeat(200)}` }))
  rows.push(qc('系统注入', 'system'))
  const L = buildContextLines(jsonl(rows))
  check('中途补充：queued_command 记成 [user 中途补充]，超预算也保留', L.includes('[user 中途补充]: 改成从 tc 库导出') && L.join('\n').includes('cmd-199'), L.slice(0, 4).join(' | '))
  check('中途补充：origin 不是 human 的不收', !L.join('\n').includes('系统注入'))
  check('中途补充：带上它后摘录总量仍不超预算', L.join('\n').length <= 12000 + 40, String(L.join('\n').length))
}
// ---- 前几轮问答（4.19.0 Q1-a）----
const said = (text) => ({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text }] } })
{
  const rows = []
  for (let i = 1; i <= 5; i++) rows.push(user(`第${i}问`), said(`第${i}答-中间`), toolUse('Bash', { command: 'x' }), toolResult('y'), said(`第${i}答-最终`))
  rows.push(user('本轮'), toolUse('Bash', { command: 'ls' }))
  const L = buildContextLines(jsonl(rows))
  const s = L.join('\n')
  check('前几轮：只带最近 3 轮、标明不在审查范围', L[0] === '[…前 3 轮问答，只供理解上下文，不在审查范围…]' && !s.includes('第2问') && s.includes('第3问') && s.includes('第5问'), L.join(' | '))
  check('前几轮：每轮取助手最后一段文字', s.includes('[前轮 assistant]: 第4答-最终') && !s.includes('第4答-中间'), L.join(' | '))
  check('前几轮：按时间正序、本轮在最后', L.indexOf('[前轮 user]: 第3问') < L.indexOf('[前轮 user]: 第5问') && L.indexOf('[…以下是本轮…]') < L.indexOf('[user]: 本轮'), L.join(' | '))
}
{
  const L = buildContextLines(jsonl([user('旧'), said('x'.repeat(5000)), user('q'.repeat(3000))]))
  const s = L.join('\n')
  check('前几轮：助手回复截到 800 字', L.find((l) => l.startsWith('[前轮 assistant]:')).length <= '[前轮 assistant]: '.length + 800, s.length)
  check('本轮提问截到 1500 字', L.find((l) => l.startsWith('[user]: q')).length === '[user]: '.length + 1500, s.length)
}
{
  const rows = []
  for (let i = 0; i < 3; i++) rows.push(user(`问${i}` + 'p'.repeat(700)), said(`答${i}` + 'r'.repeat(900)))
  rows.push(user('本轮'))
  const L = buildContextLines(jsonl(rows))
  const prev = L.slice(1, L.indexOf('[…以下是本轮…]')).join('\n')
  check('前几轮：3 轮都截满时合计仍在 6000 字内', prev.length <= 6000 && prev.includes('问0') && prev.includes('问2'), prev.length)
}
{
  const L = buildContextLines(jsonl([user('有答的一问'), said('答了'), user('被打断的一问'), toolUse('Bash', { command: 'ls' }), user('本轮')]))
  check('前几轮：没有文字回复的轮不占名额', L[0] === '[…前 1 轮问答，只供理解上下文，不在审查范围…]' && L.includes('[前轮 user]: 有答的一问') && !L.join('').includes('被打断'), L.join(' | '))
  const one = buildContextLines(jsonl([user('只有一问')]))
  check('只有本轮时不加前几轮标记', one[0] === '[user]: 只有一问' && one.length === 1, one.join(' | '))
}
{
  const L = buildContextLines(jsonl([user('真实提问'), toolUse('Bash', { command: 'a' }), user('This session is being continued…', { isCompactSummary: true, isVisibleInTranscriptOnly: true }), toolUse('Bash', { command: 'b' })]))
  check('auto-compact 摘要行不当轮起点', L[0] === '[user]: 真实提问' && L.includes('[tool_use Bash]: b'), L.join(' | '))
}
{
  check('无用户提问时返回空', buildContextLines(jsonl([toolResult('x')])).length === 0)
  check('损坏行被跳过', buildContextLines('not json\n' + jsonl([user('问')]))[0] === '[user]: 问')
}
{
  const s = buildJudgeInput({ ...base, cwd: '/p' }, ['[user]: 问'], 'A $ARGUMENTS B $ARGUMENTS')
  check('判定输入：$ARGUMENTS 全部替换', !s.includes('$ARGUMENTS') && s.split('last_assistant_message').length === 3, s)
  check('判定输入：带 harness 同款问句与 transcript 包装', s.startsWith('<transcript>\n[user]: 问\n\n[assistant]: 结论：X 不存在。\n</transcript>') && s.includes('Condition: A {'), s.slice(0, 200))
}

{
  const { childEnv } = require(HOOK)
  const third = { PATH: '/bin', ANTHROPIC_BASE_URL: 'https://api.deepseek.com/anthropic', ANTHROPIC_AUTH_TOKEN: 't', ANTHROPIC_API_KEY: 'k', ANTHROPIC_MODEL: 'deepseek-chat', ANTHROPIC_DEFAULT_SONNET_MODEL: 'deepseek-chat' }
  const e1 = childEnv(third)
  check('第三方端点 → 剥掉端点、凭据与模型覆盖', !('ANTHROPIC_BASE_URL' in e1) && !('ANTHROPIC_AUTH_TOKEN' in e1) && !('ANTHROPIC_API_KEY' in e1) && !('ANTHROPIC_MODEL' in e1) && !('ANTHROPIC_DEFAULT_SONNET_MODEL' in e1), JSON.stringify(e1))
  check('第三方端点 → 其它变量与防递归标记保留', e1.PATH === '/bin' && e1.DEVKIT_STOP_AUDIT_CHILD === '1', JSON.stringify(e1))
  const e2 = childEnv({ ANTHROPIC_BASE_URL: 'https://api.anthropic.com', ANTHROPIC_API_KEY: 'k' })
  check('官方地址 → 原样继承', e2.ANTHROPIC_BASE_URL === 'https://api.anthropic.com' && e2.ANTHROPIC_API_KEY === 'k', JSON.stringify(e2))
  const e3 = childEnv({ ANTHROPIC_API_KEY: 'k' })
  check('未设端点 → API key 原样继承', e3.ANTHROPIC_API_KEY === 'k', JSON.stringify(e3))
  check('端点写错（解析不了）→ 按第三方处理', !('ANTHROPIC_BASE_URL' in childEnv({ ANTHROPIC_BASE_URL: 'not a url' })))
  const e4 = childEnv({ CLAUDE_CODE_EFFORT_LEVEL: 'high', API_TIMEOUT_MS: '600000' })
  check('子进程推理强度固定 medium、不继承用户的 high', e4.CLAUDE_CODE_EFFORT_LEVEL === 'medium', JSON.stringify(e4))
  check('子进程单次请求超时固定 85 秒、不继承用户的 600 秒', e4.API_TIMEOUT_MS === '85000', JSON.stringify(e4))
}

// ---- 5.1.0 没查清标记的句子预扫（只挑句子交给出处那路，不直接打回）----
{
  const { hedgeSentences, buildJudgeInput, loadAudits } = require(HOOK)
  const h = hedgeSentences('根因找到了。\n- 超时阈值我没去看，应该是默认 600 秒不够用。\n是否已部署到 tf 待确认')
  check('预扫：挑出「应该是」「待确认」两句，不挑无标记句', h.includes('应该是默认 600 秒') && h.includes('待确认') && !h.includes('根因找到了'), h)
  check('预扫：5.2.0 起闭集标记归脚本核对，「推测」不再进模型那路', hedgeSentences('推测是缓存没清') === '（脚本没挑出带标记的句子）')
  const q = hedgeSentences('规则会审「应该是」「可能是」这类词。\n```\nconst s = "应该是"\n```\n用 `估计` 举例。\n> 原话：这个应该是 bug')
  check('预扫：引号引文、代码块、行内代码、> 引用行里的标记不挑', q === '（脚本没挑出带标记的句子）', q)
  check('预扫：空回复 → 占位文字', hedgeSentences('') === '（脚本没挑出带标记的句子）')
  const many = hedgeSentences(Array.from({ length: 50 }, (_, i) => `第${i}句可能是错的`).join('\n'))
  check('预扫：最多 30 句', many.split('\n').length === 30)
  const src = loadAudits({})[0].template
  const input = buildJudgeInput({ last_assistant_message: 'x' }, [], src, { HEDGE_SENTENCES: '- 甲推测乙' })
  check('预扫结果填进出处那路的 <标记句>', input.includes('<标记句>\n- 甲推测乙\n</标记句>') && !input.includes('$HEDGE_SENTENCES'))
}

// ---- 4.17.0 两路并行判定：出处 + 链接 ----
{
  const { loadAudits, mergeReasons } = require(HOOK)
  const on = loadAudits({})
  check('默认跑五路：source、link、stuck、gloss、bare', on.map((a) => a.kind).join(',') === 'source,link,stuck,gloss,bare')
  check('裸值那路只审裸值、带 $ARGUMENTS 与 $TURN_OUTPUTS', on[4].template.includes('回合末裸值审查') && on[4].template.includes('$ARGUMENTS') && on[4].template.includes('$TURN_OUTPUTS') && !on[4].template.includes('卡点没挂：'))
  for (const v of ['off', 'OFF', '0', 'false']) {
    check(`DEVKIT_BARE_VALUE_AUDIT=${v} → 去掉裸值那路`, loadAudits({ DEVKIT_BARE_VALUE_AUDIT: v }).map((a) => a.kind).join(',') === 'source,link,stuck,gloss')
  }
  check('卡点那路只审卡点、带 $ARGUMENTS', on[2].template.includes('回合末卡点审查') && on[2].template.includes('$ARGUMENTS') && !on[2].template.includes('释义自写：「'))
  check('释义那路只审释义、带 $ARGUMENTS', on[3].template.includes('回合末释义审查') && on[3].template.includes('$ARGUMENTS') && !on[3].template.includes('卡点没挂：'))
  check('五路提示词都要求全部列出、不再有条数上限', on.every((a) => a.template.includes('只跑一次') && a.template.includes('不设上限') && !a.template.includes('最多')))
  for (const v of ['off', '0', 'false']) {
    check(`DEVKIT_WIKI_AUDIT=${v} → 去掉卡点、释义两路`, loadAudits({ DEVKIT_WIKI_AUDIT: v }).map((a) => a.kind).join(',') === 'source,link,bare')
  }
  check('出处那路提示词不含链接类', !on[0].template.includes('编号没给链接') && on[0].template.includes('二、能查没查'))
  check('出处那路带 $HEDGE_SENTENCES 占位、写了派子代理出口', on[0].template.includes('$HEDGE_SENTENCES') && on[0].template.includes('出口一') && on[0].template.includes('写了「依据」不算出口'))
  check('链接那路提示词只审链接、带 $ARGUMENTS', on[1].template.includes('回合末链接审查') && on[1].template.includes('$ARGUMENTS') && !on[1].template.includes('能查没查'))
  for (const v of ['off', 'OFF', '0', 'false']) {
    const off = loadAudits({ CLICKABLE_PATHS: v })
    check(`CLICKABLE_PATHS=${v} → 去掉链接那路`, off.map((a) => a.kind).join(',') === 'source,stuck,gloss,bare')
  }
  check('CLICKABLE_PATHS=on → 五路', loadAudits({ CLICKABLE_PATHS: 'on' }).length === 5)
  const K = (kind, r) => ({ kind, verdict: { ok: false, reason: r } })
  check('合并：五路都打回 → 按出处、链接、卡点、释义、裸值排', mergeReasons([K('bare', 'E'), K('gloss', 'D'), K('stuck', 'C'), K('link', 'B'), K('source', 'A')]) === 'A\n\nB\n\nC\n\nD\n\nE')
  const S = { kind: 'source', verdict: { ok: false, reason: 'A' } }
  const L = { kind: 'link', verdict: { ok: false, reason: 'B' } }
  check('合并：两路都打回 → 出处在前、空一行', mergeReasons([L, S]) === 'A\n\nB')
  check('合并：一路放行、一路失败 → 空', mergeReasons([{ kind: 'source', verdict: { ok: true } }, { kind: 'link', verdict: null }]) === '')
  check('合并：出处失败、链接打回 → 只有链接', mergeReasons([{ kind: 'source', verdict: null }, L]) === 'B')
}
{
  const r = run(base, { STUB_MODE: 'pass', STUB_LINK: 'block' })
  let j = null
  try { j = JSON.parse(r.stdout) } catch { /* 下面断言会报 */ }
  check('端到端：只有链接打回 → reason 只含链接那路', j && j.decision === 'block' && j.reason === '回合末链接审查：\n- 链接', r.stdout)
}
{
  const r = run(base, { STUB_MODE: 'block', STUB_LINK: 'block' })
  let j = null
  try { j = JSON.parse(r.stdout) } catch { /* 下面断言会报 */ }
  check('端到端：两路都打回 → 合成一条', j && j.reason === '回合末出处审查：\n- 测试\n\n回合末链接审查：\n- 链接', r.stdout)
}
{
  const log = path.join(DIR, 'kinds-default')
  run(base, { STUB_MODE: 'pass', STUB_LOG: log, CLICKABLE_PATHS: '' })
  const kinds = fs.readFileSync(log, 'utf8').trim().split('\n').sort().join(',')
  check('端到端：默认五路各调一次', kinds === 'bare,gloss,link,source,stuck', kinds)
  const log2 = path.join(DIR, 'kinds-off')
  run(base, { STUB_MODE: 'pass', STUB_LOG: log2, CLICKABLE_PATHS: 'off' })
  check('端到端：CLICKABLE_PATHS=off 不调链接那路', fs.readFileSync(log2, 'utf8').trim().split('\n').sort().join(',') === 'bare,gloss,source,stuck')
  const log3 = path.join(DIR, 'kinds-wiki-off')
  run(base, { STUB_MODE: 'pass', STUB_LOG: log3, DEVKIT_WIKI_AUDIT: 'off' })
  check('端到端：DEVKIT_WIKI_AUDIT=off 只调出处、链接、裸值三路', fs.readFileSync(log3, 'utf8').trim().split('\n').sort().join(',') === 'bare,link,source')
  const log4 = path.join(DIR, 'kinds-bare-off')
  run(base, { STUB_MODE: 'pass', STUB_LOG: log4, DEVKIT_BARE_VALUE_AUDIT: 'off' })
  check('端到端：DEVKIT_BARE_VALUE_AUDIT=off 不调裸值那路', fs.readFileSync(log4, 'utf8').trim().split('\n').sort().join(',') === 'gloss,link,source,stuck')
}
{
  const r = run(base, { STUB_MODE: 'block', STUB_LINK: 'block', STUB_STUCK: 'block', STUB_GLOSS: 'block' })
  let j = null
  try { j = JSON.parse(r.stdout) } catch { /* 下面断言会报 */ }
  check('端到端：四路都打回 → 一次打回里四路问题全在', j && j.reason === '回合末出处审查：\n- 测试\n\n回合末链接审查：\n- 链接\n\n回合末卡点审查：\n- 卡点\n\n回合末释义审查：\n- 释义', r.stdout)
  const r2 = run({ ...base, stop_hook_active: true }, { STUB_MODE: 'block', STUB_STUCK: 'block', STUB_GLOSS: 'block' })
  check('端到端：已打回过一次 → 卡点、释义两路也不再审', r2.stdout.trim() === '', r2.stdout)
}
{
  const r = run(base, { STUB_MODE: 'exit1', STUB_LINK: 'block' })
  check('端到端：出处那路失败不影响链接那路打回', r.stdout.includes('回合末链接审查'), r.stdout)
}

// ---- 4.17.0 词条核对（wiki-check.js，不经模型）----
{
  const { checkWikiFile, wikiFilesThisTurn, parseSource, wikiReason } = require(path.join(__dirname, '..', 'hooks', 'wiki-check.js'))
  const { userPromptText } = require(HOOK)
  const docs = path.join(DIR, 'repo', 'docs')
  fs.mkdirSync(docs, { recursive: true })
  const SRC = path.join(docs, 'design.md')
  const pad = Array.from({ length: 60 }, (_, i) => `填充行 ${i + 1}`)
  pad[9] = '## 定时催办'
  pad[10] = '- **定时催办**：到期前一天自动提醒负责人，'
  pad[11] = '  提醒走钉钉工作通知。'
  pad[49] = '评估 Plugin 是给作答打分的规则包。'
  fs.writeFileSync(SRC, pad.join('\n') + '\n')
  const wikiDir = path.join(DIR, 'claude-wiki', 'repo')
  fs.mkdirSync(wikiDir, { recursive: true })
  const W = (name, body) => { const f = path.join(wikiDir, name); fs.writeFileSync(f, body); return f }
  const src = (line) => `—— [design.md:${line}](vscode://file${SRC}:${line})`

  const good = W('good.md', [
    '# 定时催办', '',
    '> 「定时催办：到期前一天自动提醒负责人，提醒走钉钉工作通知。」', src(11), '',
    '> 评估 Plugin 是……打分的规则包', src(50), '',
    '## 未找到', '- 谁负责维护', '',
    '## 相关词条', '- [评估 Plugin](./eval-plugin.md)', '',
    '<!-- 写于 2026-11-21，会话主题：测试 -->', '',
  ].join('\n'))
  check('词条核对：合格词条（跨行摘录、去粗体与列表符、删节号、未找到、相关词条、注释）→ 无问题', checkWikiFile(good).length === 0, JSON.stringify(checkWikiFile(good)))

  const prose = W('prose.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', src(11), '', '它的作用是减少逾期，这次改动会用到它。', ''].join('\n'))
  const pp = checkWikiFile(prose)
  check('词条核对：骨架外的自写句子 → 报出行号', pp.length === 1 && pp[0].includes('第 6 行') && pp[0].includes('自写句子'), JSON.stringify(pp))

  const dump = W('dump.md', ['---', 'schema_version: 1', 'delivery: "D-1"', 'lifecycle: done', 'phases:', '  define: done', '---', '', '# 背景', '正文一句。', ''].join('\n'))
  const dp = checkWikiFile(dump)
  check('词条核对：整份原文放进 claude-wiki（无摘录、自写行 >3）→ 只报一条「不是词条」', dp.length === 1 && dp[0].startsWith('整份文件不是词条') && dp[0].includes('claude-sources'), JSON.stringify(dp))
  const manyProse = W('many-prose.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', src(11), '', '句一。', '句二。', '句三。', '句四。', '句五。', ''].join('\n'))
  const mp = checkWikiFile(manyProse)
  check('词条核对：有摘录但自写行 >3 → 合成一条、列前 3 个行号与总数', mp.length === 1 && mp[0].includes('第 6、7、8 行等共 5 行') && mp[0].includes('自写句子'), JSON.stringify(mp))
  const threeProse = W('three-prose.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', src(11), '', '句一。', '句二。', '句三。', ''].join('\n'))
  check('词条核对：自写行 ≤3 → 仍逐行列出', checkWikiFile(threeProse).length === 3, JSON.stringify(checkWikiFile(threeProse)))

  const h2 = W('h2.md', ['# 定时催办', '', '## 是什么', '> 到期前一天自动提醒负责人', src(11), ''].join('\n'))
  check('词条核对：自写小标题（如「是什么」）→ 报出', checkWikiFile(h2).some((x) => x.includes('是什么')), JSON.stringify(checkWikiFile(h2)))

  const reword = W('reword.md', ['# 定时催办', '', '> 到期前一天会自动提醒负责的人', src(11), ''].join('\n'))
  check('词条核对：改了字的摘录 → 找不到逐字原文', checkWikiFile(reword).some((x) => x.includes('找不到逐字原文')), JSON.stringify(checkWikiFile(reword)))

  const splice = W('splice.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人……是给作答打分的规则包', src(11), ''].join('\n'))
  check('词条核对：用删节号拼两处原文 → 各片段都在文件里时放行（行号只核第一段）', checkWikiFile(splice).length === 0, JSON.stringify(checkWikiFile(splice)))
  const tiny = W('tiny.md', ['# 定时催办', '', '> 到期……提醒……负责', src(11), ''].join('\n'))
  check('词条核对：短于 4 字的片段 → 报「像在拼句」', checkWikiFile(tiny).some((x) => x.includes('像在拼句')), JSON.stringify(checkWikiFile(tiny)))

  const badLine = W('badline.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', src(58), ''].join('\n'))
  check('词条核对：行号注错（原文在 11 行、注 58 行）→ 报行号', checkWikiFile(badLine).some((x) => x.includes('行号注错')), JSON.stringify(checkWikiFile(badLine)))
  const outRange = W('outrange.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', src(999), ''].join('\n'))
  check('词条核对：行号超出文件范围 → 报出', checkWikiFile(outRange).some((x) => x.includes('超出文件范围')), JSON.stringify(checkWikiFile(outRange)))

  const noSrc = W('nosrc.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', '', '## 未找到', '- 维护人', ''].join('\n'))
  const ns = checkWikiFile(noSrc)
  check('词条核对：摘录下没有出处行 → 报出，且算「没有一段带出处的摘录」', ns.some((x) => x.includes('没有紧跟出处行')) && ns.some((x) => x.includes('没有一段带出处的摘录')), JSON.stringify(ns))

  const self = W('self.md', ['# 定时催办', '', '> 定时催办', `—— [good.md:1](vscode://file${good}:1)`, ''].join('\n'))
  check('词条核对：出处指向词条目录 → 报出', checkWikiFile(self).some((x) => x.includes('词条目录')), JSON.stringify(checkWikiFile(self)))

  check('出处解析：file:///abs#12 与 #L12 都认', parseSource(`file://${SRC}#12`).line === 12 && parseSource(`file://${SRC}#L12`).line === 12)
  check('出处解析：vscode 链接带列号也认', parseSource(`vscode://file${SRC}:12:3`).line === 12)
  check('出处解析：Windows 盘符去掉前导斜杠', parseSource('vscode://file/C:/a/b.md:3').file === 'C:/a/b.md')

  const raw = jsonl([
    user('上一轮'),
    toolUse('Write', { file_path: prose, content: '' }),
    user('本轮'),
    toolUse('Write', { file_path: good, content: '' }),
    toolUse('Edit', { file_path: reword, old_string: 'a', new_string: 'b' }),
    toolUse('Write', { file_path: path.join(DIR, 'not-wiki.md'), content: '' }),
    toolUse('Write', { file_path: reword, content: '' }),
  ])
  const files = wikiFilesThisTurn(raw, userPromptText)
  check('本轮词条：只取本轮、只取 claude-wiki 下的 md、去重', files.length === 2 && files[0] === good && files[1] === reword, JSON.stringify(files))
  const reason = wikiReason(raw, userPromptText)
  check('打回 reason：标题、只列不合格的词条、带改法', reason.startsWith('回合末词条核对') && reason.includes('reword.md') && !reason.includes('good.md：') && reason.includes('AI 理解'), reason)
  check('打回 reason：全合格 → 空', wikiReason(jsonl([user('本轮'), toolUse('Write', { file_path: good, content: '' })]), userPromptText) === '')
  check('打回 reason：词条已被删掉 → 不核', wikiReason(jsonl([user('本轮'), toolUse('Write', { file_path: path.join(wikiDir, 'gone.md'), content: '' })]), userPromptText) === '')

  // 真实原文形态：代码注释前缀、md 表格与链接、带空格与括号的路径
  const codeSrc = path.join(docs, 'hook.js')
  fs.writeFileSync(codeSrc, "'use strict'\n// 1. stop_hook_active=true（本轮已打回过一次）→ 直接放行，\n//    不调模型。\n# python 注释：默认只检查，\n# --apply 才改动。\n")
  const code = W('code.md', ['# stop_hook_active', '', '> stop_hook_active=true（本轮已打回过一次）→ 直接放行，不调模型。', `—— [hook.js:2](vscode://file${codeSrc}:2)`, '', '> 默认只检查，--apply 才改动。', `—— [hook.js:4](vscode://file${codeSrc}:4)`, ''].join('\n'))
  check('词条核对：跨行的 // 与 # 注释原文 → 去掉注释前缀后比对通过', checkWikiFile(code).length === 0, JSON.stringify(checkWikiFile(code)))
  const tblSrc = path.join(docs, 'table.md')
  fs.writeFileSync(tblSrc, '| 档 | 说明 |\n|---|---|\n| `SessionStart` | 背景规则，见 [hook-restraint](./x.md) 的强度阶梯 |\n')
  const tbl = W('tbl.md', ['# SessionStart', '', '> | SessionStart | 背景规则，见 hook-restraint 的强度阶梯 |', `—— [table.md:3](vscode://file${tblSrc}:3)`, ''].join('\n'))
  check('词条核对：摘 md 表格行（含行内代码与链接）→ 通过', checkWikiFile(tbl).length === 0, JSON.stringify(checkWikiFile(tbl)))
  const spDir = path.join(DIR, 'dir with space(1)')
  fs.mkdirSync(spDir, { recursive: true })
  fs.copyFileSync(SRC, path.join(spDir, 'design.md'))
  const enc = encodeURI(path.join(spDir, 'design.md')).replace(/\(/g, '%28').replace(/\)/g, '%29')
  const spOk = W('sp-ok.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', `—— [design.md:11](vscode://file${enc}:11)`, ''].join('\n'))
  check('词条核对：路径含空格与括号、按 %20 %28 %29 编码 → 通过', checkWikiFile(spOk).length === 0, JSON.stringify(checkWikiFile(spOk)))
  const spRaw = W('sp-raw.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', `—— [design.md:11](vscode://file${path.join(spDir, 'design.md')}:11)`, ''].join('\n'))
  const spr = checkWikiFile(spRaw)
  check('词条核对：路径空格括号没编码 → 报「出处格式不对」并给编码写法，不误报成自写句子', spr.some((x) => x.includes('出处格式不对') && x.includes('%20')) && !spr.some((x) => x.includes('自写句子') || x.includes('没有紧跟出处行')), JSON.stringify(spr))
  const many = W('many.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', src(11), '', '## 未找到', '- a1', '- a2', '- a3', '- a4', '- a5', '- a6', ''].join('\n'))
  check('词条核对：「未找到」超过 5 条 → 报出', checkWikiFile(many).some((x) => x.includes('超过 5 条')), JSON.stringify(checkWikiFile(many)))
  const ownSrc = W('own-src.md', ['# 定时催办', '', '> 到期前一天自动提醒负责人', src(11), ''].join('\n'))
  check('词条核对：出处文件本轮被 Write / Edit 过 → 不算现有原文', checkWikiFile(ownSrc, new Set([path.resolve(SRC)])).some((x) => x.includes('本轮被你改写过')), JSON.stringify(checkWikiFile(ownSrc, new Set([path.resolve(SRC)]))))
  // 4.21.0：远端内容（钉钉文档、网页）由读取命令落到 claude-sources/ 的快照可作出处；本轮 Write / Edit 过的快照不算
  const snapDir = path.join(DIR, 'claude-sources', 'repo')
  fs.mkdirSync(snapDir, { recursive: true })
  const SNAP = path.join(snapDir, 'remote-doc.md')
  fs.writeFileSync(SNAP, '<!-- 原址：https://example.invalid/doc ｜ 读于：2026-11-23 16:17:00 +0800 ｜ 命令：curl -sL -->\n- 归档任务每晚两点运行，失败时次日早上补跑一次。\n')
  const snapW = W('snap.md', ['# 归档任务', '', '> 归档任务每晚两点运行', `—— [remote-doc.md:2](vscode://file${SNAP}:2)`, ''].join('\n'))
  check('词条核对：出处是远端内容的快照（claude-sources/）→ 通过', checkWikiFile(snapW).length === 0, JSON.stringify(checkWikiFile(snapW)))
  check('词条核对：快照本轮被 Write / Edit 过 → 不算现有原文', checkWikiFile(snapW, new Set([path.resolve(SNAP)])).some((x) => x.includes('本轮被你改写过')), JSON.stringify(checkWikiFile(snapW, new Set([path.resolve(SNAP)]))))
  const { wikiFilesInReply } = require(path.join(__dirname, '..', 'hooks', 'wiki-check.js'))
  const inReply = wikiFilesInReply(`见 [定时催办](file://${encodeURI(prose)})（「到期前一天」），另 \`${reword}\``)
  check('回复里链到的词条：file:// 链接与行内代码路径都取到', inReply.length === 2 && inReply[0] === prose && inReply[1] === reword, JSON.stringify(inReply))
  const rr = wikiReason(jsonl([user('本轮')]), userPromptText, `复用旧词条 [定时催办](file://${prose})`)
  check('打回 reason：本轮没写、但回复里链到的旧词条也核', rr.includes('prose.md') && rr.includes('自写句子'), rr)
  const rr2 = wikiReason('', userPromptText, `[x](file://${prose})`)
  check('打回 reason：读不到 transcript 时仍核回复里链到的词条', rr2.includes('prose.md'), rr2)

  const tp = path.join(DIR, 'transcript-wiki.jsonl')
  fs.writeFileSync(tp, raw)
  const r = run({ ...base, transcript_path: tp }, { STUB_MODE: 'block' })
  let j = null
  try { j = JSON.parse(r.stdout) } catch { /* 下面断言会报 */ }
  check('端到端：模型打回与词条核对合成一条，词条在最后', j && j.reason.startsWith('回合末出处审查') && j.reason.includes('\n\n回合末词条核对'), r.stdout)
  const r2 = run({ ...base, transcript_path: tp }, { STUB_MODE: 'pass', DEVKIT_STOP_AUDIT_CLAUDE: path.join(DIR, 'no-such-claude') })
  check('端到端：找不到 claude 时词条核对照样打回', r2.stdout.includes('回合末词条核对'), r2.stdout)
  const r3 = run({ ...base, transcript_path: tp, stop_hook_active: true }, { STUB_MODE: 'pass' })
  check('端到端：stop_hook_active=true 时词条也不核（每轮只打回一次）', r3.stdout === '', r3.stdout)
}

// ---- 4.19.0 链接核对（term-links.js，不经模型）：每次出现都挂、括注原文逐字 ----
{
  const { bareRepeats, quoteProblems, termLinksReason } = require(path.join(__dirname, '..', 'hooks', 'term-links.js'))
  const src = path.join(DIR, 'tl-src.md')
  fs.writeFileSync(src, ['第一行', '本轮打回过一次就直接放行，不调模型。', '第三行'].join('\n'))
  const U = `file://${src}`
  const count = (m) => Object.fromEntries(bareRepeats(m).map((h) => [h.term, h.count]))
  check('裸写两次 → 计 2', count(`[定时催办](${U}#2) 是什么。定时催办会发提醒，定时催办之后再说。`)['定时催办'] === 2)
  check('每次都挂链接 → 不报', bareRepeats(`[定时催办](${U}#2) 与 [定时催办](${U}#2)`).length === 0)
  check('文件名:行号 标签 → 文件名裸写也算', count(`见 [tl-src.md:2](${U}#2)，tl-src.md 里写了`)['tl-src.md'] === 1)
  check('长词先数不重复：README.md:12 与 README.md', JSON.stringify(count(`[README.md:12](${U}#2) 然后 README.md:12 和 README.md`)) === '{"README.md:12":1,"README.md":1}')
  check('路径中段与 data.md 不算', bareRepeats(`[a.md](${U}#1) 见 data.md 与 x/a.md/y`).length === 0)
  check('围栏代码块与 https 链接不算', bareRepeats(`[keeper](${U}#1)\n\`\`\`\nkeeper run\n\`\`\`\n[x](https://e.com/keeper)`).length === 0)
  check('行内代码恰好等于词 → 算裸写', count(`[keeper](${U}#1) 和 \`keeper\``)['keeper'] === 1)
  check('行内代码里更长的命令 → 不算', bareRepeats(`[keeper](${U}#1) 跑 \`keeper run --all\``).length === 0)
  check('非本机链接的标签不进词表', bareRepeats(`[keeper](https://e.com) 与 keeper`).length === 0)
  check('括注是原文 → 不报', quoteProblems(`[放行](${U}#2)（「本轮打回过一次就直接放行」）`).length === 0)
  check('括注用 …… 删节 → 不报', quoteProblems(`[放行](${U}#2)（「本轮打回过……不调模型」）`).length === 0)
  {
    const sideDir = path.join(DIR, 'claude-side', 'r'); fs.mkdirSync(sideDir, { recursive: true })
    const side = path.join(sideDir, 'bg.md'); fs.writeFileSync(side, '模型写的一句背景说明文字\n')
    check('括注摘自外挂文档（claude-side）→ 报：那是模型生成的', quoteProblems(`[背景](file://${side}#1)（「模型写的一句背景说明文字」）`).length === 1)
  }
  check('括注是改写 → 报', quoteProblems(`[放行](${U}#2)（「打回一次后就不再审」）`).length === 1)
  check('括注不带「」 → 不归这里', quoteProblems(`[放行](${U}#2)（我说的白话）`).length === 0)
  check('4.24.0 链解释文件 + 「AI 理解」括注（不加「」）→ 不报', quoteProblems('[审批流转](file:///nonexistent/claude-explain/kit/approval-flow.md)（AI 理解：提交后按角色逐级审）').length === 0)
  check('4.24.0「AI 理解」括注里套「」冒充原文 → 仍按原文比对、报', quoteProblems(`[放行](${U}#2)（「AI 理解：打回一次就放行」）`).length === 1)
  check('不带行号的文件按全文比对', quoteProblems(`[词条](${U})（「不调模型」）`).length === 0 && quoteProblems(`[词条](${U})（「随便编的」）`).length === 1)
  const many = Array.from({ length: 9 }, (_, i) => `[词${i}号](${U}#2) 词${i}号`).join('\n')
  check('不截断：9 个词全列', (termLinksReason(many).match(/号」1 处/g) || []).length === 9)
  check('全合格 → 空串', termLinksReason(`[词](${U}#2)（「不调模型」）`) === '')
  // 4.21.0 拍板 a：claude-sources/ 下的快照本轮被 Write / Edit 过 → 打回；不在这个目录的本轮改过的文件不受影响
  {
    const snapDir = path.join(DIR, 'claude-sources', 'tl'); fs.mkdirSync(snapDir, { recursive: true })
    const snap = path.join(snapDir, 'remote.md'); fs.writeFileSync(snap, '<!-- 原址：x -->\n归档任务每晚两点运行。\n')
    const msgFile = `[定时归档](file://${snap}#2)（「归档任务每晚两点运行」）`
    const msgVs = `[定时归档](vscode://file${snap}:2)（「归档任务每晚两点运行」）`
    const w = new Set([path.resolve(snap)])
    check('快照本轮没写过 → 不报', quoteProblems(msgFile, new Set()).length === 0 && quoteProblems(msgFile).length === 0)
    check('快照本轮被 Write 过（file:// 带 #行号）→ 报', (quoteProblems(msgFile, w)[0] || {}).problem?.includes('本轮被你用 Write / Edit 写过'), JSON.stringify(quoteProblems(msgFile, w)))
    check('快照本轮被 Write 过（vscode://file 带 :行号）→ 报', quoteProblems(msgVs, w).length === 1)
    check('快照本轮被 Write 过（不带行号）→ 报', quoteProblems(`[定时归档](file://${snap})（「归档任务每晚两点运行」）`, w).length === 1)
    check('项目文件本轮改过、括注逐字对得上 → 不报（只查 claude-sources/）', quoteProblems(`[放行](${U}#2)（「本轮打回过一次就直接放行」）`, new Set([path.resolve(src)])).length === 0)
    const tp = path.join(DIR, 'tl-snap.jsonl')
    fs.writeFileSync(tp, jsonl([user('查一下归档'), toolUse('Write', { file_path: snap, content: 'x' }), toolResult('ok')]))
    const r = run({ ...base, transcript_path: tp, last_assistant_message: msgFile }, { STUB_MODE: 'pass' })
    let j = null
    try { j = JSON.parse(r.stdout) } catch { /* 下面断言会报 */ }
    check('端到端：本轮 Write 了快照再引用 → 打回', j && j.decision === 'block' && j.reason.includes('出处快照 remote.md'), r.stdout)
    fs.writeFileSync(tp, jsonl([user('查一下归档'), toolUse('Bash', { command: 'curl -sL x > remote.md' }), toolResult('ok')]))
    const r2 = run({ ...base, transcript_path: tp, last_assistant_message: msgFile }, { STUB_MODE: 'pass' })
    check('端到端：快照由 Bash 读取命令落盘 → 放行', r2.stdout.trim() === '', r2.stdout)
  }
  const r = run({ ...base, last_assistant_message: `[定时催办](${U}#2) 然后定时催办。` }, { STUB_MODE: 'pass' })
  let j = null
  try { j = JSON.parse(r.stdout) } catch { /* 下面断言会报 */ }
  check('端到端：模型全放行、机械核对仍打回', j && j.decision === 'block' && j.reason.includes('「定时催办」1 处'), r.stdout)
  const r2 = run({ ...base, last_assistant_message: `[定时催办](${U}#2) 然后定时催办。` }, { STUB_MODE: 'pass', CLICKABLE_PATHS: 'off' })
  check('端到端：CLICKABLE_PATHS=off 不跑链接核对', r2.stdout.trim() === '', r2.stdout)
}

// ---- 第三方 settings 解析与参数（4.20.0 起只给后台事实审查用；同步四路恒走订阅）----
{
  const { thirdPartySettings, routeArgs, routeEnv } = require(HOOK)
  const sf = path.join(DIR, 'settings.third.json')
  fs.writeFileSync(sf, '{"env":{}}')
  check('没设开关 → 不走第三方', thirdPartySettings({}) === null)
  check('文件不存在 → 当没开', thirdPartySettings({ DEVKIT_STOP_AUDIT_SETTINGS: path.join(DIR, 'nope.json') }) === null)
  check('文件存在 → 返回路径', thirdPartySettings({ DEVKIT_STOP_AUDIT_SETTINGS: sf }) === sf)
  check('订阅参数：模型仍是 claude-sonnet-5-5', routeArgs(null)[routeArgs(null).indexOf('--model') + 1] === 'claude-sonnet-5-5')
  check('订阅参数：不带 --json-schema（单轮文本判定）', !routeArgs(null).includes('--json-schema'))
  check('订阅参数：带 --effort medium', routeArgs(null)[routeArgs(null).indexOf('--effort') + 1] === 'medium')
  const e = routeEnv({ ANTHROPIC_BASE_URL: 'https://api.anthropic.com', ANTHROPIC_AUTH_TOKEN: 'x' }, sf)
  check('第三方子进程剥掉父进程的 ANTHROPIC_*', e.ANTHROPIC_BASE_URL === undefined && e.ANTHROPIC_AUTH_TOKEN === undefined)

  const rl = path.join(DIR, 'route-sync')
  const lg = path.join(DIR, 'route-sync.log')
  const r = run(base, { STUB_MODE: 'block', STUB_ROUTE_LOG: rl, DEVKIT_STOP_AUDIT_SETTINGS: sf, DEVKIT_STOP_AUDIT_LOG: lg })
  const rows = fs.readFileSync(rl, 'utf8').trim().split('\n')
  check('端到端：设了 DEVKIT_STOP_AUDIT_SETTINGS，同步五路仍只走订阅各一次', rows.length === 5 && rows.every((x) => x.includes(':sub:claude-sonnet-5-5')), rows.join(' | '))
  check('端到端：同步路的打回照常生效', r.stdout.includes('回合末出处审查'), r.stdout)
  const lgRows = fs.readFileSync(lg, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
  const oks = lgRows.filter((o) => o.kind === 'ok')
  check('成功判定记日志、route=subscription、五路各一行', oks.length === 5 && oks.every((o) => o.route === 'subscription') && oks.map((o) => o.audit).sort().join(',') === 'bare,gloss,link,source,stuck', JSON.stringify(oks))
  const runRow = lgRows.filter((o) => o.kind === 'run')
  check('整次审查记一行 kind=run、stage=sync、blocked=true', runRow.length === 1 && runRow[0].stage === 'sync' && runRow[0].blocked === true && typeof runRow[0].ms === 'number', JSON.stringify(runRow))
}

// ---- 后台事实审查 stop-fact-audit.js（asyncRewake；4.39.0 起走订阅 claude -p）----
{
  const FACT = path.join(__dirname, '..', 'hooks', 'stop-fact-audit.js')
  // claude 桩（只供事实审查用）：提示词从 stdin 读；STUB_FA 选输出形态；每次调用在 STUB_LOG 追加一行
  const FC = path.join(DIR, 'stub-claude-fact')
  fs.writeFileSync(FC, `#!/usr/bin/env node
const fs = require('fs')
const argv = process.argv.slice(2)
const inp = fs.readFileSync(0, 'utf8')
if (process.env.STUB_LOG) fs.appendFileSync(process.env.STUB_LOG, 'fact\\n')
if (process.env.STUB_ARGV_LOG) fs.appendFileSync(process.env.STUB_ARGV_LOG, JSON.stringify({ argv, child: process.env.DEVKIT_STOP_AUDIT_CHILD, apiTimeout: process.env.API_TIMEOUT_MS, effortEnv: process.env.CLAUDE_CODE_EFFORT_LEVEL, watchdog: process.env.CLAUDE_CODE_RETRY_WATCHDOG || null, maxRetries: process.env.CLAUDE_CODE_MAX_RETRIES || null, base: process.env.ANTHROPIC_BASE_URL || null, input: inp }) + '\\n')
const m = process.env.STUB_FA || 'pass'
const out = (result, extra = {}) => process.stdout.write(JSON.stringify({ type: 'result', subtype: 'success', is_error: false, result, ...extra }))
if (m === 'badmodel') { process.stdout.write(JSON.stringify({ type: 'result', subtype: 'success', is_error: true, result: "There's an issue with the selected model (x). It may not exist or you may not have access to it.", terminal_reason: 'api_error' })); process.stderr.write('[claude-code:unrecognized_model] {"model":"x"}\\n'); process.exit(1) }
if (m === 'maxturns') { process.stdout.write(JSON.stringify({ type: 'result', subtype: 'error_max_turns', is_error: true, errors: ['Reached maximum number of turns (30)'] })); process.exit(1) }
if (m === 'exit1') { process.stderr.write('a\\nboom\\n'); process.exit(1) }
if (m === 'sleep') Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 10000)
if (m === 'garbage') { process.stdout.write('not json'); process.exit(0) }
if (m === 'empty') { out(''); process.exit(0) }
if (m === 'preamble') { out('I will check the file first.'); process.exit(0) }
if (m === 'block') { out('事实错误：回复说「X 不存在」，但 /tmp/a.js:3 写的是「function X」'); process.exit(0) }
if (m === 'conf') { out('事实错误：回复说「X 不存在」，但 /tmp/a.js:3 写的是「function X」（置信 95）\\n漏答：用户问「Y 呢」，回复没有回应。（置信 50）\\n范围不足：回复断定「X 只有 a.js 一处在用」，但本轮只查了 Grep X /proj/demo/a.js，其余目录没查。（置信 85）'); process.exit(0) }
if (m === 'lowonly') { out('事实错误：回复说「X 不存在」，但 /tmp/a.js:3 写的是「function X」（置信 40）'); process.exit(0) }
out('PASS\\n')
`)
  fs.chmodSync(FC, 0o755)
  const runFact = (input, env = {}) => {
    const log = path.join(DIR, `flog-${pass + fail}`)
    const r = spawnSync('node', [FACT], {
      input: typeof input === 'string' ? input : JSON.stringify(input),
      encoding: 'utf8',
      env: { ...process.env, DEVKIT_STOP_AUDIT: '', DEVKIT_STOP_AUDIT_CHILD: '', DEVKIT_FACT_AUDIT: '', DEVKIT_FACT_AUDIT_MODEL: '', DEVKIT_FACT_AUDIT_EFFORT: '', DEVKIT_FACT_AUDIT_MIN_CHARS: '0', DEVKIT_FACT_AUDIT_SEEN_DIR: path.join(DIR, `seen-${pass + fail}`), DEVKIT_STOP_AUDIT_CLAUDE: FC, DEVKIT_STOP_AUDIT_LOG: path.join(DIR, 'fact-default.log'), STUB_LOG: log, ...env },
    })
    return { status: r.status, stdout: r.stdout, stderr: r.stderr, called: fs.existsSync(log) }
  }
  const fb = { ...base, cwd: '/proj/demo', last_assistant_message: '结论：X 不存在，见 a.js。' }
  const TAG = '🔍【异步审查 · claude-sonnet-5-5】'

  const al = path.join(DIR, 'fact-argv')
  const lg = path.join(DIR, 'fact-pass.log')
  const r1 = runFact(fb, { STUB_FA: 'pass', STUB_ARGV_LOG: al, DEVKIT_STOP_AUDIT_LOG: lg, CLAUDE_CODE_RETRY_WATCHDOG: '1' })
  check('事实审查：判满足 → 退出码 0、不写 stderr', r1.status === 0 && r1.stderr === '' && r1.called, `${r1.status} ${r1.stderr}`)
  const calls = fs.readFileSync(al, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
  const a = calls[0].argv
  const after = (f) => a[a.indexOf(f) + 1]
  check('事实审查：只调一次 claude', calls.length === 1, String(calls.length))
  check('事实审查：claude -p、默认 claude-sonnet-5-5、effort medium、json 输出、不落会话', a[0] === '-p' && after('--model') === 'claude-sonnet-5-5' && after('--effort') === 'medium' && after('--output-format') === 'json' && a.includes('--no-session-persistence'), JSON.stringify(a))
  check('事实审查：只放行 Read、Grep、Glob，Bash 与写工具、Agent 禁用', after('--allowedTools') === 'Read,Grep,Glob' && ['Bash', 'Write', 'Edit', 'Agent', 'WebFetch'].every((t) => after('--disallowedTools').split(',').includes(t)), JSON.stringify(a))
  check('事实审查：--add-dir 加会话 cwd、--max-turns 30、只读项目设置、不挂 MCP', after('--add-dir') === '/proj/demo' && after('--max-turns') === '30' && after('--setting-sources') === 'project' && a.includes('--strict-mcp-config'), JSON.stringify(a))
  check('事实审查：审查员身份走 --system-prompt，不拼进输入', after('--system-prompt').startsWith('你是 Claude Code 会话的后台事实审查员') && !calls[0].input.includes('你是 Claude Code 会话的后台事实审查员'), JSON.stringify(after('--system-prompt')))
  check('事实审查：子进程带防递归标记、effort 环境同参数、API 超时 150 秒', calls[0].child === '1' && calls[0].effortEnv === 'medium' && calls[0].apiTimeout === '150000', JSON.stringify(calls[0]))
  check('事实审查：剥掉 CLAUDE_CODE_RETRY_WATCHDOG、重试上限 2', calls[0].watchdog === null && calls[0].maxRetries === '2', JSON.stringify(calls[0]))
  check('事实审查：输入里 $CWD 已替换、带被审回复', calls[0].input.includes('项目目录：/proj/demo') && !calls[0].input.includes('$CWD') && calls[0].input.includes('[assistant]: 结论：X 不存在'), calls[0].input.slice(0, 300))
  check('事实审查：输入不带同步路的「只输出一行 JSON」，也不再要求冷审', !calls[0].input.includes('只输出一行 JSON') && !calls[0].input.includes('冷审'))
  const rows = fs.readFileSync(lg, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
  check('事实审查：成功记 kind=ok、audit=fact、route=claude', rows.some((o) => o.kind === 'ok' && o.audit === 'fact' && o.route === 'claude'), JSON.stringify(rows))
  check('事实审查：记 kind=run、stage=fact、blocked=false、带 model', rows.some((o) => o.kind === 'run' && o.stage === 'fact' && o.blocked === false && o.model === 'claude-sonnet-5-5'), JSON.stringify(rows))
  {
    const al2 = path.join(DIR, 'fact-argv-env')
    runFact(fb, { STUB_FA: 'pass', STUB_ARGV_LOG: al2, DEVKIT_FACT_AUDIT_MODEL: 'claude-opus-5-5', DEVKIT_FACT_AUDIT_EFFORT: 'HIGH' })
    const c = JSON.parse(fs.readFileSync(al2, 'utf8').trim().split('\n')[0])
    const af = (f) => c.argv[c.argv.indexOf(f) + 1]
    check('事实审查：DEVKIT_FACT_AUDIT_MODEL / _EFFORT 改模型与思考等级', af('--model') === 'claude-opus-5-5' && af('--effort') === 'high' && c.effortEnv === 'high', JSON.stringify(c.argv))
    const fa = require(FACT)
    check('factModel / factEffort：非法值回默认', fa.factModel({ DEVKIT_FACT_AUDIT_MODEL: 'a b' }) === 'claude-sonnet-5-5' && fa.factModel({ DEVKIT_FACT_AUDIT_MODEL: 'claude-opus-5-5[1m]' }) === 'claude-opus-5-5[1m]' && fa.factEffort({ DEVKIT_FACT_AUDIT_EFFORT: 'ultra' }) === 'medium')
    check('tag：带当前模型名；TAG_PREFIX 认得出 4.38.0 之前的 agy 标识', fa.tag({ DEVKIT_FACT_AUDIT_MODEL: 'claude-opus-5-5' }) === '🔍【异步审查 · claude-opus-5-5】' && '🔍【异步审查 · gemini-4-neon（agy）】'.startsWith(fa.TAG_PREFIX))
  }
  {
    const al3 = path.join(DIR, 'fact-argv-third')
    runFact(fb, { STUB_FA: 'pass', STUB_ARGV_LOG: al3, ANTHROPIC_BASE_URL: 'https://api.deepseek.com/anthropic' })
    const c = JSON.parse(fs.readFileSync(al3, 'utf8').trim().split('\n')[0])
    check('事实审查：主会话走第三方端点时剥掉端点（只走订阅）', c.base === null, JSON.stringify(c.base))
  }

  const lg2 = path.join(DIR, 'fact-block.log')
  const r2 = runFact(fb, { STUB_FA: 'block', DEVKIT_STOP_AUDIT_LOG: lg2 })
  check('事实审查：判不满足 → 退出码 2（叫醒主模型）', r2.status === 2, `${r2.status} ${r2.stderr}`)
  check('事实审查：stderr 带判定理由与被审回复开头', r2.stderr.includes('/tmp/a.js:3') && r2.stderr.includes('「结论：X 不存在'), r2.stderr)
  check('事实审查：stderr 要求先核实再改', r2.stderr.includes('先用工具逐条核实'), r2.stderr)
  check('事实审查：叫醒文本以模型标识开头', r2.stderr.startsWith(TAG + '后台事实审查'), r2.stderr.slice(0, 60))
  check('事实审查：stdout 为空（不走 decision=block）', r2.stdout === '', r2.stdout)
  check('事实审查：叫醒时 run 行 blocked=true', fs.readFileSync(lg2, 'utf8').trim().split('\n').map((l) => JSON.parse(l)).some((o) => o.kind === 'run' && o.stage === 'fact' && o.blocked === true))

  for (const [name, input, env] of [
    ['DEVKIT_FACT_AUDIT=off', fb, { STUB_FA: 'block', DEVKIT_FACT_AUDIT: 'off' }],
    ['DEVKIT_STOP_AUDIT=off', fb, { STUB_FA: 'block', DEVKIT_STOP_AUDIT: 'off' }],
    ['判定子进程里', fb, { STUB_FA: 'block', DEVKIT_STOP_AUDIT_CHILD: '1' }],
    ['stop_hook_active=true（叫醒那一轮）', { ...fb, stop_hook_active: true }, { STUB_FA: 'block' }],
    ['没有 last_assistant_message', { ...fb, last_assistant_message: '' }, { STUB_FA: 'block' }],
    ['claude 路径不存在', fb, { STUB_FA: 'block', DEVKIT_STOP_AUDIT_CLAUDE: path.join(DIR, 'nope') }],
  ]) {
    const r = runFact(input, env)
    check(`事实审查：${name} → 不调模型、退出码 0`, r.status === 0 && !r.called && r.stderr === '', `${r.status} ${r.called} ${r.stderr}`)
  }
  {
    const r = runFact('oops', { STUB_FA: 'block' })
    check('事实审查 没跑判定：stdin 不是 JSON → 退出码 0、不叫醒', r.status === 0 && r.stderr === '', `${r.status} ${r.stderr}`)
  }

  // ---- 4.39.0 机械闸 ----
  {
    const glg = path.join(DIR, 'gate.log')
    const long = '这一段是解释性的文字，并未引用任何具体位置。'.repeat(12)
    const r = runFact(fb, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_MIN_CHARS: '', DEVKIT_STOP_AUDIT_LOG: glg })
    const r2 = runFact({ ...fb, last_assistant_message: long }, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_MIN_CHARS: '', DEVKIT_STOP_AUDIT_LOG: glg })
    const r3 = runFact({ ...fb, last_assistant_message: long + '见 `a.js`' }, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_MIN_CHARS: '' })
    const sk = fs.readFileSync(glg, 'utf8').trim().split('\n').map((l) => JSON.parse(l)).filter((o) => o.kind === 'skip')
    check('机械闸：默认 200 字以下不审、不调模型、记 skip=short', r.status === 0 && !r.called && sk.some((o) => o.reason === 'short' && o.stage === 'fact'), `${r.status} ${r.called} ${JSON.stringify(sk)}`)
    check('机械闸：够长但没有反引号、路径、数字、状态词 → 不审，记 skip=no-anchor', r2.status === 0 && !r2.called && sk.some((o) => o.reason === 'no-anchor'), `${r2.status} ${r2.called}`)
    check('机械闸：够长且有锚点 → 照审', r3.status === 2 && r3.called, `${r3.status} ${r3.called}`)
    const fa = require(FACT)
    check('skipReason：MIN_CHARS=0 时只看锚点；数字、路径、状态词都算锚点', fa.skipReason('a', { DEVKIT_FACT_AUDIT_MIN_CHARS: '0' }) === 'no-anchor' && fa.skipReason('共 3 处', { DEVKIT_FACT_AUDIT_MIN_CHARS: '0' }) === null && fa.skipReason('见 /a/b', { DEVKIT_FACT_AUDIT_MIN_CHARS: '0' }) === null && fa.skipReason('已推送', { DEVKIT_FACT_AUDIT_MIN_CHARS: '0' }) === null && fa.minChars({ DEVKIT_FACT_AUDIT_MIN_CHARS: '-1' }) === 200)
  }

  const lg3 = path.join(DIR, 'fact-fail.log')
  for (const [name, env, want] of [
    ['模型名错：带 is_error 的 result 原文', { STUB_FA: 'badmodel' }, "success：There's an issue with the selected model"],
    ['到 --max-turns 上限：带 subtype 与 errors', { STUB_FA: 'maxturns' }, 'error_max_turns：Reached maximum number of turns (30)'],
    ['退出码非 0、stdout 空：取 stderr 最后一行', { STUB_FA: 'exit1' }, 'boom'],
    ['输出不是 JSON', { STUB_FA: 'garbage' }, 'bad-json'],
    ['审查意见为空', { STUB_FA: 'empty' }, '审查输出为空'],
    ['只有开场白、既无 PASS 也无问题行', { STUB_FA: 'preamble' }, '既没有 PASS 也没有问题行：I will check'],
  ]) {
    const r = runFact(fb, { ...env, DEVKIT_STOP_AUDIT_LOG: lg3 })
    check(`事实审查 失败也叫醒：${name}`, r.status === 2 && r.stderr.startsWith(TAG) && r.stderr.includes('时失败') && r.stderr.includes('不复查、不重写') && r.stderr.includes('照常做完') && !r.stderr.includes('结束本轮') && r.stderr.includes(want), `${r.status} ${r.stderr}`)
  }
  {
    const fa = require(FACT)
    check('parseFactText：单独一行 PASS → 满足', JSON.stringify(fa.parseFactText('PASS')) === '{"ok":true,"reason":""}' && fa.parseFactText('**PASS**\n').ok === true)
    check('parseFactText：问题行 → 不满足、理由为整段文本（同时有 PASS 也算不满足）', fa.parseFactText('事实错误：回复说「a」，但 /x:1 写的是「b」').ok === false && fa.parseFactText('- 漏答：用户问「q」，回复没有回应。\nPASS').ok === false)
    check('parseFactText：非空但既无 PASS 也无问题行 → null（按失败处理）', fa.parseFactText('回复第 3 段的数字对不上') === null)
    check('parseFactText：空文本 → null', fa.parseFactText('') === null && fa.parseFactText('  ') === null && fa.parseFactText(undefined) === null)
    check('parseFactText：不再认冷审行', fa.parseFactText('冷审：回复断定「A」。盲问：A 在哪？') === null)
    check('factVerdict：is_error 为真 → null', fa.factVerdict({ is_error: true, result: 'PASS' }) === null && fa.factVerdict({ is_error: false, result: 'PASS' }).ok === true)
    check('failDetail：什么都没有时退回失败类别', fa.failDetail('bad-json', { stdout: 'x', stderr: '' }) === 'bad-json')
    check('failDetail：stderr 里 [claude-code:…] 那行优先', fa.failDetail('exit-nonzero', { stdout: '', stderr: '[claude-code:unrecognized_model] {"model":"x"}\nlast' }).startsWith('[claude-code:unrecognized_model]'))
  }
  const lg4 = path.join(DIR, 'fact-timeout.log')
  const r4 = runFact(fb, { STUB_FA: 'sleep', DEVKIT_FACT_AUDIT_TIMEOUT_MS: '1000', DEVKIT_STOP_AUDIT_LOG: lg4 })
  check('事实审查：超时 → 退出码 2（也叫醒）', r4.status === 2, `${r4.status} ${r4.stderr}`)
  check('事实审查：超时叫醒同样以标识开头', r4.stderr.startsWith(TAG), r4.stderr.slice(0, 60))
  check('事实审查：超时叫醒文案点明没审到、带被审回复开头、不要求复查', r4.stderr.includes('超时') && r4.stderr.includes('没有经过事实审查') && r4.stderr.includes('「结论：X 不存在') && r4.stderr.includes('不复查、不重写') && r4.stderr.includes('照常做完') && !r4.stderr.includes('结束本轮') && !r4.stderr.includes('先用工具逐条核实'), r4.stderr)
  const tr = fs.readFileSync(lg4, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
  check('事实审查：超时记 kind=timeout，run 行 timed_out=true、blocked=false', tr.some((o) => o.kind === 'timeout' && o.audit === 'fact') && tr.some((o) => o.kind === 'run' && o.stage === 'fact' && o.timed_out === true && o.blocked === false), JSON.stringify(tr))
  {
    const fa = require(FACT)
    check('事实审查：超时覆盖只接受小于默认值的正整数', fa.factTimeout({}) === fa.FACT_TIMEOUT_MS && fa.factTimeout({ DEVKIT_FACT_AUDIT_TIMEOUT_MS: 'x' }) === fa.FACT_TIMEOUT_MS && fa.factTimeout({ DEVKIT_FACT_AUDIT_TIMEOUT_MS: '999999' }) === fa.FACT_TIMEOUT_MS && fa.factTimeout({ DEVKIT_FACT_AUDIT_TIMEOUT_MS: '1000' }) === 1000)
  }
  const fr = fs.readFileSync(lg3, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
  check('事实审查：非超时失败的 run 行 timed_out=false、failed=true、共 6 行', fr.filter((o) => o.kind === 'run').every((o) => o.timed_out === false && o.failed === true) && fr.filter((o) => o.kind === 'run').length === 6, JSON.stringify(fr.filter((o) => o.kind === 'run')))
  check('事实审查：失败记日志、audit=fact、route=claude', fr.some((o) => o.kind === 'exit-nonzero' && o.audit === 'fact' && o.route === 'claude') && fr.some((o) => o.kind === 'bad-json' && o.audit === 'fact'), JSON.stringify(fr.map((o) => o.kind + '/' + o.audit)))

  // ---- 去重 ----
  {
    const seen = path.join(DIR, 'seen-shared')
    const r1 = runFact({ ...fb, session_id: 'dedupe-session' }, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_SEEN_DIR: seen })
    const r2 = runFact({ ...fb, session_id: 'dedupe-session' }, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_SEEN_DIR: seen })
    const r3 = runFact({ ...fb, session_id: 'other-session' }, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_SEEN_DIR: seen })
    const r4 = runFact(fb, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_SEEN_DIR: seen })
    const r5 = runFact(fb, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_SEEN_DIR: seen })
    check('去重：同一会话同一处证据第二次不叫醒；别的会话照常叫醒', r1.status === 2 && r2.status === 0 && r2.stderr === '' && r3.status === 2, `${r1.status} ${r2.status} ${r3.status}`)
    check('去重：拿不到 session_id 时不去重（照常叫醒）', r4.status === 2 && r5.status === 2, `${r4.status} ${r5.status}`)
  }
  {
    const fa = require(FACT)
    const v = fa.parseFactText('- 范围不足：回复断定「A 全删了」，但本轮只查了 x。\n事实错误：回复说「1」，但 /p/q.js:3-5 写的是「2」\n接续行')
    check('parseFactText：范围不足与事实错误拆成两条，接续行并入上一条', v.ok === false && v.items.length === 2 && v.items[0].kind === '范围不足' && v.items[1].text.endsWith('接续行'), JSON.stringify(v))
    check('itemKey：事实错误按证据位置，不同措辞同一位置同键', fa.itemKey({ kind: '事实错误', text: '事实错误：回复说「甲」，但 /p/q.js:3-5 写的是「2」' }) === fa.itemKey({ kind: '事实错误', text: '事实错误：回复说「乙」，但 /p/q.js:3-5 写的是「3」' }))
  }

  // ---- 4.36.0 范围不足、置信过滤、采纳统计 ----
  {
    const lg = path.join(DIR, 'conf.log')
    const r = runFact(fb, { STUB_FA: 'conf', DEVKIT_STOP_AUDIT_LOG: lg })
    check('置信：95 与 85 两条叫醒，50 的漏答丢掉', r.status === 2 && r.stderr.includes('（置信 95）') && r.stderr.includes('范围不足：') && !r.stderr.includes('Y 呢'), r.stderr)
    check('范围不足：叫醒文本带补查或改条件式的指引', r.stderr.includes('范围不足的：把它说没查的范围补查完'), r.stderr)
    const row = fs.readFileSync(lg, 'utf8').trim().split('\n').map((l) => JSON.parse(l)).filter((o) => o.kind === 'run').pop()
    check('置信：run 行记 low_conf=1、issues=2', row && row.low_conf === 1 && row.issues === 2 && row.deduped === 0, JSON.stringify(row))
  }
  {
    const lg = path.join(DIR, 'lowonly.log')
    const r = runFact(fb, { STUB_FA: 'lowonly', DEVKIT_STOP_AUDIT_LOG: lg })
    const row = fs.readFileSync(lg, 'utf8').trim().split('\n').map((l) => JSON.parse(l)).filter((o) => o.kind === 'run').pop()
    check('置信：只有低分条目 → 不叫醒、不报失败', r.status === 0 && r.stderr === '' && row.blocked === false && row.failed === false && row.low_conf === 1, `${r.status} ${r.stderr} ${JSON.stringify(row)}`)
    const r2 = runFact(fb, { STUB_FA: 'lowonly', DEVKIT_FACT_AUDIT_MIN_CONF: '30' })
    check('置信：DEVKIT_FACT_AUDIT_MIN_CONF=30 → 40 分的照常叫醒', r2.status === 2 && r2.stderr.includes('（置信 40）'), r2.stderr)
  }
  {
    const fa = require(FACT)
    check('itemConf：取行内最后一个置信分；没写为 null', fa.itemConf('a（置信 70）b (置信: 85)') === 85 && fa.itemConf('无分') === null)
    check('minConf：默认 80，非法值回默认', fa.minConf({}) === 80 && fa.minConf({ DEVKIT_FACT_AUDIT_MIN_CONF: '0' }) === 0 && fa.minConf({ DEVKIT_FACT_AUDIT_MIN_CONF: '101' }) === 80 && fa.minConf({ DEVKIT_FACT_AUDIT_MIN_CONF: 'x' }) === 80)
    const f = fa.filterConf([{ kind: '漏答', text: '漏答：…（置信 79）' }, { kind: '事实错误', text: '事实错误：…' }], 80)
    check('filterConf：低分丢、无分留', f.dropped === 1 && f.kept.length === 1 && f.kept[0].conf === null, JSON.stringify(f))
    check('parseFactText：认范围不足行', fa.parseFactText('范围不足：回复断定「全删了」，但本轮只查了 a。（置信 90）').items[0].kind === '范围不足')
    check('classifyReply：更正块 / 已在别处更正 / 其余', fa.classifyReply('**更正**：原说 A，实为 B') === 'corrected' && fa.classifyReply('已在上一条回复更正') === 'already' && fa.classifyReply('核实后原文无误，依据 a.js:3') === 'explained')
  }
  {
    const seen = path.join(DIR, 'seen-outcome')
    const lg = path.join(DIR, 'outcome.log')
    const sid = 'outcome-session'
    const r1 = runFact({ ...fb, session_id: sid }, { STUB_FA: 'block', DEVKIT_FACT_AUDIT_SEEN_DIR: seen, DEVKIT_STOP_AUDIT_LOG: lg })
    const pf = path.join(seen, `${sid}.pending.json`)
    const pend = fs.existsSync(pf) ? JSON.parse(fs.readFileSync(pf, 'utf8')) : null
    check('采纳统计：叫醒时写 pending，记种类与置信', r1.status === 2 && pend && pend.items.length === 1 && pend.items[0].kind === '事实错误', JSON.stringify(pend))
    const tr = path.join(DIR, 'outcome-transcript.jsonl')
    fs.writeFileSync(tr, JSON.stringify({ type: 'user', timestamp: '2000-01-01T00:00:00.000Z', message: { role: 'user', content: '旧的 ' + TAG } }) + '\n')
    const wake = { ...fb, session_id: sid, stop_hook_active: true, transcript_path: tr, last_assistant_message: '**更正**：原说 X 不存在，实为 a.js:3 有定义。' }
    const cal = path.join(DIR, 'outcome-argv')
    const r2 = runFact(wake, { DEVKIT_FACT_AUDIT_SEEN_DIR: seen, DEVKIT_STOP_AUDIT_LOG: lg, STUB_ARGV_LOG: cal })
    const outs = () => fs.readFileSync(lg, 'utf8').trim().split('\n').map((l) => JSON.parse(l)).filter((o) => o.kind === 'outcome')
    check('采纳统计：叫醒还没送达（只有更早的 tag 行）→ 不结算、pending 保留、不调模型', r2.status === 0 && fs.existsSync(pf) && outs().length === 0 && !fs.existsSync(cal), `${r2.status} ${outs().length}`)
    // 送达的叫醒用 4.38.0 之前的 agy 标识：按 TAG_PREFIX 认，换模型后旧 pending 也结算得了
    fs.appendFileSync(tr, JSON.stringify({ type: 'user', timestamp: new Date(Date.now() + 1000).toISOString(), message: { role: 'user', content: '<task-notification>…</task-notification>\n🔍【异步审查 · gemini-4-neon（agy）】后台事实审查…' } }) + '\n')
    const r3 = runFact(wake, { DEVKIT_FACT_AUDIT_SEEN_DIR: seen, DEVKIT_STOP_AUDIT_LOG: lg, STUB_ARGV_LOG: cal })
    const o = outs()
    check('采纳统计：送达后 stop_hook_active 那一轮记 outcome=corrected、删 pending、仍不调模型', r3.status === 0 && o.length === 1 && o[0].result === 'corrected' && o[0].adopted === true && o[0].kinds['事实错误'] === 1 && !fs.existsSync(pf) && !fs.existsSync(cal), JSON.stringify(o))
    const r4 = runFact({ ...fb, session_id: sid }, { STUB_FA: 'conf', DEVKIT_FACT_AUDIT_SEEN_DIR: path.join(DIR, 'seen-outcome2'), DEVKIT_STOP_AUDIT_LOG: lg })
    const p2 = JSON.parse(fs.readFileSync(path.join(DIR, 'seen-outcome2', `${sid}.pending.json`), 'utf8'))
    check('采纳统计：pending 记下每条的置信分', r4.status === 2 && JSON.stringify(p2.items.map((i) => i.conf)) === '[95,85]', JSON.stringify(p2))
  }

  const hj = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'hooks', 'hooks.json'), 'utf8'))
  const stop = hj.hooks.Stop.flatMap((g) => g.hooks)
  const sync = stop.find((h) => h.command.endsWith('/stop-audit.js'))
  const fact = stop.find((h) => h.command.endsWith('/stop-fact-audit.js'))
  check('hooks.json：同步审查 timeout 100、不是 async', sync && sync.timeout === 100 && !sync.async && !sync.asyncRewake, JSON.stringify(sync))
  check('hooks.json：事实审查 asyncRewake、timeout 比子进程超时多 30 秒、带一行不含模型名的 rewakeSummary', fact && fact.asyncRewake === true && fact.timeout === 330 && typeof fact.rewakeSummary === 'string' && !fact.rewakeSummary.includes('\n') && !/gemini|sonnet|agy/.test(fact.rewakeSummary), JSON.stringify(fact))
  check('冷审提示词文件已删', !fs.existsSync(path.join(__dirname, '..', 'hooks', 'stop-fact-audit-cold-prompt.txt')))
}

// ---- 订阅路文本判定解析 ----
{
  const { parseVerdictText } = require(HOOK)
  check('解析：一行 JSON', JSON.stringify(parseVerdictText('{"ok": false, "reason": "x"}')) === '{"ok":false,"reason":"x"}')
  check('解析：代码块围栏与前后文字', parseVerdictText('结论如下\n```json\n{"ok": true, "reason": ""}\n```\n完').ok === true)
  check('解析：reason 缺省补空串', parseVerdictText('{"ok": true}').reason === '')
  check('解析：ok 不是布尔 → null', parseVerdictText('{"ok": "false"}') === null)
  check('解析：被截断的 JSON → null', parseVerdictText('{"ok": false, "reason": "回合末') === null)
  check('解析：只有后半段（gemini 式截断）→ null', parseVerdictText('改完把整条回复完整重写一遍"}') === null)
  check('解析：非字符串 → null', parseVerdictText(undefined) === null)
  const two = '{"ok": false, "reason": "回合末裸值审查：\\n- 无命中"}\n\nWait — correcting:\n\n{"ok": true, "reason": ""}'
  check('解析：先后两段 JSON（模型自我更正）→ 取最后一段', JSON.stringify(parseVerdictText(two)) === '{"ok":true,"reason":""}', JSON.stringify(parseVerdictText(two)))
  const tl = path.join(DIR, 'tail-sub')
  const r = run(base, { STUB_MODE: 'block', STUB_TAIL_LOG: tl })
  const tails = fs.readFileSync(tl, 'utf8').trim().split('\n')
  check('端到端：订阅路输入末尾带「只输出一行 JSON」、不带 schema', tails.length === 5 && tails.every((x) => x === 'tail:text'), tails.join(' | '))
  check('端到端：订阅路文本判定的打回照常生效', r.stdout.includes('回合末出处审查'), r.stdout)
  const lg = path.join(DIR, 'badtext.log')
  const r2 = run(base, { STUB_MODE: 'badtext', DEVKIT_STOP_AUDIT_LOG: lg })
  const kinds = fs.readFileSync(lg, 'utf8').trim().split('\n').map((l) => JSON.parse(l).kind)
  check('端到端：文本里没有判定 → 放行并记 bad-verdict-text', r2.stdout === '' && kinds.includes('bad-verdict-text'), JSON.stringify(kinds) + ' ' + r2.stdout)
}

// ---- 失败日志 ----
{
  const logFile = path.join(DIR, 'audit.log')
  run(base, { STUB_MODE: 'exit1', DEVKIT_STOP_AUDIT_LOG: logFile })
  run(base, { STUB_MODE: 'garbage', DEVKIT_STOP_AUDIT_LOG: logFile })
  run(base, { STUB_MODE: 'pass', DEVKIT_STOP_AUDIT_LOG: logFile })
  const all = fs.existsSync(logFile) ? fs.readFileSync(logFile, 'utf8').trim().split('\n').map((l) => JSON.parse(l)) : []
  const rows = all.filter((r) => r.kind !== 'ok' && r.kind !== 'run')
  check('日志：成功判定记 kind=ok（4.19.0 起，用来算失败率）', all.filter((r) => r.kind === 'ok').length === 13, JSON.stringify(all.map((r) => r.kind)))
  check('失败日志：退出码非 0 与输出不是 JSON 各记一行', rows.length === 2 && rows[0].kind === 'exit-nonzero' && rows[0].status === 1 && rows[1].kind === 'bad-json', JSON.stringify(rows))
  check('失败日志：带耗时与截断后的 stdout', typeof rows[1]?.ms === 'number' && rows[1].stdout === 'not json', JSON.stringify(rows[1]))
  check('失败日志：带 route 与 audit', rows.every((r) => r.route === 'subscription' && r.audit === 'source'), JSON.stringify(rows))
  const runs = all.filter((r) => r.kind === 'run')
  check('三次审查各记一行 kind=run、stage=sync、都没打回', runs.length === 3 && runs.every((r) => r.blocked === false && r.stage === 'sync'), JSON.stringify(runs))
  const r = run(base, { STUB_MODE: 'block', DEVKIT_STOP_AUDIT_LOG: logFile })
  const last = fs.readFileSync(logFile, 'utf8').trim().split('\n').map((l) => JSON.parse(l)).pop()
  check('打回时 kind=run 记 blocked=true', r.stdout.includes('block') && last.kind === 'run' && last.blocked === true, JSON.stringify(last))
}

// ---- 日志轮转：超过上限改名为 .1 再重写，不清空 ----
{
  const logFile = path.join(DIR, 'rot.log')
  const big = JSON.stringify({ kind: 'ok', pad: 'x'.repeat(1024) }) + '\n'
  fs.writeFileSync(logFile, big.repeat(4 * 1024 + 8))
  run(base, { STUB_MODE: 'pass', DEVKIT_STOP_AUDIT_LOG: logFile })
  check('轮转：旧日志整份改名为 .1', fs.existsSync(logFile + '.1') && fs.statSync(logFile + '.1').size > 4 * 1024 * 1024)
  check('轮转：新日志只剩新写的几行', fs.statSync(logFile).size < 64 * 1024)
}

// ---- 统计脚本 scripts/stop-audit-stats.py ----
{
  const { spawnSync } = require('child_process')
  const py = ['python3', 'python'].find((c) => spawnSync(c, ['--version']).status === 0)
  if (!py) {
    check('统计脚本：找不到 python，跳过', true)
  } else {
    const logFile = path.join(DIR, 'stats.log')
    const now = new Date().toISOString()
    const L = (o) => JSON.stringify({ at: now, ...o })
    fs.writeFileSync(logFile, [
      JSON.stringify({ at: '2026-10-29T00:00:00Z', kind: 'timeout', ms: 75000 }), // 旧格式，默认不算
      L({ kind: 'ok', route: 'third-party', audit: 'source', ms: 10000 }),
      L({ kind: 'ok', route: 'third-party', audit: 'link', ms: 20000 }),
      L({ kind: 'timeout', route: 'third-party', audit: 'stuck', ms: 90000 }),
      L({ kind: 'ok', route: 'fallback', audit: 'stuck', ms: 6000 }),
      L({ kind: 'run', ms: 96000, thirdParty: true, blocked: true }),
      L({ kind: 'ok', route: 'subscription', audit: 'source', ms: 7000 }),
      L({ kind: 'ok', route: 'third-party', audit: 'fact', ms: 60000 }),
      L({ kind: 'timeout', route: 'third-party', audit: 'fact', ms: 300000 }),
      L({ kind: 'run', ms: 8000, stage: 'sync', blocked: false }),
      L({ kind: 'run', ms: 60000, stage: 'fact', blocked: true }),
      L({ kind: 'outcome', ms: 0, stage: 'fact', result: 'corrected', adopted: true, kinds: { 事实错误: 1 }, confs: [95] }),
      L({ kind: 'outcome', ms: 0, stage: 'fact', result: 'explained', adopted: false, kinds: { 事实错误: 1, 冷审: 1 }, confs: [85, null] }),
      L({ kind: 'outcome', ms: 0, stage: 'fact', result: 'expired', adopted: false, kinds: { 漏答: 1 }, confs: [90] }),
      L({ kind: 'skip', ms: 0, stage: 'fact', reason: 'short', chars: 30 }),
      L({ kind: 'skip', ms: 0, stage: 'fact', reason: 'short', chars: 80 }),
      L({ kind: 'skip', ms: 0, stage: 'fact', reason: 'no-anchor', chars: 300 }),
    ].join('\n') + '\n')
    const STATS = path.join(__dirname, '..', 'scripts', 'stop-audit-stats.py')
    const p = spawnSync(py, [STATS, '--log', logFile, '--json'], { encoding: 'utf8' })
    let j = null
    try { j = JSON.parse(p.stdout) } catch { /* 下面断言会报 */ }
    const tp = j && j.routes['third-party']
    check('统计脚本：后台事实审查单列为 fact，不混进第三方', !!j && j.routes.fact && j.routes.fact.total === 2 && j.routes.fact.ok === 1 && j.routes.fact.fail_kinds.timeout === 1, JSON.stringify(j && j.routes))
    check('统计脚本：整次审查按 stage 分 sync 与 fact', !!j && j.runs.sync && j.runs.sync.n === 1 && j.runs.fact && j.runs.fact.blocked === 1, JSON.stringify(j && j.runs))
    check('统计脚本：第三方 3 次、成功 2、失败 1、超时 1', !!tp && tp.total === 3 && tp.ok === 2 && tp.fail === 1 && tp.fail_kinds.timeout === 1, p.stdout + p.stderr)
    check('统计脚本：第三方成功平均 15 秒', !!tp && tp.avg_ms === 15000, JSON.stringify(tp))
    const oc = j && j.outcomes
    check('统计脚本：outcome 行不混进判定路径', !!j && j.routes.fact.total === 2, JSON.stringify(j && j.routes.fact))
    check('统计脚本：采纳率按种类、另算单类叫醒，expired 不进采纳率', !!oc && oc.total === 3 && oc.results.expired === 1 && oc.kinds['事实错误'].wakes === 2 && oc.kinds['事实错误'].adopted === 1 && oc.kinds['事实错误'].single === 1 && oc.kinds['事实错误'].single_rate === 1 && !oc.kinds['漏答'], JSON.stringify(oc))
    check('统计脚本：置信分档只算单条非冷审叫醒', !!oc && oc.conf['90+'] && oc.conf['90+'].n === 1 && !oc.conf['80-89'], JSON.stringify(oc && oc.conf))
    check('统计脚本：skip 行单独计数、按原因分、不混进判定路径', !!j && j.skips.total === 3 && j.skips.short === 2 && j.skips['no-anchor'] === 1 && j.routes.fact.total === 2, JSON.stringify(j && j.skips))
    check('统计脚本：回落订阅单列', !!j && j.routes.fallback && j.routes.fallback.ok === 1, JSON.stringify(j && j.routes))
    check('统计脚本：旧格式行默认不算（订阅只有新格式那 1 行）', !!j && j.routes.subscription && j.routes.subscription.total === 1, JSON.stringify(j && j.routes))
    check('统计脚本：整次审查按开第三方分组', !!j && j.runs['third-party on'] && j.runs['third-party on'].n === 1 && j.runs['third-party on'].blocked === 1, JSON.stringify(j && j.runs))
    const p2 = spawnSync(py, [STATS, '--log', logFile, '--json', '--all'], { encoding: 'utf8' })
    const j2 = JSON.parse(p2.stdout || '{}')
    check('统计脚本：--all 才算旧格式行', j2.routes && j2.routes.subscription && j2.routes.subscription.fail === 1 && j2.routes.subscription.total === 2, p2.stdout)
    const p3 = spawnSync(py, [STATS, '--log', logFile], { encoding: 'utf8' })
    check('统计脚本：表格输出含「第三方」一行', p3.status === 0 && p3.stdout.includes('| 第三方（third-party） | 3 | 2 | 1 | 66.7%'), p3.stdout + p3.stderr)
    check('统计脚本：表格输出含「后台事实审查」两行', p3.stdout.includes('| 后台事实审查（fact） | 2 | 1 | 1 | 50.0%') && p3.stdout.includes('| 后台事实审查（叫醒次数） | 1 | 1 |'), p3.stdout)
  }
}

// ---- 4.33.0 相对 href 核对：链接写了却点不开 ----
{
  const { relativeLinks, isRelativeHref, termLinksReason } = require(path.join(__dirname, '..', 'hooks', 'term-links.js'))
  const { relativeLinkAuditEnabled } = require(path.join(__dirname, '..', 'hooks', 'stop-audit.js'))
  const root = path.join(DIR, 'rel-root')
  fs.mkdirSync(path.join(root, 'docs 2'), { recursive: true })
  fs.writeFileSync(path.join(root, 'docs 2', 'a.md'), 'x')
  check('相对 href 判定', isRelativeHref('docs/a.md') && isRelativeHref('./a.md') && isRelativeHref('../a.md#3') && isRelativeHref('file://docs/a.md'))
  check('绝对与带 scheme 的不判', !isRelativeHref('file:///a/b.md#1') && !isRelativeHref('vscode://file/a/') && !isRelativeHref('https://e.com') && !isRelativeHref('#anchor') && !isRelativeHref('/abs/a.md') && !isRelativeHref('mailto:a@b.c'))
  const r = relativeLinks('见 [a.md:3](docs%202/a.md#3) 与 [docs](docs%202) 与 [丢](nope/x.md)', root)
  check('解析到文件 → 给 file:// 绝对链接带行号', r[0] && r[0].fix === `file://${path.join(root, 'docs%202', 'a.md').replace('docs%202', 'docs%202')}#3`, JSON.stringify(r))
  check('解析到目录 → 给 vscode://file/ 以斜杠结尾', r[1] && r[1].fix === `vscode://file${root}/docs%202/`, JSON.stringify(r))
  check('解析不到 → fix 为 null', r[2] && r[2].fix === null)
  check('同 href 不同标签各列一条', relativeLinks('[A](x.md) [B](x.md) [A](x.md)', root).length === 2)
  check('围栏代码块与行内代码里的不算', relativeLinks('```\n[a](docs/a.md)\n```\n写成 `[a](docs/a.md)` 是错的', root).length === 0)
  check('只开相对核对时不跑裸写核对', termLinksReason('[词](file:///x.md#1) 词', null, { linkAudit: false, relativeAudit: true, cwd: root }) === '')
  check('相对核对 reason 含改法', termLinksReason('[a](docs%202/a.md)', null, { linkAudit: false, relativeAudit: true, cwd: root }).includes('→ 改成 [a](file://'))
  check('默认（旧调用形态）不跑相对核对', termLinksReason('[a](docs/a.md)') === '')
  check('宿主门控：终端开、webview 与 Codex 关', relativeLinkAuditEnabled({}, {}) && !relativeLinkAuditEnabled({ CLAUDE_CODE_ENTRYPOINT: 'claude-vscode' }, {}) && !relativeLinkAuditEnabled({ PLUGIN_ROOT: '/x' }, {}) && !relativeLinkAuditEnabled({}, { turn_id: 't' }))
}

// ---- 5.4.0 引用式链接：终端不渲染，正文标记与定义行原样露出 ----
{
  const { referenceLinks, referenceLinksReason, termLinksReason } = require(path.join(__dirname, '..', 'hooks', 'term-links.js'))
  const msg = '见 **[`agent`][plan]** 与 [混部方案][plan]。\n\n| a |\n|---|\n| [清单][List] |\n\n[plan]: file:///tmp/方案.md\n[list]: file:///tmp/a.md#3'
  const r = referenceLinks(msg)
  check('引用式：定义与每处用法都列出，标签里的反引号保留、标签不分大小写', r.defs.length === 2 && r.uses.map((u) => u.fix).join('|') === '[`agent`](file:///tmp/方案.md)|[混部方案](file:///tmp/方案.md)|[清单](file:///tmp/a.md#3)', JSON.stringify(r))
  check('引用式：换算后不剩引用标记与定义行', !/\]\[|\]:/.test(r.inlined), r.inlined)
  check('引用式：折叠写法 [词][] 与尖括号、带标题的定义也认', referenceLinks('[词][]\n\n[词]: <file:///a b.md> "标题"').uses[0].fix === '[词](file:///a%20b.md)')
  const clean = ['[a](file:///a.md#1)', '数组 a[i][j] 与 [0][1]', '[注意]: 先备份', '正文[^1]\n\n[^1]: https://e.com', '```\n[a][p]\n\n[p]: file:///a.md\n```', '写成 `[词][标签]` 和 `[标签]: file:///a.md` 都不行', '- [ ] 待办\n- [x] 完成']
  check('引用式：行内式、下标、普通方括号、脚注、代码里的都不判', clean.every((t) => referenceLinksReason(t) === ''), clean.filter((t) => referenceLinksReason(t)).join(' || '))
  const both = termLinksReason('[甲乙][p]，后面又裸写甲乙\n\n[p]: file:///tmp/a.md', null, { relativeAudit: true })
  check('引用式：同一次打回里连裸写一起报', both.includes('改成 [甲乙](file:///tmp/a.md)') && both.includes('「甲乙」1 处'), both)
  check('引用式：不开 relativeAudit（webview / Codex）不判', termLinksReason(msg, null, { linkAudit: false }) === '')
  const off = run({ ...base, last_assistant_message: msg }, { STUB_MODE: 'pass', CLICKABLE_PATHS: 'off' })
  check('端到端：CLICKABLE_PATHS=off 仍打回引用式', off.stdout.includes('引用式链接'), off.stdout)
  const again = run({ ...base, stop_hook_active: true, last_assistant_message: msg }, { STUB_MODE: 'pass' })
  check('端到端：打回后的重写仍用引用式 → 再打回，且不调模型', again.stdout.includes('引用式链接') && !again.called, again.stdout)
  const web = run({ ...base, stop_hook_active: true, last_assistant_message: msg }, { STUB_MODE: 'pass', CLAUDE_CODE_ENTRYPOINT: 'claude-vscode' })
  check('端到端：VS Code 侧边栏不判', web.stdout === '', web.stdout)
  const tp = path.join(DIR, 'transcript-ref.jsonl')
  const fbRow = { type: 'user', isMeta: true, message: { role: 'user', content: 'Stop hook feedback:\n' + referenceLinksReason(msg) } }
  const blocked = (n) => {
    fs.writeFileSync(tp, jsonl([user('本轮'), ...Array(n).fill(fbRow)]))
    return run({ ...base, transcript_path: tp, stop_hook_active: true, last_assistant_message: msg }, { STUB_MODE: 'pass' }).stdout
  }
  check('端到端：本轮因引用式打回 1 次还核，满 2 次放行', blocked(1).includes('引用式链接') && blocked(2) === '')
}

// ---- 4.40.0 裸值审查：本轮写出的文档与发出的消息填进 $TURN_OUTPUTS ----
{
  const { turnOutputs, turnOutputsText, isSendCommand } = require(path.join(__dirname, '..', 'hooks', 'bare-values.js'))
  const { userPromptText } = require(HOOK)
  const doc = path.join(DIR, 'bare-doc.md'), code = path.join(DIR, 'bare.js'), oldDoc = path.join(DIR, 'bare-old.md')
  fs.writeFileSync(doc, '机构 org_9f3a 的导出失败')
  fs.writeFileSync(code, 'const orgId = 1')
  fs.writeFileSync(oldDoc, '上一轮的文档')
  const raw = jsonl([
    user('上一轮'), toolUse('Write', { file_path: oldDoc, content: '' }),
    user('本轮'),
    toolUse('Write', { file_path: doc, content: '' }), toolUse('Edit', { file_path: doc, old_string: 'a', new_string: 'b' }),
    toolUse('Write', { file_path: code, content: '' }),
    toolUse('Bash', { command: "dws chat message send --group g1 --text '昨天 org_9f3a 失败'" }),
    toolUse('Bash', { command: 'ls /tmp' }),
  ])
  const out = turnOutputs(raw, userPromptText)
  check('裸值输入：只取本轮写过的文档类文件、去重；Write 过的读磁盘全文', out.docs.length === 1 && out.docs[0].file === doc && out.docs[0].part === '全文' && out.docs[0].text.includes('org_9f3a'), JSON.stringify(out.docs))
  const longDoc = path.join(DIR, 'bare-long.md')
  fs.writeFileSync(longDoc, '旧段落 org_old\n'.repeat(500) + '本轮新写 org_new')
  const ed = turnOutputs(jsonl([user('本轮'), toolUse('Edit', { file_path: longDoc, old_string: 'x', new_string: '本轮新写 org_new' }), toolUse('MultiEdit', { file_path: longDoc, edits: [{ old_string: 'y', new_string: '第二处 org_new2' }] })]), userPromptText)
  check('裸值输入：只 Edit 过的长文档只取本轮写入的片段，不读全文', ed.docs.length === 1 && ed.docs[0].part === '本轮改动片段' && ed.docs[0].text.includes('org_new') && ed.docs[0].text.includes('org_new2') && !ed.docs[0].text.includes('org_old'), JSON.stringify(ed.docs))
  const sends = ["dws chat message send --conversation-id c --text 'x'", 'dws chat +send-to-group --group g --text x', "dws mail message send --to a --subject s", 'dws chat +dm --name 张三 --text x', 'cd /tmp && dws chat message reply --id 1 --text x', 'dws ding +send-personal --user u --text x']
  const reads = ['dws chat message list --conversation-id c', 'dws chat +chat-messages --group g', 'dws mail +search-mail --q x', "dws chat message search --keyword 'please send'", "dws chat message send --dry-run --text x", "echo 'dws chat message send'", 'dws mail message --help']
  check('裸值输入：dws 发送类子命令都认', sends.every(isSendCommand), sends.filter((c) => !isSendCommand(c)).join(' | '))
  check('裸值输入：dws 读命令、--dry-run、引号里的字样不认', reads.every((c) => !isSendCommand(c)), reads.filter(isSendCommand).join(' | '))
  check('裸值输入：取 dws 发消息命令，不取普通 Bash', out.messages.length === 1 && out.messages[0].includes('dws chat message send'), JSON.stringify(out.messages))
  check('裸值输入：两类都没有时给固定一句', turnOutputsText(turnOutputs(jsonl([user('本轮')]), userPromptText)) === '（本轮没有写文档，也没有发消息）')
  const big = path.join(DIR, 'bare-big.md')
  fs.writeFileSync(big, 'x'.repeat(5000))
  const t = turnOutputsText(turnOutputs(jsonl([user('本轮'), toolUse('Write', { file_path: big, content: '' })]), userPromptText))
  check('裸值输入：单个文档截到 3000 字并标注', t.includes('[…后面 2000 字已截断…]') && t.length < 3200, String(t.length))

  const tp = path.join(DIR, 'transcript-bare.jsonl')
  fs.writeFileSync(tp, raw)
  const al = path.join(DIR, 'bare-argv.log')
  run({ ...base, transcript_path: tp }, { STUB_MODE: 'pass', STUB_ARGV_LOG: al })
  const rows = fs.readFileSync(al, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
  const bare = rows.find((x) => x.kind === 'bare')
  const others = rows.filter((x) => x.kind !== 'bare')
  check('端到端：裸值那路的判定输入带本轮文档正文与消息命令', bare && bare.input.includes('[本轮写出的文档 ' + doc + '（全文）]') && bare.input.includes('dws chat message send') && !bare.input.includes('$TURN_OUTPUTS'), bare && bare.input.slice(0, 300))
  check('端到端：其余四路的判定输入不带文档正文', others.length === 4 && others.every((x) => !x.input.includes('[本轮写出的文档')))
  const { buildJudgeInput: bji } = require(HOOK)
  const filled = bji({ ...base, last_assistant_message: '回复里写了 $TURN_OUTPUTS' }, [], 'A=$ARGUMENTS B=$TURN_OUTPUTS C=$CWD', { TURN_OUTPUTS: '文档里写了 $ARGUMENTS' })
  check('占位符一次替换：文档正文里的 $ARGUMENTS、回复里的 $TURN_OUTPUTS 不被二次替换，未知占位符原样', filled.includes('B=文档里写了 $ARGUMENTS C=$CWD') && filled.includes('回复里写了 $TURN_OUTPUTS'), filled.slice(-300))
  const r = run({ ...base, transcript_path: tp }, { STUB_MODE: 'pass', STUB_BARE: 'block' })
  check('端到端：只有裸值打回 → reason 只含裸值那路', r.stdout.includes('回合末裸值审查') && !r.stdout.includes('回合末出处审查'), r.stdout)
}

// ---- 5.2.0 没查清标记的机械核对（hedge-markers.js）----
{
  const hm = require(path.join(__dirname, '..', 'hooks', 'hedge-markers.js'))
  const words = (t, o) => hm.scanMarkers(t, o).flatMap((h) => h.words)
  // 该拦：近两天真实回复里漏网的形态
  for (const [t, w] of [
    ['子代理给的原因是：机构里没有已发布的测评工具（我未复核）', '未复核'],
    ['其余内容是子代理读 README 后的转述，我没有复核。', '没有复核'],
    ['AK 放在 Nacos，取值我没核对', '没核对'],
    ['这一步会不会写进数据库，没核实', '没核实'],
    ['推断（未证实）：和 #103 一样', '推断'],
    ['推断（未证实）：和 #103 一样', '未证实'],
    ['其余行号是转述，我没有逐条复核。', '没有逐条复核'],
    ['重复插入会不会出重复数据，我还没核实', '还没核实'],
    ['那 7 个作业读的 topic，大概率就是 dp_cdc 产出的', '大概率'],
    ['产线实际用哪个模式，这次没有查。', '没有查'],
    ['未查。是新租户缺基础数据', '未查'],
    ['新流程别的类型还没验证', '还没验证'],
    ['数据读出顺序在主库上没有在环境里实测', '没有在环境里实测'],
    ['会不会被拦待核实', '待核实'],
    ['两种方式哪种能调通还不确定', '不确定'],
  ]) check(`标记：${w} ← ${t}`, words(t).includes(w), JSON.stringify(words(t)))
  // 该放：查过了、业务状态、别人没确认、讨论词本身、出口、更正块、登记假设
  for (const t of [
    '问题里的评估 id，名称未查到(xxx)',
    '在机构的指标库里没查到这个指标',
    '这个 1.0 机构的账密登录没有验证码',
    '合格分 60 是占位值，你没确认过',
    '状态还是「待处理」，工单待审核',
    '规则会审 `未核实` 与 `推测` 两个词',
    '提示词里写了「未复核」这个词',
    '```\n// 未核实\n```',
    '> 原话：这个推测不对',
    '【查不了】本会话没有产线库只读权限，需要 DBA 授权后再查该列默认值，现在没核实',
    '错因：当时没去查前端实际传了什么',
    '假设 AS-ZK3V 仍未验证，阻塞交接',
    '残余不确定：无',
    '子代理之前的说法，这次复核没有复现出来',
  ]) check(`不算标记：${t}`, words(t).length === 0, JSON.stringify(words(t)))
  check('【续查中】有 Agent 调用才算出口', words('【续查中】sonnet-check-nacos 在查，Nacos 取值没核实', { hasAgent: true }).length === 0 && words('【续查中】sonnet-check-nacos 在查，Nacos 取值没核实').includes('没核实'))
  const hits = hm.scanMarkers('第一行没问题\n第二行我没核实\n第三行推测如此')
  check('命中带行号、一行一条', hits.length === 2 && hits[0].line === 2 && hits[1].line === 3, JSON.stringify(hits))
  const reason = hm.markerReason(hits)
  check('打回文案：带标题、逐行列出、给三种写法', reason.startsWith('回合末标记核对') && reason.includes('第 2 行「没核实」') && reason.includes('【续查中】') && reason.includes('【查不了】'), reason)
  check('无命中 → 空文案', hm.markerReason([]) === '')

  // 端到端：transcript 里的本轮状态
  const row = (o) => JSON.stringify(o)
  const userQ = row({ type: 'user', message: { role: 'user', content: '查一下' } })
  const agentCall = row({ type: 'assistant', message: { content: [{ type: 'tool_use', name: 'Agent', input: { description: 'x', prompt: 'y' } }] } })
  const fb = row({ type: 'user', isMeta: true, message: { role: 'user', content: 'Stop hook feedback:\n回合末标记核对（脚本逐字匹配）：…' } })
  const st = hm.turnState([userQ, agentCall, fb].join('\n'))
  check('turnState：认出 Agent 调用与 1 次打回', st.hasAgent && st.blocks === 1, JSON.stringify(st))
  check('turnState：上一轮的 Agent 不算本轮', !hm.turnState([agentCall, userQ].join('\n')).hasAgent)
  const tp = path.join(DIR, 'transcript-hedge.jsonl')
  fs.writeFileSync(tp, [userQ, fb, fb].join('\n') + '\n')
  const r = run({ ...base, transcript_path: tp, stop_hook_active: true, last_assistant_message: '我没核实。' }, { STUB_MODE: 'pass' })
  check('熔断：本轮已被标记核对打回 2 次 → 放行', r.stdout === '', r.stdout)
  fs.writeFileSync(tp, [userQ, fb].join('\n') + '\n')
  const r1 = run({ ...base, transcript_path: tp, stop_hook_active: true, last_assistant_message: '我没核实。' }, { STUB_MODE: 'pass' })
  check('熔断前：打回 1 次后的重写仍带标记 → 再打回', r1.stdout.includes('回合末标记核对'), r1.stdout)
  const r0 = run({ ...base, last_assistant_message: '结论：这个值我未复核。' }, { STUB_MODE: 'pass' })
  check('首轮：模型几路都放行、标记核对单独打回', r0.stdout.includes('回合末标记核对') && !r0.stdout.includes('回合末出处审查'), r0.stdout)
  const rOff = run({ ...base, last_assistant_message: '结论：这个值我未复核。' }, { STUB_MODE: 'pass', DEVKIT_HEDGE_AUDIT: 'off' })
  check('DEVKIT_HEDGE_AUDIT=off → 不核', rOff.stdout === '', rOff.stdout)
}

// ---- 5.3.0 脚本命中后的语义复核（stop-audit-hedge-prompt.txt）----
{
  const { parseHedgeReview, buildHedgeReviewInput } = require(HOOK)
  const pv = parseHedgeReview({ result: '```json\n{"keep":[2],"drop":[{"line":3,"why":"业务状态"}]}\n```' })
  check('复核解析：容忍代码块，drop 取行号与理由', pv && pv.drop.get(3) === '业务状态' && !pv.drop.has(2), JSON.stringify(pv && [...pv.drop]))
  const pk = parseHedgeReview({ result: '{"keep":[3],"drop":[{"line":3,"why":"x"}]}' })
  check('复核解析：同一行既 keep 又 drop → 按真命中', pk && !pk.drop.has(3))
  check('复核解析：没有 keep 数组 → 失败', parseHedgeReview({ result: '{"ok":true}' }) === null && parseHedgeReview({ result: '都没问题' }) === null)
  const tpl = fs.readFileSync(path.join(__dirname, '..', 'hooks', 'stop-audit-hedge-prompt.txt'), 'utf8')
  const inp = buildHedgeReviewInput(['[user]: 查一下'], '第一行\n状态：未确认', [{ line: 2, words: ['未确认'], text: '状态：未确认' }], tpl)
  check('复核输入：带会话摘录、整条回复与逐行命中', inp.includes('[user]: 查一下') && inp.includes('第 2 行（命中「未确认」）：状态：未确认') && !inp.includes('$HITS'), inp.slice(-400))

  const msg = '结论：这个值我未复核。'
  const rd = run({ ...base, last_assistant_message: msg }, { STUB_MODE: 'pass', STUB_HEDGE: 'drop' })
  check('复核全剔除 → 不打回', rd.stdout === '', rd.stdout)
  const rk = run({ ...base, last_assistant_message: msg }, { STUB_MODE: 'pass', STUB_HEDGE: 'keep' })
  check('复核判真命中 → 打回', rk.stdout.includes('回合末标记核对'), rk.stdout)
  const rg = run({ ...base, last_assistant_message: msg }, { STUB_MODE: 'pass', STUB_HEDGE: 'garbage' })
  check('复核输出解析不了 → 按脚本结果打回', rg.stdout.includes('回合末标记核对'), rg.stdout)
  const re = run({ ...base, last_assistant_message: msg }, { STUB_MODE: 'pass', STUB_HEDGE: 'exit1' })
  check('复核进程失败 → 按脚本结果打回', re.stdout.includes('回合末标记核对'), re.stdout)
  const ra = run({ ...base, stop_hook_active: true, last_assistant_message: msg }, { STUB_MODE: 'pass', STUB_HEDGE: 'drop' })
  check('重写后复核全剔除 → 放行', ra.stdout === '', ra.stdout)
  const rv = run({ ...base, last_assistant_message: msg }, { STUB_MODE: 'pass', STUB_HEDGE: 'drop', DEVKIT_HEDGE_REVIEW: 'off' })
  check('DEVKIT_HEDGE_REVIEW=off → 不复核、按脚本结果打回', rv.stdout.includes('回合末标记核对'), rv.stdout)
  const rc = run({ ...base, last_assistant_message: msg }, { STUB_MODE: 'pass', DEVKIT_STOP_AUDIT_CLAUDE: path.join(DIR, 'nope') })
  check('找不到 claude → 按脚本结果打回', rc.stdout.includes('回合末标记核对'), rc.stdout)
  const r2 = run({ ...base, last_assistant_message: '第一行没问题\n第二行我没核实\n第三行推测如此' }, { STUB_MODE: 'pass', STUB_HEDGE: 'keep' })
  check('复核保留的行原样列进打回文案', r2.stdout.includes('第 2 行') && r2.stdout.includes('第 3 行'), r2.stdout)
  const rn = run({ ...base, last_assistant_message: '结论：已查清。' }, { STUB_MODE: 'pass' })
  const nlog = path.join(DIR, 'log-' + (pass + fail))
  const nk = fs.existsSync(nlog) ? fs.readFileSync(nlog, 'utf8') : ''
  check('脚本没命中 → 不调复核', rn.stdout === '' && !nk.includes('hedge'), nk)
}

fs.rmSync(DIR, { recursive: true, force: true })
console.log(`stop-audit: ${pass} passed, ${fail} failed`)
process.exit(fail === 0 ? 0 : 1)
