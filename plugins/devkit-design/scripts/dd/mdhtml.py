"""够读本用的 md → HTML 转换（只用标准库，02 §19）。

支持：ATX 标题、段落（行内换行保留为 <br>，正文一句一行）、无序与有序列表（可嵌套）、GFM 表格（含对齐与 \\| 转义）、
``` / ~~~ 代码块、引用块（可嵌套）、分隔线、**粗体**、*斜体*、~~删除线~~、`行内 code`、[链接](目标)、
![图片](路径)、<网址> 与裸网址、反斜杠转义，以及设计空间专有的 [[ID]] 与〔事实〕〔假设〕〔判断〕。
不透传任何 HTML：正文里的 < > & 一律转义输出。

链接、图片、[[ID]]、强度标记、标题 id 都交给调用方的 hooks 决定怎么写（见 Hooks），本模块只管语法。
改写顺序：先把行内 code、转义字符、[[ID]]、图片、链接、网址换成占位符，再转义其余文本、做强调，最后填回，
免得生成的 HTML 被二次转义，也免得标题里的 | * ` 破坏结构。
"""
import html
import re

FENCE_RE = re.compile(r'^(\s*)(```+|~~~+)\s*([^`\s]*)')
HEADING_RE = re.compile(r'^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$')
HR_RE = re.compile(r'^\s{0,3}([-*_])(\s*\1){2,}\s*$')
LIST_RE = re.compile(r'^(\s*)([-*+]|\d{1,9}[.)])(\s+)(.*)$')
DELIM_RE = re.compile(r'^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$')
QUOTE_RE = re.compile(r'^\s{0,3}>\s?(.*)$')

REF_RE = re.compile(r'\[\[([^\[\]\n]*)\]\]')
MARK_RE = re.compile('〔(事实|假设|判断)〕')
ESC_RE = re.compile(r'\\([\\`*_{}\[\]()#+\-.!|>~])')
IMG_RE = re.compile(r'!\[([^\]\n]*)\]\(\s*<?([^)\s>]*)>?(?:\s+"([^"\n]*)")?\s*\)')
LINK_RE = re.compile(r'\[((?:[^\[\]\n]|\[[^\[\]\n]*\])*)\]\(\s*<?([^)\s>]*)>?(?:\s+"([^"\n]*)")?\s*\)')
FOLLOW_RE = re.compile(LINK_RE.pattern + r'([ \t]*)\[\[([^\[\]\n]*)\]\]')  # 链接后紧跟 [[ID]]
AUTOLINK_RE = re.compile(r'<(https?://[^\s<>]+)>')
BARE_URL_RE = re.compile(r'https?://[^\s<>"\'，。；、）」』】]+')
SLOT_RE = re.compile('\x00(\\d+)\x00')


class Hooks:
    """调用方覆盖这些方法。返回值都是 HTML 片段（已转义）。"""

    def ref(self, oid, nested=False, after_link=None):
        """after_link：[[ID]] 紧跟在 md 链接之后（只隔空格、制表符）时，是该链接文字的纯文本；否则 None。"""
        return html.escape(oid)

    def link(self, url, inner, title=None):
        return f'<a href="{html.escape(url)}">{inner}</a>'

    def image(self, url, alt, title=None):
        return f'<img src="{html.escape(url)}" alt="{html.escape(alt)}">'

    def mark(self, kind):
        return html.escape(f'〔{kind}〕')

    def heading_id(self, level, text):
        return None


def plain(text):
    """标题之类的纯文字版：去掉 md 记号与 [[ ]]，用于生成锚点与目录。"""
    t = REF_RE.sub(lambda m: m.group(1), text)
    t = IMG_RE.sub(lambda m: m.group(1), t)
    t = LINK_RE.sub(lambda m: m.group(1), t)
    t = re.sub(r'[`*~]', '', t)
    return ESC_RE.sub(lambda m: m.group(1), t).strip()


# ---------- 行内 ----------

def inline(text, hooks, nested=False):
    slots = []

    def put(h):
        slots.append(h)
        return f'\x00{len(slots) - 1}\x00'

    def code(m):
        return put(f'<code>{html.escape(m.group(2).strip(" ") if m.group(2).strip() else m.group(2))}</code>')

    t = re.sub(r'(`+)(.+?)\1', code, text)
    t = ESC_RE.sub(lambda m: put(html.escape(m.group(1))), t)
    if not nested:  # 先认出「链接后紧跟 [[ID]]」，把链接文字交给 ref 判断要不要去重；链接本身留给下面照常处理
        t = FOLLOW_RE.sub(lambda m: m.group(0)[:m.start(5) - m.start(0) - 2] +
                          put(hooks.ref(m.group(5).strip(), False, after_link=plain(m.group(1)))), t)
    t = REF_RE.sub(lambda m: put(hooks.ref(m.group(1).strip(), nested)), t)
    t = IMG_RE.sub(lambda m: put(hooks.image(m.group(2), plain(m.group(1)), m.group(3))), t)
    if nested:  # 链接文字里不再套链接
        t = LINK_RE.sub(lambda m: m.group(1), t)
    else:
        t = LINK_RE.sub(lambda m: put(hooks.link(m.group(2), inline(m.group(1), hooks, True), m.group(3))), t)
        t = AUTOLINK_RE.sub(lambda m: put(hooks.link(m.group(1), html.escape(m.group(1)))), t)
        t = BARE_URL_RE.sub(lambda m: put(hooks.link(m.group(0), html.escape(m.group(0)))), t)
    t = MARK_RE.sub(lambda m: put(hooks.mark(m.group(1))), t)
    t = html.escape(t, quote=False)
    t = re.sub(r'\*\*(?=\S)(.+?)(?<=\S)\*\*', r'<strong>\1</strong>', t)
    t = re.sub(r'(?<![\w*])__(?=\S)(.+?)(?<=\S)__(?!\w)', r'<strong>\1</strong>', t)
    t = re.sub(r'(?<![\w*\\])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])', r'<em>\1</em>', t)
    t = re.sub(r'~~(?=\S)(.+?)(?<=\S)~~', r'<del>\1</del>', t)
    t = t.replace('\n', '<br>\n')
    for _ in range(4):  # 链接文字里还有占位符，最多套几层
        if '\x00' not in t:
            break
        t = SLOT_RE.sub(lambda m: slots[int(m.group(1))], t)
    return t


# ---------- 块 ----------

def _indent(line):
    return len(line) - len(line.lstrip(' '))


def _expand(line):
    return line.replace('\t', '    ')


def _split_row(line):
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    cells, cur, i, tick = [], '', 0, False
    while i < len(s):
        ch = s[i]
        if ch == '\\' and i + 1 < len(s) and s[i + 1] == '|':
            cur += '\\|'
            i += 2
            continue
        if ch == '`':
            tick = not tick
        if ch == '|' and not tick:
            cells.append(cur)
            cur = ''
        else:
            cur += ch
        i += 1
    cells.append(cur)
    return [c.strip() for c in cells]


def _align(cell):
    c = cell.strip()
    if c.startswith(':') and c.endswith(':'):
        return 'center'
    if c.endswith(':'):
        return 'right'
    return None


def _starts_block(line):
    return bool(FENCE_RE.match(line) or HEADING_RE.match(line) or HR_RE.match(line) or LIST_RE.match(line)
                or QUOTE_RE.match(line) or line.strip().startswith('|'))


def blocks(lines, hooks, tight=False):
    out, i, n = [], 0, len(lines)
    while i < n:
        line = _expand(lines[i])
        if not line.strip():
            i += 1
            continue
        m = FENCE_RE.match(line)
        if m:
            ind, fence, lang = len(m.group(1)), m.group(2), m.group(3)
            body, i = [], i + 1
            while i < n and not re.match(r'^\s*' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*$', lines[i]):
                body.append(lines[i][ind:] if lines[i][:ind].strip() == '' else lines[i])
                i += 1
            i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ''
            out.append(f'<pre><code{cls}>{html.escape(chr(10).join(body))}</code></pre>')
            continue
        m = HEADING_RE.match(line)
        if m:
            level, text = len(m.group(1)), m.group(2)
            hid = hooks.heading_id(level, text)
            idattr = f' id="{html.escape(hid)}"' if hid else ''
            lv = getattr(hooks, 'level', lambda x: x)(level)
            out.append(f'<h{lv}{idattr}>{inline(text, hooks)}</h{lv}>')
            i += 1
            continue
        if HR_RE.match(line) and not LIST_RE.match(line):
            out.append('<hr>')
            i += 1
            continue
        if line.strip().startswith('|') and i + 1 < n and DELIM_RE.match(lines[i + 1]) and '-' in lines[i + 1]:
            head = _split_row(line)
            aligns = [_align(c) for c in _split_row(lines[i + 1])]
            rows, i = [], i + 2
            while i < n and lines[i].strip().startswith('|'):
                rows.append(_split_row(lines[i]))
                i += 1

            def cell(tag, c, k):
                a = aligns[k] if k < len(aligns) else None
                st = f' style="text-align:{a}"' if a else ''
                return f'<{tag}{st}>{inline(c, hooks)}</{tag}>'
            h = '<tr>' + ''.join(cell('th', c, k) for k, c in enumerate(head)) + '</tr>'
            b = ''.join('<tr>' + ''.join(cell('td', r[k] if k < len(r) else '', k) for k in range(len(head))) + '</tr>'
                        for r in rows)
            out.append(f'<div class="table-wrap"><table><thead>{h}</thead><tbody>{b}</tbody></table></div>')
            continue
        if QUOTE_RE.match(line):
            q = []
            while i < n and lines[i].strip() and (QUOTE_RE.match(lines[i]) or not _starts_block(lines[i])):
                mm = QUOTE_RE.match(lines[i])
                q.append(mm.group(1) if mm else lines[i])
                i += 1
            out.append('<blockquote>' + blocks(q, hooks) + '</blockquote>')
            continue
        m = LIST_RE.match(line)
        if m:
            html_list, i = _list(lines, i, hooks)
            out.append(html_list)
            continue
        para = [line.strip()]
        i += 1
        while i < n and lines[i].strip() and not _starts_block(_expand(lines[i])):
            para.append(lines[i].strip())
            i += 1
        txt = inline('\n'.join(para), hooks)
        alone = txt.startswith('<figure') and txt.endswith('</figure>') and txt.count('<figure') == 1
        out.append(txt if tight or alone else f'<p>{txt}</p>')
    return '\n'.join(out)


def _list(lines, i, hooks):
    first = LIST_RE.match(_expand(lines[i]))
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    start = int(first.group(2)[:-1]) if ordered else 1
    items, n, loose = [], len(lines), False
    while i < n:
        line = _expand(lines[i])
        m = LIST_RE.match(line)
        if not m or len(m.group(1)) != base or m.group(2)[0].isdigit() != ordered:
            break
        content_col = len(m.group(1)) + len(m.group(2)) + len(m.group(3))
        item, i = [m.group(4)], i + 1
        blank = False
        while i < n:
            ln = _expand(lines[i])
            if not ln.strip():
                blank = True
                item.append('')
                i += 1
                continue
            ind = _indent(ln)
            if ind > base:
                if blank:
                    loose = True
                item.append(ln[min(ind, content_col):])
                blank = False
                i += 1
                continue
            if blank or _starts_block(ln):
                break
            item.append(ln.strip())  # 惰性续行
            i += 1
        while item and not item[-1].strip():
            item.pop()
        items.append(item)
        if blank and i < n:
            nxt = LIST_RE.match(_expand(lines[i]))
            if nxt and len(nxt.group(1)) == base:
                loose = True
    tag = 'ol' if ordered else 'ul'
    st = f' start="{start}"' if ordered and start != 1 else ''
    lis = ''.join(f'<li>{blocks(it, hooks, tight=not loose)}</li>' for it in items)
    return f'<{tag}{st}>{lis}</{tag}>', i


def convert(text, hooks):
    return blocks(text.splitlines(), hooks)


def headings(text):
    """[(级别, 原文)]，跳过代码块。供调用方先算好锚点表（页内 #链接 可能写在标题之前）。"""
    out, fence = [], None
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if m:
            fence = m.group(2)[0] if fence is None else (None if m.group(2)[0] == fence else fence)
            continue
        if fence is None:
            h = HEADING_RE.match(line)
            if h:
                out.append((len(h.group(1)), h.group(2)))
    return out
