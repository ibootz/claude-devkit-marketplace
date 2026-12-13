// guard-records.js — PreToolUse(Write|Edit|MultiEdit|NotebookEdit)：过程记录正文与交接包 md 落盘后不改
//
// 【拦什么】目标文件位于某个设计空间（向上找得到 type=space 的 space.json）内，且满足其一：
//   - 在 records/ 下（任意深度）且已存在、非空：过程记录正文落盘后不改（02 §7、01 §4 问26）。
//   - 是 handoffs/ 的直接子级 *.md 且已存在、非空：交接包 md 生成后冻结（02 §11 handoff）。
// 新建（文件不存在）与空文件放行：还没有正文落盘，记录的正文由 AI 新建后一次 Write 写入。
//
// 【不拦什么】Bash 里的 sed -i、重定向、cp、mv 不拦：判定要解析 shell 语法，属于
// .claude/rules/project/hook-restraint.md 列明不能做成 hook 的「猜语义」。人在编辑器里改也不经过本 hook。
//
// 【hook-restraint.md 六问】
//   0. 事件：PreToolUse 的 deny 能真正拦下这次写入。
//   1. 确定字段：tool_input.file_path（NotebookEdit 取 notebook_path）解析出的绝对路径；
//      向上找到的 space.json 的 type 字段；相对空间根的第一段是否等于 records / handoffs；文件是否存在且 size > 0。
//   2. 假阳性：人要求 AI 修正某条记录里的笔误。规格不留这个口子（正文落盘后不改）；
//      出口是新建记录并以 amends 关联（02 §14），或人自己在编辑器里改，或设 DEVKIT_DESIGN_GUARD=off。
//   3. 假阴性：经 Bash 改写。目标路径经符号链接从空间外指进来、或写成 Records/ 这类大小写变体时
//      按 realpath 判，仍会拦（测试里各有一条用例）。
//   4. 一次改对：deny 文案给出可照抄的 dd.py 命令（带本插件 dd.py 的绝对路径与空间根）。
//   5. 失灵：入参读不到或不是 JSON、缺路径字段、不在设计空间内时放行；前两种在 stderr 留一行原因。
//
// Opt-out：DEVKIT_DESIGN_GUARD=off（或 0 / false），两个 hook 一起关。
// 输入：stdin 的 PreToolUse JSON。输出：拦截时 stdout 一条 permissionDecision=deny 的 JSON；退出码恒为 0。

'use strict'

const fs = require('fs')
const path = require('path')
const { DD_PY, isOff, readPayload, locate, decide } = require('./lib/space')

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
    `   按回执里的 body 路径新建正文，一次 Write 写完；再用 amends 关联原记录：${dd} link <新记录ID> amends ${id}\n` +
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

function main() {
  if (isOff()) process.exit(0)
  const payload = readPayload(HOOK)
  const loc = locate(payload, ['records', 'handoffs'])
  if (!loc || !landed(loc.abs)) process.exit(0)
  if (loc.parts[0] === 'records') decide('deny', recordReason(loc))
  if (loc.parts.length === 2 && /\.md$/i.test(loc.parts[1])) decide('deny', handoffReason(loc))
  process.exit(0)
}

main()
