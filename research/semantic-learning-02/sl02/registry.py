"""Reviewed seed lexical and composition contracts. Not native source gold.
All IDs are independent of exams. No mapping from spelling to sense equivalence.
"""
from dataclasses import dataclass
PREFIX = 'OA:SL02:TEACHER:'

@dataclass(frozen=True)
class Lexical:
    surface: str
    typ: str
    definition: str
    category: str = 'N'
    @property
    def identity(self):
        return PREFIX + 'LEX:' + self.surface + ':' + self.typ

LEXICAL = tuple(Lexical(*row) for row in (
    ('部门','organization','机构内部承担一定职责的组织单位'),
    ('研发部门','organization','负责研究开发的组织单位'),
    ('负责人','person','对一项职责负有责任的人'),
    ('工作人员','person','承担某项工作的人'),
    ('企业','organization','从事经济活动的组织'),
    ('团队','organization','为共同目标组织起来的群体'),
    ('分公司','organization','公司设立的分支组织'),
    ('机构','organization','具有一定组织结构的单位'),
    ('研究所','organization','承担研究工作的机构'),
    ('委员会','organization','承担特定事务的组织'),
    ('项目','abstract','有特定目标的工作或活动'),
    ('报告','document','承载报告内容的文档，限文档义'),
    ('报告','information','向他人传达的情况或内容，限信息义'),
    ('方案','information','关于解决问题的计划内容'),
    ('文件','document','记录信息的文档'),
    ('设备','device','用于完成特定功能的装置'),
    ('零件','artifact','组成装置的部件'),
    ('器材','artifact','供活动使用的器具材料'),
    ('资料','information','供参考的信息，限内容义'),
    ('展厅','room','用于展示的室内场所'),
    ('会议室','room','用于会议的室内场所'),
    ('库房','room','用于存储的室内场所'),
    ('车间','venue','从事生产作业的场所'),
    ('实验台','furniture','实验使用的台面设施'),
    ('柜子','container','用于存放物品的柜状器具'),
    ('样品','thing','代表某种产品或材料的实例'),
    ('传感器','device','感知物理量并转换信号的装置'),
    ('工程师','person','从事工程技术工作的人员'),
    ('研究员','person','从事研究工作的人员'),
    ('技术员','person','从事技术工作的人员'),
))

@dataclass(frozen=True)
class PrefixRule:
    surface: str
    types: tuple[str,...]
    relation: str
    @property
    def identity(self): return PREFIX+'GRAMMAR:modifier:'+self.surface+':'+self.relation

# These are attributive readings; do not assert the corresponding modifier as a separate fact.
MODIFIERS = tuple(PrefixRule(*row) for row in (
    ('海外',('organization','venue'),'geographic-modifier'),
    ('国内',('organization','venue'),'geographic-modifier'),
    ('研发',('organization','person','device'),'functional-modifier'),
    ('技术',('organization','person','information'),'functional-modifier'),
    ('生产',('organization','person','device','venue'),'functional-modifier'),
    ('新型',('artifact','device'),'descriptive-modifier'),
    ('备用',('artifact','device'),'functional-modifier'),
    ('大型',('artifact','organization','venue'),'descriptive-modifier'),
    ('小型',('artifact','organization','venue'),'descriptive-modifier'),
    ('重要',('information','document','abstract'),'descriptive-modifier'),
))

# Narrow reviewed sense aliases, no whole-sentence rewrites. Not CPB role mappings.
ALIASES = {'buy': ('选购','购入')}
# New predicates have no state effect; report content is never asserted by this registry.
FRAMES = (
    ('sl02-establish', ('设立','成立'), (('agent',('social',),False),('theme',('organization',),False))),
    ('sl02-approve', ('批准','核准'), (('agent',('social',),False),('theme',('information','document','abstract'),False))),
    ('sl02-manage', ('管理',), (('agent',('social',),False),('theme',('organization','thing','abstract'),False))),
)
