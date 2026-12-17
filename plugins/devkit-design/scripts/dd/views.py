"""render：按 02 §6 生成 views/ 下的 md 视图：七个固定文件，加 views/upstream/ 下一个上游一份（0.8.1，Q2a）。

确定性：只读数据与正文，不读当前时刻；对象按 created、同刻按 ID 排序；
内容不变的文件不重写。同样的数据 render 两次，字节相同。
因此视图不判「是否到期」（那要看当前时刻），只按最晚时点列出未结的时钟项；实时到期用 clock / brief。

视图里的对象一律写成「标题(ID)」并链到条目：设计单元、过程记录链到正文，设计空间链到 space.json，
其余链到 data/<type>/<ID>.json。链接是相对视图文件所在目录的路径（views/ 或 views/upstream/）。
"""
import json
import os
import posixpath
from datetime import timezone

from . import analysis
from .graph import _EPOCH as EPOCH, Graph, disposition, is_closed, sorted_objs, status
from .schema import MACHINES, MATURITY, PROVISIONAL, TYPE_LABEL

NOTICE = '本文件由脚本生成，勿手改；改数据后重新生成'  # 逐字固定，hook 与测试按原文匹配
# 固定文件（相对 views/）。上游视图另按上游个数生成 upstream/<上游ID>.md，未挂上游的事实进 upstream/unattached.md。
# 单元汇总视图另按单元个数生成 units/<单元正文同名>.md，加 units/未归属.md（0.12.0，07 §21 Q4-a）；
# 看板 board.html 由 render 另行生成（不进 build，export 不带）。
VIEW_FILES = ['README.md', 'units.md', 'decisions.md', 'ledger.md', 'upstream/README.md',
              'coverage.md', 'handoffs.md', 'terms.md']
UPSTREAM_DIR = 'upstream'
UNATTACHED = 'unattached.md'  # 与 ID 格式（两位大写前缀-四位字符）不会撞名
UNITS_DIR = 'units'
BOARD_HTML = 'board.html'
LEGACY_FILES = ['upstream.md']  # 0.8.0 及以前的单文件上游视图，render 时删除
LEGACY_HTML = ['reader.html']  # 0.8.1 的脚本读本，0.9.0 起不再生成（06 §6），render 时删除
WARN_CHARS, MAX_CHARS = 20000, 35000  # 文档组织规范：超 2 万提醒拆，超 3.5 万必须拆（按字符计）
NONE = '（无）'
LEDGER_TYPES = ['issue', 'assumption', 'mismatch', 'request', 'workaround']


# 素材包（doc-pack）导出时置 True：表格里的对象、数组写成可读文字，不塞 JSON 原文（06 §5）。
# 缺省 False，render 与 dd export 的字节不变。
READABLE = {'on': False}


def readable(v):
    """对象写成「键：值；键：值」，嵌套对象加括号；数组：标量用顿号连，对象逐项编号。"""
    if isinstance(v, dict):
        return '；'.join(f'{k}：' + (f'（{readable(x)}）' if isinstance(x, (dict, list)) and x else readable(x))
                        for k, x in sorted(v.items())) or '（空）'
    if isinstance(v, list):
        if all(not isinstance(x, (dict, list)) for x in v):
            return '、'.join(readable(x) for x in v) or '（空）'
        return '；'.join(f'{i}) {readable(x)}' for i, x in enumerate(v, 1))
    if isinstance(v, bool):
        return '是' if v else '否'
    return '—' if v is None else str(v)


def esc(s):
    if s is None:
        return ''
    if not isinstance(s, str):
        s = readable(s) if READABLE['on'] and isinstance(s, (dict, list, bool)) else json.dumps(s, ensure_ascii=False, sort_keys=True)
    return (s.replace('\\', '\\\\').replace('|', '\\|').replace('[', '\\[').replace(']', '\\]')
            .replace('\r', ' ').replace('\n', ' '))


def target(o, root=None, base='views'):
    """相对 base（视图文件所在目录，相对空间根）的链接目标。单元、过程记录的正文文件存在时链正文，
    交接包的 md 存在时链 md，否则链数据 JSON（免得出死链）。"""
    t, b = o.get('type'), o.get('body')
    hmd = f'handoffs/{o.get("id")}.md'
    if t == 'space':
        p = 'space.json'
    elif t == 'handoff' and root is not None and os.path.isfile(os.path.join(root, hmd)):
        p = hmd
    elif t in ('unit', 'record') and isinstance(b, str) and b and \
            (root is None or os.path.isfile(os.path.join(root, b))):
        p = b
    else:
        p = f'data/{t}/{o.get("id")}.json'
    return posixpath.relpath(p.replace('\\', '/'), base)


class Ctx:
    """targeter(对象, base) -> 相对 base 的链接目标；base 是当前视图文件所在目录（相对空间根，如 views、
    views/upstream）。缺省用 target（链 data JSON 与正文），export 换成链导出的 md。"""

    def __init__(self, space, targeter=None, base='views', g=None, has_board=None):
        self.space = space
        # 看板 board.html 只在 render 落盘时生成；export 换了 targeter，导出目录里没有它，视图里就不写它的链接
        self.has_board = targeter is None if has_board is None else has_board
        self.objects = space.objects
        self.g = g or Graph(space)
        self.base = base
        self.raw_targeter = targeter or (lambda o, b: target(o, space.root, b))
        self.targeter = lambda o: self.raw_targeter(o, self.base)

    def at(self, base):
        """同一份数据、换一个所在目录的 Ctx（子目录里的视图用）。"""
        return Ctx(self.space, self.raw_targeter, base, self.g, self.has_board)

    def link(self, oid):
        o = self.objects.get(oid)
        if o is None:
            return f'不存在({esc(oid)})'
        # <...> 包住目标：路径里的空格、括号不会截断链接
        return f'[{esc(o.get("title"))}({esc(oid)})](<{self.targeter(o)}>)'

    def links(self, ids):
        return '、'.join(self.link(x) for x in ids) if ids else '—'

    def of_type(self, t):
        return sorted_objs(o for o in self.objects.values() if o.get('type') == t)


def table(headers, rows):
    if not rows:
        return [NONE]
    out = ['| ' + ' | '.join(headers) + ' |', '|' + '---|' * len(headers)]
    for r in rows:
        out.append('| ' + ' | '.join(c if c not in (None, '') else '—' for c in r) + ' |')
    return out


def page(title, body):
    lines = [NOTICE, '', f'# {title}', ''] + body
    while lines and lines[-1] == '':
        lines.pop()
    return '\n'.join(lines) + '\n'


# ---------- 各视图 ----------

def _clock_rows(c):
    items = []
    for o in c.objects.values():
        ck = o.get('clock')
        if not isinstance(ck, dict) or is_closed(o):
            continue
        due = analysis.deadline_dt(ck.get('deadline'), timezone.utc) if 'deadline' in ck else None
        items.append(((0, due, o['id']) if due else (1, o['id']), o, ck))
    items.sort(key=lambda x: x[0])
    return [[c.link(o['id']), TYPE_LABEL.get(o.get('type'), ''), esc(status(o)),
             esc(ck.get('deadline')), esc(ck.get('trigger')), esc(ck.get('on_expire'))]
            for _, o, ck in items]


def view_readme(c):
    sp = c.space.space_obj or {}
    body = ['## 目标与类型', '']
    if sp:
        body.append(f'- 空间：{c.link(sp.get("id"))}')
    for k, name in (('kind', '类型'), ('goal', '目标'), ('owner', '负责人'),
                    ('answer_user', '答案使用者'), ('budget', '投入上限')):
        body.append(f'- {name}：{esc(sp.get(k)) or "—"}')
    body += ['', '## 单元状态', '']
    units = c.of_type('unit')
    rows = [[s, str(sum(1 for u in units if status(u) == s))] for s in MACHINES['unit']['states']]
    body += table(['状态', '单元数'], rows) + ['', '逐个单元见 [units.md](units.md)。', '']
    body += ['## 其他视图', '',
             '- [units.md](units.md)：设计单元（总表，逐个单元的汇总视图在 [units/](units/) 下，不挂单元的对象见 '
             '[units/未归属.md](<units/未归属.md>)）']
    if c.has_board:
        body.append('- [board.html](board.html)：单元看板（依赖图与卡点表，浏览器打开）')
    body += ['- [decisions.md](decisions.md)：拍板',
             '- [ledger.md](ledger.md)：台账', '- [upstream/README.md](upstream/README.md)：上游与事实层（一个上游一份）',
             '- [coverage.md](coverage.md)：需求覆盖', '- [handoffs.md](handoffs.md)：交接包',
             '- [terms.md](terms.md)：术语对照', '']
    body += ['## 时钟项', '',
             '未结对象上的决策时钟，按最晚时点排序。本视图不判是否到期（那要看当前时刻）；'
             '到期与临近到期以 `dd.py clock` 或 `dd.py brief` 为准。', '']
    body += table(['对象', '类型', '状态', '最晚时点', '触发信号', '到期后'], _clock_rows(c)) + ['']
    body += ['## 阻塞与失效假设', '', '### 未处置的阻塞', '']
    lev = analysis.leverage(c.space, c.g)
    body += table(['阻塞方', '类型', '阻塞的单元数（直接加间接）', '直接阻塞的单元', '间接阻塞的单元'],
                  [[c.link(x['id']), TYPE_LABEL.get(x['type'], ''), str(x['count']), c.links(x['blocks']),
                    c.links(x['indirect'])]
                   for x in lev]) + ['']
    st = analysis.stale(c.space, c.g)
    body += ['### 失效假设', '']
    body += table(['关键假设', '状态', '仍依赖它的对象'],
                  [[c.link(x['id']), esc(x['status']), c.links(x['dependents'])]
                   for x in analysis.invalid_assumptions(c.space, st)]) + ['']
    body += ['### 过时与错误', '', '逐条明细用 `dd.py stale` 查看。', '']
    body += table(['类别', '条数'], [[k, str(st['counts'][code])] for code, k in analysis.STALE_KINDS]) + ['']
    body += ['## 最近变化', '', '按状态流转记录（history）倒序，最多 10 条。', '']
    body += table(['时刻', '对象', '流转', '由谁', '说明'],
                  [[esc(x['at']), c.link(x['id']), f'{esc(x["from"])} → {esc(x["to"])}', esc(x['by']), esc(x['note'])]
                   for x in analysis.recent_changes(c.space, 10)])
    title = f'{esc(sp.get("title"))}({esc(sp.get("id"))}) 空间总览' if sp else '空间总览'
    return page(title, body)


def view_units(c):
    from . import board
    files = board.unit_files(c.space)
    rows = []
    for u in c.of_type('unit'):
        covers = [e.dst for e in c.g.out_.get(u['id'], []) if e.rel == 'covers']
        blockers = analysis.unresolved_blockers(c.space, c.g, u['id'])
        rows.append([c.link(u['id']), esc(status(u)), esc(u.get('owner')), esc(u.get('handoff_tier')),
                     str(len(covers)), str(len(blockers)), f'[汇总](<units/{files[u["id"]]}>)'])
    return page('设计单元', ['阻塞数只算未处置的阻塞方；「单元视图」是该单元的汇总（依据、指向它的对象、依赖、卡点链）。', ''] +
                table(['单元', '状态', '负责人', '交接档位', '承接需求数', '阻塞数', '单元视图'], rows))


def view_decisions(c):
    rows, prov = [], []
    deps = {x['id']: x['units'] for x in analysis.provisional_decisions(c.space, c.g)}
    for d in c.of_type('decision'):
        fixes = [e.dst for e in c.g.out_.get(d['id'], []) if e.rel == 'corrects']
        fixed_by = sorted(e.src for e in c.g.in_.get(d['id'], []) if e.rel == 'corrects')
        if status(d) == PROVISIONAL:
            a = d.get('advice') if isinstance(d.get('advice'), dict) else {}
            prov.append([c.link(d['id']), esc(d.get('decider')), esc(a.get('source')), esc(a.get('confidence')),
                         esc(a.get('rationale')), c.links(deps.get(d['id'], []))])
            continue
        rows.append([c.link(d['id']), esc(status(d)), esc(d.get('decider')), c.links(fixes),
                     c.links(fixed_by), esc(d.get('delegate'))])
    head = ['拍板', '状态', '拍板人', '修正了', '被谁修正', '下放']
    if not prov:
        return page('拍板', table(head, rows))
    body = [f'## AI 暂定拍板（{len(prov)}，待负责人确认或推翻）', '',
            '全自动档下 AI 按强模型建议先落的拍板。交接门禁在它们被处置前不放行依赖它们的单元。'
            '确认：`dd confirm <ID> --decider <负责人>`；推翻：新拍板 `corrects` 它，或 move 已撤题。', '']
    body += table(['拍板', '暂记 decider', '建议来源', '置信度', '理由摘要', '依赖它的单元'], prov) + ['']
    body += ['## 其他拍板', ''] + table(head, rows)
    return page('拍板', body)


def ledger_point_text(o):
    """台账一行的「要点」纯文本（未转义）。"""
    t = o.get('type')
    if t == 'issue':
        parts = [f'grade={o.get("grade")}' if o.get('grade') else '', f'exit={o.get("exit")}' if o.get('exit') else '',
                 f'默认：{o["default_value"]}' if o.get('default_value') else '',
                 f'等：{o["awaiting"]}' if o.get('awaiting') else '']
    elif t == 'assumption':
        parts = ['阻塞型' if o.get('blocking') is True else '非阻塞型', o.get('condition') or '']
    elif t == 'mismatch':
        parts = [f'暂按：{o["interim"]}' if o.get('interim') else '',
                 f'欠：{"、".join(o["owed"])}' if isinstance(o.get('owed'), list) and o['owed'] else '']
    elif t == 'request':
        parts = [f'对象：{o["target"]}' if o.get('target') else '', f'结果：{o["outcome"]}' if o.get('outcome') else '']
    else:
        parts = [f'退出条件：{o["exit_condition"]}' if o.get('exit_condition') else '']
    return '；'.join(p for p in parts if p)


def _ledger_point(o):
    return esc(ledger_point_text(o))


def view_ledger(c):
    body = ['事项、关键假设按状态分组；错位、对外诉求没有状态机，按可选字段推出的处置情况分组；'
            '临时绕行不分组。', '']
    for t in LEDGER_TYPES:
        objs = c.of_type(t)
        body += [f'## {TYPE_LABEL[t]}', '']
        if not objs:
            body += [NONE, '']
            continue
        groups = {}
        for o in objs:
            key = status(o) if t in MACHINES else (disposition(o) or '全部')
            groups.setdefault(key, []).append(o)
        order = MACHINES[t]['states'] if t in MACHINES else sorted(groups)
        for key in order + sorted(k for k in groups if k not in order):
            if key not in groups:
                continue
            body += [f'### {esc(key)}（{len(groups[key])}）', '']
            body += table(['条目', '负责人', '要点', '最晚时点'],
                          [[c.link(o['id']), esc(o.get('owner')), _ledger_point(o),
                            esc((o.get('clock') or {}).get('deadline') if isinstance(o.get('clock'), dict) else None)]
                           for o in groups[key]]) + ['']
    return page('台账', body)


def _latest_snap(c, uid):
    mine = [s for s in c.of_type('snapshot') if s.get('upstream') == uid]
    latest = max(mine, key=lambda s: (analysis._snap_time(s) or EPOCH, s['id'])) if mine else None
    return mine, latest


def _maturity_counts(facts):
    parts = []
    for m in MATURITY + [None]:
        n = sum(1 for f in facts if (f.get('maturity') == m if m else f.get('maturity') not in MATURITY))
        if n:
            parts.append(f'{m or "未标成熟度"} {n}')
    return '、'.join(parts) or '—'


def upstream_views(c):
    """views/upstream/ 下的文件：README.md 索引 + 一个上游一份 <上游ID>.md + 有未挂上游的事实时 unattached.md。
    c 的 base 须为 views/upstream。返回 {相对 views/ 的路径: 内容}。"""
    out = {}
    facts = c.of_type('fact')
    ups = c.of_type('upstream')
    rows = []
    for u in ups:
        mine, latest = _latest_snap(c, u['id'])
        mf = [f for f in facts if f.get('upstream') == u['id']]
        fn = f'{u["id"]}.md'
        latest_txt = c.link(latest['id']) + '（' + esc(latest.get('version')) + '，' + esc(latest.get('taken_at')) + '）' \
            if latest else '—'
        body = ['返回 [上游索引](README.md)。', '',
                f'- 上游：{c.link(u["id"])}',
                f'- 关系：{esc(u.get("relation")) or "—"}',
                f'- 位置：{esc(u.get("location")) or "—"}',
                f'- 最新快照：{latest_txt}',
                f'- 快照数：{len(mine)}', ''] + _facts(c, mf)
        out[f'{UPSTREAM_DIR}/{fn}'] = page(f'上游 {esc(u.get("title"))}({esc(u["id"])})', body)
        rows.append([c.link(u['id']), f'[{fn}]({fn})', esc(u.get('relation')), latest_txt, str(len(mine)),
                     str(len(mf)), _maturity_counts(mf)])
    loose = [f for f in facts if f.get('upstream') not in {u['id'] for u in ups}]
    if loose:
        out[f'{UPSTREAM_DIR}/{UNATTACHED}'] = page('未挂上游的事实', ['返回 [上游索引](README.md)。', ''] + _facts(c, loose))
        rows.append(['未挂上游的事实', f'[{UNATTACHED}]({UNATTACHED})', '—', '—', '—', str(len(loose)),
                     _maturity_counts(loose)])
    index = ['一个上游一份文件，文件名是上游 ID；事实按成熟度分组写在各自的文件里。', '']
    index += table(['上游', '视图', '关系', '最新快照', '快照数', '事实数', '按成熟度'], rows)
    out[f'{UPSTREAM_DIR}/README.md'] = page('上游与事实层', index)
    return out


def _snap_cell(c, f):
    """快照列：快照链接，写了 snapshot_file 时后接文件路径。"""
    if not isinstance(f.get('snapshot'), str):
        return '—'
    sf = f.get('snapshot_file')
    return c.link(f['snapshot']) + (f' · {esc(sf)}' if isinstance(sf, str) else '')


def _facts(c, facts):
    out = []
    if not facts:
        return ['事实：' + NONE, '']
    for m in MATURITY + [None]:
        grp = [f for f in facts if f.get('maturity') == m] if m else \
              [f for f in facts if f.get('maturity') not in MATURITY]
        if not grp:
            continue
        out += [f'### 事实 · {m or "未标成熟度"}（{len(grp)}）', '']
        out += table(['事实', '坐标', '印证程度', '核实于', '快照'],
                     [[c.link(f['id']), esc(f.get('coordinate')), esc(f.get('confidence')),
                       esc(f.get('verified_at')), _snap_cell(c, f)]
                      for f in grp]) + ['']
    return out


def view_coverage(c):
    cov = analysis.coverage(c.space, c.g)
    s = cov['summary']
    body = [f'有效需求 {s["active"]} 条，已有单元承接 {s["covered"]} 条。', '']
    rows = []
    for r in cov['requirements']:
        st = ('已撤回，仍有单元承接' if r['units'] else '已撤回') if r['withdrawn'] else \
             ('已覆盖' if r['units'] else '缺口')
        rows.append([c.link(r['id']), c.links(r['units']), st])
    body += table(['需求', '承接单元', '覆盖情况'], rows) + ['', '## 缺口', '']
    gaps = cov['gaps']
    for name, key in (('没有单元承接的需求', 'uncovered'), ('已撤回但仍有单元承接的需求', 'withdrawn_but_covered'),
                      ('没有需求来源的单元', 'units_without_requirement')):
        body.append(f'- {name}：{c.links(gaps[key]) if gaps[key] else NONE}')
    return page('需求覆盖', body)


def view_handoffs(c):
    rows = []
    for h in c.of_type('handoff'):
        sup = [e.dst for e in c.g.out_.get(h['id'], []) if e.rel == 'supersedes']
        by = sorted(e.src for e in c.g.in_.get(h['id'], []) if e.rel == 'supersedes')
        units = h.get('units') if isinstance(h.get('units'), list) else []
        back = [u for u in units if status(c.objects.get(u, {})) != '已交接']
        state = '已被取代' if by else ('待更换（有单元已退回）' if back else '现行')
        rows.append([c.link(h['id']), esc(h.get('version')), state, c.links(units), c.links(sup), c.links(by),
                     esc(h.get('diff_summary'))])
    return page('交接包', ['现行状态：被别的交接包 supersedes 的为已被取代；现行版里有单元不再是已交接的为待更换（问42）。', ''] +
                table(['交接包', '版本', '现行状态', '单元', '取代', '被取代', '差异摘要'], rows))


def view_terms(c):
    rows = [[c.link(t['id']), esc(t.get('ours')), esc(t.get('product')), esc(t.get('platform')),
             esc(t.get('renamed_from'))] for t in c.of_type('term')]
    return page('术语对照', table(['术语', '本组', '产品', '平台', '曾用名'], rows))


BUILDERS = {
    'README.md': view_readme, 'units.md': view_units, 'decisions.md': view_decisions,
    'ledger.md': view_ledger, 'coverage.md': view_coverage,
    'handoffs.md': view_handoffs, 'terms.md': view_terms,
}


def build(space, targeter=None):
    """{相对 views/ 的路径: 内容}，不落盘。targeter(对象, base) 见 Ctx。"""
    c = Ctx(space, targeter)
    out = {name: BUILDERS[name](c) for name in VIEW_FILES if name in BUILDERS}
    out.update(upstream_views(c.at('views/' + UPSTREAM_DIR)))
    from . import unitviews
    out.update(unitviews.build(c))
    return dict(sorted(out.items()))


def oversize(files):
    """{路径: 内容} 里超过 WARN_CHARS 字符的文件，按字符数（Python len）判。"""
    return [{'file': name, 'chars': len(text), 'level': '必须拆' if len(text) > MAX_CHARS else '提醒拆'}
            for name, text in sorted(files.items()) if len(text) > WARN_CHARS]


def _generated(p):
    try:
        with open(p, encoding='utf-8') as f:
            return f.readline().rstrip('\n') == NOTICE
    except (OSError, UnicodeDecodeError):
        return False


def _generated_html(p):
    """0.8.1 读本的第 2 行逐字是 <!-- 生成提示 -->；只认这一种，手写的 HTML 不删。"""
    try:
        with open(p, encoding='utf-8') as f:
            f.readline()
            return f.readline().rstrip('\n') == f'<!-- {NOTICE} -->'
    except (OSError, UnicodeDecodeError):
        return False


def render(space):
    """生成并落盘；删掉不再生成的旧视图（首行是生成提示的才删）。
    返回 {'written': [...], 'unchanged': [...], 'removed': [...], 'oversize': [...]}，路径以 views/ 开头。"""
    d = os.path.join(space.root, 'views')
    os.makedirs(d, exist_ok=True)
    files = build(space)
    from . import board
    extra = {BOARD_HTML: board.render_html(space)}
    written, same, removed = [], [], []
    for name, text in {**files, **extra}.items():
        p = os.path.join(d, *name.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = text.encode('utf-8')
        try:
            with open(p, 'rb') as f:
                if f.read() == data:
                    same.append('views/' + name)
                    continue
        except OSError:
            pass
        tmp = p + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, p)
        written.append('views/' + name)
    stale = list(LEGACY_FILES)
    ud = os.path.join(d, UPSTREAM_DIR)
    if os.path.isdir(ud):
        stale += [f'{UPSTREAM_DIR}/{fn}' for fn in sorted(os.listdir(ud)) if fn.endswith('.md')]
    sd = os.path.join(d, UNITS_DIR)
    if os.path.isdir(sd):  # 改名或删了单元后，units/ 下留下的旧单元视图
        stale += [f'{UNITS_DIR}/{fn}' for fn in sorted(os.listdir(sd)) if fn.endswith('.md')]
    for name in stale:
        p = os.path.join(d, *name.split('/'))
        if name not in files and os.path.isfile(p) and _generated(p):
            os.remove(p)
            removed.append('views/' + name)
    for name in LEGACY_HTML:
        p = os.path.join(d, name)
        if os.path.isfile(p) and _generated_html(p):
            os.remove(p)
            removed.append('views/' + name)
    return {'written': written, 'unchanged': same, 'removed': removed,
            'oversize': [dict(x, file='views/' + x['file']) for x in oversize(files)]}
