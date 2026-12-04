#!/usr/bin/env python3
"""回合末审查（hooks/stop-audit.js）的运行统计：按判定路径汇总成功、失败次数与耗时。

读 stop-audit.js 写的日志（默认 $TMPDIR/devkit-stop-audit.log，连同轮转出的 .1 一起读），
输出下面几张表：
  1. 每条判定路径（subscription 订阅 / fact 后台事实审查，4.20.0 起；third-party 第三方、fallback 第三方
     失败后回落订阅，只出现在 4.19.0 的旧行里）的成功、失败次数，成功率，成功判定的平均、中位、P90 耗时，
     以及失败原因分布；
     失败原因：timeout 超时、exit-nonzero 退出码非 0、no-structured-output 没有结构化输出、
     bad-verdict-text 文字判定解析不了 等；
  2. 整次审查（kind=run）分组的次数、打回次数与平均、P90 耗时：sync 同步四路审查、fact 后台事实审查
     （这一组的「打回」指叫醒了主模型）；4.19.0 的旧行按「是否开第三方」另列两组；
  3. 后台事实审查被机械闸跳过的次数（kind=skip，4.39.0 起）：short 回复太短、no-anchor 没有反引号、路径、数字、
     状态词，这两类不调模型；
  4. 后台事实审查叫醒之后主模型怎么处理（kind=outcome，4.36.0 起）：按问题种类（事实错误 / 范围不足 / 漏答；
     4.38.0 及之前还有冷审）
     列叫醒次数与采纳率。采纳 = 主模型写了更正块或回「已在 X 处更正」。一次叫醒可能带几种问题、回复只能整体
     分一类，所以另列「单类叫醒」——只带这一种问题的叫醒——的采纳率，它才是这一种的准确数。
     超时未送达（expired）不进采纳率，单列次数。再按置信分档列单条叫醒的采纳率，用来校准置信门槛。

用法：
  python3 stop-audit-stats.py                 # 全部记录
  python3 stop-audit-stats.py --days 3        # 只看最近 3 天
  python3 stop-audit-stats.py --log /path/to/devkit-stop-audit.log
  python3 stop-audit-stats.py --json          # 输出 JSON，便于再加工
Windows 上把 python3 换成 python 或 py -3。

4.19.0 之前只记失败、不记成功，混进来会把成功率算低；所以默认只统计带 audit 字段的行与 kind=run 行
（4.19.0 起的格式）以及 kind=skip 行，--all 才把旧行一起算。
4.39.0 删了冷审、后台事实审查改走订阅 claude -p：旧日志里的冷审种类、consistent 结果、route=agy 照常统计。
"""
import argparse
import datetime as dt
import json
import os
import statistics
import sys
import tempfile
from collections import Counter, defaultdict

ROUTES = ('subscription', 'fact', 'third-party', 'fallback')


def default_log():
    return os.environ.get('DEVKIT_STOP_AUDIT_LOG') or os.path.join(tempfile.gettempdir(), 'devkit-stop-audit.log')


def read_rows(log, since, include_legacy=False):
    rows = []
    for f in (log + '.1', log):
        try:
            with open(f, encoding='utf-8') as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if not include_legacy and r.get('kind') not in ('run', 'outcome', 'skip') and 'audit' not in r:
                        continue
                    if since:
                        try:
                            at = dt.datetime.fromisoformat(str(r.get('at', '')).replace('Z', '+00:00'))
                        except ValueError:
                            continue
                        if at < since:
                            continue
                    rows.append(r)
        except OSError:
            pass
    return rows


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * q))]


def sec(ms):
    return '-' if ms is None else f'{ms / 1000:.1f}s'


def conf_bucket(c):
    if c is None:
        return '无分数'
    if c >= 90:
        return '90+'
    if c >= 80:
        return '80-89'
    return '<80'


def summarize_outcomes(outs):
    kinds = defaultdict(lambda: {'wakes': 0, 'adopted': 0, 'single': 0, 'single_adopted': 0})
    results = Counter()
    conf = defaultdict(lambda: {'n': 0, 'adopted': 0})
    for r in outs:
        res = r.get('result') or 'unknown'
        results[res] += 1
        if res == 'expired':
            continue
        ks = r.get('kinds') or {}
        adopted = bool(r.get('adopted'))
        for k in ks:
            g = kinds[k]
            g['wakes'] += 1
            g['adopted'] += 1 if adopted else 0
            if len(ks) == 1:
                g['single'] += 1
                g['single_adopted'] += 1 if adopted else 0
        confs = r.get('confs') or []
        if len(confs) == 1 and '冷审' not in ks:
            b = conf[conf_bucket(confs[0])]
            b['n'] += 1
            b['adopted'] += 1 if adopted else 0
    rate = lambda a, n: round(a / n, 3) if n else None
    return {
        'total': len(outs),
        'results': dict(results.most_common()),
        'kinds': {k: {**g, 'rate': rate(g['adopted'], g['wakes']), 'single_rate': rate(g['single_adopted'], g['single'])}
                  for k, g in sorted(kinds.items())},
        'conf': {b: {**g, 'rate': rate(g['adopted'], g['n'])} for b, g in sorted(conf.items())},
    }


def summarize(rows):
    by_route = defaultdict(lambda: {'ok': 0, 'fail': 0, 'ok_ms': [], 'fail_kinds': Counter()})
    outs = []
    skips = Counter()
    runs = defaultdict(lambda: {'n': 0, 'blocked': 0, 'ms': []})
    first = last = None
    for r in rows:
        at = r.get('at')
        if at:
            first = at if first is None or at < first else first
            last = at if last is None or at > last else last
        kind = r.get('kind')
        if kind == 'outcome':
            outs.append(r)
            continue
        if kind == 'skip':
            skips[r.get('reason') or 'unknown'] += 1
            continue
        if kind == 'run':
            # 4.20.0 起带 stage（sync / fact）；4.19.0 的旧行只有 thirdParty，按它分两组
            g = runs[r.get('stage') or ('third-party on' if r.get('thirdParty') else 'third-party off')]
            g['n'] += 1
            g['blocked'] += 1 if r.get('blocked') else 0
            if isinstance(r.get('ms'), (int, float)):
                g['ms'].append(r['ms'])
            continue
        route = 'fact' if r.get('audit') == 'fact' else (r.get('route') or 'subscription')  # 旧失败行没有 route，那时只有订阅路
        g = by_route[route]
        if kind == 'ok':
            g['ok'] += 1
            if isinstance(r.get('ms'), (int, float)):
                g['ok_ms'].append(r['ms'])
        else:
            g['fail'] += 1
            g['fail_kinds'][kind] += 1
    out = {'range': [first, last], 'routes': {}, 'runs': {}, 'outcomes': summarize_outcomes(outs),
           'skips': {'total': sum(skips.values()), **dict(skips.most_common())}}
    for route in list(ROUTES) + sorted(k for k in by_route if k not in ROUTES):
        if route not in by_route:
            continue
        g = by_route[route]
        n = g['ok'] + g['fail']
        ms = g['ok_ms']
        out['routes'][route] = {
            'total': n, 'ok': g['ok'], 'fail': g['fail'],
            'ok_rate': round(g['ok'] / n, 3) if n else None,
            'avg_ms': round(statistics.mean(ms)) if ms else None,
            'median_ms': round(statistics.median(ms)) if ms else None,
            'p90_ms': pct(ms, 0.9),
            'fail_kinds': dict(g['fail_kinds'].most_common()),
        }
    for k, g in sorted(runs.items()):
        out['runs'][k] = {
            'n': g['n'], 'blocked': g['blocked'],
            'avg_ms': round(statistics.mean(g['ms'])) if g['ms'] else None,
            'p90_ms': pct(g['ms'], 0.9),
        }
    return out


def print_table(s, log):
    print(f'日志：{log}（连同 .1）')
    print(f'时间范围：{s["range"][0] or "-"} ～ {s["range"][1] or "-"}（UTC）')
    print()
    print('| 判定路径 | 总次数 | 成功 | 失败 | 成功率 | 成功平均耗时 | 中位 | P90 | 失败原因 |')
    print('|---|---|---|---|---|---|---|---|---|')
    names = {'third-party': '第三方', 'fallback': '回落订阅', 'subscription': '订阅', 'fact': '后台事实审查'}
    for route, g in s['routes'].items():
        rate = '-' if g['ok_rate'] is None else f'{g["ok_rate"] * 100:.1f}%'
        kinds = '、'.join(f'{k} {v}' for k, v in g['fail_kinds'].items()) or '-'
        print(f'| {names.get(route, route)}（{route}） | {g["total"]} | {g["ok"]} | {g["fail"]} | {rate} | '
              f'{sec(g["avg_ms"])} | {sec(g["median_ms"])} | {sec(g["p90_ms"])} | {kinds} |')
    if not s['routes']:
        print('| （无记录；4.19.0 之前的旧行默认不算，加 --all 才算） | | | | | | | | |')
    print()
    print('| 整次审查 | 次数 | 打回或叫醒 | 平均耗时 | P90 |')
    print('|---|---|---|---|---|')
    labels = {'sync': '同步四路审查', 'fact': '后台事实审查（叫醒次数）',
              'third-party on': '开第三方（4.19.0 旧行）', 'third-party off': '只走订阅（4.19.0 旧行）'}
    for k, g in s['runs'].items():
        label = labels.get(k, k)
        print(f'| {label} | {g["n"]} | {g["blocked"]} | {sec(g["avg_ms"])} | {sec(g["p90_ms"])} |')
    if not s['runs']:
        print('| （无记录） | | | | |')
    sk = s['skips']
    print()
    detail = '、'.join(f'{k} {v}' for k, v in sk.items() if k != 'total') or '无'
    print(f'后台事实审查被机械闸跳过（4.39.0 起记录，不调模型）：共 {sk["total"]} 次；{detail}')
    print('（short 回复不足 DEVKIT_FACT_AUDIT_MIN_CHARS 字、no-anchor 没有反引号、路径、数字、状态词）')
    o = s['outcomes']
    print()
    pc = lambda x: '-' if x is None else f'{x * 100:.1f}%'
    res = '、'.join(f'{k} {v}' for k, v in o['results'].items()) or '无'
    print(f'叫醒后的处理（4.36.0 起记录）：共 {o["total"]} 次；{res}')
    print('（corrected 写了更正块、already 已在别处更正、consistent 冷审各角度一致（4.38.0 及之前）、explained 核实后原文无误、expired 未送达）')
    print()
    print('| 问题种类 | 叫醒次数 | 采纳 | 采纳率 | 单类叫醒 | 单类采纳 | 单类采纳率 |')
    print('|---|---|---|---|---|---|---|')
    for k, g in o['kinds'].items():
        print(f'| {k} | {g["wakes"]} | {g["adopted"]} | {pc(g["rate"])} | {g["single"]} | {g["single_adopted"]} | {pc(g["single_rate"])} |')
    if not o['kinds']:
        print('| （无记录） | | | | | | |')
    print()
    print('| 置信分档（只算单条、非冷审的叫醒） | 次数 | 采纳 | 采纳率 |')
    print('|---|---|---|---|')
    for b, g in o['conf'].items():
        print(f'| {b} | {g["n"]} | {g["adopted"]} | {pc(g["rate"])} |')
    if not o['conf']:
        print('| （无记录） | | | |')


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    ap = argparse.ArgumentParser(description='回合末审查运行统计')
    ap.add_argument('--log', default=default_log(), help='日志路径，默认 $TMPDIR/devkit-stop-audit.log')
    ap.add_argument('--days', type=float, help='只统计最近 N 天')
    ap.add_argument('--json', action='store_true', help='输出 JSON')
    ap.add_argument('--all', action='store_true', help='连 4.19.0 之前的旧格式行一起算（旧版只记失败，成功率会偏低）')
    a = ap.parse_args()
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.days) if a.days else None
    s = summarize(read_rows(a.log, since, a.all))
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
    else:
        print_table(s, a.log)


if __name__ == '__main__':
    main()
