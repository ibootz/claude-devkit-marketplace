"""dd.py 的命令行。说明文字给 agent 读：每个子命令写清做什么、何时被拒、拒了怎么办。"""
import argparse
import json
import os
import sys
from datetime import datetime

from . import analysis, board, closing, docpack, export, handoff, humandoc, migrate, ops, query, rename, scan, store, textout, upstream, views
from .schema import MACHINES, RELS, TYPE_LABEL, TYPES
from .validate import validate_data, validate_prose

EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
READ_ONLY = {'show', 'list', 'graph', 'impact', 'stale', 'coverage', 'clock', 'brief', 'gate', 'close-check',
             'health', 'snapshot diff'}
FINDING_CMDS = {'check', 'scan', 'doc-check'}  # 有发现即退出码 1

DESCRIPTION = """devkit-design 设计空间的数据工具：对象读写与校验、引用图分析、md 视图、上游快照、交接与收尾。
data/ 下的 JSON 一律经本工具改，不要手编；写命令落盘前先做数据层校验，不过就拒绝写入；
写成功后自动重新生成 views/ 下的 md 视图（views/ 也不要手改）。

只读命令（show、list、graph、impact、stale、coverage、clock、brief、gate、close-check、health、snapshot diff）
在数据被手改坏时照常运行，
发现的问题放在 result 里、退出码仍为 0；数据层不合规时 warnings 里另有 DATA_INVALID，提示先跑 check。

退出码：0 成功；1 被拒绝、check 发现错误或 scan 命中疑似密钥（原因逐条列出，每条带稳定的 code）；2 用法错误。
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
    p.add_argument('--set', action='append', metavar='字段=值', help='其余字段：goal、answer_user、budget、terms、autonomy（引导 / 推进 / 全自动，缺省引导）')

    p = sub.add_parser('new', parents=[common], help='新建一个对象',
                       description=f'新建对象并分配 ID（前缀-4 位随机，撞号重抽）。类型：{TYPES_LINE}。\n'
                                   '有状态机的类型不给 --status 时取初始状态；事项按 grade 推出'
                                   '（无 grade→新事项，拍板级→待答，其余→已登记）；拍板必须给 --status。\n'
                                   'AI 暂定只在空间 autonomy=全自动 时能写（--set advice=\'{"source":…,"confidence":…,"rationale":…}\' 必填），否则 PROVISIONAL_NOT_ALLOWED。\n'
                                   'unit 的 body 自动设为 design/<ID>-<标题>.md，record 的 body 自动设为 '
                                   'records/<日期>-<ID>-<标题>.md（标题按 06 §2 清洗：冒号删去，空白与 / \\ * ? " < > | # [ ] ( ) ` 换成 -，'
                                   '最长 40 字）；正文文件由你另写。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('type', help='对象类型（英文名）')
    p.add_argument('--title', required=True, help='一句话标题')
    p.add_argument('--owner', required=True, help='负责人')
    p.add_argument('--status', help='新建时的状态，只能取该类的初始状态')
    p.add_argument('--set', action='append', metavar='字段=值',
                   help='专有字段或 basis/strength/clock；数组写 JSON 或逗号分隔，对象写 JSON，布尔写 true/false。可重复')

    p = sub.add_parser('set', parents=[common], help='改对象属性（不含状态与引用）',
                       description='改属性。status 用 move 改，refs 用 link / unlink 改；'
                                   'id、type、schema、history、created、updated 由脚本维护。\n'
                                   '改设计单元的 title（且没同时改 body）时，正文文件跟着改名为 design/<ID>-<新标题>.md'
                                   '（在 git 里用 git mv），并改写空间内 md 里指向旧路径的链接；records/、handoffs/ 不改，'
                                   '残留的旧文件名在 BODY_RENAMED 提示里逐处列出。空间外的文档：空间字段 link_roots 登记的目录'
                                   '（相对空间根）自动一并改写，--also <目录> 临时追加；其中的别的设计空间整个跳过。'
                                   '目标文件名已被占用时拒绝（BODY_TARGET_EXISTS）。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', help='对象 ID')
    p.add_argument('assign', nargs='*', metavar='字段=值')
    p.add_argument('--unset', action='append', metavar='字段', help='删掉一个可选字段，可重复')
    p.add_argument('--also', action='append', metavar='目录', help='改单元标题引起正文改名时，这个空间外目录里的 md 链接也改写（在 link_roots 之外临时追加）；可重复')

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

    p = sub.add_parser('confirm', parents=[common], help='负责人确认一条 AI 暂定拍板：转已定，decider 改为负责人',
                       description='把 AI 暂定 的拍板转为已定，并把 decider 改成 --decider 给定的负责人，history 的 by 记该负责人；'
                                   'advice（建议来源、置信度、理由）留在对象上作留痕。\n'
                                   '只用于状态为 AI 暂定 的拍板，否则拒绝（CONFIRM_STATE / CONFIRM_TYPE）。move 不能做这一步（GUARD_CONFIRM）。\n'
                                   '推翻不走本命令：新建一条拍板并 link <新> corrects <暂定>，再 move <暂定> 被修正；或 move <暂定> 已撤题。\n'
                                   'AI 暂定 只在空间 autonomy=全自动 时能 new 出来（PROVISIONAL_NOT_ALLOWED）；档位改回别的档后已有的保留，'
                                   'check 给 PROVISIONAL_PENDING_CONFIRM 警告，交接门禁在它被处置前不放行依赖它的单元。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', help='AI 暂定拍板的 ID')
    p.add_argument('--decider', required=True, help='确认的负责人，写进 decider 与 history.by')
    p.add_argument('--note', help='确认说明，缺省「负责人确认」')

    rels = '、'.join(RELS)
    p = sub.add_parser('link', parents=[common], help='加一条引用 <ID> <rel> <目标ID>',
                       description=f'在 <ID> 的 refs 里加 {{rel, to, note}}。rel 取值：{rels}；'
                                   '两端类型不符 02 §4 表时拒绝，报错会写出该 rel 允许的两端类型。')
    p.add_argument('id', help='引用发出方')
    p.add_argument('rel', help='关系类型')
    p.add_argument('to', help='被引用对象 ID')
    p.add_argument('--note', help='说明')

    p = sub.add_parser('supersede', parents=[common], help='合并单元：新单元取代旧单元，旧单元转作废',
                       description='一次原子写入：<新UN> 对每个 <旧UN> 加 supersedes 引用，旧单元 move 到 作废（note 缺省「被 <新UN> 取代」）。\n'
                                   '旧单元已作废时只补引用；已有引用时只补作废。旧单元已交接时拒绝（SUPERSEDE_HANDED）：'
                                   '先 move 退回收敛中再取代。只用于设计单元，交接包的取代链由 handoff 写。\n'
                                   '旧单元作废后，待迁的引用看 show <旧UN>：「它引用的」在新单元上重建，「引用它的」改指新单元；'
                                   'stale 只报后一半（依据失效），旧单元自己的 relies_on、covers 等不会出现在 stale 里。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', help='取代方（合并后的新单元）')
    p.add_argument('old', nargs='+', help='被取代的单元，可给多个')
    p.add_argument('--note', help='写进旧单元作废 history 的理由，缺省「被 <新UN> 取代」')
    p.add_argument('--by', help='谁改的，缺省取各旧单元的 owner')

    p = sub.add_parser('unlink', parents=[common], help='删一条引用 <ID> <rel> <目标ID>')
    p.add_argument('id')
    p.add_argument('rel')
    p.add_argument('to')

    sub.add_parser('check', parents=[common], help='全量校验：数据层 + 正文 [[ID]] 与断言',
                   description='数据层：字段、取值、状态流转历史、ID、文件位置、引用的 rel 与两端类型、断链、状态不变式。\n'
                               '正文层：design/ 与 records/ 里 [[ID]] 的格式与断链；design/ 里〔事实〕〔假设〕'
                               '断言必须带 [[ID]]（断言 = 从标记到同块内下一个标记或块尾）；单元到收敛中后正文必须存在。\n'
                               '正文文件名：按约定命名的单元正文与标题不一致（含旧的 design/<ID>.md）时给 BODY_NAME_OUTDATED 警告，'
                               '跑 rename-bodies 改。\n'
                               '人读文档：空间根的 <空间标题>.html 存在、指纹缺失或与当前数据不符时给 DOC_STALE 警告（不存在不报）。\n'
                               '有错误时退出码 1；警告不影响退出码。',
                   formatter_class=argparse.RawDescriptionHelpFormatter)
    _analysis_parsers(sub, common)
    _step3_parsers(sub, common)
    return ap


def _step3_parsers(sub, common):
    p = sub.add_parser('snapshot', parents=[common], help='上游快照：add 复制本地材料并脱敏扫描；diff 比对两份快照',
                       description='snapshot add 与 snapshot diff，见各自 --help。')
    ss = p.add_subparsers(dest='action', metavar='<add|diff>')
    ss.required = True
    a = ss.add_parser('add', parents=[common], help='从本地路径复制一份上游材料到 snapshots/<上游ID>/<快照ID>/',
                      description='先对源路径跑 scan；命中疑似密钥时拒绝落盘，逐条列出 文件:行号 与规则名（不回显命中值）。\n'
                                  '处理：把源材料里的凭据换成占位符后重跑；人确认命中都不是敏感内容时加 --confirm-clean 放行，'
                                  '命中位置与确认人记进快照的 scan 字段。\n'
                                  '只从本地复制，不联网、不调 git；跳过 .git/.hg/.svn 与符号链接。源路径与空间互相包含时拒绝。\n'
                                  '只能写空间内、不能整份复制时，改用 --stdin --name <文件名>：从标准输入读一份文本摘记，'
                                  '同样先扫后落盘，落成快照目录里的单个文件（标准输入为空拒绝 SOURCE_EMPTY，像二进制拒绝 STDIN_BINARY）。',
                      formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('upstream', help='上游来源 ID（US-…）')
    a.add_argument('source', nargs='?', help='本地文件或目录；与 --stdin 二选一')
    a.add_argument('--stdin', action='store_true', help='从标准输入读一份文本摘记作快照内容，须配 --name')
    a.add_argument('--name', help='--stdin 时快照里的文件名（单个文件名，不含路径分隔符）')
    a.add_argument('--version', required=True, help='上游版本（自由文本，如 commit 短 hash、tag、日期）')
    a.add_argument('--title', help='标题，缺省「<上游标题> <版本>」')
    a.add_argument('--owner', help='负责人，缺省取上游的 owner')
    a.add_argument('--confirm-clean', action='store_true', help='人已确认命中都不是敏感内容，放行落盘')
    a.add_argument('--by', help='确认人，缺省取负责人')
    a.add_argument('--entropy', action='store_true', help='另开高熵长串规则（误报多，默认关）')
    a.add_argument('--now', help='快照时刻，带时区的 ISO 8601；缺省取本机当前时刻')
    d = ss.add_parser('diff', parents=[common], help='比对两份快照：新增 / 修改 / 删除，移动与术语改名候选',
                      description='给两个 ID 时前旧后新；只给一个时它是新快照，旧的取同一上游快照时刻更早的最近一份。\n'
                                  '改名候选：同一位置一删一增的两行，除一个词外完全相同（汉字词去掉公共前后缀）；'
                                  'consistent=true 表示旧词在新快照里已消失且新词在旧快照里没出现。候选都要人确认，'
                                  '确认后 new term --set renamed_from=旧词 记下对应。命中密钥规则的行不出候选。',
                      formatter_class=argparse.RawDescriptionHelpFormatter)
    d.add_argument('ids', nargs='+', metavar='快照ID', help='一个或两个快照 ID')

    p = sub.add_parser('scan', parents=[common], help='脱敏扫描文件或目录，命中时退出码 1',
                       description='按规则表找常见密钥形态：' + '、'.join(scan.RULE_NAMES) + '；--entropy 另开 HIGH_ENTROPY。\n'
                                   '只报 文件:行号 与规则名，不回显命中值。占位符（<SET_ME>、${VAR}、*** 等）不算命中。\n'
                                   '是否真的敏感由人确认（问67）。不需要设计空间。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('paths', nargs='+', metavar='路径')
    p.add_argument('--entropy', action='store_true', help='另开高熵长串规则（误报多，默认关）')

    p = sub.add_parser('gate', parents=[common], help='对一个单元判交接门禁：无条件 / 有条件 / 不能交接',
                       description='机械判 01 §2.3 的条件 1、3、5、6，外加单元状态与其余阻塞两项；条件 2、4 输出「需人判」'
                                   '和判断用的数据（已收敛的兄弟单元与相关契约；未处置的拍板级事项及提出它的记录）。\n'
                                   '任一机械项不满足 → 不能交接；否则按依赖事实的最低成熟度：全部已实现 → 无条件，含实现中 → 有条件。'
                                   '有条件时每个实现中的依赖都要在单元 conditions 里有一条 {fact, limit, recheck_at, fallback}，'
                                   '缺条目（COND_MISSING）或缺项（COND_INCOMPLETE）→ 不能交接。'
                                   '没写 maturity 的事实按未表态算。'
                                   '依赖事实只沿 relies_on、basis、assumes、decided_by 收集（经拍板、假设再走一层）；'
                                   '正文 [[ID]] 只提到的事实不算依赖，另给 MENTION_ONLY 警告（真依赖就 link relies_on）。'
                                   '书面约定与实现中同样判有条件。\n'
                                   '条件 2、4：没有适用项标「无适用项」；有适用项时读单元 gate_judgments 里的人判记录，'
                                   '用 set <单元ID> gate_judgments=\'{"4":{"result":"满足","by":"判定人","note":"理由"}}\' 写（at 自动补），'
                                   '人判不满足 → 不能交接；判过之后有兄弟单元新收敛或退回、契约或拍板级事项被改，给 JUDGMENT_OUTDATED 并回到需人判。'
                                   '只读，退出码 0，按 result.verdict 分支。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', help='设计单元 ID')
    p.add_argument('--now', help='判时钟到期的基准时刻，带时区；缺省取本机当前时刻')

    p = sub.add_parser('handoff', parents=[common], help='为一组可交接的单元生成新一版交接包',
                       description='逐个重跑门禁，任一单元不能交接就整体拒绝。通过后：新建交接包对象（supersedes 取代链、'
                                   'baseline 上游快照与成熟度、left_to_impl 留给实施期的事项、diff_summary 与上一版的差异、'
                                   'unit_conditions 有条件单元的三项快照），'
                                   '单元可交接 → 已交接并写 handoff_tier，另写一份自足 md 到 handoffs/<交接包ID>.md（冻结，不随数据更新）。\n'
                                   '只收可交接的单元，以及被取代那一版里仍为已交接的单元；被取代版里仍已交接的单元必须带上。\n'
                                   '取代哪一版：缺省取唯一的现行版；有多条链时用 --supersedes 指定，--supersedes none 另起一条链。'
                                   '只有方案交接型空间能出交接包。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('units', nargs='+', metavar='单元ID')
    p.add_argument('--title', help='标题，缺省「交接包 v<版本>」')
    p.add_argument('--owner', help='负责人，缺省取空间负责人')
    p.add_argument('--version', help='版本，缺省上一版 +1，首版 1')
    p.add_argument('--supersedes', help='取代的交接包 ID，或 none')
    p.add_argument('--now', help='生成时刻，带时区；也是判时钟到期的基准；缺省取本机当前时刻')

    p = sub.add_parser('close-check', parents=[common], help='检查空间能否收尾，列结转清单',
                       description='交接型按问37：单元全为已交接或作废、现行交接包无退回单元、暂缓的转出、错位与诉求关闭或转交、'
                                   '过程记录全部已吸收 / 作废 / 已归档留证、快照留档。非交接型按问54：答案被采纳由人认定。\n'
                                   '结论三档：可收尾 / 需人确认（只剩要人判的项）/ 不可收尾（有机械项不满足）。只读，退出码 0。\n'
                                   '仍有 AI 暂定拍板时每条给警告 PROVISIONAL_AT_CLOSE（不改结论档位），result.provisional 列出它们。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--now', help='判时钟到期的基准时刻，带时区；缺省取本机当前时刻')

    sub.add_parser('health', parents=[common], help='健康度量统计（问64），只统计不判优劣',
                   description='依据过期、未验证假设、未处置的拍板级事项（重大评审发现候选）、交接后回流、各方法被采纳的结论、'
                               '规则豁免（按临时绕行计）、〔判断〕断言占比。不按人排名。只读，退出码 0。')

    p = sub.add_parser('export', parents=[common], help='把整个空间导出成不装插件也能读的普通 md 目录',
                       description='输出 README.md、objects/<类型>.md、design/、records/、handoffs/、views/；[[ID]] 改写成普通链接，'
                                   '不写导出时刻，同样的数据导出两次字节相同，可直接 diff。不导出快照内容，只列快照元数据。\n'
                                   '数据层有错误时拒绝。目标目录非空时拒绝；它是上一次导出的结果时可加 --overwrite 覆盖。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('out', help='输出目录，不能在空间里')
    p.add_argument('--overwrite', action='store_true', help='覆盖上一次导出（只认 README.md 首行带导出标记的目录）')

    p = sub.add_parser('migrate', parents=[common], help='按 schema 版本把数据迁到当前版本',
                       description=f'当前版本 schema={migrate.SCHEMA_VERSION}。逐级套用迁移函数，迁移后全量校验通过才落盘。'
                                   '比当前版本新、不是整数或缺迁移路径的版本一律拒绝，不改任何文件。')
    p.add_argument('--dry-run', action='store_true', help='只列要迁移的文件，不写')

    p = sub.add_parser('rename-bodies', parents=[common], help='把单元正文改名为 design/<ID>-<标题>.md 并改写链接',
                       description='迁移旧空间：design/<ID>.md、或标题改过的 design/<ID>-<旧标题>.md，一次改成 design/<ID>-<标题>.md；'
                                   '在 git 里用 git mv，否则普通 rename；单元的 body 字段同步改。\n'
                                   '链接：空间里除 records/、handoffs/、snapshots/、data/、views/ 以外的 md，加空间字段 link_roots 登记的目录'
                                   '与 --also 临时追加的目录（其中的别的设计空间整个跳过），'
                                   '凡链接相对所在文件解析后指向旧路径的，改成新文件名，锚点保留。records/、handoffs/ 不改；'
                                   '改写后仍出现旧文件名的位置（行内代码、纯文本、冻结目录）逐处列出，交人处理。\n'
                                   '先 --dry-run 看清单。任一目标文件名已被占用时整条拒绝（BODY_TARGET_EXISTS），不改任何文件。'
                                   'body 手工指定到别处的单元跳过。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('units', nargs='*', metavar='单元ID', help='只改这些单元；不给时改全部')
    p.add_argument('--also', action='append', metavar='目录', help='在 link_roots 之外临时追加、也要改写链接的空间外目录（递归找 .md）；可重复')
    p.add_argument('--dry-run', action='store_true', help='只列要改的文件与链接，不写')

    p = sub.add_parser('doc-pack', parents=[common], help='导出撰写人读文档的素材包到空间外目录',
                       description='给 AI 调 devkit-tool:tech-doc 写人读文档用：units/（按 unit_order 排序的单元正文）、'
                                   'export/（全部对象、视图、记录与交接包，同 export，表格里的对象与数组写成可读文字）、figures/（正文引用的图与同名源稿）、'
                                   'objects.json（全部对象原样 JSON）、ownership.tsv（ID 归属：哪个单元的正文或附录）、'
                                   'review-source.md（tech-doc pack 与外审的 --source 原文）、status.json（冷启动摘要、覆盖、过时计数）、'
                                   'ids.tsv 与 manifest.json（应出现的 ID 清单、数据指纹、目标文件路径）、README.md（写作须知，目录按实际导出生成）。\n'
                                   '包内 md 的相对链接都改指包内文件；包里没有对应物的（空间外文档、未收的文件）改写成带原路径的说明文字。\n'
                                   '不给目录时新建临时目录；目录在空间里（PACK_IN_SPACE）或非空（PACK_NOT_EMPTY）时拒绝。'
                                   '数据层有错误时拒绝。人读文档落在空间根 <空间标题>.html。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('out', nargs='?', help='输出目录（空间外、空目录或不存在）；不给时建临时目录')
    p.add_argument('--now', help='status.json 里摘要的基准时刻，带时区；缺省取本机当前时刻')

    p = sub.add_parser('doc-check', parents=[common], help='核对人读文档：每个对象 ID 都出现、该在正文讲的 ID 在正文里、数据指纹一致；可盖章',
                       description='读 HTML 的可见文字（不含 script、style、template 与属性），逐个查空间里每个对象的 ID 是否出现；'
                                   '再单看正文区（去掉带 data-dd-appendix 属性的附录区、<nav>、<footer>、#wiki-store），'
                                   '查单元、空间与单元一跳引用的对象（归属见素材包 ownership.tsv）是否出现在正文；'
                                   '最后比 <meta name="dd-data-fingerprint"> 与当前数据的指纹。\n'
                                   '缺 ID 报 DOC_MISSING_ID，正文缺报 DOC_BODY_MISSING_ID，指纹缺失报 DOC_FINGERPRINT_MISSING，'
                                   '不符报 DOC_FINGERPRINT_MISMATCH；有任一条退出码 1。回执另给「正文覆盖 X/全部」。\n'
                                   '--stamp --pack <素材包目录>：素材包指纹等于当前数据（否则 DOC_DATA_CHANGED）且全文、正文都 0 缺失时，'
                                   '把当前指纹写进 <head>（替换旧的那条）。tech-doc 的 pack 会保留这条 meta，assemble 会丢，盖章放在最后。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('html', nargs='?', help='HTML 路径；缺省为空间根的 <空间标题>.html')
    p.add_argument('--stamp', action='store_true', help='核对通过后写入指纹')
    p.add_argument('--pack', help='--stamp 时给出导出素材包的目录，用它的指纹确认写作期间数据没变')


def _now_str(args):
    return analysis.parse_now(args.now).isoformat() if getattr(args, 'now', None) else None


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
                                   '流向：relies_on、assumes、decided_by、covers、corrects、amends、supersedes、about、basis、正文 [[ID]]、ID 字段'
                                   '——被指向方变了波及发出方；'
                                   'blocks、absorbed_into、raises——发出方变了波及被指向方；binds 双向。',
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('id', help='变了的对象 ID')

    sub.add_parser('stale', parents=[common], help='列依据过时、依据失效、断链、孤儿、状态矛盾',
                   description='五类（02 §4），每条带 code：BASIS_OUTDATED 依据过时、BASIS_INVALID 依据失效、'
                               'BROKEN_LINK 断链、ORPHAN 孤儿、STATE_CONFLICT 状态矛盾。\n'
                               '依据过时：事实的 snapshot 被同一上游 taken_at 更晚的快照取代、且 verified_at 不晚于新快照。'
                               '事实写了 snapshot_file 时只在该文件新旧快照内容不同（或新快照里没有）才报；内容相同的列进 result.unchanged。'
                               '处理：重核事实后 set snapshot=<新快照> verified_at=<时刻>。\n'
                               '依据失效：依赖的对象已作废、被修正（或被 corrects 指向）、已撤题、已推翻、条件失效，'
                               '需求 withdrawn=true，过程记录部分失效；corrects、amends、supersedes、split_from 这类血统边不算。\n'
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

    p = sub.add_parser('board', parents=[common], help='生成单元看板 views/board.html，或输出看板数据 json',
                       description='看板：单元按 depends_on 拓扑分层的依赖图（红、橙、黄、浅蓝、绿、灰、浅灰虚线表示阻塞状态）加卡点表，'
                                   '点单元节点展开汇总；单文件、离线可开。缺省（--format html）写 views/board.html，'
                                   '数据层有错误时拒绝；render 与写命令后的自动 render 也会重生它。'
                                   '--format json 只读：把同一份数据（单元节点、depends_on 边、四档状态、卡点表、'
                                   '每单元挂的对象、未归属对象）写到标准输出，不落盘，数据被手改坏时照常运行。')
    p.add_argument('--format', choices=['html', 'json'], default='html', help='缺省 html')

    sub.add_parser('render', parents=[common], help='重新生成 views/ 下的 md 视图',
                   description='写命令成功后会自动跑；手改了正文或想确认视图最新时手动跑。'
                               '数据层有错误时拒绝（视图不基于坏数据生成），先按 check 修好。'
                               '不再生成的旧视图（如旧版的 views/upstream.md）会删掉；'
                               '单个视图超过 2 万字符给 VIEW_TOO_LONG 警告；0.8.1 遗留的 views/reader.html 会删掉。')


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
    if c == 'scan':
        return _scan(args)
    if c == 'init':
        obj = ops.init(args.dir, args.title, args.owner, args.kind, args.set)
        return {'space': os.path.abspath(args.dir), 'object': obj}, [], f'已立项：{_summary(obj)}'
    if c == 'check':
        sp = _space(args)
        errs = validate_data(sp)
        perrs, warns = validate_prose(sp)
        warns = warns + humandoc.stale_warnings(sp) + rename.link_root_warnings(sp)
        return {'objects': len(sp.objects)}, errs + perrs, warns
    sp = _space(args)
    if c == 'snapshot':
        c = 'snapshot ' + args.action
    if c == 'snapshot add':
        if args.name is not None and not args.stdin:
            raise ops.DDError([{'code': 'USAGE', 'where': '--name', 'message': '--name 只配合 --stdin 使用'}])
        data = sys.stdin.buffer.read() if args.stdin else None
        obj = upstream.snapshot_add(sp, args.upstream, args.source, args.version, args.title, args.owner,
                                    args.confirm_clean, args.by, args.entropy, _now_str(args),
                                    stdin_data=data, name=args.name)
        sc = obj['scan']
        n = len(sc['hits'])
        skipped = sum(1 for x in sc['skipped'] if '照样复制' in x['reason'] or x['reason'].startswith('读不出'))
        text = (f'已落盘快照：{_summary(obj)} → {obj["path"]}；复制 {sc["files_copied"]} 个文件，扫描结果：{sc["result"]}'
                + (f'（{n} 处，已记入 scan.hits）' if n else ''))
        if skipped:
            text += f'\n注意：{skipped} 个文件按二进制或读不出而没扫描、照样复制了，见 scan.skipped；其中若有 UTF-16 等文本，请人工过目'
        return {'object': obj}, [], text
    if c == 'handoff':
        r = handoff.handoff(sp, args.units, args.title, args.owner, args.version, args.supersedes, _now_str(args))
        return r, [], handoff.text_handoff(r)
    if c == 'export':
        bad = validate_data(sp)
        if bad:
            raise ops.DDError(bad, ops.FIX_HINT)
        r = export.export(sp, args.out, args.overwrite)
        return r, [], f'已导出到 {r["out"]}：{len(r["files"])} 个 md'
    if c == 'migrate':
        r = migrate.migrate(sp.root, dry_run=args.dry_run)
        if r['migrated'] and not args.dry_run:
            ops.after_write(store.Space.load(sp.root))
        text = r.get('message') or ('将' if args.dry_run else '已') + f'迁移 {len(r["migrated"])} 个文件到 schema={r["target"]}'
        return r, [], text
    if c == 'new':
        obj = ops.new(sp, args.type, args.title, args.owner, args.status, args.set)
        text = f'已新建：{_summary(obj)}'
        if obj.get('body'):
            text += f'\nbody：{obj["body"]}（相对空间根 {sp.root}；正文按此路径新建）'
        return {'object': obj}, [], text
    if c == 'set':
        obj = ops.set_fields(sp, args.id, args.assign, args.unset, also=args.also)
        return {'object': obj}, [], f'已更新：{_summary(obj)}'
    if c == 'move':
        obj = ops.move(sp, args.id, args.to, args.note, args.by, args.set)
        h = obj['history'][-1]
        return {'object': obj}, [], f'已流转：{obj["id"]} {h["from"]} → {h["to"]}'
    if c == 'confirm':
        obj = ops.confirm(sp, args.id, args.decider, args.note)
        return {'object': obj}, [], f'已确认：{obj["id"]} AI 暂定 → 已定，decider={obj["decider"]}'
    if c == 'link':
        obj = ops.link(sp, args.id, args.rel, args.to, args.note)
        return {'object': obj}, [], f'已引用：{args.id} {args.rel} → {args.to}'
    if c == 'supersede':
        obj, olds = ops.supersede(sp, args.id, args.old, args.note, args.by)
        done = '、'.join(o['id'] for o in olds) or '无'
        return {'object': obj, 'voided': olds}, [], f'已取代：{args.id} supersedes {" ".join(args.old)}；转作废：{done}'
    if c == 'unlink':
        obj = ops.unlink(sp, args.id, args.rel, args.to)
        return {'object': obj}, [], f'已删除引用：{args.id} {args.rel} → {args.to}'
    if c == 'rename-bodies':
        r, skipped = ops.rename_bodies(sp, args.units or None, args.also, args.dry_run)
        r['skipped'] = skipped
        if not r['renames']:
            text = '无需改名：按约定命名的单元正文都已与标题一致' + ''.join(
                f'\n跳过 {s["id"]}：{s["reason"]}（body={s["body"]}）' for s in skipped)
        else:
            text = rename.text_of(r, skipped)
        return r, [], text
    if c == 'doc-pack':
        bad = validate_data(sp)
        if bad:
            raise ops.DDError(bad, ops.FIX_HINT)
        try:
            r = docpack.pack(sp, args.out, args.now)
        except humandoc.DocError as e:
            raise ops.DDError(e.problems, e.hint)
        return r, [], docpack.text_pack(r)
    if c == 'doc-check':
        try:
            r, errs = humandoc.check(sp, args.html, args.stamp, args.pack)
        except humandoc.DocError as e:
            raise ops.DDError(e.problems, e.hint)
        return r, errs, humandoc.text_check(r)
    if c in READ_ONLY or (c == 'board' and args.format == 'json'):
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
    if c == 'snapshot diff':
        if len(args.ids) > 2:
            raise analysis.AnalysisError('USAGE', ' '.join(args.ids), 'snapshot diff 只收一个或两个快照 ID')
        r = upstream.diff(sp, *args.ids)
        return r, [], upstream.text_diff(r)
    if c == 'gate':
        r = handoff.gate(sp, args.id, _now(args))
        return r, [], handoff.text_gate(r)
    if c == 'close-check':
        r = closing.close_check(sp, _now(args))
        ops.WARNINGS.extend(closing.close_warnings(r))
        return r, [], closing.text_close(r)
    if c == 'health':
        r = closing.health(sp)
        return r, [], closing.text_health(r)
    if c == 'board':
        if args.format == 'json':
            r = board.build(sp)
            return r, [], json.dumps(r, ensure_ascii=False, indent=2)
        errs = validate_data(sp)
        if errs:
            raise ops.DDError(errs, ops.FIX_HINT)
        r = views.render(sp)
        return {'file': 'views/' + views.BOARD_HTML, 'written': 'views/' + views.BOARD_HTML in r['written']}, [], \
            f'已生成 views/{views.BOARD_HTML}（视图同步重生：改动 {len(r["written"])} 个，未变 {len(r["unchanged"])} 个）'
    if c == 'render':
        errs = validate_data(sp)
        if errs:
            raise ops.DDError(errs, ops.FIX_HINT)
        r = views.render(sp)
        for x in r['oversize']:
            ops.WARNINGS.append({'code': 'VIEW_TOO_LONG', 'where': x['file'],
                                 'message': f'{x["chars"]} 字符，超过 {views.WARN_CHARS}（{x["level"]}；'
                                            f'超过 {views.MAX_CHARS} 必须拆）。视图按数据生成，拆分要改 dd 的视图规则，'
                                            '交插件维护者'})
        text = f'已生成 views/：改动 {len(r["written"])} 个，未变 {len(r["unchanged"])} 个，' \
               f'删除旧视图 {len(r["removed"])} 个'
        return r, [], text
    raise AssertionError(c)


def _scan(args):
    files, hits, skipped = 0, [], []
    for p in args.paths:
        if not os.path.exists(p):
            raise ops.DDError([{'code': 'USAGE', 'where': p, 'message': '路径不存在'}])
        r = scan.scan_path(p, args.entropy)
        prefix = p if os.path.isdir(p) else os.path.dirname(p)
        files += r['files']
        for h in r['hits']:
            hits.append(dict(scan.hit_dict(h), path=os.path.join(prefix, h.path).replace(os.sep, '/') if prefix else h.path))
        skipped += r['skipped']
    errors = [{'code': 'SCAN_HIT', 'where': f'{h["path"]}:{h["line"]}', 'message': f'疑似密钥：{h["rule"]}（{h["label"]}）'}
              for h in hits]
    result = {'files': files, 'hits': hits, 'skipped': skipped}
    text = f'scan：扫描 {files} 个文件，命中 {len(hits)} 处，跳过 {len(skipped)} 个'
    if hits:
        text += '\n处理：把命中处的凭据换成占位符；人确认不是敏感内容的可忽略（snapshot add 用 --confirm-clean 放行）'
    return result, errors, text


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
    payload = {'command': args.cmd + (' ' + args.action if args.cmd == 'snapshot' else '')}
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
    if args.cmd in FINDING_CMDS:
        _emit(args.json, payload, errors, list(ops.WARNINGS), None, extra)
        return EXIT_REFUSED if errors else EXIT_OK
    _emit(args.json, payload, [], list(ops.WARNINGS), None, extra)
    return EXIT_OK
