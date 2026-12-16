"""正文（design/、records/ 下的 md）里的 [[ID]] 引用与强度断言识别。

断言识别规则（02 §8 Q2 只说「标为〔事实〕或〔假设〕的断言必须带 [[ID]]」，切分规则自定）：
1. 强度标记只认全角六角括号 U+3014 / U+3015：〔事实〕〔假设〕〔判断〕。
2. 跳过 ``` 或 ~~~ 围起的代码块（代码块视同空行，结束当前块），以及行内 `code` 里的内容。
3. 正文切成块：空行结束一块；标题行（#）、表格行（|）、列表项（- * + 或 1.）、引用行（>）
   各自开新块，其中标题行与表格行单独成块；普通行续接到上一块。
4. 一条断言 = 从标记起，到同块内下一个强度标记或块尾为止。
   〔事实〕〔假设〕断言的这一段里必须至少有一个 [[...]]，否则报 ASSERT_NO_REF。
   [[...]] 里的 ID 格式与是否存在另由断链检查报。
5. 估算（05 §20）：〔假设〕断言去掉 [[...]]、日期时刻、字母开头的标识符（v2、OAuth2、Q3）后仍含阿拉伯数字，
   按估算处理；check 要求它所挂的 [[ID]] 里有验证项，否则报 ESTIMATE_UNVERIFIED 警告。
"""
import re

REF_RE = re.compile(r'\[\[([^\[\]\n]*)\]\]')
MARK_RE = re.compile('〔(事实|假设|判断)〕')
INLINE_CODE_RE = re.compile(r'`[^`\n]*`')
FENCE_RE = re.compile(r'^\s*(```|~~~)')
LIST_RE = re.compile(r'^\s*([-*+]|\d+[.)])\s')
NEEDS_REF = {'事实', '假设'}
# 判「含数字」前先剔掉：[[ID]]、日期与时刻、字母开头的标识符
NOT_NUMBER_RE = re.compile(r'\[\[[^\[\]\n]*\]\]|\d{4}-\d{2}-\d{2}(?:[T ][\d:.]+(?:[+-]\d{2}:?\d{2}|Z)?)?|[A-Za-z_][A-Za-z0-9_.-]*')
DIGIT_RE = re.compile(r'\d')


def _lines(text):
    """逐行产出 (行号, 去掉行内 code 后的文本)；代码块内各行产出空串，等同空行、结束当前块。"""
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        m = FENCE_RE.match(line)
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1) == fence:
                fence = None
            yield n, ''
            continue
        if fence is not None:
            yield n, ''
            continue
        yield n, INLINE_CODE_RE.sub('', line)


def refs(text):
    """[(行号, [[ ]] 内原文)]"""
    out = []
    for n, line in _lines(text):
        for m in REF_RE.finditer(line):
            out.append((n, m.group(1).strip()))
    return out


def _blocks(text):
    """[(起始行号, 块文本)]，按模块文档串第 3 条切分。"""
    blocks = []
    cur = None
    for n, line in _lines(text):
        s = line.strip()
        if not s:
            cur = None
            continue
        single = s.startswith('#') or s.startswith('|')
        starts = single or LIST_RE.match(line) or s.startswith('>')
        if starts or cur is None:
            cur = [n, s]
            blocks.append(cur)
            if single:
                cur = None
        else:
            cur[1] += '\n' + s
    return [(b[0], b[1]) for b in blocks]


def assertions(text):
    """[(行号, 标记, 是否带 [[...]], 断言片段前 40 字)]"""
    out = []
    for start, block in _blocks(text):
        marks = list(MARK_RE.finditer(block))
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(block)
            seg = block[m.start():end]
            line = start + block[:m.start()].count('\n')
            out.append((line, m.group(1), bool(REF_RE.search(seg)), seg.replace('\n', ' ')[:40]))
    return out


def assertion_details(text):
    """[(行号, 标记, [[ ]] 内原文列表, 是否含数字, 断言片段前 40 字)]。切分与 assertions 相同；
    是否含数字按模块文档串第 5 条剔除后再判。"""
    out = []
    for start, block in _blocks(text):
        marks = list(MARK_RE.finditer(block))
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(block)
            seg = block[m.end():end]
            line = start + block[:m.start()].count('\n')
            ids = [x.group(1).strip() for x in REF_RE.finditer(seg)]
            numeric = bool(DIGIT_RE.search(NOT_NUMBER_RE.sub(' ', seg)))
            out.append((line, m.group(1), ids, numeric, block[m.start():end].replace('\n', ' ')[:40]))
    return out


def replace_refs(text, fn):
    """把正文里的 [[ID]] 逐个换成 fn(ID) 的返回值（代码块与行内 code 里的不换）。供交接包与 export 生成
    不含插件专有语法的 md。"""
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        m = FENCE_RE.match(line)
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1) == fence:
                fence = None
            out.append(line)
            continue
        if fence is not None:
            out.append(line)
            continue
        parts = re.split(r'(`[^`\n]*`)', line)
        out.append(''.join(p if p.startswith('`') and p.endswith('`') and len(p) > 1
                           else REF_RE.sub(lambda mm: fn(mm.group(1).strip()), p) for p in parts))
    return ''.join(out)


def demote_headings(text, by):
    """正文嵌进别的文档时把标题降 by 级（最多到 ######），代码块里的不动。"""
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        m = FENCE_RE.match(line)
        if m:
            fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
        elif fence is None and re.match(r'^#{1,6}\s', line):
            n = len(line) - len(line.lstrip('#'))
            line = '#' * min(6, n + by) + line[n:]
        out.append(line)
    return ''.join(out)
