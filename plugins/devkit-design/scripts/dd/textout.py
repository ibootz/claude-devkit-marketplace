"""分析与查询命令的人读文本输出。--json 时不用本模块，直接输出 result。"""
import json

from .analysis import STALE_KINDS


def _lab(x):
    title = x.get('title') if x.get('title') is not None else '不存在'
    return f'{title}({x.get("id")})'


def _st(x):
    return f' [{x["status"]}]' if x.get('status') else ''


def show(r):
    o = r['object']
    lines = [json.dumps(o, ensure_ascii=False, indent=2, sort_keys=True), '',
             f'它引用的（{len(r["outgoing"])}）：']
    lines += [f'  {e["rel"]} → {_lab(e)}{_st(e)}  〔{e["via"]}〕' + ('' if e['exists'] else '  ← 断链')
              for e in r['outgoing']] or ['  （无）']
    lines.append(f'引用它的（{len(r["incoming"])}）：')
    lines += [f'  {_lab(e)}{_st(e)} {e["rel"]} → 它  〔{e["via"]}〕' for e in r['incoming']] or ['  （无）']
    lines.append('它变了直接波及：' + ('、'.join(r['affects']) if r['affects'] else '（无）') +
                 '；间接波及用 impact')
    return '\n'.join(lines)


def list_(rows):
    lines = [f'{x["id"]}  {x["type"]}  {x["title"]}{_st(x)}  负责人 {x["owner"]}' for x in rows]
    return '\n'.join(lines + [f'共 {len(rows)} 个'])


def impact(r):
    lines = [f'{_lab(r["root"])} 变了，受影响 {len(r["affected"])} 个：']
    for x in r['affected']:
        lines.append(f'  第 {x["level"]} 层  {_lab(x)}{_st(x)}')
        lines.append(f'          路径：{x["path_text"]}')
    if not r['affected']:
        lines.append('  （无）')
    return '\n'.join(lines)


def stale(r):
    lines = []
    for code, kind in STALE_KINDS:
        rows = [x for x in r['items'] if x['code'] == code]
        lines.append(f'{kind} {code}（{len(rows)}）')
        for x in rows:
            via = f'  〔{x["via"]}〕' if x['via'] else ''
            lines.append(f'  {x["id"]}: {x["message"]}{via}')
    same = r.get('unchanged') or []
    if same:
        lines.append(f'内容未变、不算过时（{len(same)}）：snapshot_file 在新旧快照里逐字节相同；'
                     '可 set snapshot=<新快照> 跟上')
        for x in same:
            lines.append(f'  {x["id"]}: {x["file"]}  {x["snapshot"]} → {x["newer"]}')
    return '\n'.join(lines)


def coverage(r):
    s, g = r['summary'], r['gaps']
    lines = [f'有效需求 {s["active"]} 条，已承接 {s["covered"]} 条']
    for x in r['requirements']:
        tag = '已撤回' if x['withdrawn'] else ('已覆盖' if x['units'] else '缺口')
        lines.append(f'  {_lab(x)}  {tag}  ← {"、".join(x["units"]) or "—"}')
    lines.append('没有单元承接的需求：' + ('、'.join(g['uncovered']) or '（无）'))
    lines.append('已撤回但仍有单元承接：' + ('、'.join(g['withdrawn_but_covered']) or '（无）'))
    lines.append('没有需求来源的单元：' + ('、'.join(g['units_without_requirement']) or '（无）'))
    return '\n'.join(lines)


def _clock_rows(title, rows):
    out = [f'{title}（{len(rows)}）']
    for x in rows:
        tail = f'；到期后：{x["on_expire"]}' if x.get('on_expire') else ''
        out.append(f'  {_lab(x)}{_st(x)}  最晚 {x["deadline"]}，{x["remaining"]}{tail}')
    return out


def clock(r):
    lines = [f'基准时刻 {r["now"]}，临近 = {r["days"]} 天内']
    lines += _clock_rows('已到期', r['expired']) + _clock_rows('临近到期', r['due_soon'])
    lines.append(f'只有触发信号、没有最晚时点（{len(r["waiting"])}）')
    lines += [f'  {_lab(x)}{_st(x)}  等：{x["trigger"]}' for x in r['waiting']]
    return '\n'.join(lines)


def brief(r):
    lines = [f'冷启动摘要（基准时刻 {r["now"]}）', f'自主档位：{r["autonomy"]}', '']
    lines += _clock_rows('已到期', r['clock']['expired']) + _clock_rows(f'{r["days"]} 天内到期', r['clock']['due_soon'])
    lines.append(f'AI 暂定拍板（{len(r["provisional_decisions"])}，待负责人确认或推翻；交接门禁不放行依赖它们的单元）')
    lines += [f'  {_lab(x)}{_st(x)}  来源：{(x["advice"] or {}).get("source")}，置信度：{(x["advice"] or {}).get("confidence")}'
              f'  依赖它的单元：{"、".join(x["units"]) or "（无）"}' for x in r['provisional_decisions']]
    lines.append(f'失效假设（{len(r["invalid_assumptions"])}）')
    lines += [f'  {_lab(x)}{_st(x)}  仍被依赖：{"、".join(x["dependents"])}' for x in r['invalid_assumptions']]
    lines.append(f'零阻塞单元（{len(r["zero_block_units"])}，只含可推进的）')
    lines += [f'  {_lab(x)}{_st(x)}' for x in r['zero_block_units']]
    lines.append(f'间接被卡单元（{len(r["indirect_blocked_units"])}）')
    lines += [f'  {_lab(x)}{_st(x)}  经 ' + '；'.join('→'.join(v['path']) + '（卡点：' + '、'.join(v['blockers']) + '）' for v in x['via'])
              for x in r['indirect_blocked_units']]
    lines.append(f'等待上游单元（{len(r["waiting_units"])}）')
    lines += [f'  {_lab(x)}{_st(x)}  等：{"、".join(x["waiting_on"])}' for x in r['waiting_units']]
    lines.append(f'高杠杆卡点（{len(r["leverage"])}，计直接加间接卡住的单元数）')
    lines += [f'  {_lab(x)}{_st(x)}  卡住 {x["count"]} 个单元：直接 {"、".join(x["blocks"])}'
              + (f'；间接 {"、".join(x["indirect"])}' if x['indirect'] else '') for x in r['leverage']]
    lines.append(f'最近变化（{len(r["recent_changes"])}）')
    lines += [f'  {x["at"]}  {_lab(x)}  {x["from"]} → {x["to"]}  by {x["by"]}' + (f'：{x["note"]}' if x['note'] else '')
              for x in r['recent_changes']]
    lines.append('过时与错误：' + '，'.join(f'{k} {r["stale_counts"][c]}' for c, k in STALE_KINDS) + '（明细用 stale）')
    lines.append('快照比对：' + r['snapshot_diff_note'])
    return '\n'.join(lines)
