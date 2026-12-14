// guard-records.js — PreToolUse(Write|Edit|MultiEdit|NotebookEdit|apply_patch)：过程记录正文与交接包 md 落盘后不改
//
// 【拦什么】目标文件位于某个设计空间（向上找得到 type=space 的 space.json）内，且满足其一：
//   - 在 records/ 下（任意深度）且已存在、非空：过程记录正文落盘后不改（02 §7、01 §4 问26）。
//   - 是 handoffs/ 的直接子级 *.md 且已存在、非空：交接包 md 生成后冻结（02 §11 handoff）。
// 新建（文件不存在）与空文件放行：还没有正文落盘，记录的正文由 AI 新建后一次 Write 写入。
// Codex 的 apply_patch 一次可改多个文件：补丁里每个文件的路径（Update 带 Move to 时源路径与目的路径都算）逐个判，
// 任一命中即整个补丁 deny；Delete File 删已落盘的非空记录同样 deny（删除也是改写正文）。
//
// 【不拦什么】Bash 里的 sed -i、重定向、cp、mv 不拦：判定要解析 shell 语法，属于
// .claude/rules/project/hook-restraint.md 列明不能做成 hook 的「猜语义」。人在编辑器里改也不经过本 hook。
//
// 【hook-restraint.md 六问】
//   0. 事件：PreToolUse 的 deny 能真正拦下这次写入。
//   1. 确定字段：tool_input.file_path（NotebookEdit 取 notebook_path；apply_patch 取补丁正文里
//      Add / Update / Delete File 与 Move to 行的路径）解析出的绝对路径；
//      向上找到的 space.json 的 type 字段；相对空间根的第一段是否等于 records / handoffs；文件是否存在且 size > 0。
//   2. 假阳性：人要求 AI 修正某条记录里的笔误。规格不留这个口子（正文落盘后不改）；
//      出口是新建记录并以 amends 关联（02 §14），或人自己在编辑器里改，或设 DEVKIT_DESIGN_GUARD=off。
//   3. 假阴性：经 Bash 改写（含在 shell 里调 apply_patch 命令）。目标路径经符号链接从空间外指进来、或写成 Records/ 这类大小写变体时
//      按 realpath 判，仍会拦（测试里各有一条用例）。
//   4. 一次改对：deny 文案给出可照抄的 dd.py 命令（带本插件 dd.py 的绝对路径与空间根）。
//   5. 失灵：入参读不到或不是 JSON、缺路径字段、apply_patch 的补丁解析不出文件头、不在设计空间内时放行；
//      除缺路径字段与不在空间内外，都在 stderr 留一行原因。
//
// Opt-out：DEVKIT_DESIGN_GUARD=off（或 0 / false），两个 hook 一起关。
// 输入：stdin 的 PreToolUse JSON。输出：拦截时 stdout 一条 permissionDecision=deny 的 JSON；退出码恒为 0。

'use strict'

const fs = require('fs')
const path = require('path')
const { DD_PY, isOff, failOpen, readPayload, locate, locatePath, decide, isPatch, patchText, parsePatch } = require('./lib/space')

const HOOK = 'guard-records'

function landed(abs) {
  try {
    const st = fs.statSync(abs)
    return st.isFile() && st.size > 0
  } catch {
    return false
  }
}

function recordReason(loc) {
  const m = path.basename(loc.abs).match(/(?:^|[^A-Z0-9])(PR-[A-Z0-9]{4})(?![A-Z0-9])/)
  const id = m ? m[1] : '<原记录ID>'
  const dd = `python3 "${DD_PY}" --space "${loc.root}"`
  return (
    `过程记录正文落盘后不改：${loc.rel} 已存在。状态改动只走 move；要补充或更正这条记录，按下面两步做：\n` +
    `1. ${dd} new record --title "<一句话标题>" --owner <负责人> --set kind=<方法>\n` +
    `   按回执里的 body 路径新建正文，一次写完；再用 amends 关联原记录：${dd} link <新记录ID> amends ${id}\n` +
    `2. 原记录的结论因此失效时：${dd} move ${id} 部分失效 --note "<新记录ID> 更正了……"（全部失效用 作废）。\n` +
    `（Windows 把 python3 换成 python 或 py -3。）`
  )
}

function handoffReason(loc) {
  const m = path.basename(loc.abs).match(/^(HO-[A-Z0-9]{4})\.md$/i)
  const id = m ? m[1] : '现行版'
  return (
    `交接包 md 生成后冻结：${loc.rel} 不改。要改交接内容，先改单元数据（dd.py set / move）或 design/ 正文，` +
    `再出新一版：python3 "${DD_PY}" --space "${loc.root}" handoff <单元ID …>，新版自动取代 ${id}。` +
    `（Windows 把 python3 换成 python 或 py -3。）`
  )
}

const SECTIONS = ['records', 'handoffs']

// 命中返回拒绝文案，否则 null
function verdict(loc) {
  if (!loc || !landed(loc.abs)) return null
  if (loc.parts[0] === 'records') return recordReason(loc)
  if (loc.parts.length === 2 && /\.md$/i.test(loc.parts[1])) return handoffReason(loc)
  return null
}

// apply_patch：逐文件判，第一个命中的文件决定文案；补丁整体未应用，提示去掉该文件重发
function patchMain(payload) {
  const files = parsePatch(patchText(payload))
  if (!files) failOpen(HOOK, 'apply_patch 补丁解析不出文件头，未判定')
  for (const f of files) {
    for (const p of [f.path, f.moveTo]) {
      if (!p) continue
      const loc = locatePath(payload, p, SECTIONS)
      const reason = verdict(loc)
      if (reason) {
        const what = f.op === 'delete' ? '删除' : (f.moveTo && p === f.path ? '移走' : '改写')
        decide('deny', `本次补丁要${what} ${loc.rel}，整个补丁未应用；把这个文件从补丁里去掉，其余文件可重发。\n${reason}`)
      }
    }
  }
  process.exit(0)
}

function main() {
  if (isOff()) process.exit(0)
  const payload = readPayload(HOOK)
  if (isPatch(payload)) patchMain(payload)
  const reason = verdict(locate(payload, SECTIONS))
  if (reason) decide('deny', reason)
  process.exit(0)
}

main()
