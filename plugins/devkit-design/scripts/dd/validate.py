"""校验。分两层：

- 数据层 validate_data：字段必填与类型、type/status 取值、history 流转合法、ID 格式与重复、
  文件位置、refs 的 rel 与两端类型、引用断链、状态与属性的不变式。每个写命令写入前后都跑，
  不过就拒绝写入。
- 正文层 validate_prose：design/ 与 records/ 正文里的 [[ID]] 解析与断链、
  design/ 里〔事实〕〔假设〕缺引用、单元正文缺失。只由 check 跑，不挡写命令——
  否则先写了带〔事实〕的正文、再 new fact 拿 ID 的顺序就走不通。

每条问题是 {code, where, message}；code 是稳定标识，供 --json 调用方分支。
"""
import os
import re
from datetime import date, datetime

from . import body as bodymod
from . import ids as idsmod
from . import naming
from .schema import (ADVICE_FIELDS, AUTONOMY_DEFAULT, AUTONOMY_FULL, BODY_DIR, ID_ALPHABET, PROVISIONAL, CLOCK_FIELDS, CONDITION_ITEM_FIELDS, COMMON_FIELDS, COMMON_REQUIRED, HISTORY_ITEM_FIELDS,
                     JUDGMENT_ITEM_FIELDS, JUDGMENT_KEYS, LEGACY_FIELDS, MACHINES, PREFIX, REF_ITEM_FIELDS, RELS, SCHEMA_VERSION, SPECIFIC,
                     SPECIFIC_REQUIRED, TYPE_LABEL, TYPES, TYPE_OF_PREFIX, field_spec)

# 进入这些状态时 move 必须带 --note（留理由）。出处：01:58「留理由」；01:60 退回收敛中的触发。
NOTE_REQUIRED = {
    ('unit', None, '作废'),
    ('unit', '可交接', '收敛中'), ('unit', '已交接', '收敛中'), ('unit', '暂缓', '收敛中'),
}

BASIS_TYPES = {'fact', 'decision', 'record'}  # 02:50
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def autonomy_of(space):
    """空间当前自主档位；space.json 没写或写坏了按缺省「引导」算（08 §24 Q5-a）。"""
    from .schema import AUTONOMY_LEVELS
    v = (space.space_obj or {}).get('autonomy')
    return v if v in AUTONOMY_LEVELS else AUTONOMY_DEFAULT


def problem(code, where, message):
    return {'code': code, 'where': where, 'message': message}


def parse_dt(s):
    """带时区的 ISO 8601 时刻 -> datetime；不合格返回 None。"""
    if not isinstance(s, str):
        return None
    try:
        d = datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return None
    return d if d.tzinfo is not None else None


def _type_ok(spec, v):
    """返回 None 表示合格，否则返回一句「应为……」。"""
    if spec == 'str':
        return None if isinstance(v, str) and v.strip() else '非空字符串'
    if spec == 'bool':
        return None if isinstance(v, bool) else 'true 或 false'
    if spec == 'int':
        return None if isinstance(v, int) and not isinstance(v, bool) else '整数'
    if spec == 'scalar':
        ok = (isinstance(v, str) and v.strip()) or (isinstance(v, int) and not isinstance(v, bool))
        return None if ok else '非空字符串或整数'
    if spec == 'datetime':
        return None if parse_dt(v) else '带时区的 ISO 8601 时刻，如 2026-12-13T10:00:00+08:00'
    if spec == 'when':
        if isinstance(v, str) and DATE_RE.match(v):
            try:
                date.fromisoformat(v)
                return None
            except ValueError:
                pass
        return None if parse_dt(v) else 'YYYY-MM-DD 日期或带时区的 ISO 8601 时刻'
    if spec == 'strlist':
        ok = isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)
        return None if ok else '非空字符串组成的数组'
    if spec == 'dict':
        return None if isinstance(v, dict) else 'JSON 对象'
    if spec == 'list':
        return None if isinstance(v, list) else 'JSON 数组'
    kind = spec[0]
    if kind == 'enum':
        return None if v in spec[1] else '取值之一：' + ' / '.join(spec[1])
    if kind == 'ref':
        return None if idsmod.is_id(v) and v[:2] in spec[1] else '对象 ID，前缀 ' + '/'.join(spec[1])
    if kind == 'reflist':
        ok = isinstance(v, list) and all(idsmod.is_id(x) and x[:2] in spec[1] for x in v)
        return None if ok else '对象 ID 数组，前缀 ' + '/'.join(spec[1])
    raise ValueError(spec)


def _id_targets(spec, v):
    if isinstance(spec, tuple) and spec[0] == 'ref':
        return [v]
    if isinstance(spec, tuple) and spec[0] == 'reflist':
        return list(v)
    return []


def rel_allowed(rel, from_type, to_type):
    for froms, tos in RELS.get(rel, []):
        if from_type in froms and (tos is None or to_type in tos):
            return True
    return False


def rel_rule_text(rel):
    parts = []
    for froms, tos in RELS[rel]:
        f = '、'.join(TYPE_LABEL[t] for t in sorted(froms, key=TYPES.index))
        t = '任意对象' if tos is None else '、'.join(TYPE_LABEL[x] for x in sorted(tos, key=TYPES.index))
        parts.append(f'{f} → {t}')
    return '；'.join(parts)


# ---------- 单个对象 ----------

def _validate_unit_order(obj, oid, known):
    """设计空间 unit_order（单元成文顺序，06 §5）：每项是存在的设计单元，不重复。形状（字符串数组）由通用类型检查管。"""
    v = obj.get('unit_order')
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        return []
    errs = []
    for x in v:
        if x not in known:
            errs.append(problem('REF_BROKEN', oid, f'unit_order 里的 {x} 不存在'))
        elif known[x] != 'unit':
            errs.append(problem('REF_TYPE', oid, f'unit_order 里的 {x} 是{TYPE_LABEL.get(known[x], known[x])}；只能写设计单元'))
    dup = sorted({x for x in v if v.count(x) > 1})
    if dup:
        errs.append(problem('FIELD_TYPE', oid, f'unit_order 里重复：{", ".join(dup)}'))
    return errs


def _validate_link_roots(obj, oid):
    """设计空间 link_roots（06 §3）：相对空间根的路径，不写绝对路径（空间搬家、换机器后失效）。
    目录存不存在不在这里查：数据层错误会挡住全部写命令，目录被删后就没法用 set 改回；由 check 报警告 LINK_ROOT_MISSING。"""
    v = obj.get('link_roots')
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        return []
    errs = [problem('FIELD_TYPE', oid, f'link_roots 里的 {x!r} 应为相对空间根的目录路径（可写 ..），不写绝对路径或空串')
            for x in v if not x.strip() or os.path.isabs(x) or x.startswith(('~', '\\'))]
    dup = sorted({x for x in v if v.count(x) > 1})
    if dup:
        errs.append(problem('FIELD_TYPE', oid, f'link_roots 里重复：{", ".join(dup)}'))
    return errs


def validate_object(obj, known, root=None):
    """known：空间内全部 id -> type。返回问题列表。"""
    errs = []
    oid = obj.get('id') if isinstance(obj.get('id'), str) else '?'
    E = lambda code, msg: errs.append(problem(code, oid, msg))

    for f in COMMON_REQUIRED:
        if f not in obj:
            E('FIELD_MISSING', f'缺必填字段 {f}')
    t = obj.get('type')
    if t not in TYPES:
        E('TYPE_VALUE', f'type={t!r} 不是 16 类之一：{", ".join(TYPES)}')
        return errs
    if 'schema' in obj and obj['schema'] != SCHEMA_VERSION:
        E('SCHEMA_VERSION', f'schema={obj["schema"]!r}，本脚本只认 {SCHEMA_VERSION}')
    if 'id' in obj:
        if not idsmod.is_id(obj['id']):
            E('ID_FORMAT', f'id={obj["id"]!r} 不合格：应为「前缀-4 位」，字符取自 {ID_ALPHABET}')
        elif obj['id'][:2] != PREFIX[t]:
            E('ID_PREFIX', f'{TYPE_LABEL[t]}的 ID 前缀应为 {PREFIX[t]}，实为 {obj["id"][:2]}')

    for f in SPECIFIC_REQUIRED.get(t, []):
        if f not in obj:
            E('FIELD_MISSING', f'{TYPE_LABEL[t]}缺必填字段 {f}')

    for k, v in obj.items():
        if k in LEGACY_FIELDS.get(t, ()):
            continue  # 已删除的旧字段，存量数据里静默忽略（schema.LEGACY_FIELDS）
        spec = field_spec(t, k)
        if spec is None:
            allowed = sorted(set(COMMON_FIELDS) | set(SPECIFIC[t]))
            E('FIELD_UNKNOWN', f'{TYPE_LABEL[t]}没有字段 {k}；允许的字段：{", ".join(allowed)}')
            continue
        if k in ('refs', 'history', 'clock', 'status') or (t == 'unit' and k == 'conditions'):
            continue
        why = _type_ok(spec, v)
        if why:
            E('FIELD_TYPE', f'{k}={v!r} 不合格，应为{why}')
            continue
        for target in _id_targets(spec, v):
            if target not in known:
                E('REF_BROKEN', f'{k} 指向的 {target} 不存在')
        if k == 'basis':
            for b in v:
                if idsmod.is_id(b) and b not in known:
                    E('REF_BROKEN', f'basis 里的 {b} 不存在')
                elif idsmod.is_id(b) and known[b] not in BASIS_TYPES:
                    E('REF_TYPE', f'basis 里的 {b} 是{TYPE_LABEL.get(known[b], known[b])}；basis 只能指向上游事实、拍板、过程记录（02:50）')

    if 'created' in obj and 'updated' in obj and parse_dt(obj['created']) and parse_dt(obj['updated']):
        if parse_dt(obj['updated']) < parse_dt(obj['created']):
            E('TIME_ORDER', 'updated 早于 created')

    # body 路径：只能在对应目录下，相对空间根
    if t in BODY_DIR and isinstance(obj.get('body'), str):
        b = obj['body']
        norm = os.path.normpath(b).replace(os.sep, '/')
        if os.path.isabs(b) or norm.startswith('..') or not norm.startswith(BODY_DIR[t] + '/') \
                or not norm.endswith('.md'):
            E('BODY_PATH', f'body={b!r} 应为空间根下 {BODY_DIR[t]}/ 里的 .md 相对路径')

    if t == 'fact' and isinstance(obj.get('snapshot_file'), str):
        sf = obj['snapshot_file']
        norm = os.path.normpath(sf).replace(os.sep, '/')
        if os.path.isabs(sf) or '\\' in sf or norm.startswith('..') or norm == '.':
            E('SNAPSHOT_FILE_PATH', f'snapshot_file={sf!r} 应为快照目录里某个文件的相对路径（用 / 分隔，不出快照目录）')
        if 'snapshot' not in obj:
            E('FIELD_MISSING', 'snapshot_file 是相对 snapshot 所指快照目录的路径，要与 snapshot 一起写')

    errs += _validate_clock(obj, oid)
    if t == 'space':
        errs += _validate_unit_order(obj, oid, known)
        errs += _validate_link_roots(obj, oid)
    if t == 'decision':
        errs += _validate_advice(obj, oid)
    if t == 'unit':
        errs += _validate_conditions(obj, oid, known)
        errs += _validate_judgments(obj, oid)
    errs += _validate_status_and_history(obj, oid, t)
    errs += _validate_refs(obj, oid, t, known)
    return errs


def _validate_clock(obj, oid):
    if 'clock' not in obj:
        return []
    c = obj['clock']
    if not isinstance(c, dict):
        return [problem('FIELD_TYPE', oid, 'clock 应为 JSON 对象 {deadline, trigger, on_expire}')]
    errs = []
    for k, v in c.items():
        if k not in CLOCK_FIELDS:
            errs.append(problem('FIELD_UNKNOWN', oid, f'clock 没有字段 {k}；允许 deadline / trigger / on_expire'))
            continue
        why = _type_ok(CLOCK_FIELDS[k], v)
        if why:
            errs.append(problem('FIELD_TYPE', oid, f'clock.{k}={v!r} 不合格，应为{why}'))
    if not ('deadline' in c or 'trigger' in c):
        errs.append(problem('FIELD_MISSING', oid, 'clock 至少要有 deadline（最晚时点）或 trigger（触发信号）之一'))
    return errs


def _validate_advice(obj, oid):
    """拍板 advice：{source, confidence, rationale}，三项必填非空字符串（08 §24 Q6-a：建议来源、置信度、理由摘要）。"""
    if 'advice' not in obj or not isinstance(obj['advice'], dict):
        return []  # 缺字段由状态不变式管，类型不对由通用类型检查管
    a = obj['advice']
    shape = '{"source": "模型或工具名", "confidence": "置信度", "rationale": "理由摘要"}'
    errs = []
    extra = sorted(set(a) - set(ADVICE_FIELDS))
    missing = [k for k in ADVICE_FIELDS if k not in a]
    if extra:
        errs.append(problem('FIELD_UNKNOWN', oid, f'advice 没有字段 {", ".join(extra)}；只允许 source / confidence / rationale：{shape}'))
    if missing:
        errs.append(problem('FIELD_MISSING', oid, f'advice 缺 {", ".join(missing)}；三项都必填：{shape}'))
    for k, spec in ADVICE_FIELDS.items():
        if k in a:
            why = _type_ok(spec, a[k])
            if why:
                errs.append(problem('FIELD_TYPE', oid, f'advice.{k}={a[k]!r} 不合格，应为{why}'))
    return errs


def _validate_conditions(obj, oid, known):
    """设计单元 conditions：[{fact, limit, recheck_at, fallback}]，四项必填，fact 指向存在的上游事实且不重复（05 §15）。"""
    if 'conditions' not in obj:
        return []
    c = obj['conditions']
    shape = '[{"fact": "FA-…", "limit": "使用限制", "recheck_at": "YYYY-MM-DD", "fallback": "失败退路"}]'
    if not isinstance(c, list):
        return [problem('FIELD_TYPE', oid, f'conditions 应为数组，每项 {{fact, limit, recheck_at, fallback}}：{shape}')]
    errs, seen = [], set()
    for i, item in enumerate(c):
        at = f'conditions[{i}]'
        if not isinstance(item, dict):
            errs.append(problem('FIELD_TYPE', oid, f'{at} 应为对象 {{fact, limit, recheck_at, fallback}}'))
            continue
        extra = sorted(set(item) - set(CONDITION_ITEM_FIELDS))
        missing = [k for k in CONDITION_ITEM_FIELDS if k not in item]
        if extra:
            errs.append(problem('FIELD_UNKNOWN', oid, f'{at} 没有字段 {", ".join(extra)}；只允许 fact / limit / recheck_at / fallback'))
        if missing:
            errs.append(problem('FIELD_MISSING', oid, f'{at} 缺 {", ".join(missing)}；四项都必填'))
        for k, spec in CONDITION_ITEM_FIELDS.items():
            if k not in item:
                continue
            why = _type_ok(spec, item[k])
            if why:
                errs.append(problem('FIELD_TYPE', oid, f'{at}.{k}={item[k]!r} 不合格，应为{why}'))
        f = item.get('fact')
        if not isinstance(f, str) or not idsmod.is_id(f):
            continue
        if f not in known:
            errs.append(problem('REF_BROKEN', oid, f'{at}.fact 指向的 {f} 不存在'))
        elif known[f] != 'fact':
            errs.append(problem('REF_TYPE', oid, f'{at}.fact 指向的 {f} 是{TYPE_LABEL.get(known[f], known[f])}；只能指向上游事实'))
        if f in seen:
            errs.append(problem('COND_DUP', oid, f'{at}.fact={f} 与前面某条重复；同一事实只写一条'))
        seen.add(f)
    return errs


def _validate_judgments(obj, oid):
    """设计单元 gate_judgments：{"2"|"4": {result, by, note, at}}，四项必填（at 由写命令缺省补上），05 §17。"""
    if 'gate_judgments' not in obj:
        return []
    g = obj['gate_judgments']
    shape = '{"4": {"result": "满足", "by": "判定人", "note": "理由"}}'
    if not isinstance(g, dict):
        return [problem('FIELD_TYPE', oid, f'gate_judgments 应为 JSON 对象，键是条件号 2 或 4：{shape}')]
    errs = []
    for k, item in g.items():
        at = f'gate_judgments.{k}'
        if k not in JUDGMENT_KEYS:
            errs.append(problem('FIELD_UNKNOWN', oid, f'{at}：只有门禁条件 2、4 需要人判，键只能是 "2" 或 "4"'))
            continue
        if not isinstance(item, dict):
            errs.append(problem('FIELD_TYPE', oid, f'{at} 应为对象 {{result, by, note, at}}'))
            continue
        extra = sorted(set(item) - set(JUDGMENT_ITEM_FIELDS))
        missing = [x for x in JUDGMENT_ITEM_FIELDS if x not in item]
        if extra:
            errs.append(problem('FIELD_UNKNOWN', oid, f'{at} 没有字段 {", ".join(extra)}；只允许 result / by / note / at'))
        if missing:
            errs.append(problem('FIELD_MISSING', oid, f'{at} 缺 {", ".join(missing)}；result、by、note 必填，at 由写命令补'))
        for x, spec in JUDGMENT_ITEM_FIELDS.items():
            if x in item:
                why = _type_ok(spec, item[x])
                if why:
                    errs.append(problem('FIELD_TYPE', oid, f'{at}.{x}={item[x]!r} 不合格，应为{why}'))
    return errs


def _validate_status_and_history(obj, oid, t):
    errs = []
    E = lambda code, msg: errs.append(problem(code, oid, msg))
    m = MACHINES.get(t)
    hist = obj.get('history', [])
    if m is None:
        if 'status' in obj:
            E('STATUS_FORBIDDEN', f'{TYPE_LABEL[t]}没有状态机（01 §2.2 只给了设计单元、事项、拍板、关键假设、过程记录五类），不能带 status')
        if hist:
            E('HISTORY', f'{TYPE_LABEL[t]}没有状态机，history 应为空')
        return errs
    st = obj.get('status')
    if st is None:
        E('FIELD_MISSING', f'{TYPE_LABEL[t]}有状态机，缺必填字段 status')
        return errs
    if st not in m['states']:
        E('STATUS_VALUE', f'status={st!r} 不是{TYPE_LABEL[t]}的状态之一：{" / ".join(m["states"])}')
        return errs
    if not isinstance(hist, list):
        E('HISTORY', 'history 应为数组')
        return errs
    if not hist:
        if st not in m['initial']:
            E('HISTORY', f'history 为空时 status 只能是初始状态 {" / ".join(m["initial"])}，实为 {st}')
        return errs
    prev_to, prev_at = None, None
    for i, h in enumerate(hist):
        at = f'history[{i}]'
        if not isinstance(h, dict):
            E('HISTORY', f'{at} 应为对象 {{at, from, to, by, note}}')
            return errs
        extra = set(h) - HISTORY_ITEM_FIELDS
        missing = {'at', 'from', 'to', 'by'} - set(h)
        if extra or missing:
            E('HISTORY', f'{at} 字段不对：缺 {sorted(missing)}，多 {sorted(extra)}')
            return errs
        d = parse_dt(h['at'])
        if d is None:
            E('HISTORY', f'{at}.at={h["at"]!r} 不是带时区的 ISO 8601 时刻')
        elif prev_at is not None and d < prev_at:
            E('HISTORY', f'{at}.at 早于上一条，history 只能按时间追加')
        prev_at = d or prev_at
        if i == 0 and h['from'] not in m['initial']:
            E('HISTORY', f'{at}.from={h["from"]!r} 应为初始状态 {" / ".join(m["initial"])}')
        if i > 0 and h['from'] != prev_to:
            E('HISTORY', f'{at}.from={h["from"]!r} 与上一条的 to={prev_to!r} 接不上')
        if (h['from'], h['to']) not in m['edges']:
            E('HISTORY', f'{at} 的流转 {h["from"]} → {h["to"]} 不在{TYPE_LABEL[t]}状态机里')
        if _note_required(t, h['from'], h['to']) and not (isinstance(h.get('note'), str) and h['note'].strip()):
            E('HISTORY', f'{at} 的流转 {h["from"]} → {h["to"]} 必须带 note（理由）')
        prev_to = h['to']
    if prev_to != st:
        E('HISTORY', f'history 末条 to={prev_to!r} 与 status={st!r} 不一致')
    return errs


def _note_required(t, frm, to):
    return (t, None, to) in NOTE_REQUIRED or (t, frm, to) in NOTE_REQUIRED


def _validate_refs(obj, oid, t, known):
    if 'refs' not in obj:
        return []
    refs = obj['refs']
    if not isinstance(refs, list):
        return [problem('FIELD_TYPE', oid, 'refs 应为数组，每条 {rel, to, note}')]
    errs = []
    seen = set()
    for i, r in enumerate(refs):
        at = f'refs[{i}]'
        if not isinstance(r, dict) or set(r) - REF_ITEM_FIELDS or not {'rel', 'to'} <= set(r):
            errs.append(problem('REF_SHAPE', oid, f'{at} 应为 {{rel, to, note}}，rel 与 to 必填'))
            continue
        rel, to = r['rel'], r['to']
        if 'note' in r and not isinstance(r['note'], str):
            errs.append(problem('REF_SHAPE', oid, f'{at}.note 应为字符串'))
        if rel not in RELS:
            errs.append(problem('REF_REL', oid, f'{at}.rel={rel!r} 不在 02 §4 的取值里：{", ".join(RELS)}'))
            continue
        if not idsmod.is_id(to):
            errs.append(problem('ID_FORMAT', oid, f'{at}.to={to!r} 不是合格的对象 ID'))
            continue
        if to == oid:
            errs.append(problem('REF_SELF', oid, f'{at} 指向自己'))
            continue
        if (rel, to) in seen:
            errs.append(problem('REF_DUP', oid, f'{at} 与前面某条重复：{rel} → {to}'))
        seen.add((rel, to))
        if to not in known:
            errs.append(problem('REF_BROKEN', oid, f'{at} {rel} → {to}：{to} 不存在'))
            continue
        if known[to] not in TYPES:
            continue  # 目标自身的 type 坏了，由它自己的 TYPE_VALUE 报
        if not rel_allowed(rel, t, known[to]):
            errs.append(problem('REF_TYPE', oid,
                                f'{at} {rel} 不能从{TYPE_LABEL[t]}指向{TYPE_LABEL[known[to]]}；{rel} 只允许 {rel_rule_text(rel)}'))
    return errs


# ---------- 状态与属性的不变式（跨对象）----------

def _depends_cycles(objects):
    """depends_on 成环检测（07 §21 Q1-a）：返回 [(环里最小的 ID, [环路径 ID…])]，每个强连通环报一次；自依赖也算。"""
    adj = {}
    for oid, o in objects.items():
        for r in o.get('refs', []) if isinstance(o.get('refs'), list) else []:
            if isinstance(r, dict) and r.get('rel') == 'depends_on' and r.get('to') in objects:
                adj.setdefault(oid, set()).add(r['to'])

    def reach(start):
        seen, stack = set(), list(adj.get(start, ()))
        while stack:
            n = stack.pop()
            if n not in seen:
                seen.add(n)
                stack.extend(adj.get(n, ()))
        return seen

    reached = {n: reach(n) for n in adj}
    out, done = [], set()
    for n in sorted(adj):
        if n in done or n not in reached[n]:
            continue
        comp = sorted(m for m in reached[n] if m in reached and n in reached[m])
        done.update(comp)
        # 从 n 出发找回到 n 的最短路径，作为报出的环
        prev, queue, path = {n: None}, [n], None
        while queue and path is None:
            nxt = []
            for cur in queue:
                for d in sorted(adj.get(cur, ())):
                    if d == n:
                        mid, x = [], cur
                        while x != n:
                            mid.append(x)
                            x = prev[x]
                        path = [n] + mid[::-1] + [n]
                        break
                    if d in comp and d not in prev:
                        prev[d] = cur
                        nxt.append(d)
                if path is not None:
                    break
            queue = nxt
        out.append((n, path))
    return out


def _invariants(objects):
    errs = []
    for first, path in _depends_cycles(objects):
        errs.append(problem('DEPENDS_CYCLE', first,
                            '单元依赖成环：' + ' → '.join(f'{objects[x].get("title")}({x})' for x in path)
                            + '；单元依赖必须是无环图，unlink 其中一条 depends_on（07 §21 Q1-a）'))
    incoming = {}
    for o in objects.values():
        for r in o.get('refs', []) if isinstance(o.get('refs'), list) else []:
            if isinstance(r, dict) and isinstance(r.get('to'), str):
                incoming.setdefault(r['to'], []).append((r.get('rel'), o.get('id')))
    handed = set()
    for o in objects.values():
        if o.get('type') == 'handoff' and isinstance(o.get('units'), list):
            handed.update(x for x in o['units'] if isinstance(x, str))

    for oid, o in objects.items():
        t, st = o.get('type'), o.get('status')
        E = lambda code, msg: errs.append(problem(code, oid, msg))
        if t == 'issue':
            g = o.get('grade')
            if st in ('待答', '已答待吸收', '已处置') and g != '拍板级':
                E('INVARIANT', f'事项状态 {st} 只属于拍板级分支，grade 应为 拍板级，实为 {g!r}（01:66）')
            if st == '已登记' and g not in ('默认项', '有意不定', '留给实施期'):
                E('INVARIANT', f'事项状态 已登记 要求 grade 为 默认项 / 有意不定 / 留给实施期，实为 {g!r}（01:67-69）')
            if st == '已处置' and 'exit' not in o:
                E('INVARIANT', '事项 已处置 必须写 exit（五个出口之一，01:72）')
            if st == '已登记' and g == '默认项' and 'default_value' not in o:
                E('INVARIANT', '默认项要写 default_value（02:68 列了该字段，必填为本工具自定）')
            if st == '已登记' and g == '有意不定' and 'awaiting' not in o:
                E('INVARIANT', '有意不定要写 awaiting（等的信号；02:68 列了该字段，必填为本工具自定）')
        elif t == 'decision':
            if st == PROVISIONAL and 'advice' not in o:
                E('FIELD_MISSING', '拍板 AI 暂定 必须写 advice（建议来源 source、置信度 confidence、理由摘要 rationale，08 §24 Q6-a）')
            if st == '已下放' and 'delegate' not in o:
                E('INVARIANT', '拍板 已下放 必须写 delegate（给谁、范围、时点，01:74）')
            if st == '被修正' and not any(rel == 'corrects' for rel, _ in incoming.get(oid, [])):
                E('INVARIANT', '拍板 被修正 要求有另一条拍板以 corrects 指向它（01:74、02:92）')
        elif t == 'record':
            if st == '已吸收' and not any(isinstance(r, dict) and r.get('rel') == 'absorbed_into'
                                         for r in o.get('refs', [])):
                E('INVARIANT', '过程记录 已吸收 要求至少一条 absorbed_into 引用（02:94）')
        elif t == 'unit':
            if st == '暂缓' and not (isinstance(o.get('clock'), dict) and 'deadline' in o['clock']):
                E('INVARIANT', '设计单元 暂缓 必须带 clock.deadline（最晚时点，01:57）')
            if st == '已交接' and oid not in handed:
                E('INVARIANT', '设计单元 已交接 要求某个交接包的 units 里有它（01:56）')
    return errs


# ---------- 整个空间 ----------

def validate_data(space):
    errs = [problem(c, w, m) for c, w, m in space.load_errors]
    by_id = {}
    for path, o in space.entries:
        oid = o.get('id')
        if isinstance(oid, str):
            by_id.setdefault(oid, []).append(path)
    for oid, paths in by_id.items():
        if len(paths) > 1:
            errs.append(problem('ID_DUP', oid, f'同一 ID 出现在多个文件：{", ".join(paths)}'))
    known = {oid: o.get('type') for oid, o in space.objects.items()}

    spaces = [p for p, o in space.entries if o.get('type') == 'space']
    if not spaces:
        errs.append(problem('SPACE_MISSING', 'space.json', '缺设计空间对象 space.json（type=space）'))
    for path, o in space.entries:
        t, oid = o.get('type'), o.get('id')
        if t == 'space':
            expect = 'space.json'
        elif t in TYPES and isinstance(oid, str):
            expect = f'data/{t}/{oid}.json'
        else:
            expect = None
        if expect and path != expect:
            errs.append(problem('FILE_PLACE', path, f'{TYPE_LABEL[t]} {oid} 应存放在 {expect}'))
        errs += validate_object(o, known, space.root)
    errs += _invariants(space.objects)
    return errs


VERIFY_RECORD_KINDS = {'预演', 'spike'}  # design-review 的 kind 取值里能测出数字的两种（05 §20）


def _verifies(o):
    """o 能否当估算的验证项：写了 verify_by 的关键假设，或 kind 为预演 / spike 的过程记录。"""
    if not isinstance(o, dict):
        return False
    if o.get('type') == 'assumption':
        return isinstance(o.get('verify_by'), str) and bool(o['verify_by'].strip())
    if o.get('type') == 'record':
        return str(o.get('kind', '')).strip().lower() in VERIFY_RECORD_KINDS
    return False


def validate_prose(space):
    """返回 (errors, warnings)。"""
    errs, warns = [], []
    known = set(space.objects)
    for sub, need_assert in (('design', True), ('records', False)):
        d = os.path.join(space.root, sub)
        if not os.path.isdir(d):
            continue
        for dirpath, _, files in os.walk(d):
            for fn in sorted(files):
                if not fn.endswith('.md'):
                    continue
                p = os.path.join(dirpath, fn)
                rel = space.rel(p)
                with open(p, encoding='utf-8') as f:
                    text = f.read()
                for n, inner in bodymod.refs(text):
                    where = f'{rel}:{n}'
                    if not idsmod.is_id(inner):
                        errs.append(problem('BODY_REF_FORMAT', where, f'[[{inner}]] 不是合格的对象 ID'))
                    elif inner not in known:
                        errs.append(problem('BODY_REF_BROKEN', where, f'[[{inner}]] 指向的对象不存在'))
                if need_assert:
                    for n, mark, has_ref, snippet in bodymod.assertions(text):
                        if mark in bodymod.NEEDS_REF and not has_ref:
                            errs.append(problem('ASSERT_NO_REF', f'{rel}:{n}',
                                                f'〔{mark}〕断言缺 [[ID]] 引用：「{snippet}」（02 §8 Q2）'))
                    for n, mark, ids, numeric, snippet in bodymod.assertion_details(text):
                        if mark == '假设' and numeric and ids and not any(_verifies(space.objects.get(i)) for i in ids):
                            warns.append(problem('ESTIMATE_UNVERIFIED', f'{rel}:{n}',
                                                 f'〔假设〕里有数字，按估算处理，但所挂 [[ID]] 里没有验证项：「{snippet}」；'
                                                 '挂一条写了 verify_by 的关键假设，或 kind 为 预演 / spike 的过程记录；'
                                                 '数字已核实的改标〔事实〕（05 §20）'))
    bodies = set()
    for oid, o in space.objects.items():
        if o.get('type') in BODY_DIR and isinstance(o.get('body'), str):
            bodies.add(os.path.normpath(o['body']).replace(os.sep, '/'))
            exists = os.path.isfile(os.path.join(space.root, o['body']))
            if o['type'] == 'unit' and o.get('status') in ('收敛中', '可交接', '已交接') and not exists:
                errs.append(problem('BODY_MISSING', oid, f'单元已到 {o["status"]}，正文 {o["body"]} 不存在（01:54）'))
            elif not exists and o['type'] == 'record':
                warns.append(problem('BODY_MISSING', oid, f'过程记录正文 {o["body"]} 还不存在'))
    for oid, o in sorted(space.objects.items()):
        if o.get('type') != 'snapshot':
            continue
        pth = o.get('path')
        if not isinstance(pth, str):
            warns.append(problem('SNAPSHOT_UNVERIFIED', oid, '快照没写 path，内容无从核对；用 snapshot add 从本地或标准输入导入'
                                                             '（先扫后落盘），手工 new snapshot 的登记视为待核验'))
        elif not os.path.exists(os.path.join(space.root, *pth.split('/'))):
            warns.append(problem('SNAPSHOT_UNVERIFIED', oid, f'快照目录 {pth} 不存在，内容无从核对；用 snapshot add 从本地或'
                                                             '标准输入导入（先扫后落盘），手工 new snapshot 的登记视为待核验'))
        elif not isinstance(o.get('scan'), dict):
            warns.append(problem('SNAPSHOT_UNVERIFIED', oid, f'快照目录 {pth} 在，但没有 scan 记录，不是经 snapshot add 先扫后落盘的；'
                                                             '视为待核验，用 dd scan 扫一遍并由人确认'))
    for oid, o in sorted(space.objects.items()):
        sf = o.get('snapshot_file') if o.get('type') == 'fact' else None
        snap = space.objects.get(o.get('snapshot')) if isinstance(sf, str) else None
        pth = snap.get('path') if isinstance(snap, dict) else None
        if isinstance(pth, str) and os.path.isdir(os.path.join(space.root, *pth.split('/'))) \
                and not os.path.isfile(os.path.join(space.root, *pth.split('/'), *sf.split('/'))):
            warns.append(problem('SNAPSHOT_FILE_MISSING', oid, f'snapshot_file={sf} 在快照 {o["snapshot"]} 的目录 {pth} 里不存在；'
                                                               'stale 比不了内容、只能按时间判。按快照里的实际路径 set snapshot_file'))
    for oid, o in sorted(space.objects.items()):
        if o.get('type') == 'unit' and naming.follows_unit_convention(oid, o.get('body')):
            want = naming.unit_body(oid, o.get('title'))
            if os.path.normpath(o['body']).replace(os.sep, '/') != want:
                warns.append(problem('BODY_NAME_OUTDATED', oid, f'正文 {o["body"]} 与标题算出的文件名 {want} 不一致'
                                                                '（06 §2）；先 dd rename-bodies --dry-run 看清单，再去掉 --dry-run 执行'))
    d = os.path.join(space.root, 'design')
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if fn.endswith('.md') and f'design/{fn}' not in bodies:
                warns.append(problem('BODY_ORPHAN', f'design/{fn}', '没有任何设计单元的 body 指向这份正文'))
    for oid, o in space.objects.items():
        for r in o.get('refs', []) if isinstance(o.get('refs'), list) else []:
            if isinstance(r, dict) and r.get('rel') == 'corrects':
                tgt = space.objects.get(r.get('to'), {})
                if tgt.get('status') not in (None, '被修正'):
                    warns.append(problem('CORRECTS_PENDING', r['to'],
                                         f'{oid} 以 corrects 修正它，但它的状态仍是 {tgt.get("status")}；用 move 改为 被修正'))
            if isinstance(r, dict) and r.get('rel') == 'supersedes' and o.get('type') == 'unit':
                tgt = space.objects.get(r.get('to'), {})
                if tgt.get('type') == 'unit' and tgt.get('status') != '作废':
                    fix = (f'先 dd move {r["to"]} 收敛中 --note "<退回原因>"，再 dd supersede {oid} {r["to"]}'
                           if tgt.get('status') == '已交接' else f'用 dd supersede {oid} {r["to"]} 补上作废')
                    warns.append(problem('SUPERSEDED_ALIVE', r['to'],
                                         f'{oid} 以 supersedes 取代它，但它的状态仍是 {tgt.get("status")}；{fix}（05 §20）'))
    anchored = {oid for oid, o in space.objects.items()
                for r in (o.get('refs') if isinstance(o.get('refs'), list) else [])
                if isinstance(r, dict) and r.get('rel') == 'blocks'
                and (space.objects.get(r.get('to')) or {}).get('type') == 'unit'}
    for oid, o in sorted(space.objects.items()):
        t = o.get('type')
        pending = (t == 'issue' and o.get('grade') == '拍板级' and o.get('status') == '待答') \
            or (t == 'mismatch' and o.get('owed') != [])
        reason = o.get('unanchored_reason')
        if pending and oid not in anchored and not (isinstance(reason, str) and reason.strip()):
            what = '待答的拍板级事项' if t == 'issue' else '未处置的错位'
            warns.append(problem('BLOCKER_UNANCHORED', oid,
                                 f'{what}没有 blocks 任何单元：卡哪个单元就 link {oid} blocks <单元ID>；'
                                 f'确实不卡任何单元的，set {oid} unanchored_reason="<一句话理由>" 豁免（07 §21 Q1-a、08 §24）'))
    if autonomy_of(space) != AUTONOMY_FULL:
        for oid, o in sorted(space.objects.items()):
            if o.get('type') == 'decision' and o.get('status') == PROVISIONAL:
                warns.append(problem('PROVISIONAL_PENDING_CONFIRM', oid,
                                     f'空间档位已不是全自动（{autonomy_of(space)}），这条 AI 暂定拍板仍待负责人处置：'
                                     f'确认用 dd confirm {oid} --decider <负责人>；推翻用新拍板 corrects 它、或 move 已撤题。'
                                     '交接门禁在它被处置前不放行依赖它的单元（08 §24 Q6-a）'))
    return errs, warns


# ---------- move 的流转判定 ----------

def check_transition(space, obj, to, note, via_confirm=False):
    """只判「这一步流转」本身；目标状态的不变式由写后 validate_data 判。
    via_confirm：只有 ops.confirm 传 True；AI 暂定 → 已定 必须经 dd confirm（要同时把 decider 改成负责人）。"""
    t, oid, frm = obj['type'], obj['id'], obj.get('status')
    m = MACHINES.get(t)
    if m is None:
        return [problem('NO_MACHINE', oid, f'{TYPE_LABEL[t]}没有状态机，不能 move')]
    if to not in m['states']:
        return [problem('STATUS_VALUE', oid, f'{to!r} 不是{TYPE_LABEL[t]}的状态之一：{" / ".join(m["states"])}')]
    if frm in m['terminal']:
        return [problem('TRANSITION_TERMINAL', oid, f'{frm} 是终态，不能再流转')]
    if (frm, to) not in m['edges']:
        outs = [b for a, b in m['edges'] if a == frm]
        hint = f'从 {frm} 只能到：{" / ".join(outs)}' if outs else f'{frm} 没有定义任何出口'
        return [problem('TRANSITION_UNDEFINED', oid,
                        f'{frm} → {to} 规格未定义，按保守原则拒绝；{hint}')]
    errs = []
    if t == 'decision' and (frm, to) == (PROVISIONAL, '已定') and not via_confirm:
        errs.append(problem('GUARD_CONFIRM', oid, f'AI 暂定 → 已定 要由负责人确认，用 dd confirm {oid} --decider <负责人>（同时把 decider 改为负责人），不用 move'))
    if _note_required(t, frm, to) and not (note and note.strip()):
        errs.append(problem('GUARD_NOTE', oid, f'{frm} → {to} 必须用 --note 写理由'))
    if t == 'issue' and (frm, to) == ('已登记', '待答') and obj.get('grade') == '留给实施期':
        errs.append(problem('GUARD_GRADE', oid, '留给实施期的事项没有转拍板级的出口（01:67-68 只写了默认项、有意不定可转）'))
    if t == 'unit' and (frm, to) == ('探索中', '收敛中'):
        p = os.path.join(space.root, obj.get('body', ''))
        if not (os.path.isfile(p) and os.path.getsize(p) > 0):
            errs.append(problem('GUARD_BODY', oid, f'进入收敛中要先有设计正文：{obj.get("body")} 不存在或为空（01:54）'))
    return errs
