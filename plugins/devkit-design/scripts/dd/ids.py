"""对象 ID：前缀 + 4 位随机字符（02 §8 Q1）。随机源可注入，便于测试重抽。"""
import random
import re

from .schema import ID_ALPHABET, ID_LEN, PREFIX, TYPE_OF_PREFIX

ID_RE = re.compile(r'^([A-Z]{2})-([%s]{%d})$' % (ID_ALPHABET, ID_LEN))
MAX_DRAWS = 1000

_SYSTEM_RNG = random.SystemRandom()


class IdExhausted(Exception):
    pass


def is_id(s):
    return isinstance(s, str) and bool(ID_RE.match(s)) and s[:2] in TYPE_OF_PREFIX


def type_of(id_):
    """ID 前缀对应的类型；格式不对返回 None。"""
    return TYPE_OF_PREFIX[id_[:2]] if is_id(id_) else None


def new_id(type_, existing, rng=None):
    """抽一个不在 existing 里的 ID；撞号重抽，抽满 MAX_DRAWS 次仍撞号则抛 IdExhausted。"""
    rng = rng or _SYSTEM_RNG
    prefix = PREFIX[type_]
    for _ in range(MAX_DRAWS):
        cand = prefix + '-' + ''.join(rng.choice(ID_ALPHABET) for _ in range(ID_LEN))
        if cand not in existing:
            return cand
    raise IdExhausted(f'连抽 {MAX_DRAWS} 次 {prefix} 前缀的 ID 都撞号')
