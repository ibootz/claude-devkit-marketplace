"""人读文档的机械支撑（06 §4、§5）：数据指纹、写作素材包 doc-pack、核对 doc-check、check 的 DOC_STALE。

人读文档本身由 AI 调 devkit-tool:tech-doc 撰写，落在空间根 <空间标题>.html；脚本不生成任何 HTML 正文，
只做三件事：导出素材与「应出现的 ID 清单」；核对 HTML 文本里每个 ID 都在、指纹与当前数据一致；
核对通过后把指纹盖进 <head>。
"""
import hashlib
import json
import os
import re
import tempfile
from html.parser import HTMLParser

from . import analysis, export, naming, store, views
from .graph import sorted_objs
from .schema import TYPE_LABEL, TYPES

META_NAME = 'dd-data-fingerprint'
FP_PREFIX = 'dd1-'
PACK_MARK = '本目录由设计空间工具 dd.py doc-pack 生成，是撰写人读文档的素材包，用完可删。'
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


class _Text(HTMLParser):
    """收集可见文本（不含 script、style、template 里的内容，不含属性）与指纹 meta。"""
    SKIP = {'script', 'style', 'template'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.depth, self.metas = [], 0, []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        elif tag == 'meta':
            a = dict(attrs)
            if (a.get('name') or '').lower() == META_NAME:
                self.metas.append(a.get('content') or '')

    def handle_startendtag(self, tag, attrs):
        if tag == 'meta':
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def read_doc(path):
    with open(path, encoding='utf-8') as f:
        src = f.read()
    p = _Text()
    p.feed(src)
    p.close()
    return src, '\n'.join(p.parts), p.metas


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


# ---------- 素材包 ----------

def _inside(child, parent):
    child, parent = os.path.realpath(child), os.path.realpath(parent)
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


def pack(space, out_dir=None, now=None):
    """导出写作素材包到空间外的目录；不给 out_dir 时新建临时目录。返回回执。"""
    if out_dir:
        out = os.path.abspath(out_dir)
        if _inside(out, space.root) or _inside(space.root, out):
            raise DocError([_problem('PACK_IN_SPACE', out_dir, '素材包不能放进设计空间，也不能包住设计空间')],
                           '换一个空间外的目录，或不给目录让脚本建临时目录。')
        if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
            raise DocError([_problem('PACK_NOT_EMPTY', out_dir, '目标已存在且不是空目录')],
                           '换一个空目录，或不给目录让脚本建临时目录。')
        os.makedirs(out, exist_ok=True)
    else:
        out = tempfile.mkdtemp(prefix='dd-doc-pack-')
    fp = fingerprint(space)
    sp = space.space_obj or {}
    files = {}
    for rel, text in export.build(space).items():
        files['export/' + rel] = text
    order = unit_order(space)
    units = []
    for i, o in enumerate(order, 1):
        b = o.get('body') if isinstance(o.get('body'), str) else None
        txt = None
        if b and os.path.isfile(os.path.join(space.root, b)):
            with open(os.path.join(space.root, b), encoding='utf-8') as f:
                txt = f.read()
        name = f'units/{i:02d}-{os.path.basename(naming.unit_body(o["id"], o.get("title")))}'
        head = [f'<!-- 单元 {o["id"]}：{o.get("title")} -->', f'<!-- 状态：{o.get("status")}；负责人：{o.get("owner")}；'
                f'交接档位：{o.get("handoff_tier") or "—"}；正文：{b or "—"} -->', '']
        files[name] = '\n'.join(head) + (txt if txt is not None else '（正文还没写）\n')
        units.append({'seq': i, 'id': o['id'], 'title': o.get('title'), 'status': o.get('status'),
                      'body': b, 'pack_file': name, 'body_exists': txt is not None})
    objs = sorted_objs(space.objects.values())
    required = [{'id': o['id'], 'type': o.get('type'), 'type_label': TYPE_LABEL.get(o.get('type'), o.get('type')),
                 'title': o.get('title'), 'status': o.get('status')} for o in objs]
    files['ids.tsv'] = 'ID\t类型\t标题\t状态\n' + ''.join(
        f'{r["id"]}\t{r["type_label"]}\t{(r["title"] or "").replace(chr(9), " ").replace(chr(10), " ")}\t{r["status"] or ""}\n'
        for r in required)
    now_dt = analysis.parse_now(now) if now else None
    from datetime import datetime
    now_dt = now_dt or datetime.now().astimezone()
    status = {'brief': analysis.brief(space, now_dt), 'coverage': analysis.coverage(space),
              'stale_counts': analysis.stale(space)['counts']}
    files['status.json'] = json.dumps(status, ensure_ascii=False, indent=2, default=str) + '\n'
    doc = doc_path(space)
    counts = {t: sum(1 for o in objs if o.get('type') == t) for t in TYPES}
    manifest = {'space': {'id': sp.get('id'), 'title': sp.get('title'), 'root': space.root},
                'doc_file': doc, 'fingerprint': fp, 'meta': meta_tag(fp),
                'units': units, 'required_ids': required, 'counts': counts}
    files['manifest.json'] = json.dumps(manifest, ensure_ascii=False, indent=2) + '\n'
    files['README.md'] = _readme(sp, doc, fp, units, counts, len(required))
    for rel, text in sorted(files.items()):
        p = os.path.join(out, *rel.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
    return {'out': out, 'doc_file': doc, 'fingerprint': fp, 'units': len(units),
            'required_ids': len(required), 'files': len(files)}


def _readme(sp, doc, fp, units, counts, n_ids):
    L = [PACK_MARK, '', f'# 写作素材包：{sp.get("title")}({sp.get("id")})', '',
         f'- 目标文件：`{doc}`（空间根，文件名按 06 §2 由空间标题清洗而来）',
         f'- 数据指纹：`{fp}`。从导出本包到核对盖章之间，不要跑任何 dd 写命令，否则指纹对不上。',
         f'- 应出现的 ID：{n_ids} 个，清单在 `ids.tsv` 与 `manifest.json` 的 `required_ids`；HTML 可见文字里每个 ID 都要出现，'
         '写成「名称(ID)」。', '',
         '## 内容在哪', '',
         '- `units/`：设计单元正文，文件名前的序号就是成文顺序（空间字段 unit_order 在前，其余按上下级与创建时刻）；'
         '正文里的 `[[ID]]` 是对象引用，成文时写成「名称(ID)」。',
         '- `export/objects/<类型>.md`：全部对象，一类一份，每个对象的全部字段、引用、被引用与状态流水。',
         '- `export/views/`：单元一览、拍板、台账、上游与事实层、需求覆盖、交接包、术语的一览表。',
         '- `export/records/`、`export/handoffs/`：过程记录与交接包正文（效力低于设计单元正文，供引用出处）。',
         '- `status.json`：冷启动摘要（到期、失效假设、零阻塞单元、高杠杆卡点、最近变化）、需求覆盖、过时与错误计数。', '',
         '## 单元顺序', '']
    L += views.table(['序', '单元', '状态', '素材'],
                     [[str(u['seq']), views.esc(f'{u["title"]}({u["id"]})'), views.esc(u['status']), f'`{u["pack_file"]}`']
                      for u in units])
    L += ['', '## 各类对象个数', '']
    L += views.table(['类型', '个数'], [[f'{TYPE_LABEL[t]}（{t}）', str(counts[t])] for t in TYPES if counts[t]])
    L += ['', '## 写完以后', '',
          '1. tech-doc 的 `pack` 0 警告、交付前外审走完。',
          f'2. `dd doc-check "{doc}"` 直到缺失 ID 为 0。',
          f'3. `dd doc-check "{doc}" --stamp --pack <本目录>`：核对通过才把指纹写进 `<head>`。', '']
    return '\n'.join(L)


# ---------- 核对与盖章 ----------

def _id_re(oid):
    return re.compile(r'(?<![A-Za-z0-9-])' + re.escape(oid) + r'(?![A-Za-z0-9])')


def check(space, html_path=None, stamp=False, pack_dir=None):
    """返回 (回执, 错误列表)。错误码：DOC_MISSING_ID、DOC_FINGERPRINT_MISSING、DOC_FINGERPRINT_MISMATCH。"""
    path = os.path.abspath(html_path) if html_path else doc_path(space)
    if not os.path.isfile(path):
        raise DocError([_problem('DOC_NOT_FOUND', path, '人读文档不存在')],
                       '先按 design-close「生成人读文档」写出来；路径不是缺省值时把文件路径作为参数给出。')
    src, text, metas = read_doc(path)
    cur = fingerprint(space)
    missing = []
    objs = sorted_objs(space.objects.values())
    for o in objs:
        if not _id_re(o['id']).search(text):
            missing.append({'id': o['id'], 'type': o.get('type'), 'title': o.get('title')})
    found = metas[-1] if metas else None
    fp_status = '缺失' if found is None else ('一致' if found == cur else '不一致')
    errs = []
    if missing:
        head = '、'.join(m['id'] for m in missing[:10]) + ('……' if len(missing) > 10 else '')
        errs.append(_problem('DOC_MISSING_ID', os.path.basename(path),
                             f'{len(missing)} 个 ID 没在文档可见文字里出现：{head}（明细见 result.missing）'))
    result = {'file': path, 'required': len(objs), 'present': len(objs) - len(missing), 'missing': missing,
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
        if missing:
            raise DocError(errs, f'还有 {len(missing)} 个 ID 没在文档里出现，补齐后再盖章。')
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
    fpr = r['fingerprint']
    L = [f'doc-check：{r["file"]}', f'应出现 {r["required"]} 个 ID，出现 {r["present"]} 个，缺 {len(r["missing"])} 个',
         f'指纹：{fpr["status"]}（文档 {fpr["found"] or "无"}，当前 {fpr["current"]}）' + ('；已盖章' if r['stamped'] else '')]
    for m in r['missing'][:50]:
        L.append(f'  缺 {m["id"]}  {TYPE_LABEL.get(m["type"], m["type"])}  {m["title"]}')
    if len(r['missing']) > 50:
        L.append(f'  ……另有 {len(r["missing"]) - 50} 个，见 --json 的 result.missing')
    return '\n'.join(L)


def text_pack(r):
    return (f'已导出素材包：{r["out"]}\n目标文件：{r["doc_file"]}\n数据指纹：{r["fingerprint"]}\n'
            f'单元 {r["units"]} 个，应出现的 ID {r["required_ids"]} 个，文件 {r["files"]} 个；先读素材包里的 README.md')

