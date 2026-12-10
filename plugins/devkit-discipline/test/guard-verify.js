#!/usr/bin/env node
// guard-verify.js — write-guard / agent-dispatch / dispatch-ledger 的回归套件
//
// 用法：node plugins/devkit-discipline/test/guard-verify.js
// 退出码 0 = 全绿，1 = 有用例失败。
//
// 【为什么用 spawnSync 而不是 shell 管道】
// guard 的输入是命令字符串，而测试数据里大量出现引号、heredoc、子 shell。若用
// `echo '<payload>' | node <guard>` 这种形式，测试脚本自身的 shell 引号一旦失衡，
// 后面的测试数据就变成裸命令——2026-07-31 审计真撞过一次：当时的 bash-guard（已删除）把审计脚本里
// 20 多行测试数据当成真命令拦下，并原样回灌进 finding（单条撑到 900+ 字符）。
// spawnSync 直接把字符串写进子进程 stdin，全程不经过 shell，杜绝这类自伤。
//
// 【为什么 fixture 是临时生成的】
// write-guard 的两条检查都要读真实文件。用机器上现成的大文件做样本有两个问题：
// 换台机器就跑不了，而且找不到"正好 1000 行"这种边界样本（3.6.0 修的 +1 偏移
// 恰恰只在边界上体现）。这里在 os.tmpdir() 下现造一棵最小项目树，跑完即删。
//
// 【判据两侧都要有用例】
// 每组都同时覆盖「3.6.0 前误杀、现在应放行」与「原本正确拦截、现在仍应拦截」。
// 只测前者会把 guard 改废；只测后者发现不了误杀。

'use strict'

const fs = require('fs')
const os = require('os')
const path = require('path')
const { spawnSync } = require('child_process')

const HOOKS_DIR = path.join(__dirname, '..', 'hooks')
const WRITE_GUARD = path.join(HOOKS_DIR, 'guards', 'write-guard.js')
const AGENT_GUARD = path.join(HOOKS_DIR, 'guards', 'agent-dispatch.js')

// ── fixture：一棵最小项目树 ──────────────────────────────────────────
const FIXTURE_ROOT = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'wd-guard-')))
const PROJECT = path.join(FIXTURE_ROOT, 'proj')
const OUTSIDE = path.join(FIXTURE_ROOT, 'outside')

// n 行、以换行结尾（POSIX 文本文件的常态，也是 +1 偏移的触发条件）
const lines = (n) => 'x\n'.repeat(n)

function put(filePath, content) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true })
  fs.writeFileSync(filePath, content)
  return filePath
}

const F = {
  exact1000: put(path.join(PROJECT, 'src/exact1000.js'), lines(1000)),
  over1000: put(path.join(PROJECT, 'src/over1000.js'), lines(1001)),
  bigMjs: put(path.join(PROJECT, 'scripts/big.mjs'), lines(1200)),
  bigSh: put(path.join(PROJECT, 'scripts/big.sh'), lines(1200)),
  bigSql: put(path.join(PROJECT, 'db/schema.sql'), lines(3500)),
  bigCss: put(path.join(PROJECT, 'src/theme.css'), lines(4000)),
  vendorCss: put(path.join(PROJECT, 'node_modules/animate.css/animate.css'), lines(4000)),
  distBundle: put(path.join(PROJECT, 'dist/bundle.js'), lines(2500)),
  targetSql: put(path.join(PROJECT, 'target/classes/schema.sql'), lines(3500)),
  minJs: put(path.join(PROJECT, 'src/vendor.min.js'), lines(2000)),
  claudeMd200: put(path.join(PROJECT, 'CLAUDE.md'), lines(200)),
  claudeMd201: put(path.join(PROJECT, 'docs/CLAUDE.md'), lines(201)),
  rulesClaudeMd: put(path.join(PROJECT, '.claude/rules/CLAUDE.md'), lines(900)),
  rulesTopic: put(path.join(PROJECT, '.claude/rules/project/hook-restraint.md'), lines(900)),
  outsideClaudeMd: put(path.join(OUTSIDE, 'CLAUDE.md'), lines(700)),
}

// 旧实现 /(^|\/)\.claude\/rules\// 的绕过点：路径任意位置含该段就关闭检查
const RULES_ESCAPE = path.join(PROJECT, '.claude/rules/../../../outside/CLAUDE.md')
// 对照组：换成无关中间段，证明放行（若发生）是那个路径段导致的而非 `..`
const PLAIN_ESCAPE = path.join(PROJECT, 'docs/../../outside/CLAUDE.md')

// ── 执行与断言 ──────────────────────────────────────────────────────
let pass = 0
const failures = []

function run(guard, payload, env) {
  const r = spawnSync('node', [guard], {
    input: JSON.stringify(payload),
    encoding: 'utf8',
    env: env ? { ...process.env, ...env } : process.env,
  })
  return { code: r.status, err: (r.stderr || '').trim() }
}

function check(label, expect, actual, detail) {
  if (expect === actual) {
    pass++
    return
  }
  failures.push({ label, expect, actual, detail })
}

function write(label, filePath, cwd, expect) {
  const r = run(WRITE_GUARD, { tool_name: 'Write', tool_input: { file_path: filePath }, cwd })
  check(label, expect, r.code, r.err)
  return r
}

const BLOCK = 2
const PASS = 0

// ── write-guard ─────────────────────────────────────────────────────
// 行数边界：3.6.0 修掉 +1 偏移，正好 1000 行且以换行结尾的文件不该被拦
write('源码正好 1000 行', F.exact1000, PROJECT, PASS)
write('源码 1001 行', F.over1000, PROJECT, BLOCK)

// 扩展名黑洞：3.6.0 前 .mjs / .sh 完全不受约束
write('.mjs 纳入源码集合', F.bigMjs, PROJECT, BLOCK)
write('.sh 纳入源码集合', F.bigSh, PROJECT, BLOCK)

// 行数与"职责过大"无关的类型：3.6.0 移出源码集合
write('.sql 建表脚本放行', F.bigSql, PROJECT, PASS)
write('.css 样式表放行', F.bigCss, PROJECT, PASS)

// 依赖 / 构建产物 / 生成物
write('node_modules 依赖放行', F.vendorCss, PROJECT, PASS)
write('dist 打包产物放行', F.distBundle, PROJECT, PASS)
write('target 构建产物放行', F.targetSql, PROJECT, PASS)
write('.min.js 生成物放行', F.minJs, PROJECT, PASS)

// CLAUDE.md：边界 + 项目树限定 + rules 排除
write('CLAUDE.md 正好 200 行', F.claudeMd200, PROJECT, PASS)
write('子目录 CLAUDE.md 201 行', F.claudeMd201, PROJECT, BLOCK)
write('项目外 CLAUDE.md 不管', F.outsideClaudeMd, PROJECT, PASS)
write('.claude/rules/ 下的 CLAUDE.md 放行', F.rulesClaudeMd, PROJECT, PASS)
write('.claude/rules/ 下的其他 md 放行', F.rulesTopic, PROJECT, PASS)
write('rules 路径段绕过已失效', RULES_ESCAPE, PROJECT, PASS)
write('对照组: 无关中间段爬出项目', PLAIN_ESCAPE, PROJECT, PASS)

// 基础设施异常不误拦
write('文件不存在', path.join(PROJECT, 'src/ghost.js'), PROJECT, PASS)
check(
  'tool_name 非 Write/Edit',
  PASS,
  run(WRITE_GUARD, { tool_name: 'Read', tool_input: { file_path: F.over1000 }, cwd: PROJECT }).code
)
check(
  'file_path 缺失',
  PASS,
  run(WRITE_GUARD, { tool_name: 'Write', tool_input: {}, cwd: PROJECT }).code
)

// ── write-guard / 同一会话同一文件只提醒一次（4.12.0）──────────────────
// 去重按 session_id + 文件绝对路径，状态落 DEVKIT_WRITE_GUARD_STATE_DIR（这里指到 fixture 下，
// 不碰真实临时目录）。上面的老用例 payload 没有 session_id，等于不去重，行为不变。
const WG_STATE = path.join(FIXTURE_ROOT, 'wg-state')
const WG_ENV = { DEVKIT_WRITE_GUARD_STATE_DIR: WG_STATE }

function writeS(label, sessionId, filePath, expect, env) {
  const payload = { tool_name: 'Write', tool_input: { file_path: filePath }, cwd: PROJECT }
  if (sessionId !== undefined) payload.session_id = sessionId
  const r = run(WRITE_GUARD, payload, env || WG_ENV)
  check(label, expect, r.code, r.err)
  return r
}

writeS('去重: 首次提醒', 'sess-a', F.over1000, BLOCK)
writeS('去重: 同会话同文件第二次不提醒', 'sess-a', F.over1000, PASS)
writeS('去重: 同会话同文件第三次仍不提醒', 'sess-a', F.over1000, PASS)
writeS('去重: 同会话换文件照常提醒', 'sess-a', F.bigMjs, BLOCK)
writeS('去重: 换会话同文件照常提醒', 'sess-b', F.over1000, BLOCK)
writeS('去重: CLAUDE.md 首次提醒', 'sess-a', F.claudeMd201, BLOCK)
writeS('去重: CLAUDE.md 同会话第二次不提醒', 'sess-a', F.claudeMd201, PASS)
writeS('去重: 阈值内文件不受影响且不占去重表', 'sess-a', F.exact1000, PASS)
writeS('去重: Edit 与 Write 共用一张表', 'sess-a', F.over1000, PASS)
{
  const r = run(
    WRITE_GUARD,
    { tool_name: 'Edit', tool_input: { file_path: F.bigSh }, cwd: PROJECT, session_id: 'sess-a' },
    WG_ENV
  )
  check('去重: Edit 首次提醒', BLOCK, r.code, r.err)
  const r2 = run(
    WRITE_GUARD,
    { tool_name: 'Write', tool_input: { file_path: F.bigSh }, cwd: PROJECT, session_id: 'sess-a' },
    WG_ENV
  )
  check('去重: Edit 提醒过后 Write 同文件不再提醒', PASS, r2.code, r2.err)
}
writeS('去重: 缺 session_id 照常提醒(第一次)', undefined, F.over1000, BLOCK)
writeS('去重: 缺 session_id 照常提醒(第二次)', undefined, F.over1000, BLOCK)
writeS('去重: session_id 为空串照常提醒', '', F.over1000, BLOCK)

// 状态文件格式：一个会话一个 json，登记绝对路径
{
  const sf = path.join(WG_STATE, 'sess-a.json')
  let st = null
  try {
    st = JSON.parse(fs.readFileSync(sf, 'utf8'))
  } catch (_) {}
  check(
    '去重: 状态文件格式 {v:1, files:{绝对路径:时间戳}}',
    true,
    !!st && st.v === 1 && typeof st.files[F.over1000] === 'number' && typeof st.files[F.claudeMd201] === 'number'
  )
}

// 状态文件损坏 / 结构不对 / 目录不可用：一律照常提醒，且不崩
fs.writeFileSync(path.join(WG_STATE, 'sess-bad.json'), '{not json')
writeS('去重: 状态文件不是合法 JSON 时照常提醒', 'sess-bad', F.over1000, BLOCK)
writeS('去重: 损坏后已被重写，下一次不再提醒', 'sess-bad', F.over1000, PASS)
fs.writeFileSync(path.join(WG_STATE, 'sess-shape.json'), JSON.stringify({ files: ['x'] }))
writeS('去重: 状态文件结构不对时照常提醒', 'sess-shape', F.over1000, BLOCK)
fs.writeFileSync(path.join(WG_STATE, 'sess-val.json'), JSON.stringify({ v: 1, files: { [F.over1000]: 'yes' } }))
writeS('去重: 条目值不是时间戳时照常提醒', 'sess-val', F.over1000, BLOCK)
{
  const blocker = put(path.join(FIXTURE_ROOT, 'wg-not-a-dir'), 'x')
  writeS('去重: 状态目录建不出来时照常提醒', 'sess-c', F.over1000, BLOCK, { DEVKIT_WRITE_GUARD_STATE_DIR: path.join(blocker, 'sub') })
}
{
  // session_id 含路径分隔符：落盘文件名被净化，状态文件不会跑出状态目录
  writeS('去重: 含 ../ 的 session_id 首次提醒', '../evil/id', F.over1000, BLOCK)
  writeS('去重: 含 ../ 的 session_id 第二次不提醒', '../evil/id', F.over1000, PASS)
  check('去重: 含 ../ 的 session_id 不会写出状态目录', false, fs.existsSync(path.join(FIXTURE_ROOT, 'evil')))
}

// 体积上限与过期清理
{
  const big = {}
  for (let i = 0; i < 600; i++) big[`/fake/file-${i}.js`] = i + 1
  fs.writeFileSync(path.join(WG_STATE, 'sess-big.json'), JSON.stringify({ v: 1, files: big }))
  writeS('去重: 超大状态文件里没有的文件照常提醒', 'sess-big', F.over1000, BLOCK)
  const st = JSON.parse(fs.readFileSync(path.join(WG_STATE, 'sess-big.json'), 'utf8'))
  check('去重: 单会话条目数封顶 500', 500, Object.keys(st.files).length)
  check('去重: 封顶时丢最早的、保留新登记的', true, typeof st.files[F.over1000] === 'number' && st.files['/fake/file-0.js'] === undefined)
}
{
  const old = path.join(WG_STATE, 'sess-old.json')
  const fresh = path.join(WG_STATE, 'sess-fresh.json')
  fs.writeFileSync(old, JSON.stringify({ v: 1, files: {} }))
  fs.writeFileSync(fresh, JSON.stringify({ v: 1, files: {} }))
  const eightDays = new Date(Date.now() - 8 * 24 * 3600 * 1000)
  fs.utimesSync(old, eightDays, eightDays)
  writeS('去重: 清理过期状态文件时本次仍照常提醒', 'sess-prune', F.over1000, BLOCK)
  check('去重: 超过 7 天的状态文件被清掉', false, fs.existsSync(old))
  check('去重: 7 天内的状态文件保留', true, fs.existsSync(fresh))
}

// ── write-guard / 检查三：md 里写 mermaid 而本会话没调画图技能（4.16.0）──────
{
  const MD = put(path.join(PROJECT, 'docs/design.md'), '# x\n')
  const SKILL_REF = put(path.join(PROJECT, 'plugins/p/skills/s/references/figures.md'), '# x\n')
  const trNoDraw = path.join(FIXTURE_ROOT, 'tr-nodraw.jsonl')
  fs.writeFileSync(trNoDraw, JSON.stringify({ type: 'assistant', message: { content: [
    { type: 'tool_use', name: 'Skill', input: { skill: 'devkit-tool:tech-doc' } }] } }) + '\n')
  const trDraw = path.join(FIXTURE_ROOT, 'tr-draw.jsonl')
  fs.writeFileSync(trDraw, JSON.stringify({ type: 'assistant', message: { content: [
    { type: 'tool_use', name: 'Skill', input: { skill: 'devkit-readable:show-me' } }] } }) + '\n')
  const trExc = path.join(FIXTURE_ROOT, 'tr-exc.jsonl')
  fs.writeFileSync(trExc, JSON.stringify({ type: 'assistant', message: { content: [
    { type: 'tool_use', name: 'Skill', input: { skill: 'devkit-readable:excalidraw-diagram' } }] } }) + '\n')
  const trSvg = path.join(FIXTURE_ROOT, 'tr-svg.jsonl')
  fs.writeFileSync(trSvg, JSON.stringify({ type: 'assistant', message: { content: [
    { type: 'tool_use', name: 'Skill', input: { skill: 'devkit-readable:svg-diagram' } }] } }) + '\n')
  const MER = '## 流程\n\n```mermaid\nsequenceDiagram\nA->>B: x\n```\n'
  const mm = (label, sess, tool, file, input, tr, expect) => {
    const r = run(WRITE_GUARD, { tool_name: tool, tool_input: { file_path: file, ...input },
      cwd: PROJECT, session_id: sess, transcript_path: tr }, WG_ENV)
    check(label, expect, r.code, r.err)
    return r
  }
  const r1 = mm('mermaid: Write 新写 mermaid、未调画图技能 → 提醒', 'mm-1', 'Write', MD, { content: MER }, trNoDraw, BLOCK)
  check('mermaid: 提醒文案点名 show-me', true, /devkit-readable:show-me/.test(r1.err), r1.err)
  mm('mermaid: 同会话同文件第二次不提醒', 'mm-1', 'Write', MD, { content: MER }, trNoDraw, PASS)
  mm('mermaid: Edit 的 new_string 含 mermaid → 提醒', 'mm-2', 'Edit', MD, { old_string: 'a', new_string: MER }, trNoDraw, BLOCK)
  mm('mermaid: Edit 新文本不含 mermaid → 放行', 'mm-3', 'Edit', MD, { old_string: 'a', new_string: '普通段落' }, trNoDraw, PASS)
  mm('mermaid: 调过 show-me → 放行', 'mm-4', 'Write', MD, { content: MER }, trDraw, PASS)
  mm('mermaid: 调过 excalidraw-diagram → 放行', 'mm-5', 'Write', MD, { content: MER }, trExc, PASS)
  mm('mermaid: 调过 svg-diagram → 放行', 'mm-5b', 'Write', MD, { content: MER }, trSvg, PASS)
  check('mermaid: 提醒文案点名 svg-diagram 为默认', true, /devkit-readable:svg-diagram/.test(r1.err), r1.err)
  mm('mermaid: 无 transcript_path → 放行', 'mm-6', 'Write', MD, { content: MER }, undefined, PASS)
  mm('mermaid: transcript 读不到 → 放行', 'mm-7', 'Write', MD, { content: MER }, path.join(FIXTURE_ROOT, 'nope.jsonl'), PASS)
  mm('mermaid: skills/references 下的规约 md → 放行', 'mm-8', 'Write', SKILL_REF, { content: MER }, trNoDraw, PASS)
  mm('mermaid: 非 md 文件 → 放行', 'mm-9', 'Write', put(path.join(PROJECT, 'docs/a.txt'), ''), { content: MER }, trNoDraw, PASS)
  mm('mermaid: 正文只提到 mermaid 一词、无围栏 → 放行', 'mm-10', 'Write', MD, { content: '回复里不写 mermaid 代码块' }, trNoDraw, PASS)
  mm('mermaid: 去重键与行数检查互不吞（同文件先 mermaid 后仍可提醒别的检查）', 'mm-1', 'Write', F.over1000, {}, trNoDraw, BLOCK)
}

// ── 派发账本（dispatch-ledger.js，3.12.0 新增）────────────────────────
//
// 它是纯注入 hook，失败是静默的——没有断言就没人发现它已经不数数了。
// 三件事必须钉住：(a) 数得对；(b) 判据失灵时**不注入**而不是注「0 派发」；
// (c) 会话早期不注入（零成本）。
const LEDGER = path.join(HOOKS_DIR, 'dispatch-ledger.js')

function transcript(rows) {
  const f = path.join(FIXTURE_ROOT, `tr-${Math.random().toString(36).slice(2)}.jsonl`)
  fs.writeFileSync(f, rows.map((r) => JSON.stringify(r)).join('\n'), 'utf8')
  return f
}
// 造一条 assistant 行：tools 是工具名数组
const asst = (tools, sidechain) => ({
  type: 'assistant',
  isSidechain: !!sidechain,
  message: { content: tools.map((name) => ({ type: 'tool_use', name, input: {} })) },
})

function ledger(label, rows, assertFn) {
  const payload = rows === null ? {} : { transcript_path: transcript(rows) }
  const r = spawnSync('node', [LEDGER], { input: JSON.stringify(payload), encoding: 'utf8' })
  const out = (r.stdout || '').trim()
  let ctx = ''
  if (out) {
    try {
      ctx = JSON.parse(out).hookSpecificOutput.additionalContext
    } catch (e) {
      ctx = `<不是合法 JSON: ${out.slice(0, 80)}>`
    }
  }
  const ok = assertFn(ctx)
  check(label, true, ok === true, ok === true ? '' : `实际输出: ${ctx || '(空)'}`)
}

// 15 次主会话调用 + 3 次派发（另有 sidechain 行与 1 条 Task 旧工具名）
ledger(
  '账本计数正确（主会话 16 / 派发 3，sidechain 不计入）',
  [
    asst(['Bash', 'Read', 'Grep', 'Glob', 'Read', 'Bash']),
    asst(['Agent', 'Agent']),
    asst(['Bash', 'Read', 'Grep', 'Glob', 'Read', 'Bash', 'Write']),
    asst(['Task']),
    asst(['Bash', 'Bash', 'Bash', 'Agent'], true), // sidechain：整行不计
  ],
  (c) => c.includes('主会话工具调用 16 次') && c.includes('派发 3 次')
)

ledger(
  '0 派发且调用数达阈值时追加提示',
  [asst(Array(22).fill('Bash'))],
  (c) => c.includes('派发 0 次') && c.includes('检查点②')
)

ledger(
  '有派发时不追加提示（避免每轮唠叨）',
  [asst(Array(22).fill('Bash')), asst(['Agent'])],
  (c) => c.includes('派发 1 次') && !c.includes('检查点②')
)

ledger(
  '会话早期（调用数 < 12）零输出',
  [asst(['Bash', 'Read', 'Grep'])],
  (c) => c === ''
)

ledger(
  '无 transcript_path → 零输出',
  null,
  (c) => c === ''
)

ledger(
  '解析不出任何 assistant 行时不注入（不谎报 0 派发）',
  [{ type: 'user', message: { content: 'hi' } }, { type: 'system', subtype: 'x' }],
  (c) => c === ''
)

ledger(
  '损坏行被跳过而不是整体失败',
  [asst(Array(14).fill('Bash')), asst(['Agent'])],
  (c) => c.includes('派发 1 次')
)

// 损坏行单独造：上面 transcript() 只能写合法 JSON
{
  const f = path.join(FIXTURE_ROOT, 'tr-broken.jsonl')
  fs.writeFileSync(
    f,
    [JSON.stringify(asst(Array(14).fill('Bash'))), '{ 这行不是 JSON', JSON.stringify(asst(['Agent']))].join('\n'),
    'utf8'
  )
  const r = spawnSync('node', [LEDGER], { input: JSON.stringify({ transcript_path: f }), encoding: 'utf8' })
  const ctx = r.stdout ? JSON.parse(r.stdout).hookSpecificOutput.additionalContext : ''
  check('半路损坏行不影响其余计数', true, ctx.includes('主会话工具调用 15 次') && ctx.includes('派发 1 次'), ctx)
}

// ── 派发账本 3.15.0：自上次派发以来的检索计数 ─────────────────────────
//
// 这一段的判据两侧都要覆盖：过线该提示、没过线不该提示、派发后必须真的清零。
// 中间那条最要紧——若清零写漏，提示会从"越界告警"退化成"每轮唠叨"，
// 而唠叨的注入在 AI 眼里等价于噪音，整个反馈回路就白做了。

ledger(
  '自上次派发以来 ≥6 次检索 → 追加越界提示',
  [asst(['Agent']), asst(['Read', 'Grep', 'Glob', 'Bash', 'Read', 'Grep']), asst(Array(8).fill('Read'))],
  (c) => c.includes('已亲手检索 14 次') && c.includes('已过检查点②的次数线')
)

ledger(
  '派发后计数清零 → 不追加越界提示',
  [asst(Array(9).fill('Read')), asst(Array(9).fill('Grep')), asst(['Agent'])],
  (c) => c.includes('已亲手检索 0 次') && !c.includes('已过检查点②的次数线')
)

ledger(
  '未过线（5 次）不追加提示',
  [asst(['Agent']), asst(Array(12).fill('Bash')), asst(['Agent']), asst(Array(5).fill('Read'))],
  (c) => c.includes('已亲手检索 5 次') && !c.includes('已过检查点②的次数线')
)

ledger(
  '写操作与派发外的工具不计入检索数',
  [asst(['Agent']), asst(Array(13).fill('Write')), asst(['Edit', 'TodoWrite', 'Read'])],
  (c) => c.includes('已亲手检索 1 次')
)

// 0 派发分支（calls ≥ NUDGE_AT）优先于越界分支：它的措辞更重，两段一起注是重复唠叨。
ledger(
  '从未派发过时，检索数等于全会话累计（不是 0）',
  [asst(Array(22).fill('Read'))],
  (c) => c.includes('派发 0 次') && c.includes('连查 22 次') && !c.includes('已过检查点②的次数线')
)

// 未到 NUDGE_AT 但已过 PROBE_LIMIT 的中间地带：走越界分支，不走 0 派发分支。
ledger(
  '0 派发但调用数未达 20 时，只给越界提示',
  [asst(Array(14).fill('Read'))],
  (c) => c.includes('已过检查点②的次数线') && !c.includes('整段会话一次没派过')
)

// ── agent-dispatch check 8：name 必须体现插件专用 agent 的身份 ───────
//
// 与上面的 write-guard 不同，agent-dispatch **始终 exit 0**，判定表达在 stdout 的 JSON 里：
// deny / 自动补名（updatedInput）/ 静默放行三态，所以不能复用按退出码断言的 write()。
//
// 判据两侧都覆盖：check 8 该拦的两条、绝不能误杀的十一条，
// 外加两条旧判据（缺 model / 前缀不符）确认没被 check 8 挤掉。
function agentVerdict(ti) {
  const r = spawnSync('node', [AGENT_GUARD], {
    input: JSON.stringify({ tool_name: 'Agent', tool_input: ti }),
    encoding: 'utf8',
  })
  const out = (r.stdout || '').trim()
  if (!out) return { verdict: 'ALLOW', detail: '' }
  let j
  try {
    j = JSON.parse(out)
  } catch (_) {
    return { verdict: 'UNPARSABLE', detail: out.slice(0, 200) }
  }
  const hso = j.hookSpecificOutput || {}
  if (hso.permissionDecision === 'deny') {
    return { verdict: 'DENY', detail: String(hso.permissionDecisionReason || '').slice(0, 200) }
  }
  if (hso.updatedInput) return { verdict: 'AUTONAME', detail: hso.updatedInput.name }
  return { verdict: 'ALLOW', detail: '' }
}

function agent(label, ti, expect) {
  const r = agentVerdict(ti)
  check(`agent-dispatch: ${label}`, expect, r.verdict, r.detail)
  return r
}

const AD_BASE = { model: 'sonnet', description: '排查登录超时' }
const ad = (over) => Object.assign({}, AD_BASE, over)
const adO = (over) => Object.assign({}, AD_BASE, { model: 'opus' }, over)

// 该拦：subagent_type 含冒号（插件专用 agent），name 不含任何身份词
const ad8 = agent('cavecrew-reviewer 身份丢失', ad({ name: 'sonnet-check-diff', subagent_type: 'caveman:cavecrew-reviewer' }), 'DENY')
check('agent-dispatch: check 8 finding 点明身份词', true, /身份词/.test(ad8.detail), ad8.detail)
agent('cavecrew-builder 身份丢失', adO({ name: 'opus-ledger-tidy', subagent_type: 'caveman:cavecrew-builder' }), 'DENY')

// 不得误杀：含任一身份词即可，位置与大小写不限
agent('带全身份词', ad({ name: 'sonnet-cavecrew-reviewer-open-audit', subagent_type: 'caveman:cavecrew-reviewer' }), 'ALLOW')
agent('只带尾词 reviewer', ad({ name: 'sonnet-open-audit-reviewer', subagent_type: 'caveman:cavecrew-reviewer' }), 'ALLOW')
agent('只带首词 cavecrew', ad({ name: 'sonnet-cavecrew-open-audit', subagent_type: 'caveman:cavecrew-reviewer' }), 'ALLOW')
agent('大小写不敏感', ad({ name: 'sonnet-Cavecrew-Audit', subagent_type: 'caveman:cavecrew-reviewer' }), 'ALLOW')
agent('下划线分隔', ad({ name: 'sonnet_reviewer_audit', subagent_type: 'caveman:cavecrew-reviewer' }), 'ALLOW')
agent('内建 Explore 不校验', ad({ name: 'sonnet-find-auth-refs', subagent_type: 'Explore' }), 'ALLOW')
agent('内建 general-purpose 不校验', ad({ name: 'sonnet-fix-login', subagent_type: 'general-purpose' }), 'ALLOW')
agent('无 subagent_type 不校验', ad({ name: 'sonnet-fix-login' }), 'ALLOW')
agent('通用词滤空后跳过 foo:use', ad({ name: 'sonnet-do-thing', subagent_type: 'foo:use' }), 'ALLOW')
agent('fpf:fpf-agent 滤掉 agent 只剩 fpf', ad({ name: 'sonnet-fpf-hypothesis', subagent_type: 'fpf:fpf-agent' }), 'ALLOW')
agent('plugin-validator 命中 plugin', ad({ name: 'sonnet-validate-plugin-json', subagent_type: 'plugin-dev:plugin-validator' }), 'ALLOW')

// 旧判据仍然生效
const adNoModel = agent('旧判据: 缺 model 仍 deny', { name: 'sonnet-reviewer-x', description: 'x', subagent_type: 'caveman:cavecrew-reviewer' }, 'DENY')
check('agent-dispatch: 缺 model 的 finding 仍在', true, /缺 model/.test(adNoModel.detail), adNoModel.detail)
agent('旧判据: 前缀与 model 不符仍 deny', { model: 'opus', name: 'sonnet-reviewer-x', description: 'x', subagent_type: 'caveman:cavecrew-reviewer' }, 'DENY')

// 自动补名路径：补出来的名字自己必须满足 check 8，否则等于补了个 guard 不放行的形态。
for (const [label, desc] of [['中文 description', '排查登录超时'], ['ASCII description', 'triage open bugs']]) {
  const r = agent(`缺 name 自动补(${label})`, { model: 'sonnet', description: desc, subagent_type: 'caveman:cavecrew-reviewer' }, 'AUTONAME')
  if (r.verdict === 'AUTONAME') {
    check(`agent-dispatch: 自动名含身份词(${label})`, true, /cavecrew|reviewer/i.test(r.detail), r.detail)
  }
}

agent('普通 Agent ASCII description 不误伤', ad({ name: 'sonnet-fix-login', subagent_type: 'general-purpose', description: 'Fix login timeout' }), 'ALLOW')

// ── 收尾 ────────────────────────────────────────────────────────────
fs.rmSync(FIXTURE_ROOT, { recursive: true, force: true })

const total = pass + failures.length
if (failures.length === 0) {
  console.log(`✓ guard 回归 ${total}/${total} 全部通过`)
  process.exit(0)
}

console.log(`✗ guard 回归 ${pass}/${total} 通过，${failures.length} 条失败：\n`)
// agent-dispatch 的用例断言的是字符串判定（DENY / ALLOW / AUTONAME）与布尔，
// 不是退出码；直接套 BLOCK/PASS 映射会把 'DENY' 显示成 'PASS'，反向误导。
const verdictLabel = (v) => (v === BLOCK ? 'BLOCK' : v === PASS ? 'PASS' : String(v))

for (const f of failures) {
  const want = verdictLabel(f.expect)
  const got = verdictLabel(f.actual)
  console.log(`  [want ${want} got ${got}] ${f.label}`)
  if (f.detail) console.log(`      ${f.detail}`)
}
process.exit(1)
