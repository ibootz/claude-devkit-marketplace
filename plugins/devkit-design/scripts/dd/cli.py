"""dd.py 的命令行。说明文字给 agent 读：每个子命令写清做什么、何时被拒、拒了怎么办。"""
import argparse
import json
import os
import sys
from datetime import datetime

from . import analysis, ops, query, store, textout, views
from .schema import MACHINES, RELS, TYPE_LABEL, TYPES
from .validate import validate_data, validate_prose

EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
READ_ONLY = {'show', 'list', 'graph', 'impact', 'stale', 'coverage', 'clock', 'brief'}

DESCRIPTION = """devkit-design 设计空间的数据工具：对象读写与校验、引用图分析、md 视图生成。
data/ 下的 JSON 一律经本工具改，不要手编；写命令落盘前先做数据层校验，不过就拒绝写入；
写成功后自动重新生成 views/ 下的 md 视图（views/ 也不要手改）。

只读命令（show、list、graph、impact、stale、coverage、clock、brief）在数据被手改坏时照常运行，
发现的问题放在 result 里、退出码仍为 0；数据层不合规时 warnings 里另有 DATA_INVALID，提示先跑 check。

退出码：0 成功；1 被拒绝或 check 发现错误（原因逐条列出，每条带稳定的 code）；2 用法错误。
加 --json 输出 {"ok", "command", "result", "errors", "warnings", "hint"}，供程序解析。
空间根目录：--space <目录>；不给时从当前目录向上找 space.json。"""

TYPES_LINE = '，'.join(f'{t}（{TYPE_LABEL[t]}）' for t in TYPES if t != 'space')
STATES_LINE = '；'.join(f'{t}：{" / ".join(m["states"])}' for t, m in MACHINES.items())


def _common():
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument('--space', default=argparse.SUPPRESS, help='设计空间根目录（含 space.json）')
    p.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='输出 JSON 回执')
    return p


def build_parser():
    common = _common()
    ap = argparse.ArgumentParser(prog='dd.py', description=DESCRIPTION,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--space', default=None, help='设计空间根目录（含 space.json）')
    ap.add_argument('--json', action='store_true', default=False, help='输出 JSON 回执')
    sub = ap.add_subparsers(dest='cmd', metavar='<子命令>')
    sub.required = True

    p = sub.add_parser('init', parents=[common], help='立项：在 <目录> 建空间骨架与 space.json',
                       description='在 <目录> 建 data/ design/ records/ snapshots/ views/ 与 space.json。'
                                   '目录里已有 space.json、或上层目录已是设计空间时拒绝。')
    p.add_argument('dir', help='空间根目录，不存在则新建')
    p.add_argument('--title', required=True, help='一句话标题')
    p.add_argument('--owner', required=True, help='负责人')
    p.add_argument('--kind', required=True, help='空间类型：方案交接 / 调研预演 / 讨论对齐')
    p.add_argument('--set', action='append', metavar='字段=值', help='其余字段：goal、answer_user、budget、terms')

    p = sub.add_parser('new', parents=[common], help='新建一个对象',
                       description=f'新建对象并分配 ID（前缀-4 位随机，撞号重抽）。类型：{TYPES_LINE}。\n'
                                   '有状态机的类型不给 --status 时取初始状态；事项按 grade 推出'
                                   '（无 grade→新事项，拍板级→待答，其余→已登记）；拍板必须给 --status。\n'
                                   'unit 的 body 自动设为 design/<ID>.md，record 的 body 自动设为 '
                                   'records/<日期>-<ID>-<标题>.md；正文文件由你另写。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('type', help='对象类型（英文名）')
    p.add_argument('--title', required=True, help='一句话标题')
    p.add_argument('--owner', required=True, help='负责人')
    p.add_argument('--status', help='新建时的状态，只能取该类的初始状态')
    p.add_argument('--set', action='append', metavar='字段=值',
                   help='专有字段或 basis/strength/clock；数组写 JSON 或逗号分隔，对象写 JSON，布尔写 true/false。可重复')

    p = sub.add_parser('set', parents=[common], help='改对象属性（不含状态与引用）',
                       description='改属性。status 用 move 改，refs 用 link / unlink 改；'
                                   'id、type、schema、history、created、updated 由脚本维护。')
    p.add_argument('id', help='对象 ID')
    p.add_argument('assign', nargs='*', metavar='字段=值')
    p.add_argument('--unset', action='append', metavar='字段', help='删掉一个可选字段，可重复')

    p = sub.add_parser('move', parents=[common], help='改状态（按状态机校验）',
                       description=f'按状态机流转并追加 history。各类状态：{STATES_LINE}。\n'
                                   '终态不可出；规格没写的流转一律拒绝，报错会列出当前状态能去哪里。\n'
                                   '要同时改属性（如事项转拍板级要改 grade）用 --set，与状态一起原子写入。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', help='对象 ID')
    p.add_argument('to', help='目标状态')
    p.add_argument('--note', help='理由；作废、退回收敛中必填')
    p.add_argument('--by', help='谁改的，缺省取对象的 owner')
    p.add_argument('--set', action='append', metavar='字段=值', help='随本次流转一起改的属性')

    rels = '、'.join(RELS)
    p = sub.add_parser('link', parents=[common], help='加一条引用 <ID> <rel> <目标ID>',
                       description=f'在 <ID> 的 refs 里加 {{rel, to, note}}。rel 取值：{rels}；'
                                   '两端类型不符 02 §4 表时拒绝，报错会写出该 rel 允许的两端类型。')
    p.add_argument('id', help='引用发出方')
    p.add_argument('rel', help='关系类型')
    p.add_argument('to', help='被引用对象 ID')
    p.add_argument('--note', help='说明')

    p = sub.add_parser('unlink', parents=[common], help='删一条引用 <ID> <rel> <目标ID>')
    p.add_argument('id')
    p.add_argument('rel')
    p.add_argument('to')

    sub.add_parser('check', parents=[common], help='全量校验：数据层 + 正文 [[ID]] 与断言',
                   description='数据层：字段、取值、状态流转历史、ID、文件位置、引用的 rel 与两端类型、断链、状态不变式。\n'
                               '正文层：design/ 与 records/ 里 [[ID]] 的格式与断链；design/ 里〔事实〕〔假设〕'
                               '断言必须带 [[ID]]（断言 = 从标记到同块内下一个标记或块尾）；单元到收敛中后正文必须存在。\n'
                               '有错误时退出码 1；警告不影响退出码。',
                   formatter_class=argparse.RawDescriptionHelpFormatter)
    _analysis_parsers(sub, common)
    return ap


def _now_opts(p):
    p.add_argument('--now', help='基准时刻，带时区的 ISO 8601，如 2026-12-13T10:00:00+08:00；缺省取本机当前时刻')
    p.add_argument('--days', type=int, default=7, help='临近到期的窗口天数，缺省 7')


def _analysis_parsers(sub, common):
    p = sub.add_parser('show', parents=[common], help='看一个对象及它引用的、引用它的对象',
                       description='输出对象 JSON、它引用的（refs、basis、ID 字段、正文 [[ID]]）、引用它的，'
                                   '以及它变了会直接波及的对象。间接波及用 impact。')
    p.add_argument('id', help='对象 ID')

    p = sub.add_parser('list', parents=[common], help='按条件列对象（按 created 排序）',
                       description='各条件取交集；--type、--status 可重复或逗号分隔。')
    p.add_argument('--type', action='append', help='对象类型（英文名）')
    p.add_argument('--status', action='append', help='状态')
    p.add_argument('--owner', help='负责人')
    p.add_argument('--grep', help='标题包含的文字')

    p = sub.add_parser('graph', parents=[common], help='导出引用图（json 或 dot 文本）',
                       description='节点是全部对象加断链目标（missing=true）；边带 rel、来源 via、影响流向 flow。'
                                   'dot 是纯文本，可交给 graphviz 另行出图，本工具不调用它。')
    p.add_argument('--format', choices=['json', 'dot'], default='json', help='缺省 json')

    p = sub.add_parser('impact', parents=[common], help='一个对象变了，列出直接与间接受影响的对象',
                       description='沿影响流向广度优先遍历（已访问的不再走，环不会死循环），每个受影响对象给层级与最短路径。\n'
                                   '流向：relies_on、assumes、decided_by、covers、corrects、supersedes、about、basis、正文 [[ID]]、ID 字段'
                                   '——被指向方变了波及发出方；'
                                   'blocks、absorbed_into、raises——发出方变了波及被指向方；binds 双向。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', help='变了的对象 ID')

    sub.add_parser('stale', parents=[common], help='列依据过时、依据失效、断链、孤儿、状态矛盾',
                   description='五类（02 §4），每条带 code：BASIS_OUTDATED 依据过时、BASIS_INVALID 依据失效、'
                               'BROKEN_LINK 断链、ORPHAN 孤儿、STATE_CONFLICT 状态矛盾。\n'
                               '依据过时：事实的 snapshot 被同一上游 taken_at 更晚的快照取代、且 verified_at 不晚于新快照。'
                               '处理：重核事实后 set snapshot=<新快照> verified_at=<时刻>。\n'
                               '依据失效：依赖的对象已作废、被修正（或被 corrects 指向）、已撤题、已推翻、条件失效，'
                               '需求 withdrawn=true，过程记录部分失效；corrects、supersedes、split_from 这类血统边不算。\n'
                               '断链：refs、basis、ID 字段、正文 [[ID]] 指向不存在的对象。\n'
                               '孤儿：没有未作废单元承接的有效需求；没有 covers 的单元；没有 basis 的拍板或标了 strength 的条目。\n'
                               '状态矛盾：可交接或已交接的单元仍有未处置的 blocks 来源；拍板被 corrects 指向却未改为被修正。\n'
                               '有发现时退出码仍为 0，按 result.counts 分支。',
                   formatter_class=argparse.RawDescriptionHelpFormatter)

    sub.add_parser('coverage', parents=[common], help='需求覆盖映射与缺口',
                   description='每条需求由哪些未作废单元 covers；缺口：没有单元承接的有效需求、'
                               '已撤回却仍被承接的需求、没有 covers 的单元。')

    p = sub.add_parser('clock', parents=[common], help='列已到期与临近到期的决策时钟',
                       description='到期 = 最晚时点 <= 基准时刻（恰好到期算到期）；带时区按绝对时刻比较。'
                                   '纯日期的最晚时点当天内都算未到期。已结对象（终态、已证实的假设、'
                                   'owed 为空的错位、landed 的诉求）不计。有发现时退出码仍为 0。')
    _now_opts(p)

    p = sub.add_parser('brief', parents=[common], help='冷启动摘要数据',
                       description='到期与临近到期、失效假设、零阻塞单元、高杠杆卡点（blocks 最多单元的未处置对象）、'
                                   '最近变化（history 倒序）、过时与错误计数。快照比对是第 3 步，本步留空。')
    _now_opts(p)
    p.add_argument('--recent', type=int, default=10, help='最近变化取几条，缺省 10')

    sub.add_parser('render', parents=[common], help='重新生成 views/ 下八个 md 视图',
                   description='写命令成功后会自动跑；手改了正文或想确认视图最新时手动跑。'
                               '数据层有错误时拒绝（视图不基于坏数据生成），先按 check 修好。')


def _split(vals):
    return [x.strip() for v in vals or [] for x in v.split(',') if x.strip()] or None


def _nonneg(args, *names):
    for n in names:
        v = getattr(args, n)
        if v < 0:
            raise analysis.AnalysisError('USAGE', f'--{n}', f'--{n}={v} 不能为负数')


def _now(args):
    return analysis.parse_now(args.now) if args.now else datetime.now().astimezone()


def _space(args):
    root = args.space or store.find_root(os.getcwd())
    if not root or not os.path.isfile(os.path.join(root, store.SPACE_FILE)):
        raise ops.DDError([{'code': 'SPACE_NOT_FOUND', 'where': args.space or os.getcwd(),
                            'message': '找不到设计空间（space.json）'}],
                          '用 --space 指定空间根目录，或先 init 立项。')
    return store.Space.load(root)


def _summary(obj):
    s = f'{obj["id"]}  {obj["type"]}  {obj["title"]}'
    return s + (f'  [{obj["status"]}]' if 'status' in obj else '')


def run(args):
    c = args.cmd
    if c == 'init':
        obj = ops.init(args.dir, args.title, args.owner, args.kind, args.set)
        return {'space': os.path.abspath(args.dir), 'object': obj}, [], f'已立项：{_summary(obj)}'
    if c == 'check':
        sp = _space(args)
        errs = validate_data(sp)
        perrs, warns = validate_prose(sp)
        return {'objects': len(sp.objects)}, errs + perrs, warns
    sp = _space(args)
    if c == 'new':
        obj = ops.new(sp, args.type, args.title, args.owner, args.status, args.set)
        return {'object': obj}, [], f'已新建：{_summary(obj)}'
    if c == 'set':
        obj = ops.set_fields(sp, args.id, args.assign, args.unset)
        return {'object': obj}, [], f'已更新：{_summary(obj)}'
    if c == 'move':
        obj = ops.move(sp, args.id, args.to, args.note, args.by, args.set)
        h = obj['history'][-1]
        return {'object': obj}, [], f'已流转：{obj["id"]} {h["from"]} → {h["to"]}'
    if c == 'link':
        obj = ops.link(sp, args.id, args.rel, args.to, args.note)
        return {'object': obj}, [], f'已引用：{args.id} {args.rel} → {args.to}'
    if c == 'unlink':
        obj = ops.unlink(sp, args.id, args.rel, args.to)
        return {'object': obj}, [], f'已删除引用：{args.id} {args.rel} → {args.to}'
    if c in READ_ONLY:
        bad = validate_data(sp)
        if bad:
            ops.WARNINGS.append({'code': 'DATA_INVALID', 'where': sp.root,
                                 'message': f'数据层有 {len(bad)} 个问题，读不出或重复的对象不在本结果里；先跑 check 修好'})
    if c == 'show':
        r = query.show(sp, args.id)
        return r, [], textout.show(r)
    if c == 'list':
        r = query.list_objects(sp, _split(args.type), _split(args.status), args.owner, args.grep)
        return r, [], textout.list_(r)
    if c == 'graph':
        if args.format == 'dot':
            dot = query.graph_dot(sp)
            return {'format': 'dot', 'dot': dot}, [], dot.rstrip('\n')
        r = query.graph_json(sp)
        return r, [], json.dumps(r, ensure_ascii=False, indent=2)
    if c == 'impact':
        r = analysis.impact(sp, args.id)
        return r, [], textout.impact(r)
    if c == 'stale':
        r = analysis.stale(sp)
        return r, [], textout.stale(r)
    if c == 'coverage':
        r = analysis.coverage(sp)
        return r, [], textout.coverage(r)
    if c == 'clock':
        _nonneg(args, 'days')
        r = analysis.clock(sp, _now(args), args.days)
        return r, [], textout.clock(r)
    if c == 'brief':
        _nonneg(args, 'days', 'recent')
        r = analysis.brief(sp, _now(args), args.days, args.recent)
        return r, [], textout.brief(r)
    if c == 'render':
        errs = validate_data(sp)
        if errs:
            raise ops.DDError(errs, ops.FIX_HINT)
        r = views.render(sp)
        return r, [], f'已生成 views/：改动 {len(r["written"])} 个，未变 {len(r["unchanged"])} 个'
    raise AssertionError(c)


def _emit(as_json, payload, errors, warnings, hint, text):
    if as_json:
        print(json.dumps({'ok': not errors, 'command': payload.get('command'),
                          'result': payload.get('result'), 'errors': errors,
                          'warnings': warnings, 'hint': hint}, ensure_ascii=False, indent=2))
        return
    for e in errors:
        print(f'ERROR {e["code"]} {e["where"]}: {e["message"]}')
    for w in warnings:  # 走 stderr：graph --format dot 的 stdout 要能直接交给 graphviz
        print(f'WARN  {w["code"]} {w["where"]}: {w["message"]}', file=sys.stderr)
    if text:
        print(text)
    if hint:
        print('处理：' + hint)


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    args = build_parser().parse_args(argv)
    payload = {'command': args.cmd}
    ops.WARNINGS.clear()
    try:
        result, errors, extra = run(args)
    except ops.DDError as e:
        _emit(args.json, payload, e.problems, [], e.hint, '')
        return EXIT_USAGE if all(p['code'] == 'USAGE' for p in e.problems) else EXIT_REFUSED
    except analysis.AnalysisError as e:
        usage = e.problem['code'] == 'USAGE'
        _emit(args.json, payload, [e.problem], [], None if usage else '用 list 查对象 ID。', '')
        return EXIT_USAGE if usage else EXIT_REFUSED
    except Exception as e:  # 兜底：不让调用方拿到 traceback 而不是回执
        _emit(args.json, payload, [{'code': 'INTERNAL', 'where': args.cmd,
                                    'message': f'{type(e).__name__}: {e}'}], [],
              '这是 dd.py 自身的缺陷，不是数据问题；先跑 check 看数据，再把这条报错交给插件维护者。', '')
        return EXIT_REFUSED
    payload['result'] = result
    if args.cmd == 'check':
        warns = extra
        text = f'check：{result["objects"]} 个对象，{len(errors)} 个错误，{len(warns)} 个警告'
        _emit(args.json, payload, errors, warns, None, text)
        return EXIT_REFUSED if errors else EXIT_OK
    _emit(args.json, payload, [], list(ops.WARNINGS), None, extra)
    return EXIT_OK
