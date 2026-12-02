"""Stable category IDs. Do not collapse stage symptoms into causes."""
# F01-F19 are the project-defined semantic diagnostic vocabulary.
TAXONOMY = {
    'F01': ('LEXICAL_SPAN', '词形/分词候选'),
    'F02': ('SENSE_INVENTORY', '正确义项缺失'),
    'F03': ('TYPE_MAPPING', '类型或来源映射'),
    'F04': ('PREDICATE_ANCHOR', '谓词身份及跨度'),
    'F05': ('FRAME_COVERAGE', '谓词配价合同'),
    'F06': ('ARGUMENT_DOMAIN', '论元候选域'),
    'F07': ('ROLE_BINDING', '论元角色绑定'),
    'F08': ('CONSTRUCTION', '构式转换合同'),
    'F09': ('COMPOSITION', '递归组合'),
    'F10': ('SCOPE', '作用域'),
    'F11': ('CONSTRAINT_REJECT', '错误约束拒绝'),
    'F12': ('SEARCH_LIMIT', '搜索预算或保留限制'),
    'F13': ('FEATURE_COLLISION', '表征/评分特征碰撞'),
    'F14': ('RANKING', '排序'),
    'F15': ('ACCEPTANCE', '接受策略'),
    'F16': ('MEMORY_STATE', '指代/更正/状态'),
    'F17': ('EXECUTION', 'Def/执行'),
    'F18': ('REALIZATION', '表达'),
    'F19': ('REFERENCE', '参考歧义或评分口径'),
    'UNLOCALIZED': ('UNLOCALIZED', '证据不足'),
}
# Domain extensions: keep the semantic IDs stable and register new namespaces.
EXTENSIONS = {
    'REASON.PREMISE': '缺少可用前提', 'REASON.RULE': '推理规则不可用',
    'REASON.PROOF': '推导链不成立', 'MEMORY.REVISION': '更正未推进版本',
    'MEMORY.STALE': '引用过时状态', 'MEMORY.RETRIEVAL': '状态检索缺失',
    'ACTION.PLAN': '计划缺失', 'ACTION.PRECONDITION': '执行前提不成立',
    'ACTION.PERMISSION': '权限或授权不足（合理拒绝不能算故障）',
    'ACTION.TOOL': '工具执行失败', 'ACTION.VERIFY': '执行结果未验证',
    'SYSTEM.TIMEOUT': '超时', 'SYSTEM.IO': '输入输出错误',
    'SYSTEM.TRACE': '监测缺失/截断',
}
# Observable root outcomes, deliberately not F01/F05 etc.
ROOT_STAGES = ('CORRECT_ACCEPTED', 'FIRST_CORRECT_NOT_ACCEPTED', 'RANKING_MISS',
               'RETENTION_MISS_OBSERVED', 'ROOT_NOT_OBSERVED', 'EMPTY_OBSERVED_ROOT_POOL',
               'WRONG_ONLY_OBSERVED_ROOT_POOL', 'UNSCORABLE')
