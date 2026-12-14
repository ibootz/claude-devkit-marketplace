// guard-snapshot.js — PreToolUse(Write|Edit|MultiEdit|NotebookEdit|apply_patch)：写进快照的内容落盘前跑脱敏扫描
//
// 【查什么】目标文件位于某个设计空间（向上找得到 type=space 的 space.json）的 snapshots/ 下时，
// 把这次要写入的文本交给 scripts/dd/scan.py 的 scan_text 扫（规则同 `dd.py scan`，默认不开 HIGH_ENTROPY）：
//   Write 扫 content；Edit 扫 new_string；MultiEdit 扫每个 edits[].new_string；NotebookEdit 扫 new_source；
//   Codex 的 apply_patch 按补丁逐文件判：落点（Update 带 Move to 时取目的路径）在 snapshots/ 下的文件，
//   扫它的 "+" 行（Add File 即新文件全文，Update 即新增行），其余文件不扫。
// 只扫这次新写入的文本，不扫文件里原有内容（原有内容在 snapshot add 时已扫过、命中已由人确认）。
// 命中 → Claude Code 下 permissionDecision=ask（02 §7「命中疑似密钥时转为询问，由人确认后放行」）；
// Codex 下 ask 不生效（Agents.md「Hooks」节），改 deny 并给出脱敏或 snapshot add --confirm-clean 的出路。
// 文案只给位置与规则名，不回显命中值。
//
// 【不查什么】`dd.py snapshot add` 是脚本内部复制，不经 Write/Edit，由它自己先扫后落盘；
// Bash 里的 cp、重定向写进 snapshots/ 不查（解析 shell 属于 hook-restraint.md 的「猜语义」）。
//
// 【Python 解释器】按 python3 → python → py -3 逐个真跑 `--version`，输出含 "Python 3." 的第一个即选中。
// 只在目标确属 snapshots/ 时才探测，其余写入不起子进程。调用带 -I（不读 PYTHON* 环境、不加用户 site）
// 与 -B（不在插件目录留 __pycache__），工作目录设为 scripts/，文本经 stdin 传 JSON，不进 argv、不落临时文件。
// 成败以 stdout 能否解析成 {"hits": [...]} 判定，不看退出码（命中与崩溃不能混为一谈）。
//
// 【hook-restraint.md 六问】
//   0. 事件：PreToolUse 的 ask / deny 在写入前生效。
//   1. 确定字段：目标路径（apply_patch 取补丁里各文件的落点路径）相对空间根的第一段是否为 snapshots；写入文本是否命中 scan.RULES 的锚定正则。
//   2. 假阳性：测试夹具里的假密钥、文档里的示例值。ask 把决定交给人，点允许即过。
//   3. 假阴性：规则表外的密钥形态；经 Bash 写入（含在 shell 里调 apply_patch 命令）；HIGH_ENTROPY 默认关；
//      apply_patch 用 Move to 把空间外已有内容挪进 snapshots/ 时，只扫新增行、不扫挪进来的原有行。
//   4. 一次改对：文案给出命中的行号与规则名，以及「换成占位符再写」的做法。
//   5. 失灵：入参不是 JSON、缺写入文本、apply_patch 补丁解析不出文件头、找不到 Python 3、扫描超时或回执无法解析时一律放行，
//      stderr 留一行固定文案的原因（不转发子进程输出，免得带出写入内容）。
//
// Opt-out：DEVKIT_DESIGN_GUARD=off（或 0 / false），两个 hook 一起关。
// 输入：stdin 的 PreToolUse JSON。输出：命中时 stdout 一条 permissionDecision=ask（Codex 为 deny）的 JSON；退出码恒为 0。

'use strict'

const path = require('path')
const { spawnSync } = require('child_process')
const {
  DD_PY, isOff, isCodex, failOpen, readPayload, locate, locatePath, decide, isPatch, patchText, parsePatch,
} = require('./lib/space')

const HOOK = 'guard-snapshot'
const SCRIPTS = path.dirname(DD_PY)
const CANDIDATES = [['python3'], ['python'], ['py', '-3']]
const PY_CODE = 'import sys;sys.path.insert(0,sys.argv[1]);from dd.scan import stdin_main;sys.exit(stdin_main())'
const MAX_LISTED = 20

// 返回 [{ where, text }]；where 是给人读的片段名，Write 为 null（行号即文件行号）
function fragments(payload) {
  const input = payload.tool_input || {}
  switch (payload.tool_name) {
    case 'Write':
      return typeof input.content === 'string' ? [{ where: null, text: input.content }] : null
    case 'Edit':
      return typeof input.new_string === 'string' ? [{ where: '本次替换文本', text: input.new_string }] : null
    case 'NotebookEdit':
      return typeof input.new_source === 'string' ? [{ where: '本次单元格内容', text: input.new_source }] : null
    case 'MultiEdit': {
      if (!Array.isArray(input.edits)) return null
      const out = []
      input.edits.forEach((e, i) => {
        if (e && typeof e.new_string === 'string') out.push({ where: `第 ${i + 1} 处修改`, text: e.new_string })
      })
      return out
    }
    default:
      return null
  }
}

function findPython() {
  for (const cand of CANDIDATES) {
    const r = spawnSync(cand[0], [...cand.slice(1), '--version'], { encoding: 'utf8', timeout: 3000, windowsHide: true })
    if (r.status === 0 && /Python 3\./.test(`${r.stdout || ''}${r.stderr || ''}`)) return cand
  }
  return null
}

function scan(py, texts) {
  const r = spawnSync(py[0], [...py.slice(1), '-I', '-B', '-c', PY_CODE, SCRIPTS], {
    cwd: SCRIPTS,
    input: JSON.stringify({ texts }),
    encoding: 'utf8',
    timeout: 8000,
    windowsHide: true,
  })
  try {
    const out = JSON.parse(r.stdout)
    return Array.isArray(out.hits) ? out.hits : null
  } catch {
    return null
  }
}

function listing(frags, hits) {
  const lines = hits.map((h) => {
    const f = frags[h.index] || {}
    return `- ${f.where ? `${f.where}第 ${h.line} 行` : `第 ${h.line} 行`} ${h.rule}（${h.label}）`
  })
  const shown = lines.slice(0, MAX_LISTED)
  if (lines.length > MAX_LISTED) shown.push(`- 另有 ${lines.length - MAX_LISTED} 处未列出`)
  return shown.join('\n')
}

// apply_patch：返回 { rels, frags }；落点不在任何空间 snapshots/ 下的文件不收
function patchFragments(payload) {
  const files = parsePatch(patchText(payload))
  if (!files) failOpen(HOOK, 'apply_patch 补丁解析不出文件头，未扫描')
  const rels = []
  const frags = []
  let root = null
  for (const f of files) {
    if (f.op === 'delete') continue
    const loc = locatePath(payload, f.moveTo || f.path, ['snapshots'])
    if (!loc) continue
    root = root || loc.root
    rels.push(loc.rel)
    if (f.added) frags.push({ where: f.op === 'add' ? `${loc.rel} ` : `${loc.rel} 本次新增文本`, text: f.added })
  }
  return { rels, frags, root }
}

function main() {
  if (isOff()) process.exit(0)
  const payload = readPayload(HOOK)
  let loc
  let frags
  if (isPatch(payload)) {
    const got = patchFragments(payload)
    if (!got.rels.length) process.exit(0)
    loc = { rel: got.rels.join('、'), root: got.root }
    frags = got.frags
  } else {
    loc = locate(payload, ['snapshots'])
    if (!loc) process.exit(0)
    frags = fragments(payload)
    if (!frags) failOpen(HOOK, `${payload.tool_name} 入参缺少写入文本字段`)
  }
  if (!frags.length) process.exit(0)
  const py = findPython()
  if (!py) failOpen(HOOK, '找不到可运行的 Python 3（试过 python3、python、py -3），未扫描')
  const hits = scan(py, frags.map((f) => f.text))
  if (!hits) failOpen(HOOK, '扫描进程失败或超时，未扫描')
  if (!hits.length) process.exit(0)

  const head = `写入设计空间快照 ${loc.rel} 的内容疑似含密钥（只列位置与规则名，不显示原值）：\n${listing(frags, hits)}\n`
  if (isCodex(payload)) {
    decide('deny', head +
      '先把命中行的值换成占位符（如 <SET_ME>）再写。人确认这些都不是敏感内容时，' +
      `把材料放在空间外的本地目录，改用 python3 "${DD_PY}" --space "${loc.root}" snapshot add <上游ID> <本地路径> ` +
      '--version <版本> --confirm-clean --by <确认人> 导入，命中位置与确认人会记进快照。')
  }
  decide('ask', head + '确认这些是假值或已脱敏再允许；是真密钥就拒绝，让 AI 先把值换成占位符（如 <SET_ME>）再写。')
}

main()
