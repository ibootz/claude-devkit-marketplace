"""dd.py 的命令行。说明文字给 agent 读：每个子命令写清做什么、何时被拒、拒了怎么办。"""
import argparse
import json
import os
import sys

from . import ops, store
from .schema import MACHINES, RELS, TYPE_LABEL, TYPES
from .validate import validate_data, validate_prose

EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2

DESCRIPTION = """devkit-design 设计空间的数据工具：对象的新建、改属性、改状态、加减引用与校验。
data/ 下的 JSON 一律经本工具改，不要手编；写命令落盘前先做数据层校验，不过就拒绝写入。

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
    return ap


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
    raise AssertionError(c)


def _emit(as_json, payload, errors, warnings, hint, text):
    if as_json:
        print(json.dumps({'ok': not errors, 'command': payload.get('command'),
                          'result': payload.get('result'), 'errors': errors,
                          'warnings': warnings, 'hint': hint}, ensure_ascii=False, indent=2))
        return
    for e in errors:
        print(f'ERROR {e["code"]} {e["where"]}: {e["message"]}')
    for w in warnings:
        print(f'WARN  {w["code"]} {w["where"]}: {w["message"]}')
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
    try:
        result, errors, extra = run(args)
    except ops.DDError as e:
        _emit(args.json, payload, e.problems, [], e.hint, '')
        return EXIT_USAGE if all(p['code'] == 'USAGE' for p in e.problems) else EXIT_REFUSED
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
    _emit(args.json, payload, [], [], None, extra)
    return EXIT_OK
