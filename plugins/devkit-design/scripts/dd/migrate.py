"""migrate：按对象的 schema 版本把数据迁到当前版本（02 §2「schema：数据格式版本号，脚本据此做迁移」）。

迁移表 MIGRATIONS：{起始版本 n: 函数(对象) -> 版本 n+1 的新对象}。从对象自己的 schema 起逐级套用到目标版本。
现在只有 schema=1，表是空的；加第 2 版时在这里登记 {1: _v1_to_v2}，并把 schema.SCHEMA_VERSION 改成 2。
_noop_example 是写法示例（只改版本号、不动字段），测试用它验证框架，不登记进表。

不走写命令的闸（ops._commit）：数据层校验只认当前版本，迁移前的数据必然过不了。做法是
读原始 JSON → 在内存里逐级迁移 → 对迁移后的全量对象跑一次数据层校验 → 全部通过才落盘，否则一个字节都不写。
遇到比目标版本还新、不是整数、或缺迁移函数的版本，一律拒绝。
"""
import json
import os

from . import store
from .schema import SCHEMA_VERSION
from .ops import DDError
from .validate import problem, validate_data


def _noop_example(obj):
    """迁移函数写法示例：返回新对象，不改入参；版本号由框架改，函数只管字段。"""
    return dict(obj)


MIGRATIONS = {}


MigrateError = DDError  # 与写命令同一种拒绝，cli 统一处理


def _raw_files(root):
    out = []
    sp = os.path.join(root, store.SPACE_FILE)
    if os.path.isfile(sp):
        out.append(sp)
    data = os.path.join(root, 'data')
    for d, dirs, fs in os.walk(data):
        dirs.sort()
        out += [os.path.join(d, f) for f in sorted(fs) if f.endswith('.json')]
    return out


def plan(root, target=SCHEMA_VERSION, migrations=None):
    """返回 (待改 [(路径, 新对象, 起始版本)], 问题)。不落盘。"""
    migrations = MIGRATIONS if migrations is None else migrations
    todo, probs = [], []
    for p in _raw_files(root):
        rel = os.path.relpath(p, root).replace(os.sep, '/')
        try:
            with open(p, encoding='utf-8') as f:
                obj = json.load(f)
        except (OSError, ValueError) as e:
            probs.append(problem('FILE_UNREADABLE', rel, f'不是合法的 UTF-8 JSON：{e}'))
            continue
        v = obj.get('schema') if isinstance(obj, dict) else None
        if not isinstance(v, int) or isinstance(v, bool):
            probs.append(problem('SCHEMA_UNKNOWN', rel, f'schema={v!r} 不是整数版本号，无从迁移'))
            continue
        if v > target:
            probs.append(problem('SCHEMA_UNKNOWN', rel, f'schema={v} 比本工具支持的 {target} 还新；先升级插件'))
            continue
        cur, start = obj, v
        while v < target:
            fn = migrations.get(v)
            if fn is None:
                probs.append(problem('SCHEMA_UNKNOWN', rel, f'schema={start} 没有迁移路径（缺 {v} → {v + 1} 的迁移函数）'))
                break
            cur = dict(fn(cur))
            v += 1
            cur['schema'] = v
        else:
            if start != target:
                todo.append((p, cur, start))
    return todo, probs


def migrate(root, target=SCHEMA_VERSION, migrations=None, dry_run=False):
    todo, probs = plan(root, target, migrations)
    if probs:
        raise MigrateError(probs, '迁移被拒绝，未改动任何文件。')
    result = {'target': target, 'migrated': [{'path': os.path.relpath(p, root).replace(os.sep, '/'), 'from': s,
                                              'to': target} for p, _, s in todo], 'dry_run': dry_run}
    if not todo:
        result['message'] = f'全部对象已是 schema={target}，无需迁移'
        return result
    if target == SCHEMA_VERSION:
        sp = store.Space.load(root)
        after = sp.copy_with([o for _, o, _ in todo])
        errs = validate_data(after)
        if errs:
            raise MigrateError(errs, '迁移后的数据过不了数据层校验，未改动任何文件；迁移函数有缺陷。')
    if dry_run:
        return result
    for p, o, _ in todo:
        store.write_json(p, o)
    return result
