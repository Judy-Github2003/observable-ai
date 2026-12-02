"""Codex, 2026-12-02. Scoped, effect-free Mandarin predicate sense contracts.

The teacher supplies the sense, role meanings, types and exclusions. A source
can attest a particular labeled topology. It never licenses a dialogue fact.
"""
from dataclasses import dataclass
from collections import defaultdict

NS = 'OA:SL02:SOURCE-FRAME:'
LOC = ('location', 'venue', 'container', 'furniture')
SOC = ('social',)
ANI = ('animate', 'vehicle')
WORK = ('work', 'event', 'information')
PROP = ('proposition', 'information')
ENTITY = ('entity',)
LEVEL = ('quantity', 'property', 'financial')


@dataclass(frozen=True, slots=True)
class Slot:
    native: str
    role: str
    types: tuple[str, ...]
    side: str
    optional: bool = False


@dataclass(frozen=True, slots=True)
class Contract:
    key: str
    forms: tuple[str, ...]
    definition: str
    grammar: str
    excludes: str
    slots: tuple[Slot, ...]
    reuse: bool = False

    @property
    def identity(self):
        return NS + self.key + ':' + self.grammar + ':1'


# ARG assignments below belong to one frame reading. They are not mappings for
# a dependency label, for a whole lexeme, or for any other frame.
def l(role, types, native='ARG0', optional=False):
    return Slot(native, role, types, 'left', optional)


def r(role, types, native='ARG1', optional=False):
    return Slot(native, role, types, 'right', optional)


def f(key, forms, definition, grammar, excludes, *slots, reuse=False):
    return Contract(key if reuse else 'sl02-src:' + key, tuple(forms.split()),
                    definition, grammar, excludes, slots, reuse)


def binary(key, forms, definition, excludes, left, right, grammar='svo'):
    return f(key, forms, definition, grammar, excludes, l(*left), r(*right))


def administrative(key, forms, definition, excludes, target_types=WORK):
    return binary(key, forms, definition, excludes, ('agent', SOC), ('theme', target_types))


def speech(key, forms, definition, excludes):
    return binary(key, forms, definition, excludes, ('speaker', SOC), ('content', PROP), 'content')


CONTRACTS = (
    # Different grammatical signals are required for the frequent function-word
    # readings. Each contract retains its own semantic identity and slot roles.
    f('is-a', '是', '被判断对象属于一个明确示标的类别。', 'class-marker',
      '排除焦点结构、同一判断、句子补语和答话是。', l('theme', ENTITY), r('class', ENTITY), reuse=True),
    binary('copula-identity', '是 即为', '左右指称被明确说成同一对象。',
           '不从无标记的普通名词判断推断同一身份，排除分类、焦点是。',
           ('referent', ('person','organization','name')), ('identity', ('person','organization','name')), 'identity-marker'),
    f('possess', '有 拥有 持有', '有生命或机构持有某个显式对象。', 'possess-overt',
      '排除处所存在、有数量及元语言用法。', l('holder', ('social','animate')), r('theme', ENTITY), reuse=True),
    binary('exist-place', '有 存在', '处所内存在一个显式参与者。', '位置主题必需，排除拥有及存在抽象属性。',
           ('location', LOC), ('theme', ENTITY), 'locative'),
    binary('absence-place', '没有 无', '明确处所不含所述实体。', '排除句首否定、没有证实和完成体否定。',
           ('location', LOC), ('theme', ENTITY), 'locative'),
    binary('absence-possession', '没有 无', '有生命者未持有所述对象。',
           '排除抽象尚未完成的动作和间接否定。', ('holder', ('social','animate')), ('theme', ('thing', 'information')), 'possess-overt'),
    f('goal-purpose', '为 为了', '为某项行动的目标作解释。', 'prefix-content',
      '排除身份系词、被动标志及替某人做的受益关系。', r('purpose', ('proposition',))),
    binary('copula-office', '为 作为', '把实体指派为一个角色或职务。',
           '仅明确职务名词；排除介词目的或给与。', ('referent', ('social',)), ('office', ('person','name')), 'office-marker'),
    f('can-act', '可以 能够 能', '主体具有或获得执行补语行动的可能。', 'content',
      '不将补语转为已执行事实，排除名词可能性。', l('actor', ('animate','social')), r('content', ('proposition',))),
    f('skill-act', '会', '主体掌握明确的技能型动作。', 'skill-marker',
      '无技能标记的会保留为未判定，排除将来推测和会议名词。', l('actor', ('animate','social')), r('content', ('proposition',))),
    f('future-act', '会 将会', '以明确未来表达叙述可能事件。', 'future-marker',
      '排除能力、保证及已经发生。', l('actor', ENTITY), r('content', ('proposition',))),
    f('must-act', '必须 应当 应该', '对内容行动施加义务或建议。', 'content',
      '不把义务投射为行动已经发生，排除名物化。', l('actor', ('animate','social')), r('content', ('proposition',))),
    f('want', '想 想要 希望', '主体希望一项内容实现。', 'content',
      '排除思考义与将来义；要必须有可辨认的愿望或主动请求。',
      l('experiencer', ('animate','social')), r('content', ('entity','proposition')), reuse=True),
    f('demand', '需要 索要', '主体有明确对象或条件的需求。', 'svo',
      '排除仅用作情态的需要、缺少名词对象的泛化需求。', l('agent', SOC), r('theme', ('entity','proposition')), reuse=True),
    f('conduct-activity', '进行', '执行或开展名词化活动，限显式承担方。', 'svo',
      '排除单纯进行体或活动正在延展的不及物进行。', l('agent', SOC), r('activity', WORK)),
    f('act', '做 执行', '实施已命名的任务或工作。', 'svo',
      '排除担任职位、制作实物或纯形容补语。', l('agent', SOC), r('theme', ('work','event')), reuse=True),
    f('say', '说 声称 表示', '说话者报告一个内容。', 'content',
      '排除称量、专名、指示符号、批准及补语事实投射。', l('agent', SOC), r('content', PROP), reuse=True),
    binary('signify', '表示', '符号、标记或信息表达其解释内容。', '排除人的报道和其他发言事件。',
           ('signal', ('information','artifact')), ('meaning', PROP), 'svo'),
    binary('weigh', '称 称量', '行动者给物体称重。', '排除称谓、社会传闻和持有人身份。',
           ('agent', SOC), ('theme', ('thing',)), 'weigh-marker'),
    f('arrive', '到 到达 抵达', '可移动者到达特定空间。', 'svo',
      '排除数字达到、结果补语、介词终点。', l('agent', ANI), r('destination', ('location',)), reuse=True),
    f('reach-level', '到 达 达到', '增长或状态达到一个可量化阈值。', 'measure-marker',
      '排除空间移动、介词终点和模糊程度。', l('theme', ('entity',)), r('limit', LEVEL)),
    f('become', '成为 变成 变为', '显式主题转换到某一结果类别。', 'svo',
      '排除单纯同一判断和名词化角色。', l('theme', ENTITY), r('result', ENTITY), reuse=True),
    f('believe', '认为 觉得 相信', '理解者对内容具有判断或信念。', 'content',
      '观点的内容不能升级为系统事实。', l('experiencer', ('animate','social')), r('content', PROP), reuse=True),
    f('complete', '完成 做完', '任务由一个行动者完成。', 'svo',
      '只映射显式活动对象，排除结果补语和动作边界被拆出的用法。',
      l('agent', SOC), r('theme', ('work','event')), reuse=True),
    f('start', '开始 启动', '行动者启动显式活动或装置。', 'svo',
      '只对名词化活动或装置监督，排除独立体貌的开始。',
      l('agent', SOC), r('theme', ('work','event','device'), optional=True), reuse=True),
    f('onset-event', '开始', '已命名活动或事件进入起始阶段。', 'suffix',
      '排除启动具体装置和带对象的施事开端。', l('theme', ('event','work'), native='ARG1')),
    f('cause-action', '令 让 使 促使', '使役主体使另一个参与者承担补语动作。', 'pivotal',
      '排除让出物件、职务命名和句首让的请求义。', l('agent', SOC),
      r('recipient', ('animate','organization')), r('content', ('proposition',), native='ARG2'), reuse=True),
    f('request', '要求 请求', '请求方提出信息或行动内容。', 'content',
      '排除三个角色都在场的兼语、指标要求的名词义。', l('agent', SOC), r('content', PROP), reuse=True),
    f('request', '要求 请求', '请求一位接受者实施一项补语行动。', 'pivotal',
      '显式受请者与动作互补，不从请求推断已采取行动。', l('agent', SOC),
      r('recipient', SOC), r('content', ('proposition',), native='ARG2'), reuse=True),
    f('provide', '提供', '提供者交付某种物品或信息；受益方可无。', 'svo',
      '排除把接收者当成提供者和无主说话。', l('agent', SOC), r('theme', ('thing','information')),
      l('recipient', SOC, native='ARG2', optional=True), reuse=True),
    f('located', '在 位于 坐落在', '主题具有一个明确、受类型支持的位置。', 'svo',
      '排除进行体、为主语引入状语的介词在。', l('theme', ENTITY), r('location', LOC), reuse=True),
    f('appear-at', '出现', '事件或参与实体在某个明示地点首次显现。', 'locative',
      '排除主体某处出现却没有显式地点以及感知补语。', l('location', LOC), r('theme', ('entity','event'))),
    f('happen-alone', '发生', '一个明确的事件或问题发生。', 'suffix',
      '排除地点在左、事态在右的双槽位读法。', l('theme', ('event','information','work'), native='ARG0')),
    f('exist-unary', '存在', '有明确命名的存在对象或问题。', 'suffix',
      '排除带显式场所的存在、保有对象。', l('theme', ENTITY, native='ARG1')),
    f('increase-level', '上升 上涨 增长 增加', '数值在一个尺度上增大。', 'suffix',
      '排除有人主动增加对象、排除明示变化量加入此单槽。', l('theme', LEVEL, native='ARG0'), reuse=True),
    f('decrease-level', '下降 下跌 减少 降低', '数值在一个尺度上减小。', 'suffix',
      '排除有人主动减少对象、变化量另有合同。', l('theme', LEVEL, native='ARG0'), reuse=True),
    binary('increase-amount', '增长 上涨 上升 增加', '某尺度增大一个明示变化量。',
           '排除一个参与者主动增加对象和从无基准推断增幅。', ('theme', LEVEL), ('delta', ('quantity','amount')), 'measure-marker'),
    binary('decrease-amount', '下降 下跌 减少 降低', '某尺度减小一个明示变化量。',
           '排除一个参与者主动减少对象和仅说明末值。', ('theme', LEVEL), ('delta', ('quantity','amount')), 'measure-marker'),
    binary('compare-above', '超过 高于', '一个有序值位于清楚给出的参照上方。',
           '排除从物理身旁超越移动物。', ('subject', LEVEL), ('standard', LEVEL), 'measure-marker'),
    binary('compare-below', '低于 少于', '一个有序值位于清楚给出的参照下方。',
           '排除主观评价没有参照。', ('subject', LEVEL), ('standard', LEVEL), 'measure-marker'),
    f('acquire', '获得 取得 得到', '显式取得者获得成果、物件或信息。', 'svo',
      '排除虚词得、被动和方向补语。', l('recipient', SOC), r('theme', ('thing','information','work','financial'))),
    binary('include-member', '包括 包含', '整体或集合包含一个明示的成员。',
           '排除空间容器、已收纳物品和举例引导词不带整体。', ('whole', ('entity','event')), ('member', ('entity','event'))),
    binary('comply', '符合 满足', '待核对象满足外显标准或条件。',
           '排除喜欢或心理满足以及把条件当施事。', ('subject', ENTITY), ('criterion', ('information','abstract'))),
    binary('cause-outcome', '造成 导致 引发', '原因事件带来明确结果。',
           '不据此声称已独立验证结果。', ('cause', ('entity','proposition')), ('result', ('event','abstract','proposition')), 'content'),
    binary('affect', '影响', '一个因素改变或制约明确对象。',
           '排除影响作为名词以及未明示对象的抽象评价。', ('cause', ('entity','proposition')), ('affected', ('entity','proposition')), 'svo'),
    binary('promote-process', '促进 推动 带动', '推动者使既有过程更容易前进。',
           '排除推动物件与无外显过程的泛指。', ('cause', ('entity','proposition')), ('process', ('work','event','abstract')), 'svo'),
    binary('experience-adverse', '遭 遭遇 面临 面对', '显式主体经历或面临某种不利事态。',
           '排除物理朝向、名词化面对和无补语的情绪。', ('affected', ENTITY), ('event', ('event','work','abstract','proposition')), 'content'),
    binary('state-in', '处于', '主题处在一个限定的状态或阶段。',
           '排除空间地点与估计某事件将来会发生。', ('theme', ENTITY), ('state', ('property','time','abstract'))),
    binary('represent', '代表', '代表者在一个组织或群体名义下活动。',
           '排除象征和单纯表述内容。', ('agent', SOC), ('represented', ('social','organization'))),
    binary('respect-to', '涉及 涉及到', '信息或工作与一个明确的事项有关。',
           '排除触碰、转述及无范围的泛化。', ('basis', ('work','event','information')), ('topic', ('abstract','entity'))),
    binary('conclude-result', '形成', '过程形成一个明示结果、机构或安排。',
           '排除形成作无主补语，排除把结果行动立即写入事实。', ('cause', ('entity','event')), ('result', ('organization','abstract','information'))),
    f('die', '死亡 身亡 去世', '有生命主体发生死亡。', 'suffix', '排除死亡数字名词读法。', l('theme', ('animate',), native='ARG1')),
    f('improve-cue', '有所改善 好转', '明示状态朝较好方向变化。', 'suffix',
      '排除主动管理者改善对象或说话者的命令。', l('theme', ('abstract','property'), native='ARG1')),
    binary('continuation', '继续 持续', '主体继续一个已命名活动。',
           '排除只有时间跨度的自延续和省略后动作。', ('agent', SOC), ('activity', ('proposition','event','work')), 'content'),
    f('provide-use', '用于', '一件物品被描述具有一个目的或功能。', 'svo',
      '排除已经完成了目的内的行动。', l('instrument', ('thing',)), r('purpose', ('work','event','proposition'))),
    binary('allow-act', '允许 准许', '授权者允许一个内容行动发生。',
           '不执行任何真实动作，排除把授权当执行。', ('authority', SOC), ('content', PROP), 'content'),
    f('plan', '计划 打算 准备', '决策主体制定一项尚未完成的安排。', 'content',
      '排除计划作为名词和准备器材的有形对象义。', l('agent', SOC), r('content', ('proposition','work')), reuse=True),
    speech('claim-attributed', '称', '把内容归给提出主张的人或机构。', '排除职务称谓、称重及单层肯定事实。'),
    speech('reveal-information', '透露 披露', '对一项原来未充分公开的信息作披露。', '排除渗漏、统计图显现及报告内容事实化。'),
    speech('point-out-content', '指出', '发言者突出指出讨论中的内容。', '排除手朝物体指向及缺少内容。'),
    speech('release-information', '发布 通报', '公开一个公告、文本或可传达的信息。', '排除发行金融产品和原生内容事实化。'),
    speech('respond-content', '回应 答复 回应称', '说话者给出针对前文的回应内容。', '排除机械反馈和没有内容的简短表态。'),
    speech('discuss-content', '讨论 商议 探讨', '主体针对一个清楚话题进行讨论。', '非现实行动授权；不催生所议事实。'),
    speech('describe-content', '反映 体现', '信息承载者表达一个经选择的内容。', '排除玻璃反射和纯物理影像。'),
    f('sl02-establish', '建立 设立 成立 组建', '组织主体建立长期机构。', 'svo',
      '排除抽象关系建立或架设实物。', l('agent', SOC), r('theme', ('organization',)), reuse=True),
    administrative('organize-event', '组织 举行 举办 开展', '组织者组织或主持一个明示活动。', '排除组织作为单位名词和无事件的管理义。'),
    administrative('strengthen-practice', '加强 强化 增强', '承担方提高某工作实践、机制或属性的强度。', '排除增大尺寸和物体结构维修。', ('abstract','work','event')),
    administrative('develop-field', '发展 开发', '行动者建设一项事业或培育工作领域。', '排除不及物自然发展和开发的物理开出。', ('work','abstract','organization')),
    administrative('improve-quality', '提高 提升 改善 优化', '行动者提高或改善某个属性、服务或工作。', '排除无施事的上升、地理位置和词缀。', ('property','work','abstract')),
    administrative('refine-system', '完善 健全 规范', '行动者使制度、规则或安排更完整。', '排除健全形容词、对实体的维修。', ('work','information','abstract')),
    administrative('accelerate-process', '加快 加速', '明确行动主体使其工作过程提速。', '排除移动者自身加速或速度数值。', ('work','event','abstract')),
    administrative('achieve-objective', '实现 做到', '显式实行方达到一个目标结果。', '排除复现概念、被动无明示主体。', ('work','event','abstract')),
    administrative('commence-operation', '启动 开动', '行动者使装置或机制进入工作。', '排除项目启动型同义句和时间起点。', ('device','tool')),
    administrative('construct-project', '建设 打造', '一个承担方推进一项建设项目或体系。', '排除已经存在的物件及建设作为名词。', ('work','organization','abstract')),
    administrative('adjust-policy', '调整 调节', '行动者变更原有安排、属性或机构设置。', '排除数值自行波动和职位被动换人。', ('work','abstract','property','organization')),
    administrative('advance-process', '推进 落实 推行', '承担方推动一个具体安排进入实施。', '排除推动物体的位移和已验证结果。'),
    administrative('endorse-position', '支持 赞成', '一方公开或实质支持一个项目或提议。', '排除物理支撑和无意联想。', ('work','information','abstract')),
    administrative('participate-event', '参与 参赛 出席', '参与方参加有明确名称的活动。', '排除参与者被认定为主持者和组织事件自动成立。', ('work','event')),
    administrative('use-resource', '使用 利用 运用', '行动者采用物品、信息或资源完成目标。', '排除作用依存关系的被动句。', ('thing','information','work')),
    administrative('control-process', '控制 管控 调控', '承担方把一个对象或量维维持在目标范围。', '排除设备控制按钮的名词义和单纯观察。', ('property','abstract','thing','work')),
    administrative('formulate-policy', '制定 规定', '有权限的一方作出显式规则、方案或安排。', '排除状态描述以及内容无条件生效。'),
    administrative('adhere-practice', '坚持 维持 保持', '行动者维持一个做法、状态或工作。', '排除保持器件这个名词和结构切断。', ('abstract','property','work')),
    administrative('accept-document', '接受 接纳', '收受方接受一个明示文件、信息或提议。', '排除受到不利事态与仅同意无需对象。', ('thing','information','work')),
    administrative('solve-problem', '解决 处理 应对', '承担方主动处理一项问题或困难。', '排除物理加工与事件单纯发生。', ('abstract','work','event')),
    administrative('choose-item', '选择 选定', '选择者决定取一明确对象。', '排除选择作为名词或替未知主体选择。', ('entity',)),
    administrative('raise-proposal', '提出 给出', '明确提出某项建议、内容或信息。', '排除物理提起某个东西和纯问句。', ('work','information','abstract')),
    administrative('apply-for', '申请 申办', '具名申请者提出获取许可、事项或角色的请求。', '排除申请的纸质文档名词。', ('work','abstract','information','organization')),
    administrative('issue-instrument', '发行 出让', '明示发行方投放某种金融或文书工具。', '排除受让、普通报道发布和创建新持有。', ('financial','document')),
    administrative('introduce-product', '推出 出台', '主体正式提出可用的产品或制度。', '排除向外推送物品和纯方向补语。', ('work','abstract','thing','information')),
    administrative('verify-safety', '确保 保障 保护', '主体采取保障资源或状态的安排。', '排除对结论的已经证实或执行结果。', ('entity','work','event')),
    administrative('study-question', '调查 分析 考虑', '主体对对象、问题或材料作调查分析。', '排除调查结果作名词和对象自行发生。', ('entity','proposition')),
    administrative('take-measure', '采取', '一个主体采取措施或行动。', '排除物理取出对象并获得所有权。', ('work','event','abstract')),
    administrative('engage-in-work', '从事 经营', '明确行动者持续承担一项工作或经营业务。', '排除经营作为名词或仅支付投资。', ('work','organization','abstract')),
    administrative('influence-policy', '引导 引领', '行动者为主体或工作提供引导。', '排除物理移动直接转移控制权。', ('social','work','event')),
    administrative('restore-operation', '恢复 重启', '行动者恢复一个被中断的过程或功能。', '排除主体自行康复与无基线的修复。', ('work','event','property','device')),
    administrative('design-object', '设计 策划', '人或机构为一个明确对象形成设计。', '排除结果物本身作为名词。', ('thing','document','work','event')),
)


# R03 expansion. These senses are distinct from the earlier administrative
# and modal families. Canonical legacy contracts retain their own identity.
ADDITIONAL = (
    f('buy', '购买 买 购入', '购买方通过交易取得某物。', 'svo',
      '排除买卖抽象描述和明确卖方作主语。', l('agent', SOC), r('theme', ('thing','financial','ticket')), reuse=True),
    f('sell', '卖 出售', '销售方把交易对象出售。', 'svo',
      '排除销售行为作为名词和无外显买方的接受。', l('agent', SOC), r('theme', ('thing','financial')), reuse=True),
    f('enter', '进入 进', '移动者进入明确的空间。', 'svo',
      '排除阶段进入、迭代和参与组织的非物理用法。', l('agent', ANI), r('destination', ('location',)), reuse=True),
    f('see', '看到 看见', '感知者看到一个显式对象。', 'svo',
      '排除预料或发现一项抽象结论的补语。', l('experiencer', ('animate','social')), r('theme', ('thing','person','animal','location')), reuse=True),
    f('hear', '听到 听见', '感知者听到一个声音、信息或活动。', 'svo',
      '排除把转述内容认定为经历。', l('experiencer', ('animate','social')), r('theme', ('information','animate','event')), reuse=True),
    f('eat', '吃 食用', '有生命者吃一个可用作食物的对象。', 'svo',
      '排除吃亏、承受与其他一字形扩展。', l('agent', ('animate',)), r('theme', ('food','plant')), reuse=True),
    f('discover', '发现 发觉', '经历者觉察到新信息或存在对象。', 'content',
      '不把发现者推测直接变成事实，排除发问。', l('experiencer', ('animate','social')), r('content', ('proposition','entity')), reuse=True),
    f('verify', '核实 核验 查实', '核对者检查一个命题或证件的可靠性。', 'content',
      '不把核实动词本身当作核实成功。', l('agent', SOC), r('content', ('information','proposition','document')), reuse=True),
    f('confirm-content', '确认 证实', '主体声明正面确认一项命题。', 'content',
      '支配否定或是否领起时不导出已确认事实。', l('agent', ('person','organization')), r('content', PROP), reuse=True),
    f('discover-knowledge', '了解到 获悉', '经历者获得一项以前未知的内容。', 'content',
      '排除场所和物件作为了解对象的字面认识。', l('experiencer', ('animate','social')), r('content', PROP)),
    binary('interpret-topic', '关注 重视', '主体分配注意力给某一事项。',
           '排除关注的网络按钮、单纯物理瞭望。', ('experiencer', ('animate','social')), ('topic', ('abstract','entity','proposition'))),
    binary('show-evidence', '显示 表明', '一个证据、装置或记录呈现某项结论或读数。',
           '证据内容不自动成为验证事实；排除某人主动陈述。', ('sign', ('information','device','document')), ('indication', ('information','property','proposition')), 'content'),
    binary('prevail-open', '获胜 胜出', '参赛者在明确竞争中胜出。',
           '没有明显竞争对象时采用不及物胜出的其他合同。', ('competitor', ('social','animate')), ('competition', ('work','event'))),
    f('arise-process', '产生', '显式情形产生一个结果或现象。', 'svo',
      '排除主体自身突然显现，以及有形实体生产。', l('cause', ('entity','event')), r('effect', ('abstract','event'))),
    f('continue-unary', '持续 延续', '某现象在指定长度内继续。', 'measure-marker',
      '排除施事继续推进计划或将时间当主体。', l('theme', ('event','work','property')), r('duration', ('duration','quantity'))),
    f('consume-time', '耗时 耗费', '过程花费一个显式数量的时间或资源。', 'measure-marker',
      '排除人为有意付费和没有持续性。', l('theme', ('event','work','entity')), r('resource', ('duration','quantity','amount'))),
    f('attain-share', '占 占据', '一个组成单位从整体中占有数值份额。', 'measure-marker',
      '占据场所和职位须使用其他义项。', l('part', ENTITY), r('share', ('quantity','amount'))),
    f('occupy-place', '占据 占领', '参与者占据一个空间位置。', 'loc-object',
      '排除份额、抽象地位和职位；无现实控制权写入。', l('occupier', SOC), r('place', ('location',))),
    f('undergo-event', '经历 遭到 受到', '承受者遭遇一个外显的状态或经过。', 'content',
      '排除收到物品、捕捉已实现事件和简称。', l('affected', ENTITY), r('event', ('event','work','abstract','proposition'))),
    f('encounter-obstacle', '遇到 遭遇', '主体遇到一个明确的困难或意外。', 'content',
      '排除普通相遇两个生命体和到达用法。', l('experiencer', ('animate','social')), r('obstacle', ('work','event','abstract'))),
    f('miss-resource', '缺乏 缺少', '某个主体缺少特定资源或性质。', 'svo',
      '排除单纯否定取得过程和数量短语没有参与者。', l('holder', ENTITY), r('missing', ('thing','information','abstract'))),
    f('equip-with', '具备 配备', '某载体具有一项装备、能力或条件。', 'svo',
      '排除单纯保有金融资产以及已经实施该能力。', l('bearer', ('social','artifact','organization')), r('resource', ('device','tool','abstract','property'))),
    f('resemble-kind', '类似 近似', '某对象在可比较特征上近似另一对象。', 'svo',
      '不推出身份等同；排除类似作为名词修饰词。', l('subject', ENTITY), r('standard', ENTITY)),
    f('produce-signal', '发出', '发出者使一种信号、声音或文告传出。', 'svo',
      '排除把消息交付给一个确定接受者和物件出厂。', l('emitter', ('animate','social','device')), r('signal', ('information','message','document'))),
    f('suffer-damage', '受损 损坏', '物件进入已受损状态。', 'suffix',
      '排除具名施事使某物受损的及物读法。', l('theme', ('thing',),native='ARG1')),
    f('result-switch', '转为 改为', '既有对象转换成明确新状态或类别。', 'svo',
      '排除转移物件和以为观点。', l('theme', ENTITY), r('result', ('entity','proposition'))),
    f('maintain-speed', '维持 保持', '一个对象维持清楚的尺度或性质现状。', 'svo',
      '排除行动者坚持一个制度做法。', l('theme', ('thing','animate')), r('state', LEVEL)),
    f('resume-person', '恢复 康复', '人或生命体恢复健康或原来能力。', 'suffix',
      '排除机构恢复制度和重新制造物件。', l('patient', ('animate',),native='ARG1')),
    f('emerge-subject', '涌现 出现', '某参与者或现象成为可观察对象。', 'suffix',
      '明确场所作主题且对象在右，使用另一配价。', l('theme', ('entity','event'),native='ARG1')),
    binary('originate-location', '起源于 源于', '有名称对象来自某处所或组织。',
           '起因事件与空间来源保持不同；排除认定所属。', ('theme', ENTITY), ('source', ('location','organization'))),
    binary('arise-cause', '源于 由于', '一个情形被归因为另一个原因。',
           '排除历史地点来源，排除连词由于连接的无主左侧。', ('effect', ('event','work','abstract')), ('cause', ('event','proposition','abstract')), 'content'),
    administrative('create-information', '创造 创新', '主体创造一个具有明确内容的成果。', '排除创新作为过程无对象或产生实物。', ('information','work','abstract')),
    administrative('arrange-work', '安排 布置 部署', '主体安排明确任务执行或资源部署。', '排除仅位置布置没有可调用对象。', ('work','event','information')),
    administrative('inspect-object', '检测 监测 审查', '主体核查对象或指标。', '排除把监测中的候选状态当测得结论。', ('thing','property','information','document')),
    f('manufacture', '生产 制造', '主体形成有形产品。', 'svo',
      '排除产生抽象后果与生产作为名词。', l('agent', SOC), r('theme', ('thing',)), reuse=True),
    administrative('expand-scale', '扩大 扩建', '主体增加空间、项目或机构的规模。', '排除无施事规模自己扩大。', ('work','venue','organization','property')),
    administrative('regulate-resource', '调配 分配', '主体分配一项有界资源。', '排除多个接收者省略或实际转移事实。', ('amount','thing','work')),
    administrative('reflect-trend', '呈现 显现', '一个明确事物展示可察觉的属性或局面。', '排除主播宣告及图形光学反射。', ('property','information','abstract')),
    administrative('mobilize-holder', '吸引 招募', '明确组织吸引一定人员参与。', '排除物理引力和参与已经发生。', ('person','social')),
    administrative('aid-recovery', '缓解 减轻', '主体减轻明确不利状态的程度。', '排除无施事状况自行缓和。', ('property','abstract','work')),
    administrative('reinforce-resource', '投入 投放', '主体把资源投入涉及的活动。', '排除投产阶段和已经得到回报。', ('amount','thing','work')),
    administrative('spread-information', '推广 普及', '主体扩大信息或普遍方法的传播。', '排除已经成功说服每个接受者。', ('information','work','abstract')),
    administrative('compensate-impact', '补偿 赔偿', '主体补偿明示的对象、损失或金额。', '排除补偿金额的名词义；不产生实体状态写入。', ('amount','financial','social','abstract')),
    speech('notify-audience', '通告', '发布者向受众传播消息；限可见内容角色。', '排除通知文本作为名词及未收到的推断。'),
    speech('admit-position', '坦言', '主体就明确命题表示承认或坦白。', '排除对法律效力、最终结果的外部确认。'),
    speech('comment-report', '评论 评价', '主体对某种现象或文本作评价。', '排除事实授权和评论作为名词。'),
    speech('explain-ref', '说明 解读', '说话者给出解释性的内容。', '排除提示纸质文档及决定内容真实。'),
)

CONTRACTS = (*CONTRACTS, *ADDITIONAL)


def contracts_by_form(contracts=CONTRACTS):
    forms = defaultdict(list)
    for contract in contracts:
        if len({slot.native for slot in contract.slots}) != len(contract.slots):
            raise ValueError(f'repeated frame-native labels: {contract.key}')
        for form in contract.forms:
            forms[form].append(contract)
    return {key:tuple(found) for key, found in forms.items()}


BY_FORM = contracts_by_form()
