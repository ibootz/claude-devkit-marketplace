"""单元正文改名与链接改写（06 §3）。

改名：design/<ID>.md 或旧标题的 design/<ID>-<旧标题>.md → design/<ID>-<新标题>.md；文件在 git 里用 git mv，否则普通 rename。
链接：md 里指向旧路径的链接（按「相对所在文件解析后等于旧路径」判，不按字符串）改成新文件名，锚点原样保留。
范围：空间里除 records/、handoffs/、snapshots/、data/、views/ 以外的 md（views/ 由 render 重新生成），
加上空间字段 link_roots 登记的目录与调用方用 --also 临时追加的目录（遇到别的设计空间整个跳过）；records/、handoffs/ 里指向旧路径的链接不改（正文落盘后不改、交接包冻结），
连同改写后仍残留的旧文件名一起列进 left，交人处理。
"""
import os
import posixpath
import re
import subprocess
from urllib.parse import unquote

from . import naming, store
from .body import FENCE_RE

# 空间里不改写的顶层目录：前两个列进 left，后三个连查都不查
FROZEN_DIRS = {'records': '过程记录正文落盘后不改', 'handoffs': '交接包 md 冻结'}
SKIP_DIRS = {'snapshots', 'data', 'views'}
SKIP_ANY = {'.git', '.hg', '.svn', 'node_modules'}

INLINE_RE = re.compile(r'(\]\(\s*)(<[^>\n]*>|[^\s()<>]+(?:\([^\s()]*\)[^\s()<>]*)*)((?:\s+(?:"[^"\n]*"|\'[^\'\n]*\'))?\s*\))')
REFDEF_RE = re.compile(r'^( {0,3}\[[^\]\n]+\]:[ \t]*)(<[^>\n]*>|\S+)')
SCHEME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]*:')
CODE_SPLIT_RE = re.compile(r'(`[^`\n]*`)')


class RenameError(Exception):
    def __init__(self, problems):
        super().__init__('; '.join(p['message'] for p in problems))
        self.problems = problems


def _key(p):
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


def plan(space, titles=None, only=None):
    """titles：{单元ID: 新标题}（set 改标题时传）；only：只看这些单元（None 为全部）。
    返回 (items, skipped)。items 每项 {id, old, new, file}；skipped 每项 {id, body, reason}。"""
    items, skipped = [], []
    titles = titles or {}
    for oid, o in sorted(space.objects.items()):
        if o.get('type') != 'unit' or (only is not None and oid not in only):
            continue
        old = o.get('body')
        if not naming.follows_unit_convention(oid, old):
            skipped.append({'id': oid, 'body': old, 'reason': 'body 不是 design/<ID>.md 或 design/<ID>-….md，按手工指定处理，不改名'})
            continue
        new = naming.unit_body(oid, titles.get(oid, o.get('title')))
        old_n = os.path.normpath(old).replace(os.sep, '/')
        if old_n == new:
            continue
        items.append({'id': oid, 'old': old_n, 'new': new,
                      'file': os.path.isfile(os.path.join(space.root, *old_n.split('/')))})
    return items, skipped


def conflicts(space, items):
    out = []
    for it in items:
        src = os.path.join(space.root, *it['old'].split('/'))
        dst = os.path.join(space.root, *it['new'].split('/'))
        if os.path.exists(dst) and not (os.path.exists(src) and os.path.samefile(src, dst)):
            out.append({'code': 'BODY_TARGET_EXISTS', 'where': it['id'],
                        'message': f'要改成的 {it["new"]} 已存在（不是本单元的正文）；先处理那份文件再重试'})
    return out


def link_roots(space, also=None):
    """空间字段 link_roots（相对空间根）与 --also（相对当前目录）合成的空间外目录。
    返回 (存在的目录绝对路径列表, 跳过清单)；跳过清单每项 {dir, reason}：不存在、不是目录。"""
    dirs, skipped = [], []
    sp = space.space_obj or {}
    cand = [(os.path.normpath(os.path.join(space.root, x)), f'link_roots：{x}') for x in sp.get('link_roots') or []
            if isinstance(x, str) and not os.path.isabs(x)]
    cand += [(os.path.abspath(a), f'--also：{a}') for a in also or []]
    for d, src in cand:
        if os.path.isdir(d):
            dirs.append(d)
        else:
            skipped.append({'dir': d, 'reason': f'{src} 不存在或不是目录，未改写'})
    return dirs, skipped


def link_root_warnings(space):
    """check 用：link_roots 里不存在的目录报 LINK_ROOT_MISSING（警告；改名时跳过它）。"""
    out = []
    for x in (space.space_obj or {}).get('link_roots') or []:
        if isinstance(x, str) and not os.path.isabs(x) and not os.path.isdir(os.path.join(space.root, x)):
            out.append({'code': 'LINK_ROOT_MISSING', 'where': 'space.json',
                        'message': f'link_roots 里的 {x} 不存在或不是目录（相对空间根解析为 '
                                   f'{os.path.normpath(os.path.join(space.root, x))}）；改单元标题时跳过它。'
                                   '目录搬走了就用 set 改 link_roots'})
    return out


def _md_files(root, also):
    """返回 (可改写的 md, 冻结目录里的 md, 跳过的别的设计空间)，均为绝对路径，按真实路径去重。
    also 里的目录遇到别的设计空间（含 type=space 的 space.json、且不是本空间根）整个子树跳过。"""
    root = os.path.abspath(root)
    real_root = os.path.realpath(root)
    seen, edit, frozen, others = set(), [], [], []

    def classify(p):
        rp = os.path.realpath(p)
        if rp in seen:
            return
        seen.add(rp)
        rel = os.path.relpath(rp, os.path.realpath(root))
        if not rel.startswith('..') and not os.path.isabs(rel):
            top = rel.split(os.sep)[0]
            if top in SKIP_DIRS:
                return
            if top in FROZEN_DIRS and os.sep in rel:
                frozen.append(p)
                return
        edit.append(p)

    def other_space(d):
        if os.path.realpath(d) == real_root or not store._is_space_file(os.path.join(d, store.SPACE_FILE)):
            return False
        if os.path.realpath(d) not in others:
            others.append(os.path.realpath(d))
        return True

    for i, base in enumerate([root] + [os.path.abspath(a) for a in also or []]):
        if i and other_space(base):
            continue
        for d, dirs, files in os.walk(base):
            dirs[:] = sorted(x for x in dirs if x not in SKIP_ANY and not other_space(os.path.join(d, x)))
            for fn in sorted(files):
                if fn.endswith('.md'):
                    classify(os.path.join(d, fn))
    return edit, frozen, others


def _sub_target(raw, file_dir, mapping):
    angle = raw.startswith('<') and raw.endswith('>')
    t = raw[1:-1] if angle else raw
    if not t or t.startswith('#') or SCHEME_RE.match(t):
        return None
    cut = min([i for i in (t.find('#'), t.find('?')) if i >= 0] or [len(t)])
    path, tail = t[:cut], t[cut:]
    p = unquote(path)
    new_abs = mapping.get(_key(os.path.join(file_dir, p)))
    if new_abs is None:
        return None
    d = posixpath.dirname(p.replace('\\', '/'))
    out = (posixpath.join(d, os.path.basename(new_abs)) if d else os.path.basename(new_abs)) + tail
    return f'<{out}>' if angle or re.search(r'[\s()<>]', out) else out


def rewrite_text(text, file_dir, mapping):
    """返回 (新文本, 改写处数)。代码块与行内 code 里的不改。"""
    out, fence, n = [], None, 0

    def fix(seg):
        nonlocal n

        def inline(m):
            nonlocal n
            new = _sub_target(m.group(2), file_dir, mapping)
            if new is None:
                return m.group(0)
            n += 1
            return m.group(1) + new + m.group(3)

        seg = INLINE_RE.sub(inline, seg)
        m = REFDEF_RE.match(seg)
        if m:
            new = _sub_target(m.group(2), file_dir, mapping)
            if new is not None:
                n += 1
                seg = m.group(1) + new + seg[m.end():]
        return seg

    for line in text.splitlines(keepends=True):
        m = FENCE_RE.match(line)
        if m:
            fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
            out.append(line)
            continue
        if fence is not None:
            out.append(line)
            continue
        parts = CODE_SPLIT_RE.split(line)
        out.append(''.join(p if (p.startswith('`') and p.endswith('`') and len(p) > 1) else fix(p) for p in parts))
    return ''.join(out), n


def _left(text, names):
    """文本里仍出现旧文件名的行：[(行号, 旧文件名, 行文本前 80 字)]。"""
    hits = []
    pats = [(nm, re.compile(r'(?<![A-Za-z0-9_-])' + re.escape(nm) + r'(?![A-Za-z0-9_])')) for nm in names]
    for i, line in enumerate(text.splitlines(), 1):
        for nm, pat in pats:
            if pat.search(line):
                hits.append((i, nm, line.strip()[:80]))
    return hits


def _git_tracked(p):
    try:
        r = subprocess.run(['git', '-C', os.path.dirname(p), 'ls-files', '--error-unmatch', '--', os.path.basename(p)],
                           capture_output=True, text=True)
    except OSError:
        return False
    return r.returncode == 0


def _move(src, dst):
    if _git_tracked(src):
        d = os.path.dirname(src)
        r = subprocess.run(['git', '-C', d, 'mv', '--', os.path.basename(src), os.path.relpath(dst, d)],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return 'git mv'
    if os.path.exists(dst) and os.path.samefile(src, dst):  # 大小写不敏感的卷上只改大小写
        tmp = dst + '.dd-rename'
        os.rename(src, tmp)
        os.rename(tmp, dst)
    else:
        os.rename(src, dst)
    return 'rename'


def _show(root, p):
    rel = os.path.relpath(os.path.realpath(p), os.path.realpath(root))
    return p if rel.startswith('..') or os.path.isabs(rel) else rel.replace(os.sep, '/')


def apply(root, items, also=None, dry_run=False, skipped_roots=None):
    """按 items 改名并改写链接。also：空间外要改写链接的目录（已由 link_roots() 合并 link_roots 与 --also）；
    skipped_roots：link_roots() 跳过的目录，原样进回执。dry_run 时只算不写。返回回执 dict（不含 skipped）。"""
    root = os.path.abspath(root)
    mapping = {_key(os.path.join(root, *it['old'].split('/'))): os.path.join(root, *it['new'].split('/'))
               for it in items}
    names = sorted({posixpath.basename(it['old']) for it in items})
    edit, frozen, others = _md_files(root, also)
    texts, links = {}, []
    for p in edit:
        try:
            with open(p, encoding='utf-8') as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        new, n = rewrite_text(text, os.path.dirname(p), mapping)
        texts[p] = new
        if n:
            links.append({'file': _show(root, p), 'count': n, '_path': p, '_text': new})
    left = []
    for p, text in texts.items():
        for line, nm, snippet in _left(text, names):
            left.append({'file': _show(root, p), 'line': line, 'name': nm, 'text': snippet,
                         'reason': '不是可解析到旧路径的 md 链接（行内代码、纯文本或别处同名文件），未改'})
    for p in frozen:
        try:
            with open(p, encoding='utf-8') as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        top = os.path.relpath(os.path.realpath(p), os.path.realpath(root)).split(os.sep)[0]
        for line, nm, snippet in _left(text, names):
            left.append({'file': _show(root, p), 'line': line, 'name': nm, 'text': snippet,
                         'reason': FROZEN_DIRS[top] + '，未改'})
    renames = [dict(it, how=None) for it in items]
    if not dry_run:
        moved, written = [], []
        try:
            for r in renames:
                if r['file']:
                    src = os.path.join(root, *r['old'].split('/'))
                    dst = os.path.join(root, *r['new'].split('/'))
                    r['how'] = _move(src, dst)
                    moved.append((src, dst))
            for x in links:
                p = mapping.get(_key(x['_path']), x['_path'])  # 被改名的正文本身里也有链接时，写到新路径
                with open(p, encoding='utf-8', newline='') as f:
                    orig = f.read()
                with open(p, 'w', encoding='utf-8', newline='') as f:
                    written.append((p, orig))
                    f.write(x['_text'])
        except OSError as e:
            for p, orig in reversed(written):
                try:
                    with open(p, 'w', encoding='utf-8', newline='') as f:
                        f.write(orig)
                except OSError:
                    pass
            for src, dst in reversed(moved):
                try:
                    _move(dst, src)
                except OSError:
                    pass
            raise RenameError([{'code': 'RENAME_FAILED', 'where': getattr(e, 'filename', None) or root,
                                'message': f'改名或改写链接失败，已还原改过的文件并把正文移回：{type(e).__name__}: {e}'}])
    roots_skipped = list(skipped_roots or []) + [
        {'dir': d, 'reason': '是另一个设计空间（含 space.json），整个跳过'} for d in others]
    return {'dry_run': dry_run, 'renames': renames, 'link_roots': [os.path.abspath(a) for a in also or []],
            'roots_skipped': roots_skipped,
            'links': [{'file': x['file'], 'count': x['count']} for x in links],
            'links_total': sum(x['count'] for x in links), 'left': left}


def text_of(r, skipped=()):
    verb = '将' if r['dry_run'] else '已'
    files = [x for x in r['renames'] if x['file']]
    L = [f'{verb}改名 {len(files)} 个文件' + (f'，另有 {len(r["renames"]) - len(files)} 个单元只改 body（正文还没写）'
                                           if len(r['renames']) > len(files) else '') + '：']
    for x in r['renames']:
        L.append(f'  {x["id"]}  {x["old"]} → {x["new"]}' + ('' if x['file'] else '（正文不存在，只改 body）')
                 + (f'  [{x["how"]}]' if x.get('how') else ''))
    L.append(f'{verb}改写链接 {r["links_total"]} 处，涉及 {len(r["links"])} 个文件：')
    for x in r['links']:
        L.append(f'  {x["file"]}  {x["count"]} 处')
    if r['left']:
        L.append(f'残留旧文件名 {len(r["left"])} 处（未改，请人工处理）：')
        for x in r['left']:
            L.append(f'  {x["file"]}:{x["line"]}  {x["name"]}  {x["reason"]}')
    if r.get('link_roots'):
        L.append('空间外一并改写的目录：' + '、'.join(r['link_roots']))
    for x in r.get('roots_skipped') or []:
        L.append(f'跳过目录 {x["dir"]}：{x["reason"]}')
    for s in skipped:
        L.append(f'跳过 {s["id"]}：{s["reason"]}（body={s["body"]}）')
    return '\n'.join(L)
