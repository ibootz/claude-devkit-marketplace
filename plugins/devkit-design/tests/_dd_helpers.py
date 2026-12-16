"""dd 测试共用：进程内导入 dd 包、子进程跑 dd.py、断言记账。"""
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, 'scripts')
DD = os.path.join(SCRIPTS, 'dd.py')
sys.path.insert(0, SCRIPTS)

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

from dd import ids, ops, store  # noqa: E402
from dd.validate import validate_data, validate_prose  # noqa: E402

FAILED = []
NOW = '2026-12-13T10:00:00+08:00'


def expect(label, ok, detail=''):
    if ok:
        print(f'  PASS  {label}')
    else:
        print(f'  FAIL  {label}\n        {detail}')
        FAILED.append(label)


def finish():
    print(f'\n{"全部通过" if not FAILED else f"失败 {len(FAILED)} 条"}')
    sys.exit(1 if FAILED else 0)


def cli(*args, cwd=None, input=None):
    """input：喂给标准输入的文本（--stdin 导入用）；不给时标准输入为空。"""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
    r = subprocess.run([sys.executable, DD] + list(args), cwd=cwd, capture_output=True,
                       text=True, encoding='utf-8', env=env, input=input if input is not None else '')
    return r.returncode, r.stdout + r.stderr


def cli_json(*args, cwd=None, input=None):
    code, out = cli(*args, '--json', cwd=cwd, input=input)
    try:
        return code, json.loads(out)
    except ValueError:
        return code, {'raw': out}


def init_space(root, kind='方案交接'):
    ops.init(root, '测试空间', '张强', kind, now=NOW)
    return store.Space.load(root)


def load(root):
    return store.Space.load(root)


def refused(fn, *a, **kw):
    """调用写操作，返回被拒时的 code 列表；没被拒返回 None。"""
    try:
        fn(*a, **kw)
    except ops.DDError as e:
        return [p['code'] for p in e.problems]
    return None


def body_of(root, oid):
    """对象的 body 路径（单元正文按 design/<ID>-<标题>.md 命名，测试不写死文件名）。"""
    return store.Space.load(root).objects[oid]['body']


def write(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text)
    return p


def snapshot_tree(root):
    """空间里全部文件 -> 字节，用于断言「被拒时一个字节都没改」。"""
    out = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            with open(p, 'rb') as fh:
                out[os.path.relpath(p, root)] = fh.read()
    return out


class SeqRng:
    """按给定字符串序列出字符的假随机源，用于测 ID 撞号重抽。"""

    def __init__(self, *draws):
        self.chars = list(''.join(draws))

    def choice(self, seq):
        return self.chars.pop(0)
