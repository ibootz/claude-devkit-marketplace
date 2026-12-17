"""写操作：init / new / set / move / link / unlink / supersede。

每个写操作走同一个闸 _commit：先对现状跑数据层校验，不过就拒绝（列出现存问题）；
再对改后的内存副本跑一次，不过也拒绝；两次都过才落盘，然后调 after_write。
"""
import json
import os
from datetime import datetime

from . import ids as idsmod
from . import naming, rename, store
from .schema import (AUTONOMY_FULL, LEGACY_FIELDS, MACHINES, PROVISIONAL, READONLY_FIELDS, RELS, SCHEMA_VERSION, SPECIFIC,
                     TYPE_LABEL, TYPES, field_spec)
from .validate import autonomy_of, check_transition, problem, rel_allowed, rel_rule_text, validate_data


class DDError(Exception):
    def __init__(self, problems, hint=None):
        super().__init__('; '.join(p['message'] for p in problems))
        self.problems = problems
        self.hint = hint


# 本进程最近一次写命令产生的警告（自动 render 失败等）；cli 每条命令开始前清空、结束时并入回执。
WARNINGS = []


def after_write(space):
    """写命令成功后自动 render（02 §5「写命令成功后自动跑 render」）。

    此时数据已落盘，render 失败不能再报「被拒绝」：转成 RENDER_FAILED 警告，提示手动重跑 render。"""
    from . import views
    try:
        views.render(space)
    except Exception as e:  # noqa: BLE001  视图失败不影响已落盘的数据
        WARNINGS.append(problem('RENDER_FAILED', 'views/',
                                f'数据已写入，但自动生成视图失败：{type(e).__name__}: {e}；'
                                '修好原因后跑 dd.py render 重新生成'))


FIX_HINT = ('空间里已有数据层问题，任何写命令都先拒绝。按上面每条的 where 找到 '
            'space.json 或 data/<type>/<ID>.json，手改修好后跑 check 确认，再重试本命令。')


def _precheck(space):
    """写操作入口先校验现存数据：不干净就拒绝，也免得后续逻辑踩到手改坏的字段。"""
    before = validate_data(space)
    if before:
        raise DDError(before, FIX_HINT)


def _commit(space, changed, before_save=None):
    """before_save：校验通过后、落盘前要做的文件操作（如单元正文改名）；它抛 DDError 时什么都不写。"""
    _precheck(space)
    after_sp = space.copy_with(changed)
    after = validate_data(after_sp)
    if after:
        raise DDError(after, '本次改动会让数据不合规，已拒绝写入，未改动任何文件。')
    if before_save is not None:
        before_save()
    for o in changed:
        space.save(o)
    after_write(after_sp)
    return after_sp


# ---------- 值解析：按 schema 声明的类型把命令行字符串转成 JSON 值 ----------

def parse_value(type_, name, raw):
    spec = field_spec(type_, name)
    if spec is None:
        allowed = sorted(set(SPECIFIC[type_]) | {'basis', 'strength', 'clock', 'title', 'owner'})
        raise DDError([problem('FIELD_UNKNOWN', name,
                               f'{TYPE_LABEL[type_]}没有字段 {name}；可设的字段：{", ".join(allowed)}')])
    if name in READONLY_FIELDS:
        how = {'status': '用 move 改状态', 'refs': '用 link / unlink 改引用'}.get(name, '由脚本维护')
        raise DDError([problem('FIELD_READONLY', name, f'{name} 不能用 set 改：{how}')])
    kind = spec if isinstance(spec, str) else spec[0]
    try:
        if kind == 'bool':
            if raw not in ('true', 'false'):
                raise ValueError('写 true 或 false')
            return raw == 'true'
        if kind == 'int':
            return int(raw)
        if kind in ('strlist', 'reflist'):
            if raw.lstrip().startswith('['):
                return json.loads(raw)
            return [x.strip() for x in raw.split(',') if x.strip()]
        if kind in ('dict', 'list'):
            return json.loads(raw)
    except ValueError as e:
        raise DDError([problem('FIELD_TYPE', name, f'{name} 的值 {raw!r} 解析失败：{e}')])
    return raw


def parse_assignments(type_, pairs):
    out = {}
    for p in pairs or []:
        if '=' not in p:
            raise DDError([problem('USAGE', p, f'--set 的参数应写成 字段=值，收到 {p!r}')])
        k, v = p.split('=', 1)
        out[k.strip()] = parse_value(type_, k.strip(), v)
    return out


# ---------- 有条件交接三项 → clock 同步（05 §15）----------

def earliest_recheck(conditions, tz=None):
    """conditions 里最早的 recheck_at：返回 (原值, 到期时刻)；没有合格条目返回 (None, None)。"""
    from .analysis import deadline_dt
    best = (None, None)
    for c in conditions if isinstance(conditions, list) else []:
        v = c.get('recheck_at') if isinstance(c, dict) else None
        d = deadline_dt(v, tz) if isinstance(v, str) else None
        if d is not None and (best[1] is None or d < best[1]):
            best = (v, d)
    return best


def sync_conditions_clock(obj, fields):
    """本次写入带了单元 conditions 时，把最早的 recheck_at 并进 clock.deadline：
    clock 已有更早（或同刻）的 deadline 就保留；只动 deadline，trigger / on_expire 原样保留。
    返回 CLOCK_SYNCED 提示（没改返回 None）；调用方在 _commit 成功后再并入 WARNINGS，被拒的写入不报。"""
    from datetime import timezone
    from .analysis import deadline_dt
    if obj.get('type') != 'unit' or 'conditions' not in fields:
        return None
    tz = datetime.now(timezone.utc).astimezone().tzinfo
    v, d = earliest_recheck(obj.get('conditions'), tz)
    if v is None:
        return None
    ck = obj.get('clock')
    if ck is not None and not isinstance(ck, dict):
        return None  # 形状不对交给校验报
    ck = dict(ck or {})
    old = ck.get('deadline')
    od = deadline_dt(old, tz) if isinstance(old, str) else None
    if od is not None and od <= d:
        return None
    ck['deadline'] = v
    obj['clock'] = ck
    return problem('CLOCK_SYNCED', obj['id'], f'clock.deadline {old or "（原无）"} → {v}：取 conditions 里最早的重核时点'
                                              '（05 §15）；clock 其余子项未动')


def fill_judgment_at(obj, fields, now):
    """本次写入带了单元 gate_judgments 时，给没写 at 的条目补上本次写入时刻（05 §17）。
    gate 拿 at 与候选对象的 updated 比，判这条人判是否已被后来的变化盖过。"""
    if obj.get('type') != 'unit' or 'gate_judgments' not in fields or not isinstance(obj.get('gate_judgments'), dict):
        return
    for item in obj['gate_judgments'].values():
        if isinstance(item, dict) and 'at' not in item:
            item['at'] = now


def _note(p):
    if p:
        WARNINGS.append(p)


# ---------- init ----------

def init(path, title, owner, kind, extra_pairs=None, rng=None, now=None):
    root = os.path.abspath(path)
    if os.path.exists(os.path.join(root, store.SPACE_FILE)):
        raise DDError([problem('SPACE_EXISTS', root, '这里已经有 space.json，不重复立项')])
    outer = store.find_root(os.path.dirname(root))
    if outer:
        raise DDError([problem('SPACE_NESTED', root, f'上层目录 {outer} 已是设计空间，不嵌套立项')])
    now = now or store.now_iso()
    obj = {'schema': SCHEMA_VERSION, 'id': idsmod.new_id('space', set(), rng), 'type': 'space',
           'title': title, 'owner': owner, 'created': now, 'updated': now, 'kind': kind}
    obj.update(parse_assignments('space', extra_pairs))
    sp = store.Space(root)
    errs = validate_data(sp.copy_with([obj]))
    if errs:
        raise DDError(errs, '立项参数不合规，未创建任何文件。')
    for d in store.SUBDIRS:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    sp.save(obj)
    after_write(sp.copy_with([obj]))
    return obj


# ---------- new ----------

def new(space, type_, title, owner, status=None, pairs=None, rng=None, now=None):
    if type_ == 'space':
        raise DDError([problem('USAGE', 'space', '设计空间用 init 建，不用 new')])
    if type_ not in TYPES:
        raise DDError([problem('TYPE_VALUE', type_, f'类型应为 {", ".join(t for t in TYPES if t != "space")} 之一')])
    _precheck(space)
    fields = parse_assignments(type_, pairs)
    now = now or store.now_iso()
    try:
        oid = idsmod.new_id(type_, set(space.objects), rng)
    except idsmod.IdExhausted as e:
        raise DDError([problem('ID_EXHAUSTED', type_, str(e))])
    obj = {'schema': SCHEMA_VERSION, 'id': oid, 'type': type_, 'title': title, 'owner': owner,
           'created': now, 'updated': now}
    m = MACHINES.get(type_)
    if m is not None:
        if status is None:
            status = _default_status(type_, fields)
        if status is None:
            raise DDError([problem('STATUS_REQUIRED', type_,
                                   f'{TYPE_LABEL[type_]}新建时必须用 --status 指定：{" / ".join(m["initial"])}')])
        if status not in m['initial']:
            raise DDError([problem('STATUS_INITIAL', type_,
                                   f'{TYPE_LABEL[type_]}新建时状态只能是 {" / ".join(m["initial"])}，收到 {status}')])
        if status == PROVISIONAL and autonomy_of(space) != AUTONOMY_FULL:
            raise DDError([problem('PROVISIONAL_NOT_ALLOWED', type_,
                                   f'AI 暂定 只能在空间档位为全自动时写入，当前是「{autonomy_of(space)}」；'
                                   f'要全自动先 dd set <空间ID> autonomy={AUTONOMY_FULL}，否则按引导、推进档把建议交负责人拍板（08 §24 Q6-a）')])
        obj['status'] = status
    elif status is not None:
        raise DDError([problem('STATUS_FORBIDDEN', type_, f'{TYPE_LABEL[type_]}没有状态机，不能带 --status')])
    if type_ == 'unit':
        obj['body'] = naming.unit_body(oid, title)
    elif type_ == 'record':
        day = datetime.fromisoformat(now).strftime('%Y%m%d')
        obj['body'] = naming.record_body(day, oid, title)
    obj.update(fields)
    synced = sync_conditions_clock(obj, fields)
    fill_judgment_at(obj, fields, now)
    _commit(space, [obj])
    _note(synced)
    return obj


def _default_status(type_, fields):
    if type_ == 'issue':
        g = fields.get('grade')
        if g is None:
            return '新事项'
        return '待答' if g == '拍板级' else '已登记'
    if type_ == 'decision':
        return None
    return MACHINES[type_]['initial'][0]


# ---------- set ----------

def _get(space, oid):
    _precheck(space)
    o = space.objects.get(oid)
    if o is None:
        raise DDError([problem('NOT_FOUND', oid, f'空间里没有 {oid}；用 check 或查看 data/ 确认 ID')])
    return json.loads(json.dumps(o))


def set_fields(space, oid, pairs, unsets=None, now=None, also=None):
    """改设计单元 title（且没同时给 body）时，按 06 §3 同步改正文文件名与指向它的链接；
    空间外一并改写的目录 = 空间字段 link_roots + also（--also 临时追加）。"""
    obj = _get(space, oid)
    fields = parse_assignments(obj['type'], pairs)
    for k in unsets or []:
        legacy = k in LEGACY_FIELDS.get(obj['type'], ())  # 已删除的旧字段只能清掉（schema.LEGACY_FIELDS）
        if (field_spec(obj['type'], k) is None and not legacy) or k in READONLY_FIELDS or k in ('title', 'owner'):
            raise DDError([problem('FIELD_READONLY', k, f'{k} 不能 --unset')])
        obj.pop(k, None)
    if not fields and not unsets:
        raise DDError([problem('USAGE', oid, 'set 至少要一个 字段=值 或 --unset 字段')])
    obj.update(fields)
    synced = sync_conditions_clock(obj, fields)
    now = now or store.now_iso()
    fill_judgment_at(obj, fields, now)
    obj['updated'] = now
    before = None
    if obj['type'] == 'unit' and 'title' in fields and 'body' not in fields:
        items, _ = rename.plan(space, titles={oid: obj['title']}, only={oid})
        if items:
            bad = rename.conflicts(space, items)
            if bad:
                raise DDError(bad, '改标题会让正文改名撞上已有文件，已拒绝，未改动任何文件。')
            obj['body'] = items[0]['new']

            def before():
                dirs, skipped_roots = rename.link_roots(space, also)
                try:
                    r = rename.apply(space.root, items, dirs, skipped_roots=skipped_roots)
                except rename.RenameError as e:
                    raise DDError(e.problems)
                WARNINGS.append(problem('BODY_RENAMED', oid, rename.text_of(r)))
    _commit(space, [obj], before)
    _note(synced)
    return obj


def rename_bodies(space, only=None, also=None, dry_run=False, now=None):
    """把单元正文改成 design/<ID>-<标题>.md（06 §3）。返回 (回执, skipped)。"""
    _precheck(space)
    for x in only or []:
        if x not in space.objects or space.objects[x].get('type') != 'unit':
            raise DDError([problem('NOT_FOUND', x, f'{x} 不是本空间的设计单元')])
    items, skipped = rename.plan(space, only=set(only) if only else None)
    bad = rename.conflicts(space, items)
    if bad:
        raise DDError(bad, '有单元的目标文件名已被占用，整条命令已拒绝，未改动任何文件。')
    dirs, skipped_roots = rename.link_roots(space, also)
    if dry_run or not items:
        return dict(rename.apply(space.root, items, dirs, dry_run=True, skipped_roots=skipped_roots),
                    dry_run=dry_run), skipped
    now = now or store.now_iso()
    changed = []
    for it in items:
        o = json.loads(json.dumps(space.objects[it['id']]))
        o['body'] = it['new']
        o['updated'] = now
        changed.append(o)
    box = {}

    def before():
        try:
            box['r'] = rename.apply(space.root, items, dirs, skipped_roots=skipped_roots)
        except rename.RenameError as e:
            raise DDError(e.problems)
    _commit(space, changed, before)
    return box['r'], skipped


# ---------- move ----------

def move(space, oid, to, note=None, by=None, pairs=None, now=None):
    obj = _get(space, oid)
    errs = check_transition(space, obj, to, note)
    if errs:
        raise DDError(errs, '流转被拒绝，未改动任何文件。')
    now = now or store.now_iso()
    frm = obj['status']
    fields = parse_assignments(obj['type'], pairs)
    obj.update(fields)
    synced = sync_conditions_clock(obj, fields)
    fill_judgment_at(obj, fields, now)
    entry = {'at': now, 'from': frm, 'to': to, 'by': by or obj['owner'], 'note': note or ''}
    obj.setdefault('history', []).append(entry)
    obj['status'] = to
    obj['updated'] = now
    _commit(space, [obj])
    _note(synced)
    return obj


# ---------- confirm ----------

def confirm(space, did, decider, note=None, now=None):
    """负责人确认一条 AI 暂定拍板：转已定，decider 改为给定的负责人，history 的 by 记负责人（08 §24 Q6-a）。
    advice 留在对象上作留痕。推翻不走本命令：新拍板 corrects 它再 move 被修正，或 move 已撤题。"""
    obj = _get(space, did)
    if obj.get('type') != 'decision':
        raise DDError([problem('CONFIRM_TYPE', did, f'{did} 是{TYPE_LABEL.get(obj.get("type"), obj.get("type"))}；confirm 只用于拍板')])
    if obj.get('status') != PROVISIONAL:
        raise DDError([problem('CONFIRM_STATE', did, f'{did} 的状态是「{obj.get("status")}」，不是 {PROVISIONAL}，无需确认')])
    if not isinstance(decider, str) or not decider.strip():
        raise DDError([problem('USAGE', did, 'confirm 要用 --decider 给出确认的负责人')])
    errs = check_transition(space, obj, '已定', note, via_confirm=True)
    if errs:
        raise DDError(errs, '确认被拒绝，未改动任何文件。')
    now = now or store.now_iso()
    old = obj.get('decider')
    obj['decider'] = decider.strip()
    text = (note or '').strip() or f'负责人确认{"（原 decider：" + old + "）" if old else ""}'
    obj.setdefault('history', []).append({'at': now, 'from': PROVISIONAL, 'to': '已定', 'by': decider.strip(), 'note': text})
    obj['status'] = '已定'
    obj['updated'] = now
    _commit(space, [obj])
    return obj


# ---------- supersede ----------

def supersede(space, new_id, old_ids, note=None, by=None, now=None):
    """合并单元：新单元对每个旧单元写 supersedes，旧单元转作废，一次原子写入（05 §20）。

    旧单元已作废时只补引用；已有这条 supersedes 时只补作废；两样都齐的报 SUPERSEDE_NOOP。
    旧单元已交接时拒绝：状态机没有「已交接 → 作废」，先 move 退回收敛中再取代。"""
    new = _get(space, new_id)
    if new.get('type') != 'unit':
        raise DDError([problem('SUPERSEDE_TYPE', new_id, f'{new_id} 是{TYPE_LABEL.get(new.get("type"), new.get("type"))}；'
                                                          'supersede 只用于设计单元。交接包的取代链由 handoff --supersedes 写')])
    if not old_ids:
        raise DDError([problem('USAGE', new_id, '至少给一个被取代的单元 ID')])
    now = now or store.now_iso()
    errs, olds, refs = [], [], new.setdefault('refs', [])
    seen = set()
    for oid in old_ids:
        if oid in seen:
            continue
        seen.add(oid)
        if oid == new_id:
            errs.append(problem('REF_SELF', oid, '单元不能取代自己'))
            continue
        o = space.objects.get(oid)
        if o is None:
            errs.append(problem('NOT_FOUND', oid, f'空间里没有 {oid}；用 list --type unit 查 ID'))
            continue
        if o.get('type') != 'unit':
            errs.append(problem('SUPERSEDE_TYPE', oid, f'{oid} 是{TYPE_LABEL.get(o.get("type"), o.get("type"))}，不是设计单元'))
            continue
        linked = any(r.get('rel') == 'supersedes' and r.get('to') == oid for r in refs)
        dead = o.get('status') == '作废'
        if linked and dead:
            errs.append(problem('SUPERSEDE_NOOP', oid, f'{new_id} 已取代 {oid}，{oid} 也已作废，无需再做'))
            continue
        if o.get('status') == '已交接':
            errs.append(problem('SUPERSEDE_HANDED', oid, f'{oid} 已交接，状态机没有「已交接 → 作废」；先 dd move {oid} 收敛中 '
                                                          '--note "<退回原因>"，再重跑本命令；新一版交接包由 handoff 出'))
            continue
        if not linked:
            refs.append({'rel': 'supersedes', 'to': oid})
        if not dead:
            o = json.loads(json.dumps(o))
            text = note or f'被 {new_id} 取代'
            bad = check_transition(space, o, '作废', text)
            if bad:
                errs += bad
                continue
            o.setdefault('history', []).append({'at': now, 'from': o['status'], 'to': '作废',
                                                'by': by or o['owner'], 'note': text})
            o['status'] = '作废'
            o['updated'] = now
            olds.append(o)
    if errs:
        raise DDError(errs, '取代被拒绝，未改动任何文件。')
    new['updated'] = now
    _commit(space, [new] + olds)
    return new, olds


# ---------- link / unlink ----------

def link(space, oid, rel, to, note=None, now=None):
    obj = _get(space, oid)
    if to not in space.objects:
        raise DDError([problem('REF_BROKEN', oid, f'{to} 不存在，不能引用')])
    from_t, to_t = obj['type'], space.objects[to].get('type')
    if rel not in RELS:
        raise DDError([problem('REF_REL', oid, f'rel={rel!r} 不在 02 §4 的取值里')])
    if not rel_allowed(rel, from_t, to_t):
        raise DDError([problem('REF_TYPE', oid,
                               f'{rel} 不能从{TYPE_LABEL[from_t]}指向{TYPE_LABEL[to_t]}；{rel} 只允许 {rel_rule_text(rel)}')])
    refs = obj.setdefault('refs', [])
    if any(r.get('rel') == rel and r.get('to') == to for r in refs):
        raise DDError([problem('REF_DUP', oid, f'已有 {rel} → {to}')])
    item = {'rel': rel, 'to': to}
    if note:
        item['note'] = note
    refs.append(item)
    obj['updated'] = now or store.now_iso()
    _commit(space, [obj])
    return obj


def unlink(space, oid, rel, to, now=None):
    obj = _get(space, oid)
    refs = obj.get('refs', [])
    keep = [r for r in refs if not (r.get('rel') == rel and r.get('to') == to)]
    if len(keep) == len(refs):
        raise DDError([problem('REF_NOT_FOUND', oid, f'{oid} 没有 {rel} → {to} 这条引用')])
    if keep:
        obj['refs'] = keep
    else:
        obj.pop('refs')
    obj['updated'] = now or store.now_iso()
    _commit(space, [obj])
    return obj
