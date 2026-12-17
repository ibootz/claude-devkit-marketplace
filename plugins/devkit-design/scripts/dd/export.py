"""export：把整个设计空间导出成不装插件也读得懂的普通 md 目录（问61「迁出时整体导出成普通 md」）。

导出目录结构：
    <输出目录>/
    ├── README.md            总览：空间字段、各类对象计数、目录说明、字段与标记的读法
    ├── objects/<type>.md    每类对象一份，每个对象一节：字段表、引用、被引用、状态流水
    ├── design/…             设计单元正文，[[ID]] 改写成指向 objects/ 的普通链接
    ├── records/…            过程记录正文，同上
    ├── handoffs/…           交接包 md 原样复制（本来就是自足 md）
    └── views/…              视图（含 views/upstream/ 一个上游一份），链接改指导出目录里的 md

确定性：不写导出时刻，排序同 render；同样的数据导出两次字节相同，导出结果可直接 diff。
不导出快照内容（问67「快照内容不复制进其他仓库」）：快照只列元数据与扫描结果。
"""
import json
import os
import shutil

from . import body as bodymod
from . import views
from .graph import Graph, sorted_objs
from .schema import BODY_DIR, LEGACY_FIELDS, PREFIX, SPECIFIC, TYPE_LABEL, TYPES
from .ops import DDError
from .validate import problem

EXPORT_MARK = '本目录由设计空间工具 dd.py export 生成，可直接阅读，不需要任何插件。'

REL_LABEL = {
    'covers': '承接需求', 'relies_on': '依赖事实', 'assumes': '依赖假设', 'decided_by': '内容由拍板定',
    'binds': '约束单元', 'blocks': '阻塞', 'corrects': '修正', 'amends': '补充或更正', 'supersedes': '取代',
    'absorbed_into': '结论吸收到', 'raises': '冒出', 'about': '关联', 'basis': '依据', 'mentions': '正文提到',
    'conditions': '有条件交接三项涉及',
}
FIELD_LABEL = {
    'status': '状态', 'owner': '负责人', 'created': '创建于', 'updated': '更新于', 'basis': '依据',
    'strength': '断言强度', 'clock': '决策时钟（最晚时点 deadline / 触发信号 trigger / 到期后 on_expire）',
    'kind': '类型', 'goal': '目标', 'answer_user': '答案使用者', 'terms': '术语对照',
    'unit_order': '单元成文顺序', 'link_roots': '连带改链接的空间外目录',
    'relation': '关系类型', 'authority': '按主题的权威顺序', 'maturity_rules': '成熟度识别规则', 'location': '位置',
    'upstream': '上游', 'version': '版本', 'taken_at': '快照时刻', 'path': '快照路径', 'scan': '脱敏扫描结果',
    'coordinate': '坐标', 'verify_method': '核实方式', 'confidence': '印证程度', 'maturity': '成熟度',
    'verified_at': '核实于', 'snapshot': '快照', 'snapshot_file': '快照内文件', 'withdrawn': '已撤回', 'body': '正文', 'parent': '上级单元',
    'split_from': '拆自', 'handoff_tier': '交接档位',
    'gate_judgments': '门禁人判记录（条件号 → 结论 result / 判定人 by / 理由 note / 判于 at）',
    'conditions': '有条件交接三项（事实 fact / 使用限制 limit / 重核时点 recheck_at / 失败退路 fallback）', 'scope': '范围', 'level': '级别', 'producer': '提供方',
    'consumer': '使用方', 'examples': '正反例', 'frozen': '已冻结', 'grade': '分级', 'exit': '出口',
    'default_value': '默认取值', 'awaiting': '等的信号', 'decider': '拍板人', 'content': '内容',
    'delegate': '下放', 'reopen_when': '重开条件', 'condition': '条件', 'verify_by': '验证方式',
    'blocking': '阻塞型', 'parties': '各方能决定什么', 'interim': '暂按', 'owed': '还欠谁确认',
    'target': '对象', 'sent': '已发出', 'reply': '答复', 'outcome': '结果', 'landed': '已落地',
    'breaks': '突破到哪层', 'risk_owner': '风险负责人', 'exit_condition': '退出条件', 'return_to': '回到',
    'units': '单元', 'baseline': '上游基线', 'left_to_impl': '留给实施期', 'diff_summary': '差异摘要',
    'unit_conditions': '有条件单元的三项快照',
    'ours': '本组叫法', 'product': '产品叫法', 'platform': '平台叫法', 'renamed_from': '曾用名',
}
SKIP_FIELDS = {'schema', 'id', 'type', 'title', 'refs', 'history'}


ExportError = DDError  # 与写命令同一种拒绝，cli 统一处理


def _obj_file(o):
    return f'objects/{o["type"]}.md'


class Linker:
    """生成导出目录内的相对链接。base：当前文件所在目录（相对导出根，/ 分隔）。"""

    def __init__(self, space):
        self.space = space
        self.objects = space.objects

    def target(self, o, base):
        t = o.get('type')
        if t == 'space':
            p = 'README.md'
        elif t in BODY_DIR and isinstance(o.get('body'), str) and \
                os.path.isfile(os.path.join(self.space.root, o['body'])):
            p = o['body'].replace('\\', '/')
        elif t == 'handoff' and os.path.isfile(os.path.join(self.space.root, 'handoffs', o['id'] + '.md')):
            p = f'handoffs/{o["id"]}.md'
        else:
            p = _obj_file(o) + '#' + o['id']
        return os.path.relpath(p.split('#')[0], base or '.').replace(os.sep, '/') + \
            ('#' + p.split('#')[1] if '#' in p else '')

    def entry(self, oid, base):
        """链到对象在 objects/ 里的那一节（不链正文）。"""
        o = self.objects.get(oid)
        if o is None:
            return f'不存在({views.esc(oid)})'
        p = 'README.md' if o.get('type') == 'space' else _obj_file(o)
        rel = os.path.relpath(p, base or '.').replace(os.sep, '/')
        anchor = '' if o.get('type') == 'space' else '#' + oid
        return f'[{views.esc(o.get("title"))}({oid})](<{rel}{anchor}>)'

    def plain(self, oid, base):
        o = self.objects.get(oid)
        if o is None:
            return f'不存在({oid})'
        return f'[{views.esc(o.get("title"))}({oid})](<{self.target(o, base)}>)'


def _val(lk, type_, k, v, base):
    spec = SPECIFIC.get(type_, {}).get(k)
    is_ref = isinstance(spec, tuple) and spec[0] in ('ref', 'reflist')
    if k == 'basis' and isinstance(v, list):
        return '、'.join(lk.entry(x, base) if x in lk.objects else views.esc(x) for x in v) or '—'
    if is_ref:
        vals = v if isinstance(v, list) else [v]
        return '、'.join(lk.entry(x, base) for x in vals) or '—'
    if k == 'body' and isinstance(v, str):
        if os.path.isfile(os.path.join(lk.space.root, v)):
            return f'[{views.esc(v)}](<{os.path.relpath(v, base).replace(os.sep, "/")}>)'
        return views.esc(v) + '（文件不存在）'
    if isinstance(v, bool):
        return '是' if v else '否'
    if isinstance(v, (dict, list)) and views.READABLE['on']:
        return views.esc(views.readable(v))
    if isinstance(v, (dict, list)):
        return '`' + json.dumps(v, ensure_ascii=False, sort_keys=True).replace('`', "'").replace('|', '\\|') + '`'
    return views.esc(v)


def object_section(lk, g, o, base):
    oid = o['id']
    L = [f'<a id="{oid}"></a>', '', f'## {views.esc(o.get("title"))}({oid})', '']
    rows = [[f'{FIELD_LABEL.get(k, k)}（{k}）', _val(lk, o['type'], k, o[k], base)]
            for k in sorted(o) if k not in SKIP_FIELDS and k not in LEGACY_FIELDS.get(o['type'], ())]
    L += views.table(['字段', '值'], rows) + ['']
    outs = [e for e in g.out_.get(oid, []) if e.via == 'refs' or e.rel in ('basis', 'mentions')]
    if outs:
        L += ['引用：', '']
        seen = set()
        for e in sorted(outs, key=lambda e: (e.rel, e.dst)):
            if (e.rel, e.dst) in seen:
                continue
            seen.add((e.rel, e.dst))
            note = next((r.get('note') for r in o.get('refs', []) if r.get('rel') == e.rel and r.get('to') == e.dst
                         and r.get('note')), None)
            L.append(f'- {REL_LABEL.get(e.rel, e.rel)}（{e.rel}）→ {lk.entry(e.dst, base)}' +
                     (f'：{views.esc(note)}' if note else ''))
        L.append('')
    ins = sorted({(e.rel, e.src) for e in g.in_.get(oid, [])})
    if ins:
        L += ['被引用：', '']
        L += [f'- {lk.entry(src, base)} {REL_LABEL.get(rel, rel)}（{rel}）→ 本条' for rel, src in ins]
        L.append('')
    hist = o.get('history') if isinstance(o.get('history'), list) else []
    if hist:
        L += ['状态流水：', '']
        L += views.table(['时刻', '从', '到', '由谁', '说明'],
                         [[views.esc(h.get('at')), views.esc(h.get('from')), views.esc(h.get('to')),
                           views.esc(h.get('by')), views.esc(h.get('note'))] for h in hist]) + ['']
    return L


def build(space):
    """导出内容：相对路径 -> 文本。不落盘。"""
    lk = Linker(space)
    g = Graph(space)
    out = {}
    objs = sorted_objs(space.objects.values())
    sp = space.space_obj or {}
    counts = {t: sum(1 for o in objs if o.get('type') == t) for t in TYPES if t != 'space'}

    for t in TYPES:
        if t == 'space' or not counts[t]:
            continue
        L = [EXPORT_MARK, '', f'# {TYPE_LABEL[t]}（{t}）', '', f'共 {counts[t]} 个，按创建时刻排序。', '']
        for o in objs:
            if o.get('type') == t:
                L += object_section(lk, g, o, 'objects')
        out[f'objects/{t}.md'] = '\n'.join(L).rstrip('\n') + '\n'

    for o in objs:
        if o.get('type') not in BODY_DIR or not isinstance(o.get('body'), str):
            continue
        p = os.path.join(space.root, o['body'])
        if not os.path.isfile(p):
            continue
        rel = o['body'].replace('\\', '/')
        base = os.path.dirname(rel)
        with open(p, encoding='utf-8') as f:
            txt = f.read()
        head = f'> 导出说明：本文是{TYPE_LABEL[o["type"]]} {lk.entry(o["id"], base)} 的正文，' \
               '文中「标题(编号)」链到该条目。\n\n'
        out[rel] = head + bodymod.replace_refs(txt, lambda x: lk.entry(x, base))

    hd = os.path.join(space.root, 'handoffs')
    if os.path.isdir(hd):
        for fn in sorted(os.listdir(hd)):
            if fn.endswith('.md'):
                with open(os.path.join(hd, fn), encoding='utf-8') as f:
                    out[f'handoffs/{fn}'] = f.read()

    for name, text in views.build(space, lambda o, base: lk.target(o, base)).items():
        out[f'views/{name}'] = text

    L = [EXPORT_MARK, '', f'# {views.esc(sp.get("title"))}({sp.get("id")})', '']
    for k in ('kind', 'goal', 'owner', 'answer_user', 'created', 'updated'):
        L.append(f'- {FIELD_LABEL.get(k, k)}：{views.esc(sp.get(k)) or "—"}')
    if sp.get('terms'):
        L.append('- 术语对照：' + '、'.join(lk.entry(x, '') for x in sp['terms']))
    L += ['', '## 目录', '',
          '- [views/README.md](<views/README.md>)：空间总览（单元状态、时钟项、阻塞、最近变化），从这里读起。',
          '- `objects/`：全部对象，一类一份，每个对象一节，列出全部字段、引用、被引用与状态流水。',
          '- `design/`：设计单元正文；`records/`：过程记录正文（留档，落盘后不改）。',
          '- `handoffs/`：各版交接包，每份是当时的冻结副本。',
          '- `views/`：按数据生成的一览表；上游与事实层在 `views/upstream/`，一个上游一份。', '',
          '## 各类对象', '']
    L += views.table(['类型', '个数'], [[f'[{TYPE_LABEL[t]}（{t}）](<objects/{t}.md>)' if counts[t] else f'{TYPE_LABEL[t]}（{t}）',
                                        str(counts[t])] for t in TYPES if t != 'space'])
    L += ['', '## 读法', '',
          '- 对象一律写成「标题(编号)」，编号前两个字母是类型：' +
          '、'.join(f'{PREFIX[t]} {TYPE_LABEL[t]}' for t in sorted(TYPES, key=lambda t: PREFIX[t])) + '。',
          '- 正文里的〔事实〕〔假设〕〔判断〕是断言强度：事实有出处（后面跟着它的依据），假设尚未证实，判断是设计者的推断。',
          '- 上游快照只导出元数据与脱敏扫描结果，不导出快照内容（快照内容不复制到其他仓库）。', '']
    snaps = [o for o in objs if o.get('type') == 'snapshot']
    if snaps:
        L += ['## 上游快照（只列元数据）', '']
        L += views.table(['快照', '上游', '版本', '快照时刻', '原路径', '扫描结果'],
                         [[lk.entry(s['id'], ''), lk.entry(s['upstream'], '') if s.get('upstream') else '—',
                           views.esc(s.get('version')), views.esc(s.get('taken_at')), views.esc(s.get('path')),
                           views.esc((s.get('scan') or {}).get('result')) if isinstance(s.get('scan'), dict) else '—']
                          for s in snaps])
    out['README.md'] = '\n'.join(L).rstrip('\n') + '\n'
    return out


def _inside(child, parent):
    child, parent = os.path.realpath(child), os.path.realpath(parent)
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


def export(space, out_dir, overwrite=False):
    out = os.path.abspath(out_dir)
    if _inside(out, space.root) or _inside(space.root, out):
        raise ExportError([problem('EXPORT_OVERLAP', out_dir, '导出目录不能在设计空间里，也不能包住设计空间')])
    if os.path.exists(out) and not os.path.isdir(out):
        raise ExportError([problem('EXPORT_NOT_DIR', out_dir, '导出目标已存在且不是目录')])
    if os.path.isdir(out) and os.listdir(out):
        marker = os.path.join(out, 'README.md')
        first = ''
        if os.path.isfile(marker):
            with open(marker, encoding='utf-8') as f:
                first = f.readline().rstrip('\n')
        if not overwrite or first != EXPORT_MARK:
            why = '加 --overwrite 覆盖上一次导出' if first == EXPORT_MARK else \
                '它不是上一次导出的结果（README.md 首行不是导出标记），不覆盖；换一个空目录'
            raise ExportError([problem('EXPORT_NOT_EMPTY', out_dir, f'导出目录非空；{why}')])
        for x in os.listdir(out):
            p = os.path.join(out, x)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
    files = build(space)
    for rel, text in sorted(files.items()):
        p = os.path.join(out, *rel.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
    return {'out': out, 'files': sorted(files)}
