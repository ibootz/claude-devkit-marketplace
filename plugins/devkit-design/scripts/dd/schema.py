"""设计空间的数据定义：16 类对象、通用与专有字段、引用关系、五条状态机。

出处：
- 对象与状态机：docs/devkit-design/01-插件规格.md §2.1（第 24-41 行）、§2.2（第 47-78 行）。
- 字段、ID 前缀、rel 表：docs/devkit-design/02-数据与脚本规格.md §2（第 40-53 行）、
  §3（第 59-76 行）、§4（第 84-96 行）、§8（第 166-175 行）。

规格没写清的地方按最保守处理，每处在注释里标「推断」。改规则只改本文件的表。
"""

SCHEMA_VERSION = 1

# ---------- ID（02 §8 Q1：前缀 + 4 位随机；字母表去掉 0 O 1 I L）----------

ID_ALPHABET = ''.join(c for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789' if c not in '0O1IL')
ID_LEN = 4

# ---------- 16 类对象与 ID 前缀（02 §3 表）----------

PREFIX = {
    'space': 'SP', 'upstream': 'US', 'snapshot': 'SN', 'fact': 'FA',
    'requirement': 'RQ', 'unit': 'UN', 'contract': 'CT', 'issue': 'IS',
    'decision': 'DC', 'assumption': 'AS', 'mismatch': 'MM', 'request': 'RE',
    'workaround': 'WA', 'record': 'PR', 'handoff': 'HO', 'term': 'TM',
}
TYPES = list(PREFIX)
TYPE_OF_PREFIX = {v: k for k, v in PREFIX.items()}
TYPE_LABEL = {
    'space': '设计空间', 'upstream': '上游来源', 'snapshot': '上游快照', 'fact': '上游事实',
    'requirement': '需求条目', 'unit': '设计单元', 'contract': '契约', 'issue': '事项',
    'decision': '拍板', 'assumption': '关键假设', 'mismatch': '错位', 'request': '对外诉求',
    'workaround': '临时绕行', 'record': '过程记录', 'handoff': '交接包', 'term': '术语',
}

# ---------- 字段类型描述 ----------
# 'str'        非空字符串
# 'bool'       true / false
# 'int'        整数
# 'scalar'     非空字符串或整数
# 'datetime'   带时区的 ISO 8601 时刻
# 'when'       YYYY-MM-DD 日期，或带时区的 ISO 8601 时刻
# 'strlist'    非空字符串组成的数组
# 'dict'       JSON 对象
# 'list'       JSON 数组
# ('enum', [..])      取值之一
# ('ref', (前缀..))    单个对象 ID，必须存在且前缀在列内
# ('reflist', (前缀..)) 对象 ID 数组


def enum(*values):
    return ('enum', list(values))


def ref(*types):
    return ('ref', tuple(PREFIX[t] for t in types))


def reflist(*types):
    return ('reflist', tuple(PREFIX[t] for t in types))


# 自主档位（08 §24 Q5-a）：space.json 的 autonomy；缺省按「引导」算，存量空间不受影响
AUTONOMY_LEVELS = ['引导', '推进', '全自动']
AUTONOMY_DEFAULT = '引导'
AUTONOMY_FULL = '全自动'
# 拍板的「AI 暂定」状态（08 §24 Q6-a）：只在全自动档写入；交接门禁不放行；负责人确认转已定、推翻走 corrects 或撤题
PROVISIONAL = 'AI 暂定'
# 拍板 advice 字段（强模型建议的出处）：三项都必填，状态为 AI 暂定时 advice 必填（08 §25）
ADVICE_FIELDS = {'source': 'str', 'confidence': 'str', 'rationale': 'str'}

STRENGTHS = ['事实', '假设', '判断']                     # 02:51
MATURITY = ['已实现', '实现中', '书面约定', '蓝图', '明确不支持', '未表态']  # 01 §2.3 门禁表；书面约定见 05 §17
# 门禁判「有条件」的成熟度：实现中，以及上游书面写明但实现未经源码或实测核实的书面约定（05 §17，用户 2026-12-14 拍板）
PENDING_MATURITY = ('实现中', '书面约定')

# 通用字段（02 §2）。status / refs / history / basis / strength / clock 单独校验。
COMMON_REQUIRED = ['schema', 'id', 'type', 'title', 'owner', 'created', 'updated']
COMMON_FIELDS = {
    'schema': 'int', 'id': 'str', 'type': 'str', 'title': 'str', 'status': 'str',
    'owner': 'str', 'created': 'datetime', 'updated': 'datetime', 'refs': 'list',
    'basis': 'strlist', 'strength': enum(*STRENGTHS), 'clock': 'dict', 'history': 'list',
}
CLOCK_FIELDS = {'deadline': 'when', 'trigger': 'str', 'on_expire': 'str'}
REF_ITEM_FIELDS = {'rel', 'to', 'note'}
# 设计单元 conditions 每项：fact 指向上游事实；limit 使用限制、recheck_at 重核时点、fallback 失败退路（05 §15）
CONDITION_ITEM_FIELDS = {'fact': ('ref', ('FA',)), 'limit': 'str', 'recheck_at': 'when', 'fallback': 'str'}
HISTORY_ITEM_FIELDS = {'at', 'from', 'to', 'by', 'note'}
# 设计单元 gate_judgments：{"2"|"4": {result, by, note, at}}；result 只取满足 / 不满足，at 缺省由写命令补当前时刻（05 §17）
JUDGMENT_KEYS = ('2', '4')
JUDGMENT_RESULTS = ('满足', '不满足')
JUDGMENT_ITEM_FIELDS = {'result': ('enum', list(JUDGMENT_RESULTS)), 'by': 'str', 'note': 'str', 'at': 'when'}

# 旧字段兼容：已删除、但存量数据里可能还留着的字段。validate 跳过不报，视图、导出、health 不展示，
# set 不再接受（报 FIELD_UNKNOWN），--unset 可以清掉；写命令不主动删它，space.json 原样保留。
# - space.budget（投入上限，可附多模型额度）：0.15.0 起插件不管预算，字段删除（08 §28）。
LEGACY_FIELDS = {'space': {'budget'}}

# 专有字段（02 §3）。规格没给必填与类型：类型按字段含义定（推断）；
# 必填只取规格别处依赖它的几项，见 SPECIFIC_REQUIRED。
SPECIFIC = {
    'space': {
        'kind': enum('方案交接', '调研预演', '讨论对齐'), 'goal': 'str', 'answer_user': 'str',
        'terms': reflist('term'),
        # 单元成文顺序（06 §5，doc-pack 按它排素材）。取字符串数组而不取 reflist：排序是版式偏好，不进引用图；存在性与类型由 validate 单独查
        'unit_order': 'strlist',
        # 改单元标题、rename-bodies 时一并改写链接的空间外目录（06 §3），相对空间根，可写 ..；不进引用图
        'link_roots': 'strlist',
        # 自主档位（08 §24 Q5-a）：引导 / 推进 / 全自动；可缺省，缺省 = 引导
        'autonomy': enum(*AUTONOMY_LEVELS),
    },
    'upstream': {
        'relation': enum('照单全收', '隔离层', '供需'), 'authority': 'dict',
        'maturity_rules': 'strlist', 'location': 'str',
    },
    'snapshot': {
        'upstream': ref('upstream'), 'version': 'scalar', 'taken_at': 'datetime',
        'path': 'str', 'scan': 'dict',
    },
    'fact': {
        'upstream': ref('upstream'), 'coordinate': 'str', 'verify_method': 'str',
        'confidence': 'str', 'maturity': enum(*MATURITY), 'verified_at': 'when',
        'snapshot': ref('snapshot'),
        'snapshot_file': 'str',  # 事实所依据的快照内文件（相对快照目录），stale 按它比内容（05 §20）
    },
    'requirement': {'upstream': ref('upstream'), 'coordinate': 'str', 'withdrawn': 'bool'},
    'unit': {
        'body': 'str', 'parent': ref('unit'), 'split_from': reflist('unit'),
        'handoff_tier': enum('无条件', '有条件'),
        'conditions': 'list',     # 有条件交接三项，逐项形状见 CONDITION_ITEM_FIELDS（05 §15）
        'gate_judgments': 'dict',  # 门禁条件 2、4 的人判记录，逐项形状见 JUDGMENT_ITEM_FIELDS（05 §17）
    },
    'contract': {
        'scope': enum('单元间', '团队间', '空间间'), 'level': enum('红线', '可协商'),
        'producer': 'str', 'consumer': 'str', 'examples': 'list', 'frozen': 'bool',
    },
    'issue': {
        'grade': enum('拍板级', '默认项', '有意不定', '留给实施期'),
        'exit': enum('转拍板', '转关键假设', '转错位', '改设计', '写理由关闭'),
        'default_value': 'str', 'awaiting': 'str',
        # 确实不卡任何单元的豁免理由（一句话）；写了就不报 BLOCKER_UNANCHORED（08 §24「漏挂卡点的豁免写法」）
        'unanchored_reason': 'str',
    },
    'decision': {
        'decider': 'str', 'content': 'str', 'delegate': 'dict', 'reopen_when': 'str',
        # 建议来源 {source, confidence, rationale}；状态为 AI 暂定时必填（08 §24 Q6-a），其余状态可留作留痕
        'advice': 'dict',
    },
    'assumption': {'condition': 'str', 'verify_by': 'str', 'blocking': 'bool'},
    'mismatch': {'parties': 'dict', 'interim': 'str', 'owed': 'strlist',
                 'unanchored_reason': 'str'},   # 同事项：确实不卡任何单元的豁免理由
    'request': {
        'target': 'str', 'sent': 'bool', 'reply': 'str',
        'outcome': enum('已采纳', '部分采纳', '保留分歧'), 'landed': 'bool',
    },
    'workaround': {'breaks': 'str', 'risk_owner': 'str', 'exit_condition': 'str', 'return_to': 'str'},
    'record': {'body': 'str', 'kind': 'str'},
    'handoff': {
        'version': 'scalar', 'units': reflist('unit'), 'baseline': 'list',
        'left_to_impl': reflist('issue'), 'diff_summary': 'str',
        'unit_conditions': 'dict',  # 有条件单元的三项快照：{单元ID: [条目]}（05 §15）
    },
    'term': {'ours': 'str', 'product': 'str', 'platform': 'str', 'renamed_from': 'str'},
}
SPECIFIC_REQUIRED = {
    'space': ['kind'],            # 三类空间收尾条件不同（03:66），推断
    'unit': ['body'],             # 每个单元有 design/ 正文（02:20、02:66）
    'record': ['body', 'kind'],   # 正文在 records/（02:21、02:74）
    'assumption': ['blocking'],   # 「另标阻塞型或非阻塞型」（01:76）
}
BODY_DIR = {'unit': 'design', 'record': 'records'}

# ---------- 引用关系（02 §4 表；amends 见 05 §14）----------
# rel -> [(允许的 from 类型集合, 允许的 to 类型集合)]；to 为 None 表示任意类型。
LEDGER = ['issue', 'assumption', 'mismatch', 'request', 'workaround']  # 「台账条目」借 02:143 ledger 视图的五类，推断
RELS = {
    'covers':        [({'unit'}, {'requirement'})],
    'relies_on':     [({'unit', 'decision', 'assumption'}, {'fact'})],
    'assumes':       [({'unit', 'decision'}, {'assumption'})],
    'decided_by':    [({'unit', 'contract'}, {'decision'})],
    'binds':         [({'contract'}, {'unit'})],
    'blocks':        [({'mismatch', 'assumption', 'issue'}, {'unit'})],
    'corrects':      [({'decision'}, {'decision'})],
    'amends':        [({'record'}, {'record'})],     # 05 §14，用户 2026-12-13 拍板
    'supersedes':    [({'handoff'}, {'handoff'}), ({'unit'}, {'unit'})],
    'depends_on':    [({'unit'}, {'unit'})],   # 07 §21 Q1-a：依赖方要等被依赖方可交接；不许成环（DEPENDS_CYCLE）
    'absorbed_into': [({'record'}, {'unit', 'decision'} | set(LEDGER))],
    'raises':        [({'record', 'unit'}, {'issue', 'mismatch', 'request'})],
    'about':         [({'issue', 'mismatch', 'request'}, None)],
}

# ---------- 五条状态机（01 §2.2）----------
# initial：new 时允许的状态；edges：(from, to) -> 出处；terminal：终态，不可出。
# 没列进 edges 的流转一律拒绝（保守）。guards 见 validate.check_transition。

MACHINES = {
    'unit': {   # 01:49-60
        'states': ['探索中', '收敛中', '可交接', '已交接', '暂缓', '作废'],
        'initial': ['探索中'],                       # 01:53「新建；或拆分后的新块」
        'terminal': ['作废'],                        # 推断
        'edges': {
            ('探索中', '收敛中'): '01:54 有设计正文',
            ('收敛中', '可交接'): '01:55 过交接门禁（门禁在第 3 步实现，本步不拦）',
            ('可交接', '已交接'): '01:56 进入某一版交接包',
            ('可交接', '收敛中'): '01:54/01:60 从后面的状态退回',
            ('已交接', '收敛中'): '01:54/01:60 从后面的状态退回',
            ('暂缓', '收敛中'):   '01:54 从后面的状态退回（暂缓在表中排在后面，推断）',
            ('探索中', '暂缓'):   '01:57 负责人决定（来源状态未写，推断）',
            ('收敛中', '暂缓'):   '01:57 负责人决定（来源状态未写，推断）',
            ('可交接', '暂缓'):   '01:57 负责人决定（来源状态未写，推断）',
            ('探索中', '作废'):   '01:58 负责人决定（来源状态未写，推断）',
            ('收敛中', '作废'):   '01:58 负责人决定（来源状态未写，推断）',
            ('可交接', '作废'):   '01:58 负责人决定（来源状态未写，推断）',
            ('暂缓', '作废'):     '01:58 负责人决定（来源状态未写，推断）',
        },
    },
    'issue': {  # 01:62-72
        # 「留给实施期」在 01:69 没有状态名，与默认项、有意不定共用「已登记」（推断）
        'states': ['新事项', '待答', '已答待吸收', '已处置', '已登记'],
        'initial': ['新事项', '待答', '已登记'],        # 新建时已分级则直接进对应分支（推断）
        'terminal': ['已处置'],                        # 推断
        'edges': {
            ('新事项', '待答'):     '01:66 拍板级 → 待答',
            ('新事项', '已登记'):   '01:67-69 默认项 / 有意不定 / 留给实施期',
            ('待答', '已答待吸收'): '01:66',
            ('已答待吸收', '已处置'): '01:66 五个出口之一',
            ('已登记', '待答'):     '01:67-68 推翻或触发信号到达时转拍板级',
        },
    },
    'decision': {  # 01:74，只列了取值，没有流转
        'states': ['已定', '部分已定', '已下放', '已撤题', '被修正', PROVISIONAL],
        # 推断：拍板记录建时即为结果。AI 暂定是 08 §24 加的初始状态，只在 autonomy=全自动 时写入（ops.new 拦）
        'initial': ['已定', '部分已定', '已下放', '已撤题', PROVISIONAL],
        'terminal': ['已撤题', '被修正'],                    # 推断
        'edges': {
            ('已定', '被修正'):     '01:74 被修正（起点未写，推断）',
            ('部分已定', '被修正'): '01:74 被修正（起点未写，推断）',
            ('已下放', '被修正'):   '01:74 被修正（起点未写，推断）',
            (PROVISIONAL, '已定'):   '08 §24 Q6-a 负责人确认（经 dd confirm，decider 改为负责人）',
            (PROVISIONAL, '被修正'): '08 §24 Q6-a 推翻：新拍板 corrects 它',
            (PROVISIONAL, '已撤题'): '08 §24 Q6-a 推翻：撤题',
        },
    },
    'assumption': {  # 01:76
        'states': ['未验证', '已证实', '已推翻', '条件失效'],
        'initial': ['未验证'],
        'terminal': ['已推翻', '条件失效'],          # 推断
        'edges': {
            ('未验证', '已证实'):   '01:76（只列取值，流转推断）',
            ('未验证', '已推翻'):   '01:76（只列取值，流转推断）',
            ('未验证', '条件失效'): '01:76（只列取值，流转推断）',
        },
    },
    'record': {  # 01:78、01:149
        'states': ['有效', '部分失效', '已吸收', '作废', '已归档留证'],
        'initial': ['有效'],
        'terminal': ['已吸收', '作废', '已归档留证'],  # 已归档留证见 01:149；其余推断
        'edges': {
            ('有效', '部分失效'):     '01:78（流转未写，推断）',
            ('有效', '已吸收'):       '01:78（流转未写，推断）',
            ('有效', '作废'):         '01:78（流转未写，推断）',
            ('有效', '已归档留证'):   '01:149 收尾时可选去向',
            ('部分失效', '已吸收'):   '01:78（流转未写，推断）',
            ('部分失效', '作废'):     '01:78（流转未写，推断）',
            ('部分失效', '已归档留证'): '01:149 收尾时可选去向',
        },
    },
}

# set 不能改的字段：status 走 move，refs 走 link / unlink，其余由脚本维护
READONLY_FIELDS = {'schema', 'id', 'type', 'status', 'refs', 'history', 'created', 'updated'}


def field_spec(type_, name):
    if name in COMMON_FIELDS:
        return COMMON_FIELDS[name]
    return SPECIFIC.get(type_, {}).get(name)
