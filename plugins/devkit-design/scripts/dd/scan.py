"""脱敏扫描：按规则表找常见密钥形态（问67：脚本扫描，是否敏感由人确认）。

对外接口（第 4 步的快照 hook 复用）：
- scan_text(text, name='') -> [Hit]：扫一段文本，不读盘。hook 在 PreToolUse 时内容还没落盘，走这条。
- scan_path(path, entropy=False) -> {'files', 'hits', 'skipped'}：扫一个文件或目录。
- hit_line(hit) -> 'name:行号 规则名'：给人读的一行。
- stdin_main()：guard-snapshot hook 的只读入口，stdin 收 {"texts": [...]}、stdout 回命中 JSON（无值）。

硬约束：命中的原值不出现在任何返回值里。Hit 只有 path、line、rule、label，没有 value 字段；
规则正则只用于判断「有没有」，不把 group 往外传。

占位符放行：脱敏后的快照里本来就该是占位符（问67「替换成占位符」），所以赋值类规则的值若是
<...>、${VAR}、$VAR、{{ var }}、%VAR%、***、xxx、changeme、redacted、placeholder、set_me 之类，不算命中；
不含数字的代码表达式（self.get_token()、password: string）与 @引用 也不算。
口径实测：2026-12-13 在本仓 plugins/（438 个文件）与两份脱敏后的上游源码快照（1260 个文件）上跑，
只剩测试夹具里的假值命中（16 处），正是要人确认的那一类。
"""
import math
import os
import re
from collections import namedtuple

Hit = namedtuple('Hit', 'path line rule label')

# 不进扫描、也不进快照的目录：版本库元数据
SKIP_DIRS = {'.git', '.hg', '.svn'}
BINARY_SNIFF = 8192

_ASSIGN_KEYS = (r'password|passwd|pwd|secret|client_secret|secret_key|token|access_token|refresh_token|'
                r'auth_token|api_key|apikey|access_key|private_key|credentials?')

# camelCase 写法（accessToken、clientSecret、dbPassword）：小写字母后紧跟大写开头的键名
_CAMEL_KEYS = (r'(?:Password|Passwd|Pwd|Secret|ClientSecret|SecretKey|Token|AccessToken|RefreshToken|AuthToken|'
               r'ApiKey|APIKey|AccessKey|PrivateKey|Credentials?)')

# 规则表：(规则名, 说明, 正则, 值组号或 None)。值组号非 None 的规则要再过占位符判断。
RULES = [
    ('PRIVATE_KEY', '私钥块', re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----'), None),
    ('AWS_ACCESS_KEY_ID', 'AWS 访问密钥 ID', re.compile(r'(?<![A-Z0-9])(?:AKIA|ASIA|AGPA|AIDA|AROA)[A-Z0-9]{16}(?![A-Z0-9])'), None),
    ('AWS_SECRET_ACCESS_KEY', 'AWS 秘密访问密钥赋值',
     re.compile(r'(?i)aws_?secret_?access_?key["\']?\s*[:=]\s*["\']?([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])'), 1),
    ('GCP_API_KEY', 'Google / GCP API Key', re.compile(r'(?<![A-Za-z0-9_-])AIza[0-9A-Za-z_-]{35}(?![A-Za-z0-9_-])'), None),
    ('GCP_SERVICE_ACCOUNT_KEY', 'GCP 服务账号私钥 ID',
     re.compile(r'"private_key_id"\s*:\s*"([0-9a-f]{40})"'), 1),
    ('GITHUB_TOKEN', 'GitHub token', re.compile(r'(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{36,}(?![A-Za-z0-9_])'), None),
    ('GITHUB_PAT', 'GitHub 细粒度 PAT', re.compile(r'(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{22,}'), None),
    ('SLACK_TOKEN', 'Slack token', re.compile(r'(?<![A-Za-z0-9])xox[abposr]-[A-Za-z0-9-]{10,}'), None),
    ('SLACK_WEBHOOK', 'Slack webhook URL',
     re.compile(r'https://hooks\.slack\.com/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9]+'), None),
    ('JWT', 'JWT', re.compile(r'(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}'), None),
    ('SECRET_ASSIGNMENT', 'password= / secret= / token= 一类赋值',
     re.compile(r'(?:(?<![A-Za-z0-9])(?i:' + _ASSIGN_KEYS + r')|(?<=[a-z])' + _CAMEL_KEYS + r')'
                r'["\']?\s*[:=]\s*["\']?([!#-&(-+\--:<-_a-z|~]{4,})'), 1),
]
RULE_NAMES = [r[0] for r in RULES]
ENTROPY_RULE = ('HIGH_ENTROPY', '高熵长串（可选规则，--entropy 开启）')
ENTROPY_RE = re.compile(r'[A-Za-z0-9+/=_-]{32,}')
ENTROPY_MIN = 4.0

# 占位符：脱敏后应有的样子，不算命中。只收明确的占位写法与占位词，不收前缀匹配（免得 mysql_root_2024 被放过）
PLACEHOLDER_RE = re.compile(
    r'(?i)^(?:<[^<>]*>|\$\{[^}]*\}|\$\(?[A-Za-z_][A-Za-z0-9_]*\)?|\{\{[^}]*\}\}|%[A-Za-z_]+%|\*+|x+|\.+|-+|'
    r'changeme|change_me|redacted|placeholder|set_me|your_password|your_token|your_secret|your_api_key|'
    r'todo|none|null|nil|true|false|example|dummy|test)$')
# 代码表达式而非字面量：纯字母标识符、属性访问、函数调用、下标（token = self.get_token()、password: string、
# password=password、key = os.environ[...]）。含数字的不算，所以 hunter22、MyP4ssw0rd 照样命中。
CODE_VALUE_RE = re.compile(r'^[A-Za-z_][A-Za-z_.]*(?:[(\[].*)?$')
# 指向密钥仓库或环境的引用：@env_name、@secrets.db（同样不含数字才算）
REF_VALUE_RE = re.compile(r'^@[A-Za-z_][A-Za-z_.]*$')


def is_placeholder(v):
    v = v.strip().strip('"\'')
    return bool(PLACEHOLDER_RE.match(v))


def _placeholder_value(v):
    # 值组可能把右侧的 ) ] 一并吃进来，去掉再判一次
    v2 = v.rstrip(')]')
    if v.startswith('<'):  # <SET_ME>、<E2B 模板 ID>：值类遇空格或中文就截断，只剩开头的 <
        return True
    return any(is_placeholder(x) or CODE_VALUE_RE.match(x) or REF_VALUE_RE.match(x) for x in (v, v2))


def _entropy(s):
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s)))


def scan_text(text, name='', entropy=False):
    """逐行扫一段文本，返回 [Hit]（按行号、规则表顺序）。同一行同一规则只报一次。"""
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        for rule, label, rx, grp in RULES:
            for m in rx.finditer(line):
                if grp is not None and _placeholder_value(m.group(grp)):
                    continue
                hits.append(Hit(name, n, rule, label))
                break
        if entropy and not any(h.line == n and h.path == name for h in hits):
            for m in ENTROPY_RE.finditer(line):
                s = m.group(0)
                if _entropy(s) >= ENTROPY_MIN and not s.isalpha() and not s.isdigit():
                    hits.append(Hit(name, n, ENTROPY_RULE[0], ENTROPY_RULE[1]))
                    break
    return hits


def read_text(path):
    """读文本文件；二进制（前 8KB 含 NUL）返回 None。非 UTF-8 字节按替换字符读，照样扫。"""
    with open(path, 'rb') as f:
        data = f.read()
    if b'\0' in data[:BINARY_SNIFF]:
        return None
    return data.decode('utf-8', errors='replace')


def iter_files(root):
    """目录下要扫、要复制的文件：[(绝对路径, 相对 root 的 / 分隔路径)]，以及跳过清单 [(相对路径, 原因)]。

    跳过：版本库元数据目录、符号链接（不跟随，免得扫到或复制到源目录以外的内容）。"""
    files, skipped = [], []
    if os.path.isfile(root) and not os.path.islink(root):
        return [(root, os.path.basename(root))], skipped
    for d, dirs, fs in os.walk(root, followlinks=False):
        rel_d = os.path.relpath(d, root)
        keep = []
        for x in sorted(dirs):
            rp = x if rel_d == '.' else f'{rel_d}/{x}'.replace(os.sep, '/')
            if x in SKIP_DIRS:
                skipped.append((rp + '/', '版本库元数据目录'))
            elif os.path.islink(os.path.join(d, x)):
                skipped.append((rp, '符号链接，不跟随'))
            else:
                keep.append(x)
        dirs[:] = keep
        for x in sorted(fs):
            p = os.path.join(d, x)
            rp = os.path.relpath(p, root).replace(os.sep, '/')
            if os.path.islink(p):
                skipped.append((rp, '符号链接，不跟随'))
            else:
                files.append((p, rp))
    return files, skipped


def scan_path(path, entropy=False):
    """扫文件或目录。hits 里的 path 相对 path（path 是文件时为文件名）。"""
    files, skipped = iter_files(path)
    hits = []
    n = 0
    for p, rp in files:
        try:
            text = read_text(p)
        except OSError as e:
            skipped.append((rp, f'读不出：{e.strerror}'))
            continue
        if text is None:
            skipped.append((rp, '二进制文件，未扫描'))
            continue
        n += 1
        hits += scan_text(text, rp, entropy)
    return {'files': n, 'hits': hits, 'skipped': [{'path': a, 'reason': b} for a, b in sorted(skipped)]}


def hit_dict(h):
    return {'path': h.path, 'line': h.line, 'rule': h.rule, 'label': h.label}


def hit_line(h):
    return f'{h.path}:{h.line} {h.rule}（{h.label}）'


def stdin_main():
    """只读辅助入口，供 hooks/guard-snapshot.js 调：stdin 收 UTF-8 JSON {"texts": [文本, …]}，
    stdout 回 ASCII JSON {"hits": [{"index", "line", "rule", "label"}]}，index 是 texts 里的下标，不含命中值。

    只走 stdin / stdout，不读写任何文件。hook 以 stdout 能否解析成这个 JSON 判成败、不看退出码，
    所以这里始终退出 0；入参不合规时回 {"error": "类别"}。"""
    import json
    import sys
    try:
        texts = json.loads(sys.stdin.buffer.read().decode('utf-8', errors='replace'))['texts']
        if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        sys.stdout.write(json.dumps({'error': 'bad input'}))
        return 0
    hits = [{'index': i, 'line': h.line, 'rule': h.rule, 'label': h.label}
            for i, t in enumerate(texts) for h in scan_text(t)]
    sys.stdout.write(json.dumps({'hits': hits}, ensure_ascii=True))
    sys.stdout.flush()
    return 0
