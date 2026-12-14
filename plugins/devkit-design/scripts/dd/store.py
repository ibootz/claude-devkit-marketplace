"""设计空间的定位、读取与落盘。只管文件，不做校验。"""
import json
import os
from datetime import datetime

SPACE_FILE = 'space.json'
SUBDIRS = ['data', 'design', 'records', 'snapshots', 'views']


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def dumps(obj):
    """统一的 JSON 写法：UTF-8 原文、缩进 2、键排序，便于 git diff。"""
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + '\n'


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(dumps(obj))
    os.replace(tmp, path)


def _is_space_file(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f).get('type') == 'space'
    except (OSError, ValueError, AttributeError):
        return False


def find_root(start):
    """从 start 向上找含 type=space 的 space.json 的目录；找不到返回 None。"""
    d = os.path.abspath(start)
    while True:
        if _is_space_file(os.path.join(d, SPACE_FILE)):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def obj_path(root, obj):
    if obj.get('type') == 'space':
        return os.path.join(root, SPACE_FILE)
    return os.path.join(root, 'data', obj['type'], obj['id'] + '.json')


class Space:
    """一个设计空间的内存副本。

    objects：id -> 对象（含 space 本身）。
    entries：(相对路径, 对象或 None) 的全量清单，用于查重复 ID 与放错位置。
    load_errors：读不出来的文件，每项 (code, where, message)。
    """

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.objects = {}
        self.entries = []
        self.load_errors = []

    def rel(self, path):
        return os.path.relpath(path, self.root).replace(os.sep, '/')

    def _read(self, path):
        try:
            with open(path, encoding='utf-8') as f:
                obj = json.load(f)
        except (OSError, ValueError) as e:
            self.load_errors.append(('FILE_UNREADABLE', self.rel(path), f'不是合法的 UTF-8 JSON：{e}'))
            return
        if not isinstance(obj, dict):
            self.load_errors.append(('FILE_UNREADABLE', self.rel(path), '顶层必须是 JSON 对象'))
            return
        self.entries.append((self.rel(path), obj))
        oid = obj.get('id')
        if isinstance(oid, str) and oid not in self.objects:
            self.objects[oid] = obj

    @classmethod
    def load(cls, root):
        sp = cls(root)
        sp._read(os.path.join(sp.root, SPACE_FILE))
        data = os.path.join(sp.root, 'data')
        if os.path.isdir(data):
            for dirpath, dirnames, filenames in os.walk(data):
                dirnames.sort()
                for fn in sorted(filenames):
                    if fn.endswith('.json'):
                        sp._read(os.path.join(dirpath, fn))
                    elif not fn.startswith('.'):
                        sp.load_errors.append(('FILE_STRAY', sp.rel(os.path.join(dirpath, fn)),
                                               'data/ 下只放对象 JSON'))
        return sp

    @property
    def space_obj(self):
        for _, o in self.entries:
            if o.get('type') == 'space':
                return o
        return None

    def copy_with(self, changed):
        """返回替换或新增 changed 里对象后的副本（不落盘），用于写前校验。"""
        sp = Space(self.root)
        sp.load_errors = list(self.load_errors)
        ids = {o['id'] for o in changed}
        sp.entries = [(p, o) for p, o in self.entries if o.get('id') not in ids]
        for o in changed:
            sp.entries.append((sp.rel(obj_path(self.root, o)), o))
        sp.objects = {}
        for _, o in sp.entries:
            oid = o.get('id')
            if isinstance(oid, str) and oid not in sp.objects:
                sp.objects[oid] = o
        return sp

    def save(self, obj):
        write_json(obj_path(self.root, obj), obj)
