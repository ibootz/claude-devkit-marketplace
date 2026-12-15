"""上游快照：snapshot add（复制本地材料并脱敏扫描）与 snapshot diff（比对两份快照，含术语改名候选）。

不联网、不调 git：snapshot add 只从本地路径复制。口径见 docs/devkit-design/02-数据与脚本规格.md §11。
"""
import difflib
import os
import re
import shutil

from . import ids as idsmod
from . import ops, scan, store
from .analysis import AnalysisError, _snap_time
from .graph import label
from .schema import SCHEMA_VERSION, TYPE_LABEL
from .validate import problem, validate_data

SCAN_HINT = ('快照未落盘，未改动任何文件。先在源材料里把凭据、token、密钥换成占位符（如 <SET_ME>）再重跑；'
             '人逐条确认这些命中都不是敏感内容后，加 --confirm-clean 放行，命中位置会记进快照的 scan 字段。')


def _inside(child, parent):
    child, parent = os.path.realpath(child), os.path.realpath(parent)
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


def scan_files(files, skipped, entropy=False):
    """scan.scan_path 的拆分版：扫一份已列好的文件清单，保证扫的与复制的是同一批文件。
    二进制文件照样复制、只是不扫，记进 skipped。返回 (扫了几个文件, [Hit], [(相对路径, 原因)])。"""
    hits, n, skipped = [], 0, list(skipped)
    for p, rp in files:
        try:
            text = scan.read_text(p)
        except OSError as e:
            skipped.append((rp, f'读不出：{e.strerror}'))
            continue
        if text is None:
            skipped.append((rp, '二进制文件，未扫描（照样复制）'))
            continue
        n += 1
        hits += scan.scan_text(text, rp, entropy)
    return n, hits, sorted(skipped)


# ---------- snapshot add ----------

def _stdin_name_ok(name):
    return (isinstance(name, str) and name.strip() == name and name not in ('', '.', '..')
            and '/' not in name and '\\' not in name and not os.path.isabs(name) and '\0' not in name)


def snapshot_add(space, upstream_id, source, version, title=None, owner=None, confirm_clean=False,
                 by=None, entropy=False, now=None, rng=None, stdin_data=None, name=None):
    """source 与 stdin_data 二选一。stdin_data 是标准输入读到的字节，按 name 落成快照目录里的单个文件（05 §17）：
    在内存里先扫后写，不经空间外的临时文件，供「只能写空间内、不能整份复制」时导入摘记。"""
    ops._precheck(space)
    up = space.objects.get(upstream_id)
    if up is None or up.get('type') != 'upstream':
        what = '不存在' if up is None else f'是{TYPE_LABEL.get(up.get("type"), up.get("type"))}，不是上游来源'
        raise ops.DDError([problem('NOT_FOUND', upstream_id, f'{upstream_id} {what}；先 new upstream 登记上游')])
    if (source is None) == (stdin_data is None):
        raise ops.DDError([problem('USAGE', 'snapshot add', '源路径与 --stdin 二选一：给本地路径，或加 --stdin --name <文件名> 从标准输入导入')])
    if stdin_data is not None:
        if not _stdin_name_ok(name):
            raise ops.DDError([problem('USAGE', str(name), '--stdin 必须配 --name <文件名>：单个文件名，不含路径分隔符、'
                                                          '不是绝对路径、不是 . 或 ..')])
        if not stdin_data:
            raise ops.DDError([problem('SOURCE_EMPTY', '<stdin>', '标准输入为空，没有可落盘的内容')])
        if b'\0' in stdin_data[:scan.BINARY_SNIFF]:
            raise ops.DDError([problem('STDIN_BINARY', '<stdin>', '标准输入像二进制（前 8KB 含 NUL），无法扫描；'
                                                                 '--stdin 只收文本摘记，二进制材料放到空间外再用路径导入')])
        files, skipped, nscan = [(None, name)], [], 1
        hits = scan.scan_text(stdin_data.decode('utf-8', errors='replace'), name, entropy)
    else:
        src = os.path.abspath(source)
        if not os.path.exists(src):
            raise ops.DDError([problem('SOURCE_NOT_FOUND', source, '源路径不存在；snapshot add 只从本地路径复制，不联网')])
        if _inside(src, space.root) or _inside(space.root, src):
            raise ops.DDError([problem('SOURCE_OVERLAP', source,
                                       '源路径与设计空间互相包含；把上游材料放在空间目录以外，且源目录不能包住空间；'
                                       '只能写空间内时改用 --stdin --name <文件名> 从标准输入导入')])
        files, skipped = scan.iter_files(src)
        if not files:
            raise ops.DDError([problem('SOURCE_EMPTY', source, '源路径下没有可复制的文件（版本库元数据与符号链接不复制）')])
        nscan, hits, skipped = scan_files(files, skipped, entropy)
    if hits and not confirm_clean:
        raise ops.DDError([problem('SCAN_HIT', f'{h.path}:{h.line}', f'疑似密钥：{h.rule}（{h.label}）')
                           for h in hits], SCAN_HINT)
    now = now or store.now_iso()
    try:
        sid = idsmod.new_id('snapshot', set(space.objects), rng)
    except idsmod.IdExhausted as e:
        raise ops.DDError([problem('ID_EXHAUSTED', 'snapshot', str(e))])
    rel = f'snapshots/{upstream_id}/{sid}'
    rules = scan.RULE_NAMES + ([scan.ENTROPY_RULE[0]] if entropy else [])
    result = '命中，人工确认非敏感' if hits else '未命中'
    scan_rec = {'at': now, 'rules': rules, 'files_scanned': nscan, 'files_copied': len(files),
                'source': 'stdin' if stdin_data is not None else 'path',
                'hits': [{'path': h.path, 'line': h.line, 'rule': h.rule} for h in hits],
                'skipped': [{'path': a, 'reason': b} for a, b in skipped], 'result': result}
    if hits:
        scan_rec['confirmed_by'] = by or owner or up['owner']
    obj = {'schema': SCHEMA_VERSION, 'id': sid, 'type': 'snapshot',
           'title': title or f'{up["title"]} {version}', 'owner': owner or up['owner'],
           'created': now, 'updated': now, 'upstream': upstream_id, 'version': version,
           'taken_at': now, 'path': rel, 'scan': scan_rec}
    if isinstance(version, str) and re.fullmatch(r'-?\d+', version.strip()):
        obj['version'] = version.strip()  # 保留原文，不转整数：版本号是自由文本
    after_sp = space.copy_with([obj])
    errs = validate_data(after_sp)
    if errs:
        raise ops.DDError(errs, '快照参数不合规，未改动任何文件。')

    final = os.path.join(space.root, *rel.split('/'))
    tmp = os.path.join(space.root, 'snapshots', upstream_id, '.tmp-' + sid)
    if os.path.exists(final):
        raise ops.DDError([problem('SNAPSHOT_DIR_EXISTS', rel, '快照目录已存在，未覆盖')])
    try:
        for p, rp in files:
            dst = os.path.join(tmp, *rp.split('/'))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if p is None:
                with open(dst, 'wb') as fh:
                    fh.write(stdin_data)
            else:
                shutil.copyfile(p, dst)
        os.replace(tmp, final)
        space.save(obj)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(final, ignore_errors=True)
        try:
            os.remove(store.obj_path(space.root, obj))
        except OSError:
            pass
        raise
    ops.after_write(after_sp)
    return obj


# ---------- snapshot diff ----------

# 词：英文标识符（2 个字符起）或连续的汉字
TOKEN_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]+|[一-鿿]+')
WORD_ID_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
CJK_RE = re.compile(r'^[一-鿿]+$')
MAX_EXAMPLES = 3
MAX_WORD = 40


def _resolve(space, sid):
    o = space.objects.get(sid)
    if o is None or o.get('type') != 'snapshot':
        raise AnalysisError('NOT_FOUND', sid, f'{sid} 不存在或不是上游快照；用 list --type snapshot 查')
    return o


def predecessor(space, snap):
    """同一上游、快照时刻严格早于 snap 的最近一份；没有返回 None。"""
    t0 = _snap_time(snap)
    best = None
    for o in space.objects.values():
        if o.get('type') != 'snapshot' or o.get('upstream') != snap.get('upstream') or o['id'] == snap['id']:
            continue
        t = _snap_time(o)
        if t is not None and t0 is not None and t < t0 and (best is None or (t, o['id']) > (_snap_time(best), best['id'])):
            best = o
    return best


def _snap_dir(space, snap):
    p = snap.get('path')
    if not isinstance(p, str):
        raise AnalysisError('SNAPSHOT_MISSING', snap['id'], '快照对象没有 path，无从比对')
    norm = os.path.normpath(p).replace(os.sep, '/')
    d = os.path.join(space.root, *norm.split('/'))
    if os.path.isabs(p) or norm.startswith('..') or not os.path.isdir(d):
        raise AnalysisError('SNAPSHOT_MISSING', snap['id'], f'快照目录 {p} 不存在；快照内容要留档（问37）')
    return d


def _load(d):
    files, _ = scan.iter_files(d)
    out = {}
    for p, rp in files:
        with open(p, 'rb') as f:
            out[rp] = f.read()
    return out


def _text(b):
    return None if b'\0' in b[:scan.BINARY_SNIFF] else b.decode('utf-8', errors='replace')


def _risky_word(w):
    """看起来像随机串的词不当改名候选：长、字母数字混杂。轮换的密钥恰好是「同一行只差一个词」。"""
    return len(w) > MAX_WORD or (len(w) >= 16 and re.search(r'\d', w) and re.search(r'[A-Za-z]', w))


def _one_word_change(a, b):
    """两行除一个词外完全相同时返回 (旧词, 新词)，否则 None。汉字词去掉公共前后缀后再取。"""
    ta, tb = list(TOKEN_RE.finditer(a)), list(TOKEN_RE.finditer(b))
    if len(ta) != len(tb) or not ta:
        return None
    diff = [i for i in range(len(ta)) if ta[i].group(0) != tb[i].group(0)]
    if len(diff) != 1:
        return None
    i = diff[0]
    ma, mb = ta[i], tb[i]
    if a[:ma.start()] != b[:mb.start()] or a[ma.end():] != b[mb.end():]:
        return None
    old, new = ma.group(0), mb.group(0)
    if CJK_RE.match(old) and CJK_RE.match(new):
        k = 0
        while k < min(len(old), len(new)) and old[k] == new[k]:
            k += 1
        old, new = old[k:], new[k:]
        k = 0
        while k < min(len(old), len(new)) and old[-1 - k] == new[-1 - k]:
            k += 1
        if k:
            old, new = old[:len(old) - k], new[:len(new) - k]
        if not old or not new or max(len(old), len(new)) < 2:
            return None
    elif not (WORD_ID_RE.match(old) and WORD_ID_RE.match(new)):
        return None
    if _risky_word(old) or _risky_word(new):
        return None
    return old, new


def _contains(texts, word):
    if CJK_RE.match(word):
        return any(word in t for t in texts)
    rx = re.compile(r'(?<![A-Za-z0-9_])' + re.escape(word) + r'(?![A-Za-z0-9_])')
    return any(rx.search(t) for t in texts)


def diff(space, a_id, b_id=None):
    """a_id、b_id 都给时 a 为旧、b 为新；只给一个时它是新快照，旧的取同一上游的前一份。"""
    if b_id is None:
        new = _resolve(space, a_id)
        old = predecessor(space, new)
        if old is None:
            raise AnalysisError('NO_BASE', a_id, f'{a_id} 之前没有同一上游的快照可比；要比对任意两份就给两个 ID（旧 新）')
    else:
        old, new = _resolve(space, a_id), _resolve(space, b_id)
    if old.get('upstream') != new.get('upstream'):
        ops.WARNINGS.append(problem('DIFFERENT_UPSTREAM', f'{old["id"]} {new["id"]}',
                                    '两份快照不属于同一上游，比对结果只是文件层面的差异'))
    fa, fb = _load(_snap_dir(space, old)), _load(_snap_dir(space, new))
    added = sorted(set(fb) - set(fa))
    removed = sorted(set(fa) - set(fb))
    modified, unchanged = [], 0
    pairs = {}
    for path in sorted(set(fa) & set(fb)):
        if fa[path] == fb[path]:
            unchanged += 1
            continue
        ta, tb = _text(fa[path]), _text(fb[path])
        if ta is None or tb is None:
            modified.append({'path': path, 'binary': True, 'added_lines': None, 'removed_lines': None})
            continue
        la, lb = ta.splitlines(), tb.splitlines()
        sm = difflib.SequenceMatcher(None, la, lb, autojunk=False)
        add_n = rem_n = 0
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == 'equal':
                continue
            rem_n += i2 - i1
            add_n += j2 - j1
            if tag == 'replace' and i2 - i1 == j2 - j1:
                for k in range(i2 - i1):
                    a, b = la[i1 + k], lb[j1 + k]
                    if scan.scan_text(a) or scan.scan_text(b):
                        continue  # 命中密钥规则的行不出候选，免得把轮换前后的密钥写进输出
                    ch = _one_word_change(a, b)
                    if ch:
                        pairs.setdefault(ch, []).append({'path': path, 'old_line': i1 + k + 1, 'new_line': j1 + k + 1})
        modified.append({'path': path, 'binary': False, 'added_lines': add_n, 'removed_lines': rem_n})
    moved = []
    for r in removed:
        for a in added:
            if fa[r] == fb[a]:
                moved.append({'from': r, 'to': a})
    texts_a = [t for t in (_text(b) for b in fa.values()) if t is not None]
    texts_b = [t for t in (_text(b) for b in fb.values()) if t is not None]
    terms = [o for o in space.objects.values() if o.get('type') == 'term']
    cands = []
    for (o_w, n_w), occ in pairs.items():
        known = sorted(t['id'] for t in terms if t.get('renamed_from') == o_w
                       and n_w in (t.get('ours'), t.get('product'), t.get('platform')))
        cands.append({'old': o_w, 'new': n_w, 'count': len(occ),
                      'old_gone': not _contains(texts_b, o_w), 'new_fresh': not _contains(texts_a, n_w),
                      'known_term': known, 'examples': occ[:MAX_EXAMPLES]})
    for c in cands:
        c['consistent'] = c['old_gone'] and c['new_fresh']
    cands.sort(key=lambda c: (not c['consistent'], -c['count'], c['old'], c['new']))
    brief = lambda o: {'id': o['id'], 'title': o.get('title'), 'version': o.get('version'), 'taken_at': o.get('taken_at')}
    return {'from': brief(old), 'to': brief(new), 'added': added, 'removed': removed, 'modified': modified,
            'unchanged': unchanged, 'moved_candidates': moved, 'rename_candidates': cands,
            'counts': {'added': len(added), 'removed': len(removed), 'modified': len(modified),
                       'rename_candidates': len(cands)},
            'note': '改名候选与移动候选都是启发式结果，需人确认；确认的改名用 new term --set renamed_from=旧名 记下对应（问66）'}


def text_diff(r):
    lines = [f'{label(r["from"])} → {label(r["to"])}：新增 {r["counts"]["added"]}，修改 {r["counts"]["modified"]}，'
             f'删除 {r["counts"]["removed"]}，未变 {r["unchanged"]}']
    lines += [f'  + {p}' for p in r['added']]
    lines += [f'  - {p}' for p in r['removed']]
    lines += [f'  ~ {m["path"]}' + ('（二进制）' if m['binary'] else f'  +{m["added_lines"]} -{m["removed_lines"]} 行')
              for m in r['modified']]
    lines.append(f'移动候选（{len(r["moved_candidates"])}，需人确认）')
    lines += [f'  {m["from"]} → {m["to"]}' for m in r['moved_candidates']]
    lines.append(f'术语改名候选（{len(r["rename_candidates"])}，需人确认）')
    for c in r['rename_candidates']:
        flag = '旧词消失且新词新出现' if c['consistent'] else '旧词仍在或新词原已有'
        known = f'，已登记于 {"、".join(c["known_term"])}' if c['known_term'] else ''
        ex = '、'.join(f'{e["path"]}:{e["old_line"]}→{e["new_line"]}' for e in c['examples'])
        lines.append(f'  {c["old"]} → {c["new"]}  成对 {c["count"]} 处，{flag}{known}  例：{ex}')
    lines.append(r['note'])
    return '\n'.join(lines)
