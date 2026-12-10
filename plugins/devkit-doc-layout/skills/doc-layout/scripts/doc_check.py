#!/usr/bin/env python3
"""doc_check.py：按 devkit-doc-layout 文档组织规范只读检查目录，不改任何文件。

用法（Windows 把 python3 换成 python 或 py -3）：
  python3 doc_check.py <路径>... [--unit 目录]... [--shared] [--moved 旧路径]...
                       [--exclude 通配]... [--fixed-name 文件名]... [--require-status] [--avoid-words]

两类检查：
  通用检查：对 <路径> 下全部 md / HTML 跑。体量（R20）、死链、md 里的锚点与本机绝对路径（R5）、
           按节号引用（R12）、派生物落后于源（R12）、旧路径残留（R5，--moved）、
           词表退役词（R9，--avoid-words 才跑：短词会命中普通用法，噪声大）。
  一事目录检查：只对 --unit 点名的目录跑。命名（R2）、子目录（R18）、索引登记（R19）、
           状态取值与局部过时写法（R21、R7）；顶层有 INDEX.md 时另查按需加载索引（R26）
           与顶层、records/ 的 agent 约定（R28、R27）。工具规定布局的目录不要点名成 --unit（R16）。

级别：FAIL 判不通过，有一条退出码就是 1；WARN 提醒，要人判断；UNSURE 脚本判不了角色，交人确认。
"""
import argparse
import datetime
import fnmatch
import html.parser
import os
import re
import subprocess
import sys
import unicodedata
from urllib.parse import unquote

LIMIT_WARN, LIMIT_FAIL = 20000, 35000
DOC_EXT = {'.md', '.html', '.htm'}
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', '.tox',
             '.mypy_cache', '.pytest_cache'}
FIXED_NAMES = {'README.md', 'INDEX.md', 'GLOSSARY.md', 'GLOSSARY-MAP.md', 'CONTEXT.md', 'CONTEXT-MAP.md',
               'AGENTS.md', 'CLAUDE.md', 'SKILL.md', 'CHANGELOG.md', 'CONTRIBUTING.md',
               'LICENSE.md', 'SECURITY.md', 'CODE_OF_CONDUCT.md'}
DATED_SUBDIRS = {'records', 'snapshots'}
# agent 约定与按需加载索引（R26、R27、R28）：不要求在 README.md 登记
AGENT_FILES = {'INDEX.md', 'AGENTS.md', 'CLAUDE.md'}
# 常见的非规范子目录名 → 规范里对应的去处（R18）
NONSTD_SUBDIRS = {
    'research': 'records/', '.research': 'records/', 'notes': 'records/',
    '调研': 'records/', '记录': 'records/', '快照': 'snapshots/',
    'diagrams': 'figures/', 'images': 'figures/', 'img': 'figures/', 'pics': 'figures/',
    '图': 'figures/',
    'archive': '按「R7 过时分三级」处置', 'archived': '按「R7 过时分三级」处置',
    'old': '按「R7 过时分三级」处置', '归档': '按「R7 过时分三级」处置',
}
STATUS_OK = ('草稿', '确认中', '定稿')
PLACEHOLDER_PATHS = ('path/to/', '/abs/path', 'NN-', 'YYYY', 'xxx', '...', '…')
PLACEHOLDER_USERS = {'name', 'user', 'username', 'me', 'you', 'xxx', 'foo', 'example', 'someone'}
TEXT_EXT = {'.md', '.html', '.htm', '.txt', '.json', '.yml', '.yaml', '.toml', '.js', '.mjs',
            '.cjs', '.ts', '.py', '.sh', '.cfg', '.ini', '.csv', '.xml'}


# ---------- 计量（R20） ----------

SKIP_TAGS = {'script', 'style', 'template', 'dialog'}


class _Visible(html.parser.HTMLParser):
    """收集 HTML 里默认可见的文字：跳过 script/style/template/dialog、带 hidden 的元素、
    未展开的 details（其 summary 照计）。"""

    def __init__(s):
        super().__init__(convert_charrefs=True)
        s.skip_tag = None
        s.depth = 0
        s.in_summary = 0
        s.buf = []

    def handle_starttag(s, t, a):
        attrs = dict(a)
        if s.skip_tag:
            if t == s.skip_tag:
                s.depth += 1
            if s.skip_tag == 'details' and t == 'summary' and s.depth == 1:
                s.in_summary += 1
            return
        hide = (t in SKIP_TAGS or 'hidden' in attrs
                or (t == 'details' and 'open' not in attrs))
        if hide:
            s.skip_tag, s.depth = t, 1

    def handle_endtag(s, t):
        if not s.skip_tag:
            return
        if s.skip_tag == 'details' and t == 'summary' and s.in_summary:
            s.in_summary -= 1
            return
        if t == s.skip_tag:
            s.depth -= 1
            if s.depth == 0:
                s.skip_tag = None

    def handle_data(s, d):
        if not s.skip_tag or s.in_summary:
            s.buf.append(d)


FENCE = re.compile(r'^\s{0,3}(`{3,}|~{3,})')
CODE_SPAN = re.compile(r'(`+)(.+?)\1')
IMG = re.compile(r'!\[[^\]]*\]\([^)]*\)')
TAG = re.compile(r'<(?!https?:|mailto:)/?[A-Za-z][^<>]*>')
COMMENT = re.compile(r'<!--.*?-->', re.S)


def _strip_prose(t):
    out, last = [], 0
    for m in CODE_SPAN.finditer(t):
        out.append(TAG.sub('', IMG.sub('', t[last:m.start()])))
        out.append(m.group(0))
        last = m.end()
    out.append(TAG.sub('', IMG.sub('', t[last:])))
    return ''.join(out)


def md_len(text):
    """md 计量：围栏代码块与行内代码原样；其余去掉 HTML 注释、内联 HTML 标签（保留标签内文字）
    与图片语法后 len()。"""
    lines = text.split('\n')
    parts, buf, fence = [], [], None

    def flush():
        if buf:
            parts.append(_strip_prose(COMMENT.sub('', '\n'.join(buf))))
            buf.clear()
    for ln in lines:
        m = FENCE.match(ln)
        if fence is None and m:
            flush()
            fence = m.group(1)[0] * 3
            parts.append(ln)
        elif fence is not None:
            parts.append(ln)
            if ln.strip().startswith(fence):
                fence = None
        else:
            buf.append(ln)
    flush()
    return len('\n'.join(parts))


def html_len(text):
    """HTML 计量：默认可见的标签外文字，空白压成单个空格后 len()。"""
    v = _Visible()
    v.feed(text)
    return len(' '.join(''.join(v.buf).split()))


# ---------- 读文件与 md 分行 ----------

def read_text(p):
    try:
        with open(p, encoding='utf-8', errors='ignore') as f:
            return f.read()
    except OSError:
        return ''


def md_lines(text):
    """返回 [(行号, 去掉行内代码后的正文, 原文, 是否在围栏代码块里)]。"""
    out, fence = [], None
    for i, ln in enumerate(text.split('\n'), 1):
        m = FENCE.match(ln)
        if fence is None and m:
            fence = m.group(1)[0] * 3
            out.append((i, '', ln, True))
            continue
        if fence is not None:
            out.append((i, '', ln, True))
            if ln.strip().startswith(fence):
                fence = None
            continue
        prose = CODE_SPAN.sub(lambda mm: ' ' * len(mm.group(0)), ln)
        out.append((i, prose, ln, False))
    return out


# ---------- 发现 ----------

class Report:
    def __init__(s):
        s.items = []
        s.seen = set()

    def add(s, level, rule, path, line, msg):
        key = (level, rule, path, line, msg)
        if key not in s.seen:
            s.seen.add(key)
            s.items.append(key)

    def count(s, level):
        return sum(1 for x in s.items if x[0] == level)


def show(p):
    cwd = os.getcwd()
    ap = os.path.abspath(p)
    if ap == cwd or ap.startswith(cwd + os.sep):
        return os.path.relpath(ap, cwd)
    return ap


# ---------- 遍历 ----------

def excluded(rel, name, patterns):
    rel = rel.replace(os.sep, '/')
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(name, p)
               or fnmatch.fnmatch(rel + '/', p) for p in patterns)


def walk(root, patterns):
    """返回 root 下未被排除的全部文件绝对路径。"""
    root = os.path.abspath(root)
    if os.path.isfile(root):
        return [root]
    out = []
    for d, ds, fs in os.walk(root):
        rel_d = os.path.relpath(d, root)
        keep = []
        for x in ds:
            rel = x if rel_d == '.' else os.path.join(rel_d, x)
            if x in SKIP_DIRS or excluded(rel, x, patterns):
                continue
            keep.append(x)
        ds[:] = sorted(keep)
        for f in sorted(fs):
            rel = f if rel_d == '.' else os.path.join(rel_d, f)
            if not excluded(rel, f, patterns):
                out.append(os.path.join(d, f))
    return out


def segments(p):
    return set(os.path.normpath(p).split(os.sep))


def ext_of(p):
    return os.path.splitext(p)[1].lower()


# ---------- R20 体量 ----------

def check_size(p, text, rep):
    seg = segments(p)
    if 'snapshots' in seg or '废弃' in seg:
        return
    n = md_len(text) if ext_of(p) == '.md' else html_len(text)
    if n > LIMIT_FAIL:
        rep.add('FAIL', 'R20', show(p), 0, f'{n:,} 字符，超过 {LIMIT_FAIL:,}，必须按子话题拆')
    elif n > LIMIT_WARN:
        rep.add('WARN', 'R20', show(p), 0, f'{n:,} 字符，超过 {LIMIT_WARN:,}，建议拆')


# ---------- R5 链接 ----------

MD_LINK = re.compile(r'!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+["\'(][^)]*)?\)')
MD_REFDEF = re.compile(r'^\s{0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)')
ATTR_LINK = re.compile(r'(?:href|src)\s*=\s*["\']([^"\']+)["\']', re.I)
SCHEME = re.compile(r'^[a-zA-Z][a-zA-Z0-9+.-]*:')
WIN_DRIVE = re.compile(r'^[A-Za-z]:[\\/]')
LOCAL_ROOTS = ('/Users/', '/home/', '/tmp/', '/private/', '/var/', '/opt/', '/Volumes/',
               '/mnt/', '/etc/', '/root/')
LINE_SUFFIX = re.compile(r':\d+(?::\d+)?$')
ABS_TEXT = re.compile(r'(?<![\w.\-/])(?:file:///[^\s<>\'"`*{$]+|/(?:Users|home)/([^/\s\'"`)\]<>]+)/|'
                      r'[A-Za-z]:\\Users\\([^\\\s\'"`]+)\\)')


def _exists(path):
    for form in ('NFC', 'NFD'):
        if os.path.exists(unicodedata.normalize(form, path)):
            return True
    return False


def resolve_target(raw, base_dir, root):
    """返回 (类别, 路径)。类别：None 不查 / 'abs' 本机绝对路径 / 'rel' 相对路径。"""
    t = raw.strip()
    if t.startswith('<') and t.endswith('>'):
        t = t[1:-1].strip()
    if not t or t.startswith('#'):
        return None, None
    if any(c in t for c in '<{$*') or any(x in t for x in PLACEHOLDER_PATHS):
        return None, None
    if t.startswith('file:'):
        p = unquote(re.sub(r'^file:(//)?', '', t))
        return 'abs', p.split('#')[0]
    if WIN_DRIVE.match(t):
        return 'abs', unquote(t.split('#')[0])
    if SCHEME.match(t):
        return None, None
    t = t.split('#')[0].split('?')[0]
    t = unquote(t)
    if not t:
        return None, None
    if t.startswith('~/'):
        return 'abs', os.path.expanduser(t)
    if t.startswith('/'):
        if t.startswith(LOCAL_ROOTS) or _exists(t):
            return 'abs', t
        return 'rel', os.path.join(root, t.lstrip('/'))
    return 'rel', os.path.normpath(os.path.join(base_dir, t))


def link_targets(p, text):
    """返回 [(行号, 原始目标)]，md 只取代码之外的。"""
    out = []
    if ext_of(p) == '.md':
        for i, prose, _, _ in md_lines(text):
            if not prose:
                continue
            for m in MD_LINK.finditer(prose):
                out.append((i, m.group(1)))
            m = MD_REFDEF.match(prose)
            if m:
                out.append((i, m.group(1)))
            for m in ATTR_LINK.finditer(prose):
                out.append((i, m.group(1)))
    else:
        for i, ln in enumerate(text.split('\n'), 1):
            for m in ATTR_LINK.finditer(ln):
                out.append((i, m.group(1)))
    return out


HEADING = re.compile(r'^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$')
EXPLICIT_ID = re.compile(r'(?:\bid|\bname)\s*=\s*["\']([^"\']+)["\']|\{#([^}\s]+)\}', re.I)
LINE_ANCHOR = re.compile(r'^L?\d+(?:-L?\d+)?$')
_ANCHOR_CACHE = {}


def _heading_text(t):
    t = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', t)
    t = re.sub(r'<[^>]+>', '', t)
    return t.replace('`', '').replace('*', '')


def slug_variants(title, seen):
    """标题算出锚点：GitHub 与 VS Code 一套，GitLab 再把连续的 - 并成一个。两种都认。"""
    base = re.sub(r'[^\w\- ]', '', _heading_text(title).strip().lower()).replace(' ', '-')
    out = set()
    for b in {base, re.sub(r'-{2,}', '-', base)}:
        n = seen.get(b, 0)
        seen[b] = n + 1
        out.add(b if n == 0 else f'{b}-{n}')
    return out


def anchors_of(path):
    """返回目标文件里能被 # 跳到的锚点集合（小写）；读不出返回 None。"""
    key = os.path.abspath(path)
    if key in _ANCHOR_CACHE:
        return _ANCHOR_CACHE[key]
    try:
        text = read_text(path)
    except OSError:
        _ANCHOR_CACHE[key] = None
        return None
    found, seen = set(), {}
    if ext_of(path) == '.md':
        for _, prose, raw, in_code in md_lines(text):
            if in_code:
                continue
            m = HEADING.match(raw)
            if m:
                found |= slug_variants(m.group(2), seen)
            for mm in EXPLICIT_ID.finditer(raw):
                found.add((mm.group(1) or mm.group(2)).lower())
    else:
        for mm in EXPLICIT_ID.finditer(text):
            if mm.group(1):
                found.add(mm.group(1).lower())
    _ANCHOR_CACHE[key] = found
    return found


def check_anchor(p, i, raw, target, rep):
    """md 里指向 md / HTML 的 #锚点：目标里没有这个标题或 id 即报。按行号跳（#L12、#12）的不查。"""
    t = raw.strip().strip('<>')
    if '#' not in t:
        return
    frag = unquote(t.split('#', 1)[1]).strip()
    if not frag or LINE_ANCHOR.match(frag) or ext_of(target) not in DOC_EXT:
        return
    found = anchors_of(target)
    if found is not None and frag.lower() not in found:
        rep.add('FAIL', 'R5', show(p), i, f'锚点不存在：{raw}（目标里没有这个标题或 id；标题改过就按新标题重算锚点）')


def check_links(p, text, root, shared, rep):
    base = os.path.dirname(p)
    abs_lines = set()
    for i, raw in link_targets(p, text):
        if ext_of(p) == '.md' and raw.strip().strip('<>').startswith('#'):
            check_anchor(p, i, raw, p, rep)
            continue
        kind, path = resolve_target(raw, base, root)
        if kind is None:
            continue
        if kind == 'abs' and shared:
            abs_lines.add(i)
            rep.add('FAIL', 'R5', show(p), i, f'多人共享的存放地里链到本机绝对路径：{raw}（改成相对路径）')
            continue
        if _exists(path) or _exists(LINE_SUFFIX.sub('', path)):
            if ext_of(p) == '.md' and os.path.isfile(path):
                check_anchor(p, i, raw, path, rep)
            continue
        rep.add('FAIL', 'R5', show(p), i, f'死链：{raw}')
    if shared:
        for i, ln in enumerate(text.split('\n'), 1):
            if i in abs_lines:
                continue
            for m in ABS_TEXT.finditer(ln):
                user = m.group(1) or m.group(2)
                if user and (user.lower() in PLACEHOLDER_USERS or any(c in user for c in '<${%*')):
                    continue
                rep.add('FAIL', 'R5', show(p), i, f'正文写了本机绝对路径：{m.group(0)}（别人的机器上没有这个路径）')
                break


# ---------- R12 按节号引用、派生物 ----------

SECREF = re.compile(r'§\s*\d|第\s*[0-9一二三四五六七八九十百]+\s*[节章](?!点)'
                    r'|(?<![\d.])\d+(?:\.\d+)+\s*节(?!点)|\b[Ss]ection\s+\d')


def check_secref(p, text, rep):
    if ext_of(p) != '.md':
        return
    for i, prose, _, _ in md_lines(text):
        if not prose or prose.lstrip().startswith('#'):
            continue
        m = SECREF.search(prose)
        if m:
            rep.add('WARN', 'R12', show(p), i, f'按节号引用「{m.group(0)}」，拆分或插节后会静默失效，改写章节标题')


def _git(args, cwd):
    try:
        r = subprocess.run(['git'] + args, cwd=cwd, capture_output=True, text=True, timeout=20)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def last_change(p):
    d, f = os.path.dirname(p), os.path.basename(p)
    dirty = _git(['status', '--porcelain', '--', f], d)
    if dirty is None or dirty:
        return os.path.getmtime(p)
    ts = _git(['log', '-1', '--format=%ct', '--', f], d)
    return float(ts) if ts else os.path.getmtime(p)


KIND = re.compile(r'^(.+)\.([a-z][a-z0-9-]*)(\.[A-Za-z0-9]+)$')


def derived_source(name, siblings, read=None):
    """返回派生物 name 的源文件名；不是派生物返回 None。siblings 是同目录的文档文件名集合。

    带种类后缀 `<源主干>.<种类词>.<扩展名>`：源是同目录主干相同、不带种类后缀的文件；
    有多个候选时取派生物正文里点名的那个，点名不唯一时取 .md。
    不带种类后缀：与同主干 .md 并存的 .html。
    """
    m = KIND.match(name)
    if m:
        cands = sorted(s for s in siblings if s != name and os.path.splitext(s)[0] == m.group(1))
        if cands:
            if read and len(cands) > 1:
                text = read()
                named = [c for c in cands if c in text]
                if len(named) == 1:
                    return named[0]
            md = [c for c in cands if ext_of(c) == '.md']
            return (md or cands)[0]
    if ext_of(name) in ('.html', '.htm'):
        src = os.path.splitext(name)[0] + '.md'
        if src in siblings:
            return src
    return None


def check_derived(files, rep):
    by_dir = {}
    for p in files:
        if ext_of(p) in DOC_EXT:
            by_dir.setdefault(os.path.dirname(p), []).append(p)
    for d, ps in by_dir.items():
        names = {os.path.basename(p) for p in ps}
        for p in ps:
            src_name = derived_source(os.path.basename(p), names, lambda p=p: read_text(p))
            if not src_name:
                continue
            src = os.path.join(d, src_name)
            if last_change(src) > last_change(p) + 1:
                rep.add('WARN', 'R12', show(p), 0, f'源文件 {os.path.basename(src)} 比派生物新，确认后重出')
            if os.path.basename(src) not in read_text(p):
                rep.add('WARN', 'R12', show(p), 0, f'派生物里没写源文件名 {os.path.basename(src)}（文首记源文件与源版本）')


# ---------- R9 词表退役词 ----------

TERM_HEAD = re.compile(r'^\s*\*\*(.+?)\*\*')
AVOID = re.compile(r'^\s*_Avoid_\s*[:：]\s*(.+)$')
PAREN = re.compile(r'（[^）]*）|\([^)]*\)')


def find_glossaries(files):
    """每个目录先认 GLOSSARY.md，没有再认 CONTEXT.md（R15 的读取回退）。"""
    by_dir = {}
    for p in files:
        name = os.path.basename(p)
        if name in ('GLOSSARY.md', 'CONTEXT.md'):
            d = os.path.dirname(p)
            if name == 'GLOSSARY.md' or d not in by_dir:
                by_dir[d] = p
    return by_dir


def parse_glossary(p):
    preferred, avoid, cur = set(), {}, None
    for ln in read_text(p).split('\n'):
        m = TERM_HEAD.match(ln)
        if m:
            cur = m.group(1).strip().rstrip('：:').strip()
            if cur:
                preferred.add(cur)
            continue
        m = AVOID.match(ln)
        if m and cur:
            for w in re.split(r'[、,，;；]', PAREN.sub('', m.group(1))):
                w = w.strip().strip('`*_ ')
                if w and w != cur:
                    avoid[w] = cur
    return preferred, avoid


def _spans(word, line):
    if word.isascii():
        pat = re.compile(r'(?<![A-Za-z0-9_])' + re.escape(word) + r'(?![A-Za-z0-9_])', re.I)
    else:
        pat = re.compile(re.escape(word))
    return [(m.start(), m.end()) for m in pat.finditer(line)]


def check_avoid(files, rep):
    for gdir, gpath in find_glossaries(files).items():
        preferred, avoid = parse_glossary(gpath)
        if not avoid:
            continue
        for p in files:
            if ext_of(p) != '.md' or os.path.basename(p) in ('GLOSSARY.md', 'CONTEXT.md', 'GLOSSARY-MAP.md'):
                continue
            if not (p.startswith(gdir + os.sep)) or 'snapshots' in segments(p):
                continue
            hits = {}
            for i, prose, _, _ in md_lines(read_text(p)):
                if not prose:
                    continue
                cover = [s for t in preferred for s in _spans(t, prose)]
                for w, pref in avoid.items():
                    for s, e in _spans(w, prose):
                        if any(cs <= s and e <= ce for cs, ce in cover):
                            continue
                        hits.setdefault(w, []).append(i)
            for w, lines in hits.items():
                head = '、'.join(str(x) for x in lines[:3])
                more = f' 等 {len(lines)} 处' if len(lines) > 3 else ''
                rep.add('WARN', 'R9', show(p), lines[0],
                        f'用了词表退役词「{w}」（首选「{avoid[w]}」，见 {show(gpath)}），行 {head}{more}')


# ---------- R5 旧路径残留 ----------

def check_moved(files, olds, rep):
    for p in files:
        if os.path.basename(p) == 'README.md' or ext_of(p) not in TEXT_EXT:
            continue
        try:
            if os.path.getsize(p) > 2_000_000:
                continue
        except OSError:
            continue
        for i, ln in enumerate(read_text(p).split('\n'), 1):
            for old in olds:
                if old in ln:
                    rep.add('FAIL', 'R5', show(p), i, f'旧路径残留：{old}')


# ---------- 一事目录检查（R2 R18 R19 R21 R7） ----------

NN = re.compile(r'^(\d{2})-')
DATED = re.compile(r'^(\d{8})-')
DATE_IN = re.compile(r'(?<!\d)20\d{2}(?:-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])|'
                     r'(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))(?!\d)')
STATUS_LINE = re.compile(r'^\s*(?:>\s*)*(?:[-*]\s*)?(?:\*\*)?(?:Status|状态)(?:\*\*)?\s*[:：]\s*(?:\*\*)?\s*(.*)$', re.I)
STRIKE = re.compile(r'~~[^~\n]+~~')


def _valid_date(s):
    try:
        datetime.datetime.strptime(s, '%Y%m%d')
        return True
    except ValueError:
        return False


def _index_links(readme, udir):
    regs = set()
    if not os.path.isfile(readme):
        return regs
    for _, raw in link_targets(readme, read_text(readme)):
        kind, path = resolve_target(raw, udir, udir)
        if kind == 'rel':
            regs.add(os.path.normpath(path))
    return regs


def check_unit(udir, units, patterns, fixed, require_status, rep):
    udir = os.path.abspath(udir)
    if not os.path.isdir(udir):
        rep.add('FAIL', 'R3', show(udir), 0, '--unit 点名的目录不存在')
        return
    names = sorted(os.listdir(udir))
    docs = [n for n in names if os.path.isfile(os.path.join(udir, n)) and ext_of(n) in DOC_EXT
            and not excluded(n, n, patterns)]
    subdirs = [n for n in names if os.path.isdir(os.path.join(udir, n)) and n not in SKIP_DIRS
               and not excluded(n, n, patterns)]
    doc_set = set(docs)

    def derived(n):
        return derived_source(n, doc_set, lambda: read_text(os.path.join(udir, n)))

    # R2 命名
    nn_map = {}
    for n in docs:
        p = os.path.join(udir, n)
        if n in fixed:
            if n == 'CONTEXT.md':
                rep.add('WARN', 'R15', show(p), 0, '词表文件名统一为 GLOSSARY.md（自己维护的仓 git mv 改名）')
            continue
        if derived(n):
            continue
        m = NN.match(n)
        if m:
            nn_map.setdefault(m.group(1), set()).add(os.path.splitext(n)[0])
            if DATE_IN.search(n[3:]):
                rep.add('FAIL', 'R2', show(p), 0, '现行文档的文件名带日期，日期只写在文首一处')
            elif ext_of(n) == '.md':
                for ln in read_text(p).split('\n'):
                    if ln.startswith('# '):
                        if DATE_IN.search(ln):
                            rep.add('FAIL', 'R2', show(p), 0, f'现行文档的标题带日期：{ln.strip()}')
                        break
            continue
        if DATED.match(n):
            rep.add('FAIL', 'R18', show(p), 0, '带日期前缀的记录或快照放在了一事目录顶层，移进 records/ 或 snapshots/')
            continue
        rep.add('UNSURE', 'R2', show(p), 0, '文件名看不出角色：现行文档应为 NN-；决定记录、台账、约定可按工具或自定名，人工确认')
    for nn, stems in sorted(nn_map.items()):
        if len(stems) > 1:
            rep.add('FAIL', 'R2', show(udir), 0, f'编号 {nn} 重复：{"、".join(sorted(stems))}')

    # R2 记录、快照的日期前缀；R18 子目录名
    sub_docs = []
    for sd in subdirs:
        if sd in DATED_SUBDIRS:
            for n in sorted(os.listdir(os.path.join(udir, sd))):
                p = os.path.join(udir, sd, n)
                if not os.path.isfile(p) or ext_of(n) not in DOC_EXT or n in AGENT_FILES | {'README.md'}:
                    continue
                sub_docs.append(p)
                m = DATED.match(n)
                if not m or not _valid_date(m.group(1)):
                    rep.add('FAIL', 'R2', show(p), 0, f'{sd}/ 里的文件要以 YYYYMMDD- 开头')
        elif sd in NONSTD_SUBDIRS:
            rep.add('WARN', 'R18', show(os.path.join(udir, sd)), 0, f'非规范子目录名，对应去处：{NONSTD_SUBDIRS[sd]}')

    # R19 索引
    sub_units = [os.path.join(udir, sd) for sd in subdirs if os.path.abspath(os.path.join(udir, sd)) in units]
    others = [n for n in docs if n != 'README.md' and n not in AGENT_FILES]
    readme = os.path.join(udir, 'README.md')
    total = len(others) + len(sub_docs) + len(sub_units)
    if not os.path.isfile(readme):
        if total >= 2:
            rep.add('FAIL', 'R19', show(udir), 0, f'除索引外有 {total} 个文件，缺索引 README.md')
    else:
        regs = _index_links(readme, udir)

        def registered(p, *alts):
            return any(os.path.normpath(x) in regs for x in (p,) + alts)
        for n in others:
            p = os.path.join(udir, n)
            src = derived(n)
            alts = (os.path.join(udir, src),) if src else ()
            if not registered(p, *alts):
                rep.add('FAIL', 'R19', show(p), 0, '索引 README.md 没登记这个文件')
        for p in sub_docs:
            if not registered(p, os.path.dirname(p)):
                rep.add('FAIL', 'R19', show(p), 0, '索引 README.md 没登记这个文件，也没登记它所在的子目录')
        for p in sub_units:
            if not registered(p, os.path.join(p, 'README.md')):
                rep.add('FAIL', 'R19', show(p), 0, '索引 README.md 没登记这个子一事目录')

    # R26 按需加载索引、R27 records/ 的 agent 约定：顶层有 INDEX.md 才查（读者含 agent 的信号）
    top_index = os.path.join(udir, 'INDEX.md')
    if os.path.isfile(top_index):
        check_agent_index(udir, top_index, others, subdirs, units, fixed, derived, rep)

    # R21 状态、R7 局部过时写法
    for n in docs:
        if not NN.match(n) or ext_of(n) != '.md' or derived(n):
            continue
        p = os.path.join(udir, n)
        text = read_text(p)
        head = text.split('\n')[:20]
        status = None
        for i, ln in enumerate(head, 1):
            m = STATUS_LINE.match(ln)
            if m and status is None:
                status = (i, m.group(1).strip().strip('*').strip())
            if '部分失效' in ln:
                rep.add('FAIL', 'R21', show(p), i, '不设「部分失效」，局部过时直接改正文')
        if status:
            i, val = status
            if not val.startswith(STATUS_OK):
                rep.add('FAIL', 'R21', show(p), i, f'状态取值「{val[:20]}」不在 草稿 / 确认中 / 定稿 之内')
        elif require_status:
            rep.add('FAIL', 'R21', show(p), 0, '文首缺状态行（草稿 / 确认中 / 定稿）')
        for i, prose, _, _ in md_lines(text):
            if prose and STRIKE.search(prose):
                rep.add('WARN', 'R7', show(p), i, '用删除线留着旧文，局部过时直接改正文、旧文交给版本机制')
                break


def check_agent_index(udir, top_index, others, subdirs, units, fixed, derived, rep):
    top_regs = _index_links(top_index, udir)
    for n in others:
        p = os.path.join(udir, n)
        src = derived(n)
        cands = [p] + ([os.path.join(udir, src)] if src else [])
        if not any(os.path.normpath(x) in top_regs for x in cands):
            rep.add('FAIL', 'R26', show(p), 0, 'INDEX.md 没登记这个文件（每行：什么时候读 + 链接）')
    for sd in subdirs:
        sdir = os.path.join(udir, sd)
        if os.path.abspath(sdir) in units:
            continue
        files = [n for n in sorted(os.listdir(sdir))
                 if os.path.isfile(os.path.join(sdir, n)) and not n.startswith('.') and n not in fixed]
        sub_index = os.path.join(sdir, 'INDEX.md')
        if not os.path.isfile(sub_index):
            if len(files) >= 2:
                rep.add('WARN', 'R26', show(sdir), 0, f'顶层有 INDEX.md，这个子目录有 {len(files)} 个文件却没有 INDEX.md')
            continue
        if not any(os.path.normpath(x) in top_regs for x in (sub_index, sdir)):
            rep.add('FAIL', 'R26', show(sub_index), 0, '顶层 INDEX.md 没指向这个子目录的 INDEX.md')
        regs = _index_links(sub_index, sdir)
        for n in files:
            if ext_of(n) in DOC_EXT and os.path.normpath(os.path.join(sdir, n)) not in regs:
                rep.add('FAIL', 'R26', show(os.path.join(sdir, n)), 0, '所在子目录的 INDEX.md 没登记这个文件')
    if not os.path.isfile(os.path.join(udir, 'AGENTS.md')):
        rep.add('WARN', 'R28', show(udir), 0, '顶层有 INDEX.md 却缺 AGENTS.md：写明先读 INDEX、各类结论的准本、改完查断链与事实冲突')
    elif not os.path.isfile(os.path.join(udir, 'CLAUDE.md')):
        rep.add('WARN', 'R28', show(udir), 0, '顶层有 AGENTS.md 但缺 CLAUDE.md（只写一行 @AGENTS.md）')
    rec = os.path.join(udir, 'records')
    if os.path.isdir(rec) and any(ext_of(n) in DOC_EXT and n not in fixed for n in os.listdir(rec)):
        if not os.path.isfile(os.path.join(rec, 'AGENTS.md')):
            rep.add('WARN', 'R27', show(rec), 0, 'records/ 缺 AGENTS.md：写明记录效力低于现行文档、引用前核对')
        elif not os.path.isfile(os.path.join(rec, 'CLAUDE.md')):
            rep.add('WARN', 'R27', show(rec), 0, 'records/ 有 AGENTS.md 但缺 CLAUDE.md（只写一行 @AGENTS.md）')


# ---------- 入口 ----------

def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='按 devkit-doc-layout 文档组织规范检查目录（只读）')
    ap.add_argument('paths', nargs='+', help='要检查的目录或文件')
    ap.add_argument('--unit', action='append', default=[], help='点名一事目录，跑命名、子目录、索引、状态检查；可重复')
    ap.add_argument('--shared', action='store_true', help='多人共享的存放地：本机绝对路径（链接与正文）判不通过')
    ap.add_argument('--moved', action='append', default=[], help='改名或搬迁的旧路径，查残留；可重复')
    ap.add_argument('--exclude', action='append', default=[], help='排除的相对路径或名字通配；可重复')
    ap.add_argument('--fixed-name', action='append', default=[], help='追加工具定死的文件名，不要求 NN- 前缀；可重复')
    ap.add_argument('--require-status', action='store_true', help='现行文档缺状态行判不通过')
    ap.add_argument('--avoid-words', action='store_true', help='查词表 _Avoid_ 退役词（短词噪声大，整理术语时再开）')
    a = ap.parse_args(argv)

    rep = Report()
    all_files, docs = [], []
    for root in a.paths:
        if not os.path.exists(root):
            rep.add('FAIL', 'R5', show(root), 0, '要检查的路径不存在')
            continue
        rootdir = os.path.abspath(root if os.path.isdir(root) else os.path.dirname(root))
        files = walk(root, a.exclude)
        all_files.extend(files)
        for p in files:
            if ext_of(p) not in DOC_EXT:
                continue
            docs.append(p)
            text = read_text(p)
            check_size(p, text, rep)
            check_links(p, text, rootdir, a.shared, rep)
            check_secref(p, text, rep)
    check_derived(docs, rep)
    if a.avoid_words:
        check_avoid(docs, rep)
    if a.moved:
        check_moved(all_files, a.moved, rep)
    units = {os.path.abspath(u) for u in a.unit}
    fixed = FIXED_NAMES | set(a.fixed_name)
    for u in a.unit:
        check_unit(u, units, a.exclude, fixed, a.require_status, rep)

    order = {'FAIL': 0, 'WARN': 1, 'UNSURE': 2}
    for level, rule, path, line, msg in sorted(rep.items, key=lambda x: (x[2], x[3], order[x[0]])):
        loc = f'{path}:{line}' if line else path
        print(f'{level}\t{rule}\t{loc}\t{msg}')
    n_md = sum(1 for p in docs if ext_of(p) == '.md')
    print(f'汇总：FAIL {rep.count("FAIL")} · WARN {rep.count("WARN")} · UNSURE {rep.count("UNSURE")}'
          f'（扫描 md {n_md} 个、HTML {len(docs) - n_md} 个；一事目录 {len(a.unit)} 个）')
    return 1 if rep.count('FAIL') else 0


if __name__ == '__main__':
    sys.exit(main())
