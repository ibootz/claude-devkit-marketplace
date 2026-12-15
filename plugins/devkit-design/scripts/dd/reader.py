"""读本：把设计空间编成一份给人从头读到尾的单文件 HTML（02 §19），缺省落在 views/reader.html。

结构（tech-doc「解释」骨架裁剪）：封面与数据基线 → 一句话与怎么读 → 一、全景 → 二、设计正文（逐个单元）→ 附录 A～E。
确定性同 md 视图：不读当前时刻，封面写「数据截至」（全部对象 updated 的最大值）；内容不变不重写。

锚点：每个对象全文只有一个，id 就是对象 ID。进了正文的单元锚在节标题，空间锚在封面，其余锚在附录 E 的条目。
附录 E 收录读本里被链到的全部对象；条目里再链到的对象只在它也有条目时出链接，否则写成文字。
"""
import base64
import html
import os
import posixpath
import re
from datetime import timezone

from . import analysis
from . import body as bodymod
from . import mdhtml, views
from .export import FIELD_LABEL, REL_LABEL
from .graph import _EPOCH, Graph, created_key, disposition, is_closed, is_dead, sorted_objs, status
from .ops import DDError
from .reader_style import CSS, JS
from .schema import BODY_DIR, MACHINES, PREFIX, SPECIFIC, TYPE_LABEL, TYPES
from .validate import parse_dt, problem

READER_FILE = 'views/reader.html'
NOTICE_LINE = f'<!-- {views.NOTICE} -->'
SHORT = 20                          # [[ID]] 行内标签最多显示的标题字符数
MAX_BYTES = 20 * 1024 * 1024        # tech-doc：超过 20 MB 钉钉、邮件传不上
IMAGE_MIME = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif',
              '.webp': 'image/webp', '.svg': 'image/svg+xml'}
SHORT_LABEL = {
    'space': '空间', 'upstream': '上游', 'snapshot': '快照', 'fact': '事实', 'requirement': '需求',
    'unit': '单元', 'contract': '契约', 'issue': '事项', 'decision': '拍板', 'assumption': '假设',
    'mismatch': '错位', 'request': '诉求', 'workaround': '绕行', 'record': '记录', 'handoff': '交接包', 'term': '术语',
}
# 读本用语：对象类型的白话（取自 01 §2.1 对象表的「一句话」）
TYPE_DESC = {
    'upstream': '一个被依赖的外部来源：关系类型、按主题的权威顺序、成熟度识别规则',
    'snapshot': '某一时刻来源内容的脱敏副本，用于比对变动',
    'fact': '经源码阅读或实测核实的一条事实：坐标、核实方式、印证程度、日期、成熟度',
    'requirement': '上游需求的一条，挂覆盖映射', 'unit': '一块可独立收敛、独立交接的设计',
    'contract': '单元之间、团队之间、空间之间的约定', 'issue': '一个待决定的问题，先分级再处置',
    'decision': '拍板级事项的决定记录', 'assumption': '设计成立所依赖、尚未证实的前提',
    'mismatch': '上游现状与我方期望对不上的一处', 'request': '要上游做的事，只登记不发送',
    'workaround': '上游未到位时的权宜做法，带退出契约', 'record': '会话、调研、拷问、预演的留档，效力低于正式设计',
    'handoff': '交给实施方的一版设计，带版本与取代链', 'term': '本组、产品、平台三种叫法的对照',
}
LEDGER_TYPES = views.LEDGER_TYPES + ['contract']
ENTRY_SKIP = {'schema', 'id', 'type', 'title', 'refs', 'history', 'status'}

e = lambda s: html.escape('' if s is None else str(s))  # noqa: E731


CITE_TYPES = ('fact', 'assumption', 'upstream', 'snapshot', 'record')  # 依据类：正文里显示成角标（02 §19）
DEDUP_TYPES = ('decision', 'issue', 'request')  # 紧跟在编号对得上的链接之后时显示成角标（02 §19）
NUM_RE = re.compile(r'(?<![A-Za-z0-9])[A-Za-z]{1,4}-?[0-9]{1,4}(?![0-9])')


def same_number(link_text, title):
    """链接文字里有没有一个编号（如 Q145、EX-010）也出现在 title 里；前不接字母数字、后不接数字，区分大小写。"""
    t = str(title or '')
    return any(re.search(r'(?<![A-Za-z0-9])' + re.escape(k) + r'(?![0-9])', t) for k in NUM_RE.findall(link_text or ''))


def _short(title):
    t = ' '.join(str(title or '').split())
    return t if len(t) <= SHORT else t[:SHORT] + '…'


def unit_sequence(space, g=None):
    """(进正文的单元列表, 说明)。unit_order 列的在前，其余按 parent 树深度优先、兄弟按 created 与 ID。作废的不进正文。"""
    units = [u for u in sorted_objs(o for o in space.objects.values() if o.get('type') == 'unit') if not is_dead(u)]
    by_id = {u['id']: u for u in units}
    sp = space.space_obj or {}
    order = sp.get('unit_order') if isinstance(sp.get('unit_order'), list) else []
    head = [by_id[x] for x in dict.fromkeys(order) if x in by_id]
    kids = {}
    for u in units:
        p = u.get('parent') if u.get('parent') in by_id else None
        kids.setdefault(p, []).append(u)
    rest, seen = [], {u['id'] for u in head}

    def walk(p):
        for u in kids.get(p, []):
            if u['id'] not in seen:
                seen.add(u['id'])
                rest.append(u)
            walk(u['id'])
    walk(None)
    rest += [u for u in units if u['id'] not in seen]  # parent 成环时兜底
    note = ('前 {} 个按空间字段 unit_order 的顺序，其余按上下级与创建时刻'.format(len(head)) if head
            else '按上下级与创建时刻（空间可用 unit_order 字段指定顺序）')
    return head + rest, note


class Reader:
    def __init__(self, space):
        self.space = space
        self.objects = space.objects
        self.g = Graph(space)
        self.units, self.order_note = unit_sequence(space, self.g)
        self.body_units = {u['id'] for u in self.units}
        self.sp = space.space_obj or {}
        self.linked = set()
        self.entries = None          # 冻结后的条目集合
        self.toc = []                # (级别, id, 文字, 编号)
        self.missing = []
        self.images = 0
        self.cites = 0               # 正文里显示成角标的 [[ID]] 处数
        self.dedup = 0               # 其中按同编号去重规则显示成角标的处数
        self.dedup_by = {t: 0 for t in DEDUP_TYPES}
        self.mentions = {}           # 对象 ID -> 正文提到它的单元 ID 列表
        self.body_paths = {}         # 空间内相对路径 -> 对象 ID（单元、过程记录正文）
        for o in sorted_objs(self.objects.values()):
            if o.get('type') in BODY_DIR and isinstance(o.get('body'), str):
                self.body_paths[posixpath.normpath(o['body'].replace('\\', '/'))] = o['id']

    # ---------- 链接 ----------

    def anchored(self, oid):
        """对象有没有规范锚点（条目冻结之后才准确）。"""
        if oid in self.body_units or oid == self.sp.get('id'):
            return True
        return self.entries is not None and oid in self.entries

    def title_attr(self, o):
        st = status(o)
        return f'{TYPE_LABEL.get(o.get("type"), o.get("type"))} · {o["id"]}' + (f' · {st}' if st else '') + \
            f'\n{o.get("title") or ""}'

    def ref(self, oid, label=None, short=True, typed=True):
        """链到对象的规范锚点；冻结前记账（附录 E 据此收条目），冻结后没有锚点的写成文字。"""
        o = self.objects.get(oid)
        if o is None:
            return f'<span class="ref broken" title="空间里没有这个对象">{e(oid)}（不存在）</span>'
        text = e(label if label is not None else (_short(o.get('title')) if short else o.get('title')))
        rt = f'<span class="rt">{SHORT_LABEL.get(o.get("type"), "")}</span>' if typed else ''
        if self.entries is None:
            if oid not in self.body_units and oid != self.sp.get('id'):
                self.linked.add(oid)
        elif not self.anchored(oid):
            return f'<span class="local" title="{e(self.title_attr(o))}">{rt}{text}</span>'
        return f'<a class="ref" href="#{oid}" title="{e(self.title_attr(o))}">{rt}{text}</a>'

    def cite(self, oid, n):
        """正文角标：类型简称 + 单元内编号，上标；悬停与跳转同 ref。"""
        o = self.objects[oid]
        if self.entries is None:
            self.linked.add(oid)
        label = f'{e(SHORT_LABEL.get(o.get("type"), ""))}<span class="cn">{n}</span>'
        if self.entries is not None and not self.anchored(oid):
            return f'<sup class="cite"><span class="local" title="{e(self.title_attr(o))}">{label}</span></sup>'
        return f'<sup class="cite"><a href="#{oid}" title="{e(self.title_attr(o))}">{label}</a></sup>'

    def refs(self, ids, **kw):
        return '、'.join(self.ref(x, **kw) for x in ids) if ids else '<span class="muted">—</span>'

    def badge(self, s):
        return f'<span class="badge s-{e(s)}">{e(s)}</span>' if s else ''

    def heading(self, level, hid, text, num=None, cls=None):
        self.toc.append((level, hid, text, num))
        c = f' class="{cls}"' if cls else ''
        n = f'<span class="num">{e(num)}</span>' if num else ''
        return f'<h{level} id="{hid}"{c}>{n}{e(text)}</h{level}>'

    def table(self, headers, rows):
        if not rows:
            return '<p class="muted">（无）</p>'
        h = ''.join(f'<th>{x}</th>' for x in headers)
        b = ''.join('<tr>' + ''.join(f'<td>{c if c not in (None, "") else "—"}</td>' for c in r) + '</tr>' for r in rows)
        return f'<div class="table-wrap"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'

    def text(self, s):
        """对象字段里的自由文本：按行内 md 转，[[ID]] 走同一套引用规则。"""
        return mdhtml.inline(str(s), _FieldHooks(self))

    # ---------- 各章 ----------

    def counts(self):
        objs = list(self.objects.values())
        st = analysis.stale(self.space, self.g)
        open_ledger = [o for o in objs if o.get('type') in views.LEDGER_TYPES and not is_closed(o)]
        upd = [(parse_dt(o.get('updated')), o.get('updated')) for o in objs if parse_dt(o.get('updated'))]
        latest = max(upd, key=lambda x: x[0])[1] if upd else None
        return {'objects': len(objs), 'stale': st, 'open_ledger': len(open_ledger),
                'as_of': latest,
                'n': {t: sum(1 for o in objs if o.get('type') == t) for t in TYPES}}

    def cover(self, c):
        sp = self.sp
        rows = [('类型', sp.get('kind')), ('目标', sp.get('goal')), ('负责人', sp.get('owner')),
                ('答案使用者', sp.get('answer_user')), ('投入上限', sp.get('budget')),
                ('数据截至', f'{c["as_of"]}（全部对象最晚的更新时刻）' if c['as_of'] else None)]
        dl = ''.join(f'<dt>{k}</dt><dd>{self.text(v)}</dd>' for k, v in rows if v)
        stale_n = sum(c['stale']['counts'].values())
        cards = [(c['objects'], '对象总数', False), (c['n']['unit'], '设计单元', False), (c['n']['decision'], '拍板', False),
                 (c['n']['fact'], '上游事实', False), (c['open_ledger'], '未结台账条目', c['open_ledger'] > 0),
                 (stale_n, '过时与错误', stale_n > 0)]
        cd = ''.join(f'<div class="card{" alert" if a else ""}"><b>{n}</b><span>{k}</span></div>' for n, k, a in cards)
        return (f'<header class="cover" id="{e(sp.get("id"))}"><div class="kicker">设计空间读本 · {e(sp.get("id"))}</div>'
                f'<h1>{e(sp.get("title") or "设计空间")}</h1><dl>{dl}</dl><div class="cards">{cd}</div>'
                f'<p class="notice">本文件由 devkit-design 的 dd.py 按空间数据生成，勿手改；改数据或正文后重新生成'
                f'（dd.py render 或 dd.py reader）。</p></header>')

    def summary(self, c):
        dist = '、'.join(f'{s} {sum(1 for u in self._all_units() if status(u) == s)} 个'
                         for s in MACHINES['unit']['states'] if any(status(u) == s for u in self._all_units()))
        lev = analysis.leverage(self.space, self.g)
        stale_n = sum(c['stale']['counts'].values())
        goal = self.sp.get('goal')
        lead = (f'<strong>{"本空间要" + e(goal).rstrip("。") + "。" if goal else "本空间暂未写目标。"}</strong>'
                f'<br>现有 <strong>{c["n"]["unit"]}</strong> 个设计单元（{dist or "无"}），'
                f'未处置的阻塞方 <strong>{len(lev)}</strong> 个，未结台账条目 <strong>{c["open_ledger"]}</strong> 条，'
                f'过时与错误 <strong>{stale_n}</strong> 条。')
        how = [('这个空间要解决什么、现在到哪一步', '<a href="#summary">本节</a>与封面'),
               ('有哪些设计单元、各是什么状态、被什么卡着', '<a href="#panorama">一、全景</a>'),
               ('某一块设计具体怎么做', '<a href="#units">二、设计正文</a>（目录里点单元名）'),
               ('拍板定了什么、谁定的、有没有被修正', '<a href="#decisions">附录 A 拍板索引</a>'),
               ('还有哪些事项、假设、错位、诉求没结', '<a href="#ledger">附录 B 台账</a>'),
               ('某个叫法或对象类型是什么意思', '<a href="#terms">附录 C 术语与读本用语</a>'),
               ('设计依据来自哪些上游、哪个版本', '<a href="#upstreams">附录 D 上游与快照</a>'),
               ('正文里一处引用的完整内容', '点引用，跳到<a href="#entries">附录 E 对象条目</a>')]
        legend = ('<p class="small">正文里带虚线下划线的是<strong>引用</strong>：前面的小字是对象类型，后面是对象标题'
                  f'（超过 {SHORT} 个字截断）；悬停看完整标题，点击跳到它的条目，条目底部能跳回提到它的单元。'
                  '<span class="mark m-事实">事实</span><span class="mark m-假设">假设</span>'
                  '<span class="mark m-判断">判断</span>是断言强度：事实有出处，假设尚未证实，判断是设计者的推断。</p>')
        return (self.heading(2, 'summary', '一句话与怎么读') + f'<p class="lead">{lead}</p>' +
                self.table(['想知道什么', '去哪读'], [[a, b] for a, b in how]) + legend)

    def _all_units(self):
        return sorted_objs(o for o in self.objects.values() if o.get('type') == 'unit')

    def panorama(self, c):
        out = [self.heading(2, 'panorama', '一、全景'),
               f'<p>设计单元共 {c["n"]["unit"]} 个，进正文 {len(self.units)} 个（作废的不进正文）；正文顺序{e(self.order_note)}。</p>']
        seq = {u['id']: i + 1 for i, u in enumerate(self.units)}
        rows = []
        for u in sorted(self._all_units(), key=lambda u: (seq.get(u['id'], 10 ** 6), created_key(u))):
            covers = [x.dst for x in self.g.out_.get(u['id'], []) if x.rel == 'covers']
            bl = analysis.unresolved_blockers(self.space, self.g, u['id'])
            rows.append([f'{seq[u["id"]]:02d}' if u['id'] in seq else '—', self.ref(u['id'], short=False, typed=False),
                         self.badge(status(u)), e(u.get('owner')), e(u.get('handoff_tier')), str(len(covers)), str(len(bl))])
        out += [self.heading(3, 'panorama-units', '单元总览'),
                self.table(['序号', '单元', '状态', '负责人', '交接档位', '承接需求', '阻塞'], rows)]
        lev = analysis.leverage(self.space, self.g)
        out += [self.heading(3, 'panorama-blockers', '未处置的阻塞'),
                '<p class="small muted">阻塞方未处置、且至少阻塞一个未作废单元，按阻塞的单元数降序。</p>',
                self.table(['阻塞方', '类型', '阻塞单元数', '阻塞的单元'],
                           [[self.ref(x['id']), e(TYPE_LABEL.get(x['type'])), str(x['count']), self.refs(x['blocks'])]
                            for x in lev])]
        out += [self.heading(3, 'panorama-clock', '时钟项'),
                '<p class="small muted">未结对象上的决策时钟，按最晚时点排序。读本不判是否到期（那要看当前时刻），'
                '到期以 <code>dd.py clock</code> 或 <code>dd.py brief</code> 为准。</p>',
                self.table(['对象', '状态', '最晚时点', '触发信号', '到期后'], self._clock_rows())]
        st = c['stale']
        cov = analysis.coverage(self.space, self.g)['summary']
        out += [self.heading(3, 'panorama-stale', '过时与错误'),
                '<p class="small muted">逐条明细用 <code>dd.py stale</code> 查看。</p>',
                self.table(['类别', '条数'], [[e(k), str(st['counts'][code])] for code, k in analysis.STALE_KINDS]),
                f'<p class="small">需求覆盖：有效需求 {cov["active"]} 条，已有单元承接 {cov["covered"]} 条。</p>']
        return ''.join(out)

    def _clock_rows(self):
        items = []
        for o in self.objects.values():
            ck = o.get('clock')
            if not isinstance(ck, dict) or is_closed(o):
                continue
            due = analysis.deadline_dt(ck.get('deadline'), timezone.utc) if 'deadline' in ck else None
            items.append(((0, due, o['id']) if due else (1, o['id']), o, ck))
        items.sort(key=lambda x: x[0])
        return [[self.ref(o['id']), self.badge(status(o)), e(ck.get('deadline')), self.text(ck.get('trigger') or ''),
                 self.text(ck.get('on_expire') or '')] for _, o, ck in items]

    def unit_sections(self):
        out = [self.heading(2, 'units', '二、设计正文'),
               f'<p>按单元逐个展开，共 {len(self.units)} 个；顺序{e(self.order_note)}。每节首行是单元的状态与正文出处。</p>']
        for i, u in enumerate(self.units, 1):
            out.append(self.heading(3, u['id'], u.get('title') or u['id'], num=f'{i:02d}', cls='unit'))
            covers = [x.dst for x in self.g.out_.get(u['id'], []) if x.rel == 'covers']
            bl = analysis.unresolved_blockers(self.space, self.g, u['id'])
            meta = [self.badge(status(u)), f'负责人 {e(u.get("owner"))}', f'<code>{e(u["id"])}</code>']
            if u.get('handoff_tier'):
                meta.append(f'交接档位 {e(u["handoff_tier"])}')
            if covers:
                meta.append(f'承接需求 {len(covers)}')
            if bl:
                meta.append('被阻塞：' + self.refs(bl))
            b = u.get('body') if isinstance(u.get('body'), str) else None
            meta.append(f'正文 <code>{e(b)}</code>' if b else '没有登记正文')
            out.append('<div class="unit-meta">' + ''.join(f'<span>{m}</span>' for m in meta) + '</div>')
            txt = self._read(b)
            if txt is None:
                out.append('<p class="muted">（正文还没写）</p>')
                continue
            out.append(self.convert_body(u, b, txt))
        return ''.join(out)

    def _read(self, rel):
        if not rel:
            return None
        p = os.path.join(self.space.root, *rel.replace('\\', '/').split('/'))
        if not os.path.isfile(p):
            return None
        with open(p, encoding='utf-8') as f:
            return f.read()

    def convert_body(self, u, rel, txt):
        lines = txt.splitlines()
        k = next((i for i, l in enumerate(lines) if l.strip()), None)
        if k is not None:
            h = mdhtml.HEADING_RE.match(lines[k])
            if h and len(h.group(1)) == 1 and mdhtml.plain(h.group(2)) == ' '.join(str(u.get('title')).split()):
                lines = lines[:k] + lines[k + 1:]
        hooks = _BodyHooks(self, u, rel, '\n'.join(lines))
        return '<div class="body">' + mdhtml.blocks(lines, hooks) + '</div>'

    # ---------- 附录 ----------

    def appendix_decisions(self):
        rows = []
        for d in self._of('decision'):
            fixes = [x.dst for x in self.g.out_.get(d['id'], []) if x.rel == 'corrects']
            by = sorted(x.src for x in self.g.in_.get(d['id'], []) if x.rel == 'corrects')
            rows.append([self.ref(d['id'], short=False, typed=False), self.badge(status(d)), e(d.get('decider')),
                         self.refs(fixes), self.refs(by)])
        return (self.heading(2, 'decisions', '附录 A　拍板索引') +
                f'<p class="small muted">共 {len(rows)} 条，按创建时刻排序。点标题看拍板内容与依据。</p>' +
                self.table(['拍板', '状态', '拍板人', '修正了', '被谁修正'], rows))

    def _of(self, t):
        return sorted_objs(o for o in self.objects.values() if o.get('type') == t)

    def appendix_ledger(self):
        out = [self.heading(2, 'ledger', '附录 B　台账'),
               '<p class="small muted">事项、关键假设按状态分组；错位、对外诉求按处置情况分组；临时绕行、契约不分组。</p>']
        for t in LEDGER_TYPES:
            objs = self._of(t)
            out.append(self.heading(3, f'ledger-{t}', f'{TYPE_LABEL[t]}（{len(objs)}）'))
            if not objs:
                out.append('<p class="muted">（无）</p>')
                continue
            groups = {}
            for o in objs:
                key = status(o) if t in MACHINES else (disposition(o) or '全部')
                groups.setdefault(key, []).append(o)
            order = MACHINES[t]['states'] if t in MACHINES else sorted(groups)
            for key in order + sorted(x for x in groups if x not in order):
                if key not in groups:
                    continue
                if len(groups) > 1 or key != '全部':
                    out.append(f'<h4>{e(key)}（{len(groups[key])}）</h4>')
                point = (lambda o: self.text(views.ledger_point_text(o))) if t != 'contract' else \
                    (lambda o: e('；'.join(x for x in (o.get('level'), o.get('scope'),
                                                        f'提供方 {o["producer"]}' if o.get('producer') else '',
                                                        f'使用方 {o["consumer"]}' if o.get('consumer') else '') if x)))
                out.append(self.table(['条目', '负责人', '要点', '最晚时点'],
                                      [[self.ref(o['id'], short=False, typed=False), e(o.get('owner')), point(o),
                                        e((o.get('clock') or {}).get('deadline') if isinstance(o.get('clock'), dict) else None)]
                                       for o in groups[key]]))
        return ''.join(out)

    def appendix_terms(self):
        rows = [[self.ref(t['id'], short=False, typed=False), self.text(t.get('ours') or ''), self.text(t.get('product') or ''),
                 self.text(t.get('platform') or ''), self.text(t.get('renamed_from') or '')] for t in self._of('term')]
        kinds = [[e(TYPE_LABEL[t]), f'<code>{PREFIX[t]}-</code>', e(TYPE_DESC[t])] for t in TYPES if t in TYPE_DESC]
        return (self.heading(2, 'terms', '附录 C　术语与读本用语') +
                self.heading(3, 'terms-space', f'本空间的术语对照（{len(rows)}）') +
                self.table(['术语', '本组叫法', '产品叫法', '平台叫法', '曾用名'], rows) +
                self.heading(3, 'terms-kinds', '读本用语：对象类型') +
                '<p class="small muted">对象编号的前两个字母是类型。</p>' +
                self.table(['类型', '编号前缀', '是什么'], kinds))

    def appendix_upstreams(self):
        facts = self._of('fact')
        rows, snaps = [], self._of('snapshot')
        for u in self._of('upstream'):
            mine = [s for s in snaps if s.get('upstream') == u['id']]
            latest = max(mine, key=lambda s: (analysis._snap_time(s) or _EPOCH, s['id'])) if mine else None
            mf = [f for f in facts if f.get('upstream') == u['id']]
            rows.append([self.ref(u['id'], short=False, typed=False), e(u.get('relation')),
                         (self.ref(latest['id'], label=f'{latest.get("version")}（{latest.get("taken_at")}）', typed=False)
                          if latest else '—'), str(len(mine)), str(len(mf)), e(views._maturity_counts(mf))])
        srows = [[self.ref(s['id'], short=False, typed=False),
                  self.ref(s['upstream'], typed=False) if isinstance(s.get('upstream'), str) else '—',
                  e(s.get('version')), e(s.get('taken_at')),
                  e((s.get('scan') or {}).get('result')) if isinstance(s.get('scan'), dict) else '—'] for s in snaps]
        return (self.heading(2, 'upstreams', '附录 D　上游与快照') +
                '<p class="small muted">快照只列元数据与脱敏扫描结果，不收快照内容。成熟度按「已实现、实现中、书面约定、蓝图、'
                '明确不支持、未表态」计数。</p>' +
                self.heading(3, 'upstreams-list', f'上游（{len(rows)}）') +
                self.table(['上游', '关系', '最新快照', '快照数', '事实数', '按成熟度'], rows) +
                self.heading(3, 'upstreams-snapshots', f'快照（{len(srows)}）') +
                self.table(['快照', '上游', '版本', '快照时刻', '扫描结果'], srows))

    def appendix_entries(self):
        self.entries = frozenset(self.linked)
        out = [self.heading(2, 'entries', '附录 E　对象条目'),
               f'<p class="small muted">读本里被链到的对象共 {len(self.entries)} 个，按类型、再按创建时刻排列。'
               '条目里的字段用中文名；「被引用」列出指向它的对象，「正文提到」列出提到它的单元。</p>']
        for t in TYPES:
            objs = [o for o in self._of(t) if o['id'] in self.entries]
            if not objs:
                continue
            out.append(self.heading(3, f'entries-{t}', f'{TYPE_LABEL[t]}（{len(objs)}）'))
            out += [self.entry(o) for o in objs]
        return ''.join(out)

    def entry(self, o):
        oid, t = o['id'], o['type']
        head = (f'<div class="entry-head"><span class="badge">{e(TYPE_LABEL.get(t))}</span><code>{oid}</code>'
                f'{self.badge(status(o))}</div>')
        dl = []
        for k in sorted(o):
            if k in ENTRY_SKIP:
                continue
            dl.append(f'<dt>{e(FIELD_LABEL.get(k, k))}</dt><dd>{self.value(t, k, o[k])}</dd>')
        outs, seen = [], set()
        for x in sorted(self.g.out_.get(oid, []), key=lambda x: (x.rel, x.dst)):
            if (x.via == 'refs' or x.rel == 'basis') and (x.rel, x.dst) not in seen:
                seen.add((x.rel, x.dst))
                outs.append(f'{e(REL_LABEL.get(x.rel, x.rel))} → {self.ref(x.dst)}')
        ins = sorted({(x.rel, x.src) for x in self.g.in_.get(oid, []) if x.rel != 'mentions'})
        rels = []
        if outs:
            rels.append('<div><span class="muted">引用：</span>' + '；'.join(outs) + '</div>')
        if ins:
            rels.append('<div><span class="muted">被引用：</span>' +
                        '；'.join(f'{self.ref(s)} {e(REL_LABEL.get(r, r))}' for r, s in ins) + '</div>')
        men = self.mentions.get(oid)
        if men:
            rels.append('<div><span class="muted">正文提到：</span>' + '、'.join(self.ref(u, typed=False) for u in men) + '</div>')
        hist = o.get('history') if isinstance(o.get('history'), list) else []
        hd = ''
        if hist:
            hd = ('<details><summary>状态流水（{}）</summary>'.format(len(hist)) +
                  self.table(['时刻', '从', '到', '由谁', '说明'],
                             [[e(h.get('at')), e(h.get('from')), e(h.get('to')), e(h.get('by')), self.text(h.get('note') or '')]
                              for h in hist if isinstance(h, dict)]) + '</details>')
        return (f'<section class="entry" id="{oid}">{head}<h4>{e(o.get("title"))}</h4>'
                f'<dl>{"".join(dl)}</dl>' + (f'<div class="rels">{"".join(rels)}</div>' if rels else '') + hd + '</section>')

    def value(self, t, k, v):
        spec = SPECIFIC.get(t, {}).get(k)
        if k == 'basis' and isinstance(v, list):
            return '、'.join(self.ref(x) if x in self.objects else e(x) for x in v) or '—'
        if isinstance(spec, tuple) and spec[0] in ('ref', 'reflist'):
            return self.refs(v if isinstance(v, list) else [v])
        if k == 'body' and isinstance(v, str):
            jump = '（<a href="#{}">跳到正文</a>）'.format(e(o_id)) if (o_id := self.body_paths.get(
                posixpath.normpath(v.replace('\\', '/')))) in self.body_units else '（完整内容在设计空间里，读本不收录）'
            return f'<code>{e(v)}</code>{jump}'
        if k == 'unit_order' and isinstance(v, list):
            return self.refs([x for x in v if isinstance(x, str)], typed=False)
        if isinstance(v, bool):
            return '是' if v else '否'
        if isinstance(v, (int, float)):
            return e(v)
        if isinstance(v, str):
            if '\n' in v:  # 多行自由文本（拍板内容等）按块转，列表、段落才不糊成一段
                return '<div class="field-md">' + mdhtml.convert(v, _FieldHooks(self)) + '</div>'
            return self.text(v)
        if isinstance(v, dict):
            return '<br>'.join(f'<span class="muted">{e(FIELD_LABEL.get(kk, kk))}：</span>{self.value(t, kk, vv)}'
                               for kk, vv in v.items()) or '—'
        if isinstance(v, list):
            if all(isinstance(x, (str, int, float, bool)) for x in v):
                return '、'.join(self.value(t, '', x) for x in v) or '—'
            return '<ol>' + ''.join(f'<li>{self.value(t, "", x)}</li>' for x in v) + '</ol>'
        return e(v)

    # ---------- 拼装 ----------

    def build(self):
        for u in self.units:
            txt = self._read(u.get('body') if isinstance(u.get('body'), str) else None)
            for _, oid in (bodymod.refs(txt) if txt else []):
                lst = self.mentions.setdefault(oid, [])
                if u['id'] not in lst:
                    lst.append(u['id'])
        c = self.counts()
        parts = [self.cover(c), self.summary(c), self.panorama(c), self.unit_sections(),
                 self.appendix_decisions(), self.appendix_ledger(), self.appendix_terms(), self.appendix_upstreams()]
        parts.append(self.appendix_entries())
        toc = ''.join(f'<li class="l{lv}"><a href="#{hid}">' + (f'<span class="num">{e(num)}</span>' if num else '') +
                      f'{e(text)}</a></li>' for lv, hid, text, num in self.toc if lv <= 3 and
                      not hid.startswith(('panorama-', 'ledger-', 'terms-', 'upstreams-')))
        title = self.sp.get('title') or '设计空间'
        page = ('<!DOCTYPE html>\n' + NOTICE_LINE + '\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
                f'<title>{e(title)} · 读本</title>\n<style>{CSS}</style>\n</head>\n<body>\n<div class="layout">\n'
                f'<nav class="toc"><details><summary>目录</summary><ul>{toc}</ul></details></nav>\n'
                '<main>\n' + '\n'.join(parts) + '\n</main>\n</div>\n<a class="toplink" href="#top">回到顶部</a>\n'
                f'<script>{JS}</script>\n</body>\n</html>\n')
        page = page.replace('<body>\n', '<body id="top">\n', 1)
        cited = {oid for oid in self.mentions if oid in self.objects}
        info = {'units': len(self.units), 'cited': len(cited), 'entries': len(self.entries),
                'images': self.images, 'missing_images': self.missing, 'cites': self.cites, 'dedup': self.dedup,
                'dedup_by': dict(self.dedup_by)}
        return page, info


class _FieldHooks(mdhtml.Hooks):
    def __init__(self, r):
        self.r = r

    def ref(self, oid, nested=False, after_link=None):
        return self.r.ref(oid) if not nested else e(_short((self.r.objects.get(oid) or {}).get('title') or oid))

    def link(self, url, inner, title=None):
        if url.startswith(('http://', 'https://', 'mailto:')):
            return f'<a href="{e(url)}" target="_blank" rel="noopener">{inner}</a>'
        return f'<span class="local" title="{e("本地路径，读本里打不开：" + url)}">{inner}</span>'

    def image(self, url, alt, title=None):
        return f'<span class="local" title="{e(url)}">［图：{e(alt)}］</span>'

    def mark(self, kind):
        return f'<span class="mark m-{kind}">{kind}</span>'

    def level(self, lv):  # 字段里的标题降到 h5、h6，不带 id，不进目录
        return min(6, lv + 4)


class _BodyHooks(_FieldHooks):
    """单元正文：标题降级并带单元前缀的 id；链接、图片按 02 §19 改写。"""

    def __init__(self, r, unit, rel, text):
        super().__init__(r)
        self.unit, self.rel = unit, rel.replace('\\', '/')
        self.dir = posixpath.dirname(self.rel)
        self.n = 0
        self.slugs = {}
        self.cite_no = {}  # 对象 ID -> 本单元里的角标编号
        for i, (lv, t) in enumerate(mdhtml.headings(text), 1):
            self.slugs.setdefault(_slug(mdhtml.plain(t)), f'{unit["id"]}-h{i}')

    def level(self, lv):
        return min(6, max(4, lv + 2))

    def ref(self, oid, nested=False, after_link=None):
        """依据类与「链接后紧跟、编号对得上」的拍板、事项、对外诉求显示成角标，其余照旧内联标题（02 §19）。"""
        o = self.r.objects.get(oid)
        if nested or o is None:
            return super().ref(oid, nested)
        dedup = o.get('type') in DEDUP_TYPES and after_link is not None and same_number(after_link, o.get('title'))
        if o.get('type') not in CITE_TYPES and not dedup:
            return super().ref(oid, nested)
        n = self.cite_no.setdefault(oid, len(self.cite_no) + 1)
        self.r.cites += 1
        if dedup:
            self.r.dedup += 1
            self.r.dedup_by[o['type']] += 1
        return self.r.cite(oid, n)

    def heading_id(self, level, text):
        self.n += 1
        return f'{self.unit["id"]}-h{self.n}'

    def _resolve(self, url):
        path = url.split('#', 1)[0].split('?', 1)[0]
        from urllib.parse import unquote
        return posixpath.normpath(posixpath.join(self.dir, unquote(path)))

    def link(self, url, inner, title=None):
        if url.startswith(('http://', 'https://', 'mailto:')):
            return f'<a href="{e(url)}" target="_blank" rel="noopener">{inner}</a>'
        if url.startswith('#'):
            hid = self.slugs.get(_slug(url[1:]))
            if hid:
                return f'<a href="#{hid}">{inner}</a>'
            return f'<span class="local" title="{e("本单元里没有这个标题：" + url)}">{inner}</span>'
        target = self._resolve(url)
        oid = self.r.body_paths.get(target)
        if oid:
            o = self.r.objects[oid]
            if oid in self.r.body_units or o.get('type') == 'record':
                if self.r.entries is None and oid not in self.r.body_units:
                    self.r.linked.add(oid)
                tip = f'{TYPE_LABEL.get(o.get("type"))} · {oid}\n{o.get("title") or ""}\n原链接：{url}'
                return f'<a class="ref" href="#{oid}" title="{e(tip)}">{inner}</a>'
        return f'<span class="local" title="{e("本地文件，读本里打不开：" + url)}">{inner}</span>'

    def image(self, url, alt, title=None):
        cap = f'<figcaption>{e(alt)}</figcaption>' if alt else ''
        if url.startswith(('http://', 'https://')):
            return self._missing(url, alt, '远程图片不下载（离线读不到）')
        target = self._resolve(url)
        if target.startswith('..') or posixpath.isabs(target):
            return self._missing(url, alt, '在空间外')
        ext = os.path.splitext(target)[1].lower()
        if ext not in IMAGE_MIME:
            return self._missing(url, alt, '格式不认（只收 png、jpg、gif、webp、svg）')
        p = os.path.join(self.r.space.root, *target.split('/'))
        if not os.path.isfile(p):
            return self._missing(url, alt, '文件不存在')
        with open(p, 'rb') as f:
            data = base64.b64encode(f.read()).decode('ascii')
        self.r.images += 1
        return f'<figure><img src="data:{IMAGE_MIME[ext]};base64,{data}" alt="{e(alt)}">{cap}</figure>'

    def _missing(self, url, alt, why):
        self.r.missing.append({'unit': self.unit['id'], 'body': self.rel, 'path': url, 'reason': why})
        return (f'<figure class="missing-img">图片未内嵌（{e(why)}）：{e(alt) or "（无替代文字）"}'
                f'<br><code>{e(url)}</code></figure>')


def _slug(text):
    return ''.join(ch for ch in text.strip().lower().replace(' ', '-') if ch.isalnum() or ch in '-_')


def build(space):
    return Reader(space).build()


def write(space, out=None):
    """生成并落盘读本。out 为 None 时写 views/reader.html；内容不变不重写。返回回执 dict。"""
    page, info = build(space)
    root = os.path.realpath(space.root)
    if out is None:
        p = os.path.join(space.root, *READER_FILE.split('/'))
        shown = READER_FILE
    else:
        p = os.path.abspath(out)
        rp = os.path.realpath(p)
        inside = rp == root or rp.startswith(root.rstrip(os.sep) + os.sep)
        if inside and rp != os.path.realpath(os.path.join(space.root, *READER_FILE.split('/'))):
            raise DDError([problem('READER_OUT_IN_SPACE', out,
                                   '读本只能写到空间外，或空间里的 views/reader.html；不要写进 design/、records/ 等目录')])
        shown = p
    os.makedirs(os.path.dirname(p), exist_ok=True)
    data = page.encode('utf-8')
    written = True
    try:
        with open(p, 'rb') as f:
            written = f.read() != data
    except OSError:
        pass
    if written:
        tmp = p + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, p)
    return dict(info, file=shown, written=written, bytes=len(data), chars=len(page))


def warnings_of(r):
    """render / reader 命令的回执警告（自动渲染不报）。"""
    out = [problem('READER_IMAGE_MISSING', m['body'], f'图片 {m["path"]} 没有内嵌：{m["reason"]}；读本里显示为占位块')
           for m in r['missing_images']]
    if r['bytes'] > MAX_BYTES:
        out.append(problem('READER_TOO_LARGE', r['file'], f'{r["bytes"]} 字节，超过 20 MB，钉钉、邮件可能传不上；'
                                                          '考虑压缩正文里的图片'))
    return out


def stale_warnings(space):
    """check 用：views/reader.html 存在且与按当前数据重新生成的结果字节不同时给 READER_STALE；不存在不报。"""
    p = os.path.join(space.root, *READER_FILE.split('/'))
    if not os.path.isfile(p):
        return []
    try:
        page, _ = build(space)
    except Exception as ex:  # noqa: BLE001  生成不了也说明读本没法更新，给可见的警告
        return [problem('READER_FAILED', READER_FILE, f'检查读本是否落后时生成失败：{type(ex).__name__}: {ex}')]
    with open(p, 'rb') as f:
        if f.read() == page.encode('utf-8'):
            return []
    return [problem('READER_STALE', READER_FILE, '读本落后于当前数据或正文（与重新生成的结果不同）；'
                                                 '跑 dd.py render 或 dd.py reader 更新')]


def text_of(r):
    return (f'读本：{r["file"]}（{"已重写" if r["written"] else "未变"}；{r["bytes"]} 字节，{r["chars"]} 字符；'
            f'单元 {r["units"]} 个，正文引用对象 {r["cited"]} 个，附录条目 {r["entries"]} 个，'
            f'内嵌图片 {r["images"]} 张，缺图 {len(r["missing_images"])} 处，角标 {r["cites"]} 处（同编号去重 {r["dedup"]} 处：拍板 {r["dedup_by"]["decision"]}、'
            f'事项 {r["dedup_by"]["issue"]}、诉求 {r["dedup_by"]["request"]}））')
