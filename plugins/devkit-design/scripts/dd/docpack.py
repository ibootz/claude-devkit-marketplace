"""写作素材包 doc-pack（06 §5）：给 AI 调 devkit-tool:tech-doc 写人读文档用，落在空间外，用完可删。

除单元正文、导出内容、状态摘要外，素材包还带：
- figures/：正文引用到的空间内图片，连同同名的源稿（.json、.svg 等同主干文件）；
- objects.json：全部对象的原样 JSON；ownership.tsv：每个 ID 该写在哪个单元的正文、还是可只进附录；
- review-source.md：tech-doc pack 与外审 web_review.py 的 --source 原文（开头一段写明本文用途）。
包里每个 md 的相对链接都解析到包内的文件；包里没有对应物的（空间外文档、未收的文件）改写成带原路径的说明文字。
"""
import json
import os
import posixpath
import re
import shutil
import tempfile
from datetime import datetime
from urllib.parse import unquote

from . import analysis, export, humandoc, naming, views
from .body import FENCE_RE
from .graph import sorted_objs
from .humandoc import DocError, _problem
from .schema import LEGACY_FIELDS, TYPE_LABEL, TYPES

PACK_MARK = '本目录由设计空间工具 dd.py doc-pack 生成，是撰写人读文档的素材包，用完可删。'
LINK_RE = re.compile(r'(!?)\[((?:[^\[\]\n]|\[[^\[\]\n]*\])*)\]\(\s*(<[^>\n]*>|[^\s()<>]+(?:\([^\s()]*\)[^\s()<>]*)*)'
                     r'(?:\s+(?:"[^"\n]*"|\'[^\'\n]*\'))?\s*\)')
REFDEF_RE = re.compile(r'^( {0,3}\[([^\]\n]+)\]:[ \t]*)(<[^>\n]*>|\S+)(.*)$')
SCHEME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9+.-]*:')
CODE_SPLIT_RE = re.compile(r'(`[^`\n]*`)')
FIG_DIR = 'figures'
REVIEW_NOTE = ('本文定位：设计空间的导读文档。用途=导读，读完=了解：读者读完能讲清整个设计，不要求读者对任何一项拍板；'
               '文中出现的拍板（DC- 开头的编号）都是已经定下的结论，写出来是为了交代依据与出处。')


def _inside(child, parent):
    child, parent = os.path.realpath(child), os.path.realpath(parent)
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


class _Links:
    """包内 md 的链接改写。files：包内相对路径 -> 文本；origin：包内 md -> 它在空间里的原位置（绝对路径），
    没有原位置的（export/objects、export/README 等生成文件）只按包内解析。"""

    def __init__(self, space, files, origin, unit_files):
        self.space, self.files, self.origin = space, files, origin
        self.unit_files = unit_files  # 正文绝对路径(normcase) -> 包内 units/ 路径
        self.assets = {}  # 包内路径 -> 源文件绝对路径
        self.stats = {'kept': 0, 'redirected': 0, 'described': 0}

    def _copy_asset(self, abs_path):
        rel = os.path.relpath(abs_path, self.space.root).replace(os.sep, '/')
        d, stem = os.path.dirname(abs_path), os.path.splitext(os.path.basename(abs_path))[0]
        for fn in sorted(os.listdir(d)):
            if os.path.splitext(fn)[0] == stem and os.path.isfile(os.path.join(d, fn)):
                self.assets[posixpath.join(posixpath.dirname(rel), fn)] = os.path.join(d, fn)
        return rel

    def _map(self, rel, raw):
        """返回 ('keep'|'to'|'desc', 值)。"""
        angle = raw.startswith('<') and raw.endswith('>')
        t = raw[1:-1] if angle else raw
        if not t or t.startswith('#') or SCHEME_RE.match(t) or t.startswith('/'):
            return 'keep', None
        cut = min([i for i in (t.find('#'), t.find('?')) if i >= 0] or [len(t)])
        path, tail = unquote(t[:cut]), t[cut:]
        here = posixpath.dirname(rel)
        in_pack = posixpath.normpath(posixpath.join(here, path.replace('\\', '/')))
        if in_pack in self.files or in_pack in self.assets:
            return 'keep', None
        src = self.origin.get(rel)
        if src is None:
            return 'desc', f'原链接 {t} 在素材包里解析不到'
        abs_t = os.path.normpath(os.path.join(os.path.dirname(src), path))
        key = os.path.normcase(abs_t)
        target = None
        if key in self.unit_files:
            target = self.unit_files[key]
        elif _inside(abs_t, self.space.root):
            srel = os.path.relpath(abs_t, self.space.root).replace(os.sep, '/')
            if 'export/' + srel in self.files:
                target = 'export/' + srel
            elif srel.split('/')[0] == FIG_DIR and os.path.isfile(abs_t):
                target = self._copy_asset(abs_t)
            elif os.path.exists(abs_t):
                return 'desc', f'空间内未收：{srel}{tail}'
            else:
                return 'desc', f'空间内不存在：{srel}{tail}'
        else:
            rel_root = os.path.relpath(abs_t, self.space.root).replace(os.sep, '/')
            return 'desc', f'空间外{"" if os.path.exists(abs_t) else "（不存在）"}：{rel_root}{tail}'
        out = posixpath.relpath(target, here or '.') + tail
        return 'to', (f'<{out}>' if angle or re.search(r'[\s()<>]', out) else out)

    def _fix(self, rel, seg):
        def inline(m):
            bang, text, raw = m.group(1), m.group(2), m.group(3)
            kind, val = self._map(rel, raw)
            if kind == 'keep':
                self.stats['kept'] += 1
                return m.group(0)
            if kind == 'to':
                self.stats['redirected'] += 1
                return f'{bang}[{text}]({val})'
            self.stats['described'] += 1
            return f'〔图：{text}；{val}〕' if bang else f'{text}〔{val}〕'

        seg = LINK_RE.sub(inline, seg)
        m = REFDEF_RE.match(seg)
        if m:
            kind, val = self._map(rel, m.group(3))
            if kind == 'to':
                self.stats['redirected'] += 1
                seg = m.group(1) + val + m.group(4)
            elif kind == 'desc':
                self.stats['described'] += 1
                seg = f'<!-- 链接定义 [{m.group(2)}]：{val} -->'
        return seg

    def rewrite(self, rel, text):
        out, fence = [], None
        for line in text.splitlines(keepends=True):
            m = FENCE_RE.match(line)
            if m:
                fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
                out.append(line)
                continue
            if fence is not None:
                out.append(line)
                continue
            nl = '\n' if line.endswith('\n') else ''
            parts = CODE_SPLIT_RE.split(line[:len(line) - len(nl)])
            out.append(''.join(p if (p.startswith('`') and p.endswith('`') and len(p) > 1) else self._fix(rel, p)
                               for p in parts) + nl)
        return ''.join(out)


def strip_links(text):
    """review-source.md 用：链接只留文字、图片只留说明，免得包根下的相对链接全部失效。"""
    return LINK_RE.sub(lambda m: (f'〔图：{m.group(2)}〕' if m.group(1) else m.group(2)), text)


def unresolved_links(out_dir):
    """测试与自检用：包内 md 里解析不到包内文件的相对链接，[(文件, 目标)]。"""
    bad = []
    for d, _, fs in os.walk(out_dir):
        for fn in fs:
            if not fn.endswith('.md'):
                continue
            p = os.path.join(d, fn)
            with open(p, encoding='utf-8') as f:
                text = f.read()
            fence = None
            for line in text.splitlines():
                m = FENCE_RE.match(line)
                if m:
                    fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
                    continue
                if fence is not None:
                    continue
                for seg in CODE_SPLIT_RE.split(line):
                    if seg.startswith('`') and seg.endswith('`') and len(seg) > 1:
                        continue
                    for lm in LINK_RE.finditer(seg):
                        raw = lm.group(3)
                        t = raw[1:-1] if raw.startswith('<') and raw.endswith('>') else raw
                        if not t or t.startswith('#') or SCHEME_RE.match(t):
                            continue
                        cut = min([i for i in (t.find('#'), t.find('?')) if i >= 0] or [len(t)])
                        q = os.path.normpath(os.path.join(d, unquote(t[:cut])))
                        if not os.path.exists(q) or not _inside(q, out_dir):
                            bad.append((os.path.relpath(p, out_dir), t))
    return bad


def _ownership_tsv(space, own):
    title = {o['id']: o.get('title') for o in space.objects.values()}
    clean = lambda s: (s or '').replace('\t', ' ').replace('\n', ' ')
    rows = ['ID\t类型\t标题\t归属\t归属名称\t另见单元\n']
    for o in sorted_objs(space.objects.values()):
        x = own[o['id']]
        t = o.get('type')
        if x['where'] == 'appendix':
            where, name = '附录', f'附录：{TYPE_LABEL.get(t, t)}'
        elif x['where'] == 'space':
            where, name = '文首', clean(o.get('title'))
        else:
            where, name = x['units'][0], clean(title.get(x['units'][0]))
        rows.append(f'{o["id"]}\t{TYPE_LABEL.get(t, t)}\t{clean(o.get("title"))}\t{where}\t{name}\t'
                    f'{"、".join(x["units"][1:])}\n')
    return ''.join(rows)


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
    fp = humandoc.fingerprint(space)
    sp = space.space_obj or {}
    files, origin = {}, {}
    views.READABLE['on'] = True  # 表格里的对象、数组写成可读文字（只在素材包里，dd export 不变）
    try:
        built = export.build(space)
    finally:
        views.READABLE['on'] = False
    for rel, text in built.items():
        files['export/' + rel] = text
        if rel.split('/')[0] in ('design', 'records', 'views', 'handoffs'):
            origin['export/' + rel] = os.path.join(space.root, *rel.split('/'))
    order = humandoc.unit_order(space)
    units, unit_files = [], {}
    for i, o in enumerate(order, 1):
        b = o.get('body') if isinstance(o.get('body'), str) else None
        name = f'units/{i:02d}-{os.path.basename(naming.unit_body(o["id"], o.get("title")))}'
        if b:
            unit_files[os.path.normcase(os.path.normpath(os.path.join(space.root, b)))] = name
        units.append((i, o, b, name))
    for i, o, b, name in units:
        txt = None
        if b and os.path.isfile(os.path.join(space.root, b)):
            with open(os.path.join(space.root, b), encoding='utf-8') as f:
                txt = f.read()
            origin[name] = os.path.join(space.root, b)
        head = [f'<!-- 单元 {o["id"]}：{o.get("title")} -->', f'<!-- 状态：{o.get("status")}；负责人：{o.get("owner")}；'
                f'交接档位：{o.get("handoff_tier") or "—"}；正文：{b or "—"} -->', '']
        files[name] = '\n'.join(head) + (txt if txt is not None else '（正文还没写）\n')
    lk = _Links(space, files, origin, unit_files)
    for rel in sorted(files):
        if rel.endswith('.md'):
            files[rel] = lk.rewrite(rel, files[rel])
    unit_rows = [{'seq': i, 'id': o['id'], 'title': o.get('title'), 'status': o.get('status'), 'body': b,
                  'pack_file': name, 'body_exists': name in origin} for i, o, b, name in units]
    objs = sorted_objs(space.objects.values())
    own = humandoc.ownership(space)
    required = [{'id': o['id'], 'type': o.get('type'), 'type_label': TYPE_LABEL.get(o.get('type'), o.get('type')),
                 'title': o.get('title'), 'status': o.get('status'), 'where': own[o['id']]['where'],
                 'units': own[o['id']]['units']} for o in objs]
    files['ids.tsv'] = 'ID\t类型\t标题\t状态\n' + ''.join(
        f'{r["id"]}\t{r["type_label"]}\t{(r["title"] or "").replace(chr(9), " ").replace(chr(10), " ")}\t{r["status"] or ""}\n'
        for r in required)
    files['ownership.tsv'] = _ownership_tsv(space, own)
    shown = [{k: v for k, v in o.items() if k not in LEGACY_FIELDS.get(o.get('type'), ())} for o in objs]  # 旧字段不进素材包
    files['objects.json'] = json.dumps(shown, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
    now_dt = (analysis.parse_now(now) if now else None) or datetime.now().astimezone()
    status = {'brief': analysis.brief(space, now_dt), 'coverage': analysis.coverage(space),
              'stale_counts': analysis.stale(space)['counts']}
    files['status.json'] = json.dumps(status, ensure_ascii=False, indent=2, default=str) + '\n'
    src = [REVIEW_NOTE, '', f'# {sp.get("title")}({sp.get("id")})', '']
    for _, o, _, name in units:
        src += [files[name], '']
    src += [files[f'export/objects/{t}.md'] for t in TYPES if f'export/objects/{t}.md' in files]
    files['review-source.md'] = strip_links('\n'.join(src))
    doc = humandoc.doc_path(space)
    counts = {t: sum(1 for o in objs if o.get('type') == t) for t in TYPES}
    n_body = len(humandoc.body_required(own))
    manifest = {'space': {'id': sp.get('id'), 'title': sp.get('title'), 'root': space.root},
                'doc_file': doc, 'fingerprint': fp, 'meta': humandoc.meta_tag(fp),
                'units': unit_rows, 'required_ids': required, 'body_required': n_body, 'counts': counts,
                'figures': sorted(lk.assets), 'links': lk.stats}
    files['manifest.json'] = json.dumps(manifest, ensure_ascii=False, indent=2) + '\n'
    files['README.md'] = ''  # 先占位，目录清单里带上它自己
    files['README.md'] = _readme(sp, doc, fp, unit_rows, counts, len(required), n_body, files, lk)
    for rel, text in sorted(files.items()):
        p = os.path.join(out, *rel.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
    for rel, srcp in sorted(lk.assets.items()):
        p = os.path.join(out, *rel.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        shutil.copyfile(srcp, p)
    return {'out': out, 'doc_file': doc, 'fingerprint': fp, 'units': len(unit_rows),
            'required_ids': len(required), 'body_required': n_body, 'files': len(files) + len(lk.assets),
            'figures': sorted(lk.assets), 'links': lk.stats}


DESC = {
    'README.md': '本文件：写作须知',
    'manifest.json': '空间、目标文件、指纹、meta 行原文、单元清单、required_ids（每个 ID 的类型、标题、状态、归属）、各类个数、图片清单、链接改写计数',
    'ids.tsv': '应出现的 ID 全表',
    'ownership.tsv': 'ID 归属：每个 ID 该写进哪个单元的正文（「归属」列是单元 ID），文首（空间本身），还是可只进附录（「附录」）；分写片段按它派',
    'objects.json': '全部对象的原样 JSON（数组，按创建时刻排序），要精确字段值时读它',
    'status.json': '冷启动摘要（到期、失效假设、零阻塞单元、高杠杆卡点、最近变化）、需求覆盖、过时与错误计数',
    'review-source.md': 'tech-doc pack 与外审 web_review.py 的 --source 原文：开头一段写明「用途=导读、读完=了解」，后接全部单元正文与对象',
    'units': '设计单元正文，文件名前的序号就是成文顺序；正文里的 [[ID]] 成文时写成「名称(ID)」',
    'figures': '正文引用的图片与同名源稿（.json、.svg 等），units/ 里的图片链接已指向这里',
    'export': '同 dd export：objects/<类型>.md 全部对象（字段、引用、被引用、状态流水），views/ 一览表，design/、records/、handoffs/ 正文',
}


def _readme(sp, doc, fp, units, counts, n_ids, n_body, files, lk):
    tops = {}
    for rel in list(files) + list(lk.assets):
        top = rel.split('/')[0]
        tops[top] = tops.get(top, 0) + (1 if '/' in rel else 0)
    L = [PACK_MARK, '', f'# 写作素材包：{sp.get("title")}({sp.get("id")})', '',
         f'- 目标文件：`{doc}`（空间根，文件名按 06 §2 由空间标题清洗而来）',
         f'- 数据指纹：`{fp}`。从导出本包到核对盖章之间，不要跑任何 dd 写命令，否则指纹对不上。',
         f'- 应出现的 ID：{n_ids} 个（`ids.tsv`），可见文字里每个都要出现，写成「名称(ID)」。'
         f'其中 {n_body} 个必须出现在正文（不算附录区），归属见 `ownership.tsv`。',
         '- 附录区：外层元素加属性 `data-dd-appendix`，其中的文字只算全文覆盖、不算正文覆盖；附录表格可以用脚本从 `objects.json` 生成，'
         '正文必须由 AI 写。', '',
         '## 目录（按本次实际导出生成）', '']
    for top in sorted(tops):
        n = tops[top]
        L.append(f'- `{top}{"/" if n else ""}`' + (f'（{n} 个文件）' if n else '') + f'：{DESC.get(top, "")}')
    st = lk.stats
    L += ['', f'链接：包内 md 的相对链接都指向包内文件。改指包内 {st["redirected"]} 处；包里没有对应物的 {st["described"]} 处'
          '改写成「原文字〔说明〕」：〔空间外：…〕的路径相对空间根，〔空间内未收：…〕是空间里没收进包的文件（如 records/ 下的 html）。'
          '成文时写成说明文字（如「平台需求 NB-007，见需求缺失登记表」），不写本机路径。', '',
          '## 单元顺序', '']
    L += views.table(['序', '单元', '状态', '素材'],
                     [[str(u['seq']), views.esc(f'{u["title"]}({u["id"]})'), views.esc(u['status']), f'`{u["pack_file"]}`']
                      for u in units])
    L += ['', '## 各类对象个数', '']
    L += views.table(['类型', '个数'], [[f'{TYPE_LABEL[t]}（{t}）', str(counts[t])] for t in TYPES if counts[t]])
    L += ['', '## 写完以后', '',
          '1. 在工作目录（不是空间根）合篇，tech-doc 的 `pack` 0 警告。',
          '2. `dd doc-check <工作目录里的 html>`：全文缺失与正文缺失都为 0。',
          '3. 交付前外审，`--source` 用本包的 `review-source.md`。',
          f'4. 复制到 `{doc}`，再 `dd doc-check --stamp --pack <本目录>` 盖章。', '']
    return '\n'.join(L)


def text_pack(r):
    st = r['links']
    return (f'已导出素材包：{r["out"]}\n目标文件：{r["doc_file"]}\n数据指纹：{r["fingerprint"]}\n'
            f'单元 {r["units"]} 个，应出现的 ID {r["required_ids"]} 个（其中正文必须出现 {r["body_required"]} 个），'
            f'文件 {r["files"]} 个，图片与源稿 {len(r["figures"])} 个\n'
            f'链接：改指包内 {st["redirected"]} 处，改写成说明 {st["described"]} 处；先读素材包里的 README.md')
