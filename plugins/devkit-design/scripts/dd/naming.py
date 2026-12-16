"""文件名：标题清洗、单元正文与过程记录正文的命名、人读文档的文件名（06 §2）。

一套规则管三处：设计单元正文 design/<ID>-<标题>.md、过程记录正文 records/<日期>-<ID>-<标题>.md、
空间根的人读文档 <空间标题>.html。已存在的过程记录不改名。
"""
import os
import re
import unicodedata

SLUG_MAX = 40
# 删除：冒号类（「工作现场：全景」→「工作现场全景」，与拍板示例 UN-PC3D-工作现场全景与数据落点 一致）
_DROP_RE = re.compile('[:：]')
# 换成「-」：空白（含全角空格、换行、制表）、文件系统不认的字符、会截断 md 链接或锚点的字符、控制字符
_DASH_RE = re.compile(r'[\s/\\*?"<>|#\[\]()`\x00-\x1f\x7f]+')
_DASHES_RE = re.compile(r'-{2,}')


def slug(title):
    """标题 → 文件名片段。空标题或清洗后为空返回空串。"""
    s = unicodedata.normalize('NFC', title if isinstance(title, str) else '')
    s = _DROP_RE.sub('', s)
    s = _DASH_RE.sub('-', s)
    s = _DASHES_RE.sub('-', s).strip('-.')
    s = s[:SLUG_MAX].rstrip('-.')
    return s


def unit_body(oid, title):
    s = slug(title)
    return f'design/{oid}-{s}.md' if s else f'design/{oid}.md'


def record_body(day, oid, title):
    s = slug(title)
    return f'records/{day}-{oid}-{s}.md' if s else f'records/{day}-{oid}.md'


def follows_unit_convention(oid, body):
    """body 是否是脚本管名字的单元正文：design/ 直接子级，文件名为 <ID>.md 或 <ID>-….md。
    手工指定到别处（子目录、别的文件名）的不改名。"""
    if not isinstance(body, str):
        return False
    norm = os.path.normpath(body).replace(os.sep, '/')
    if not norm.startswith('design/') or '/' in norm[len('design/'):]:
        return False
    fn = norm[len('design/'):]
    return fn == f'{oid}.md' or (fn.startswith(f'{oid}-') and fn.endswith('.md'))


def doc_file(space_obj):
    """人读文档的文件名（相对空间根）：<清洗后的空间标题>.html；标题清洗后为空时用空间 ID。"""
    sp = space_obj or {}
    return (slug(sp.get('title')) or sp.get('id') or 'space') + '.html'
