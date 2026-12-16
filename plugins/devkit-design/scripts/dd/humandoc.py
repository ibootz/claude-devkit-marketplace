"""人读文档的机械支撑（06 §4、§5）：数据指纹、ID 归属、核对 doc-check、check 的 DOC_STALE。素材包 doc-pack 在 docpack.py。

人读文档本身由 AI 调 devkit-tool:tech-doc 撰写，落在空间根 <空间标题>.html；脚本不生成任何 HTML 正文，
只做三件事：导出素材与「应出现的 ID 清单」；核对 HTML 文本里每个 ID 都在（全文与正文两道）、指纹与当前数据一致；
核对通过后把指纹盖进 <head>。
"""
import hashlib
import json
import os
import re
from html.parser import HTMLParser

from . import naming, store
from .graph import Graph, sorted_objs
from .schema import TYPE_LABEL

META_NAME = 'dd-data-fingerprint'
FP_PREFIX = 'dd1-'
APPENDIX_ATTR = 'data-dd-appendix'
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
META_RE = re.compile(r'<meta\b[^>]*\bname\s*=\s*["\']?' + re.escape(META_NAME) + r'["\']?[^>]*>\s*', re.I)
HEAD_RE = re.compile(r'<head\b[^>]*>', re.I)


class DocError(Exception):
    def __init__(self, problems, hint=None):
        super().__init__('; '.join(p['message'] for p in problems))
        self.problems = problems
        self.hint = hint


def _problem(code, where, message):
    return {'code': code, 'where': where, 'message': message}


# ---------- 指纹 ----------

def fingerprint(space):
    """对象数据（全部 JSON，规范化后按 ID 排序）与设计单元正文的 sha256，取前 16 位，前缀 dd1-。
    过程记录正文不计（落盘后不改，新增记录必带新对象）；图片等正文引用的文件不计。"""
    h = hashlib.sha256()
    for oid in sorted(space.objects):
        h.update(b'O\0' + store.dumps(space.objects[oid]).encode('utf-8'))
    for oid in sorted(space.objects):
        o = space.objects[oid]
        if o.get('type') != 'unit' or not isinstance(o.get('body'), str):
            continue
        p = os.path.join(space.root, o['body'])
        try:
            with open(p, 'rb') as f:
                data = f.read()
        except OSError:
            data = b'\0missing'
        h.update(b'B\0' + oid.encode() + b'\0' + data)
    return FP_PREFIX + h.hexdigest()[:16]


def meta_tag(fp):
    return f'<meta name="{META_NAME}" content="{fp}">'


def doc_path(space):
    return os.path.join(space.root, naming.doc_file(space.space_obj))


def _aside(tag, attrs):
    """正文以外的区域（06 §4「正文与附录」）：带 data-dd-appendix 属性的元素（有就算，值不论；tech-doc 的 pack
    会把它写成 data-dd-appendix=""）、导航 <nav>、页脚 <footer>、tech-doc 的词条库 #wiki-store。"""
    a = dict(attrs)
    return APPENDIX_ATTR in a or tag in ('nav', 'footer') or a.get('id') == 'wiki-store'


class _Text(HTMLParser):
    """收集可见文本（不含 script、style、template 里的内容，不含属性）与指纹 meta；
    可见文本再分正文（body_parts）与正文以外（附录、导航、页脚、词条库）两份。"""
    SKIP = {'script', 'style', 'template'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.body_parts, self.depth, self.metas = [], [], 0, []
        self.stack = []  # (tag, 是否正文以外)
        self.appendix_marks = 0

    def _in_aside(self):
        return any(x for _, x in self.stack)

    def handle_starttag(self, tag, attrs):
        if tag == 'meta':
            a = dict(attrs)
            if (a.get('name') or '').lower() == META_NAME:
                self.metas.append(a.get('content') or '')
        if tag in VOID:
            return
        if tag in self.SKIP:
            self.depth += 1
        aside = _aside(tag, attrs)
        if APPENDIX_ATTR in dict(attrs):
            self.appendix_marks += 1
        self.stack.append((tag, aside))

    def handle_startendtag(self, tag, attrs):
        if tag == 'meta':
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        if any(t == tag for t, _ in self.stack):  # 没写闭合标签的（<p>、<li>）随外层一起出栈
            while self.stack:
                t, _ = self.stack.pop()
                if t == tag:
                    break

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)
            if not self._in_aside():
                self.body_parts.append(data)


def parse_doc(path):
    """返回 (源码, 全部可见文字, 正文可见文字, 指纹 meta 列表, 附录标记个数)。"""
    with open(path, encoding='utf-8') as f:
        src = f.read()
    p = _Text()
    p.feed(src)
    p.close()
    return src, '\n'.join(p.parts), '\n'.join(p.body_parts), p.metas, p.appendix_marks


def read_doc(path):
    src, text, _, metas, _ = parse_doc(path)
    return src, text, metas


def stale_warnings(space):
    """check 用：空间根的人读文档存在、而指纹缺失或与当前数据不符时给 DOC_STALE。文件不存在不报。"""
    path = doc_path(space)
    if not os.path.isfile(path):
        return []
    rel = os.path.basename(path)
    try:
        _, _, metas = read_doc(path)
    except (OSError, UnicodeDecodeError) as e:
        return [_problem('DOC_STALE', rel, f'读不出人读文档：{type(e).__name__}；按 design-close「生成人读文档」重写')]
    cur = fingerprint(space)
    if not metas:
        why = '没有数据指纹（<meta name="dd-data-fingerprint">），无从判断是否落后'
    elif metas[-1] != cur:
        why = f'指纹 {metas[-1]} 与当前数据 {cur} 不符，数据或单元正文在文档写成之后改过'
    else:
        return []
    return [_problem('DOC_STALE', rel, why + '；按 design-close「生成人读文档」重写（先 dd doc-pack）')]


# ---------- 单元顺序 ----------

def unit_order(space):
    """unit_order 列的在前；其余按 parent 建树深度优先，兄弟按 created、同刻按 ID。"""
    units = [o for o in sorted_objs(space.objects.values()) if o.get('type') == 'unit']
    by_id = {o['id']: o for o in units}
    out, seen = [], set()
    sp = space.space_obj or {}
    for x in sp.get('unit_order') or []:
        if x in by_id and x not in seen:
            out.append(by_id[x])
            seen.add(x)
    kids = {}
    for o in units:
        par = o.get('parent') if o.get('parent') in by_id else None
        kids.setdefault(par, []).append(o)

    def walk(o):
        if o['id'] not in seen:
            out.append(o)
            seen.add(o['id'])
        for k in kids.get(o['id'], []):
            walk(k)

    for root in kids.get(None, []):
        walk(root)
    for o in units:  # 父子成环的兜底
        if o['id'] not in seen:
            walk(o)
    return out


# ---------- ID 归属 ----------

def ownership(space):
    """每个对象该写在哪（06 §4「正文覆盖」）：返回 {ID: {'units': [要求它在正文出现的单元，按成文顺序], 'where': …}}。
    where：'unit'（设计单元自己）、'space'（空间本身，文首）、'body'（被某个单元一跳引用）、'appendix'（可只进附录）。
    单元的一跳引用 = 单元发出的全部边：正文 [[ID]]（mentions）、refs、basis、存 ID 的专有字段（parent 等）、conditions。
    只取一跳：真实空间 16 个单元一跳并集约 240/501，二跳会把绝大多数对象拉进正文，与「其余对象可进附录」冲突。"""
    order = [o['id'] for o in unit_order(space)]
    g = Graph(space)
    out = {}
    for oid, o in space.objects.items():
        t = o.get('type')
        out[oid] = {'units': [], 'where': 'unit' if t == 'unit' else 'space' if t == 'space' else 'appendix'}
    for uid in order:
        out[uid]['units'].append(uid)
        for e in g.out_.get(uid, []):
            if e.dst in out and e.dst != uid and uid not in out[e.dst]['units']:
                out[e.dst]['units'].append(uid)
                if out[e.dst]['where'] == 'appendix':
                    out[e.dst]['where'] = 'body'
    return out


def body_required(own):
    return [oid for oid, x in own.items() if x['where'] != 'appendix']


# ---------- 核对与盖章 ----------

def _id_re(oid):
    return re.compile(r'(?<![A-Za-z0-9-])' + re.escape(oid) + r'(?![A-Za-z0-9])')


def check(space, html_path=None, stamp=False, pack_dir=None):
    """返回 (回执, 错误列表)。错误码：DOC_MISSING_ID、DOC_BODY_MISSING_ID、DOC_FINGERPRINT_MISSING、DOC_FINGERPRINT_MISMATCH。
    两道覆盖：全文（全部 ID 在可见文字里出现）与正文（ownership() 判为 unit / space / body 的 ID 在正文区出现，
    正文区 = 可见文字去掉附录、导航、页脚、词条库）。两道都过才能盖章。"""
    path = os.path.abspath(html_path) if html_path else doc_path(space)
    if not os.path.isfile(path):
        raise DocError([_problem('DOC_NOT_FOUND', path, '人读文档不存在')],
                       '先按 design-close「生成人读文档」写出来；路径不是缺省值时把文件路径作为参数给出。')
    src, text, body_text, metas, marks = parse_doc(path)
    cur = fingerprint(space)
    objs = sorted_objs(space.objects.values())
    own = ownership(space)
    missing, body_missing, in_body = [], [], 0
    for o in objs:
        r = _id_re(o['id'])
        if not r.search(text):
            missing.append({'id': o['id'], 'type': o.get('type'), 'title': o.get('title')})
        hit = bool(r.search(body_text))
        in_body += hit
        if not hit and own[o['id']]['where'] != 'appendix':
            body_missing.append({'id': o['id'], 'type': o.get('type'), 'title': o.get('title'),
                                 'units': own[o['id']]['units']})
    n_body = len(body_required(own))
    found = metas[-1] if metas else None
    fp_status = '缺失' if found is None else ('一致' if found == cur else '不一致')
    errs = []
    if missing:
        head = '、'.join(m['id'] for m in missing[:10]) + ('……' if len(missing) > 10 else '')
        errs.append(_problem('DOC_MISSING_ID', os.path.basename(path),
                             f'{len(missing)} 个 ID 没在文档可见文字里出现：{head}（明细见 result.missing）'))
    if body_missing:
        head = '、'.join(m['id'] for m in body_missing[:10]) + ('……' if len(body_missing) > 10 else '')
        errs.append(_problem('DOC_BODY_MISSING_ID', os.path.basename(path),
                             f'{len(body_missing)} 个该在正文讲到的 ID 只在附录区或根本没出现：{head}'
                             '（明细与所属单元见 result.body.missing）'))
    result = {'file': path, 'required': len(objs), 'present': len(objs) - len(missing), 'missing': missing,
              'body': {'coverage': in_body, 'total': len(objs), 'required': n_body,
                       'present': n_body - len(body_missing), 'missing': body_missing, 'appendix_marks': marks},
              'fingerprint': {'current': cur, 'found': found, 'status': fp_status}, 'stamped': False}
    if stamp:
        if pack_dir is None:
            raise DocError([_problem('USAGE', '--stamp', '--stamp 要配 --pack <素材包目录>')])
        try:
            with open(os.path.join(pack_dir, 'manifest.json'), encoding='utf-8') as f:
                pfp = json.load(f).get('fingerprint')
        except (OSError, ValueError) as e:
            raise DocError([_problem('USAGE', pack_dir, f'读不出素材包的 manifest.json：{type(e).__name__}')])
        if pfp != cur:
            raise DocError([_problem('DOC_DATA_CHANGED', pack_dir, f'素材包指纹 {pfp} 与当前数据 {cur} 不符：导出素材包之后改过数据或正文')],
                           '重新 doc-pack，按新素材补写变动的部分，再核对盖章。')
        if missing or body_missing:
            raise DocError(errs, f'还有 {len(missing)} 个 ID 没出现、{len(body_missing)} 个该在正文讲到的 ID 没在正文里，'
                                 '补进正文（不是附录）后再盖章。')
        m = HEAD_RE.search(src)
        if not m:
            raise DocError([_problem('DOC_NO_HEAD', path, '文档没有 <head>，无处写指纹')])
        body = META_RE.sub('', src)
        m = HEAD_RE.search(body)
        new = body[:m.end()] + '\n' + meta_tag(cur) + body[m.end():]
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            f.write(new)
        os.replace(tmp, path)
        result.update(stamped=True, fingerprint={'current': cur, 'found': cur, 'status': '一致'})
        return result, []
    if fp_status == '缺失':
        errs.append(_problem('DOC_FINGERPRINT_MISSING', os.path.basename(path), '没有 <meta name="dd-data-fingerprint">；'
                             '核对 0 缺失后用 --stamp --pack <素材包目录> 写入'))
    elif fp_status == '不一致':
        errs.append(_problem('DOC_FINGERPRINT_MISMATCH', os.path.basename(path), f'文档指纹 {found}，当前数据 {cur}：文档落后于数据'))
    return result, errs


def text_check(r):
    fpr, b = r['fingerprint'], r['body']
    L = [f'doc-check：{r["file"]}', f'全文：应出现 {r["required"]} 个 ID，出现 {r["present"]} 个，缺 {len(r["missing"])} 个',
         f'正文覆盖 {b["coverage"]}/{b["total"]}（附录、导航、页脚、词条库以外的可见文字里出现的 ID；'
         f'附录标记 {APPENDIX_ATTR} {b["appendix_marks"]} 处' + ('，没有标记时整篇都算正文' if not b['appendix_marks'] else '') + '）',
         f'正文应出现 {b["required"]} 个（单元、空间与单元一跳引用的对象），出现 {b["present"]} 个，缺 {len(b["missing"])} 个',
         f'指纹：{fpr["status"]}（文档 {fpr["found"] or "无"}，当前 {fpr["current"]}）' + ('；已盖章' if r['stamped'] else '')]
    for m in r['missing'][:50]:
        L.append(f'  缺 {m["id"]}  {TYPE_LABEL.get(m["type"], m["type"])}  {m["title"]}')
    if len(r['missing']) > 50:
        L.append(f'  ……另有 {len(r["missing"]) - 50} 个，见 --json 的 result.missing')
    for m in b['missing'][:50]:
        L.append(f'  正文缺 {m["id"]}  {TYPE_LABEL.get(m["type"], m["type"])}  {m["title"]}  ← {"、".join(m["units"]) or "文首"}')
    if len(b['missing']) > 50:
        L.append(f'  ……另有 {len(b["missing"]) - 50} 个，见 --json 的 result.body.missing')
    return '\n'.join(L)
