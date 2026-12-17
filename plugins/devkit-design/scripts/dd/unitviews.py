"""views/units/ 下的单元汇总视图（07 §21 Q4-a；取值见 07 §23）。

一个单元一份 <单元正文同名>.md，另有 未归属.md。数据取自 board.unit_summary / board.unattached，
与看板点节点展开的内容是同一份。对象一律写成「标题(ID)」并链到条目，与其他视图一致。
"""
from . import analysis, board
from .graph import status
from .views import esc, page, table

UNITS = board.UNITS_DIR


def _linked(c, rows, cols):
    """rows 是 board.entry 的列表；cols 是除第一列「对象」外的字段名。"""
    return [[c.link(r['id'])] + [esc(r.get(k)) for k in cols] for r in rows]


def _unit_page(c, st, uid):
    sp = c.space
    o = sp.objects[uid]
    s = board.unit_summary(sp, c.g, st, uid)
    body = ['返回 [单元总表](../units.md)' + ('、[看板](../board.html)' if c.has_board else '') + '、[视图索引](../README.md)。', '',
            f'- 单元：{c.link(uid)}',
            f'- 单元状态：{esc(status(o)) or "—"}',
            f'- 负责人：{esc(o.get("owner")) or "—"}',
            f'- 交接档位：{esc(o.get("handoff_tier")) or "—"}',
            f'- 阻塞状态：{esc(s["state"])}', '']
    if s['provisional']:
        body += ['## 依据里的 AI 暂定拍板', '',
                 '下列拍板还是 AI 暂定（全自动档由 AI 按强模型建议先落）：交接门禁在它们被负责人处置前不放行本单元。'
                 '确认用 `dd confirm <ID> --decider <负责人>`；推翻用新拍板 `corrects` 它，或 move 已撤题。'
                 '它们同时出现在下面的「依据」表里（状态为 AI 暂定）。', '']
        body += table(['拍板', '建议来源', '置信度', '理由摘要'],
                      [[c.link(r['id']), esc((r['advice'] or {}).get('source')), esc((r['advice'] or {}).get('confidence')),
                        esc((r['advice'] or {}).get('rationale'))] for r in s['provisional']]) + ['']
    body += ['## 阻塞状态与卡点链', '']
    if s['blockers']:
        body += ['直接被卡，卡点：', ''] + table(['卡点', '类型', '状态', '待谁处理'],
                                               _linked(c, s['blockers'], ['type_label', 'status', 'who'])) + ['']
    elif s['via']:
        body += ['间接被卡，卡点链（本单元 → … → 被卡单元，每个被卡单元取最短路径）：', '']
        for v in s['via']:
            chain = ' → '.join(c.link(i) for i in v['path'])
            body.append(f'- {chain}；卡点：{"、".join(c.link(b["id"]) for b in v["blockers"])}')
        body.append('')
    elif s['waiting_on']:
        body += ['等待上游单元，还没到可交接的依赖：', ''] + table(
            ['单元', '状态'], [[c.link(r['id']), esc(r['status'])] for r in s['waiting_on']]) + ['']
    else:
        body += [f'{esc(s["state"])}；没有卡点。', '']
    body += ['## 依据的事实、拍板、关键假设', '',
             '单元经 relies_on 依据事实、经 decided_by 依据拍板、经 assumes 依赖关键假设。', '']
    body += table(['对象', '类型', '关系', '状态'],
                  [[c.link(r['id']), esc(r['type_label']), esc(r['rel']), esc(r['status'])] for r in s['basis']]) + ['']
    body += ['## 指向它的事项、错位、对外诉求、关键假设', '',
             '关系「直接卡住」是 blocks（未处置的会让本单元直接被卡）；「关联」只是 about，不卡。', '']
    body += table(['对象', '类型', '关系', '状态', '待谁处理', '是否仍卡住'],
                  [[c.link(r['id']), esc(r['type_label']), esc(r['rel']), esc(r['status']), esc(r['who']),
                    '是' if r['open'] else ('已处置' if r['rel'] == board.REL_BLOCK else '—')] for r in s['pointing']]) + ['']
    body += ['## 吸收进它的过程记录', '']
    body += table(['过程记录', '状态'], [[c.link(r['id']), esc(r['status'])] for r in s['records']]) + ['']
    body += ['## 依赖关系', '', '### 它依赖的单元', '']
    body += table(['单元', '状态'], [[c.link(r['id']), esc(r['status'])] for r in s['depends_on']]) + ['']
    body += ['### 依赖它的单元', '']
    body += table(['单元', '状态'], [[c.link(r['id']), esc(r['status'])] for r in s['depended_by']])
    return page(f'单元 {esc(o.get("title"))}({esc(uid)})', body)


def _unattached_page(c, g):
    u = board.unattached(c.space, g)
    body = ['返回 [单元总表](../units.md)' + ('、[看板](../board.html)' if c.has_board else '') + '。', '',
            '不挂任何单元的对象。该补挂就补一条 `blocks`（卡住单元）或 `about`（只是关联）；确实不卡也不关联的，给事项或错位写 `unanchored_reason`（一句话理由）豁免 `BLOCKER_UNANCHORED`，也可留在这里。', '']
    for key, name in (('issues', '事项'), ('mismatches', '错位'), ('requests', '对外诉求'), ('assumptions', '关键假设')):
        rows = u[key]
        body += [f'## {name}（{len(rows)}）', '']
        body += table(['对象', '状态', '待谁处理', '是否已结'],
                      [[c.link(r['id']), esc(r['status']), esc(r['who']), '是' if r['closed'] else '否'] for r in rows]) + ['']
    return page('未归属的对象', body)


def build(c):
    """{相对 views/ 的路径: 内容}。c 是任意 base 的 Ctx，本函数自己切到 views/units。"""
    cu = c.at('views/' + UNITS)
    st = analysis.unit_states(c.space, c.g)
    files = board.unit_files(c.space)
    out = {f'{UNITS}/{files[u]}': _unit_page(cu, st, u) for u in sorted(files)}
    out[f'{UNITS}/{board.UNATTACHED_FILE}'] = _unattached_page(cu, c.g)
    return out
