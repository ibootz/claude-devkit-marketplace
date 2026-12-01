// gitlab-dash.js — 回合末核对：老版本 GitLab 的网页链接写了 `/-/`（点开 404）
//
// 【起因】2026-12-01 实例：内网 GitLab 是 11.0（`/api/v4/version` 实测），文件链接的形态是
// `https://<host>/<group>/<repo>/blob/<ref>/<path>#L<n>`。新版 GitLab 在项目路径后插一段 `/-/`，
// 模型和不少工具默认按新版写，生成的 HTML 简报与几份设计 md 里累计 500 多条链接点开全是 404，
// 用户点了才发现。同一文件带 `/-/` 返回 404、去掉返回 200（带 PRIVATE-TOKEN curl 实测）。
//
// 【它做什么】不经模型。DEVKIT_GITLAB_LEGACY_HOSTS 列出的主机（逗号或空白分隔）上，找出
// `/-/blob|tree|raw|blame|commit|commits|compare|merge_requests|issues|tags|branches/` 形态的链接：
//   1. 最后一条回复正文（围栏代码块与行内代码除外：那里通常是在引用错误形态）；
//   2. 本轮 Write / Edit / MultiEdit 过的文件，加上回复里以 file:// / vscode://file 链到的本机文件
//      （经 Bash 脚本生成、拷贝的交付物多半会在汇报里挂链接），按磁盘现状逐行扫，含代码块。
// 命中就打回，列出位置与去掉 `/-/` 后的写法。
//
// 【什么时候不跑】DEVKIT_GITLAB_LEGACY_HOSTS 为空（默认）。新版 GitLab（13.x 起两种写法都通）不用配。
// 本轮经 Bash 生成、回复里又没链到的文件不在扫描范围：transcript 里拿不到它们的路径。

'use strict'

const fs = require('fs')

const ROUTES = 'blob|tree|raw|blame|commit|commits|compare|merge_requests|issues|tags|branches'
const MAX_FILE_BYTES = 8 * 1024 * 1024
const MAX_ITEMS = 30 // reason 里最多逐条列出的条数；超出只报总数

function legacyHosts(env) {
  return String(env.DEVKIT_GITLAB_LEGACY_HOSTS || '')
    .split(/[\s,]+/)
    .map((h) => h.trim().toLowerCase().replace(/^https?:\/\//, '').replace(/\/+$/, ''))
    .filter(Boolean)
}

function escapeRe(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function dashRe(hosts) {
  const h = hosts.map(escapeRe).join('|')
  return new RegExp(`https?://(?:${h})(?::\\d+)?/[^\\s"'<>()\\]\`]*?/-/(?:${ROUTES})/[^\\s"'<>()\\]\`]*`, 'gi')
}

function fixOf(url) {
  return url.replace(new RegExp(`/-/(${ROUTES})/`, 'i'), '/$1/')
}

function stripCode(text) {
  return String(text || '')
    .replace(/```[\s\S]*?```/g, '')
    .replace(/`[^`\n]*`/g, '')
}

// 返回 [{ where, url, fix }]
function dashLinksInText(text, hosts) {
  const re = dashRe(hosts)
  const out = []
  for (const m of stripCode(text).matchAll(re)) out.push({ where: '回复正文', url: m[0], fix: fixOf(m[0]) })
  return out
}

function dashLinksInFile(file, hosts) {
  let st
  try { st = fs.statSync(file) } catch { return [] }
  if (!st.isFile() || st.size > MAX_FILE_BYTES) return []
  let s
  try { s = fs.readFileSync(file, 'utf8') } catch { return [] }
  if (s.includes('\u0000')) return []
  const re = dashRe(hosts)
  const out = []
  const lines = s.split('\n')
  for (let i = 0; i < lines.length; i++) {
    for (const m of lines[i].matchAll(re)) out.push({ where: `${file}:${i + 1}`, url: m[0], fix: fixOf(m[0]) })
  }
  return out
}

// 回复里链到的本机文件（file:///abs#L 或 vscode://file/abs:L），返回绝对路径
function linkedFiles(message) {
  const out = new Set()
  const re = /(?:file:\/\/|vscode:\/\/file)(\/[^\s()<>"'`\]#]+)/g
  for (const m of String(message || '').matchAll(re)) {
    let f = m[1].replace(/:\d+(?::\d+)?$/, '')
    try { f = decodeURIComponent(f) } catch { /* 保留原样 */ }
    out.add(f)
  }
  return out
}

function shorten(u, n = 160) {
  return u.length <= n ? u : u.slice(0, n - 1) + '…'
}

// writtenFiles：本轮写过的绝对路径集合（可为 null）
function gitlabDashReason(message, writtenFiles, env = process.env) {
  const hosts = legacyHosts(env)
  if (!hosts.length) return ''
  const items = [...dashLinksInText(message, hosts)]
  const files0 = new Set([...(writtenFiles || []), ...linkedFiles(message)])
  for (const f of files0) items.push(...dashLinksInFile(f, hosts))
  if (!items.length) return ''
  const files = new Set(items.filter((x) => x.where !== '回复正文').map((x) => x.where.replace(/:\d+$/, '')))
  const head = `回合末 GitLab 链接核对：${hosts.join('、')} 是不认 \`/-/\` 的老版本 GitLab，下面 ${items.length} 条链接点开会 404。把 \`/-/${'<路由>'}/\` 改成 \`/<路由>/\`（例：\`/-/blob/\` → \`/blob/\`）。`
  const list = items.slice(0, MAX_ITEMS).map((x) => `- ${x.where}：${shorten(x.url)}\n  → ${shorten(x.fix)}`)
  if (items.length > MAX_ITEMS) list.push(`- ……另有 ${items.length - MAX_ITEMS} 条未列出`)
  const tail = files.size
    ? '文件里的链接全部改掉；若这些链接由脚本生成，改脚本里的链接模板再重新生成。同一批文档里没在本轮写过的，也用 grep 查一遍 `/-/` 一并改。'
    : '改完把整条回复重写一遍。'
  return [head, ...list, tail].join('\n')
}

module.exports = { gitlabDashReason, legacyHosts, linkedFiles, dashLinksInText, dashLinksInFile, fixOf }
