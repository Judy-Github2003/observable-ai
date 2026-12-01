# SEMANTIC-FOUNDATION-01 能力盘点

盘点以冻结的实代码、已跑结果与数据导入回执为准。R2 为历史执行基线，GE03 为 shadow，EL01/L2G01 和 NLP-KNOWLEDGE-01 是隔离研究路线。下表是开始本轮之前的能力边界。

| 能力 | 基线状态与实际实现 | 已执行证据和缺口 | 本轮数据或离线生产路线 |
|---|---|---|---|
| LEX-01 词义 | PARTIAL。R2 `lexical04.py`、`class_composition.py` 有可执行义项。NLPK `student/query.py` 使用已教知识状态 | NLPK D 172/180，含 8 个错误接受的反向 ILI。原结果留存，本轮隔离错误方向。尚未证明开放上下文消歧 | COW、HowNet、逐义项审查与方向测试 |
| MOR-01 构词 | PARTIAL。R2 `class_composition.py` 名词短语、修饰和数量组合 | 独立执行路径有复合修饰，广泛构词、语用重叠和量词选择尚无分层成绩 | UD 形态/POS 为辅助，审查中文形态指导、构词与量词反例 |
| POS-01 词类 | PARTIAL。R2 `lexical04.py` 候选，NLPF UD 转换保留 UPOS/XPOS | 4,997 句 GSDSimp 源标签和 123,289 词元跨度已转换，未给任意输入独立词类判定成绩 | UD 原生标签与异构来源交叉审查，义项选择不共享无证标签 |
| SYN-01 成分 | PARTIAL。R2 名词短语，GE03 `student/chart.py` 可形成递归构式节点 | 局部短语和构式有执行、chart 具结构化见证。没有广覆盖成分树 gold 对齐成绩 | CTB9/SPS 审计，授权不可用时保留 UD 为依存，审查型构式积累 |
| SYN-02 依存 | PARTIAL。NLPF 已有 UD 树导入，L2G `grammar.py` 有有限构式分析 | 导入成功而新句句法结构输出缺少原生对照 | UD 中文分语体保留原生 head/deprel，按官方分划评估 |
| SYN-03 配价 | PARTIAL。R2 `engine_r2.py`、L2G `frames.py` 的谓语与角色投射 | L2G01 结构化输入 40/40 可到达，公开规则臂在新正例 0/40 | CPB/CFSP 原生角色、离线 typed slot/alternation 反例 |
| CON-01 构式 | PARTIAL。R2 和 GE03 `chart.py` 有构式类与递归组合 | R2 CORE Class-first 26/471，GE03 有 shadow 运行证据。新题重写和交错构式仍缺 | SPS/UD 样例、带约束的专家候选、逐构式激活 |
| SEM-01 组合 | PARTIAL。R2 `compositional02.py::compose`、`class_composition.py`；GE03 `chart.py::Value` | 冻结 R2 封存直答与正确 UNKNOWN 共 137/525，范围受限 | CCG/HPSG 设计对照，真实 typed 子节点到父构式再到事件 |
| SEM-02 谓词论元 | PARTIAL。L2G `frames.py` 生成 projection、R2 类谓语和角色 | 已有显式结构化角色，未证明相同表面句法在不同谓语下正确区分 | CPB/CFSP 和显式角色交换、非 Agent 主语、非 Patient 宾语 |
| SEM-03 框架 | PARTIAL。L2G `frames.py` 有有限目标谓语与参数绑定 | 原生 Goal 到达可测，嵌套 frame 和跨资源对齐未验证 | CFSP 框架元素、CAMR 语义图；未授权资源记阻塞 |
| EVT-01 事件状态 | PARTIAL。R2 `engine04.py::Session04`、GE03 `engine_ge.py`、`ledger03.py` | 能构造局部 Event/Relation；合法工作前提录入 35/104，状态与语义仍需要分开验证 | CPG/CFSP/CAMR，审查事件、时间地点、状态变化样例 |
| LOG-01 作用域 | PARTIAL。R2 `authority03.py`、`authority05.py`；L2G `context.py::scope_boundary` | R2 旧写入对抗仍有 1/532；L2G 新样本正例未过。嵌套算子与写权限应各自评分 | typed scope、极性/可能/条件和翻转负控，中文指南 |
| LOG-02 事实性 | NOT_DEMONSTRATED。旧 `authority05.py` 识别部分引语/弱承诺 | 缺少言说者、嵌入命题、事实性和独立验证的同题分离考试 | 显式谓词契约、取消与否定控制，事实性与真值分开 |
| DIS-01 指代 | PARTIAL。R2 `engine04.py` 对话实体与短语，L2G `context.py` 受控语境 | 有 112 对话 644 轮 R2 实验，场景窄。近邻参照诱饵与开放零指代未证实 | CAMR discourse/CHILDES，独立多轮显式身份验证 |
| DIS-02 省略与信息结构 | PARTIAL。GE03 及 L2G `grammar.py` 有受控形式 | 缺失角色拒绝、话题延续和不同角色并存需分层测量 | SPS/CAMR、审查话题与省略恢复、竞争角色反例 |
| DIS-03 篇章关系 | PARTIAL。R2/GE03 有分句边界与局部 scope | 未见异构语篇标签、跨句关系的一致评分 | CPG/CAMR discourse，离线因果、转折、条件标注 |
| PRG-01 语用 | NOT_DEMONSTRATED。R2 区分一些问句、请求与陈述 | 未证明间接意图、预设、含意或礼貌推断 | CHILDES/NaturalConv 语料权利审查，有限显式言语行为例和否定例 |
| DLG-01 对话状态 | PARTIAL。R2 `engine_r2.py::SessionR2` 和工作前提；GE03 session | 原有状态有轨迹，长期会话与说话人范围未验证 | CHILDES/NaturalConv/KdConv 权利与域审计，显式轮次与来源 |
| DLG-02 修复 | PARTIAL。L2G 旧修复 L1/L2 30/30，R2 支持部分重述 | L2G 15/60 新分均来自控制，真实对话更新、新话题的效果需测 | 修复标记、候选消歧、重新绑定与历史不变反例 |
| DLG-03 连贯性 | NOT_DEMONSTRATED。历史有上下文和重复访问 | 无跨话题、干扰、多轮连续判定的独立关卡 | 按对话文档给 gold，区分同话题、省略、切换和澄清 |
| GOAL-01 Goal 界面 | PARTIAL。L2G `runtime.py::project`、`frames.py::project_bindings`、EL01 原生校验 | 40/40 结构化可达，0/40 新正例，20 安全控制无执行。结构可达与意图理解分计 | 复用已冻结的原生 Goal/Def 合同，发送操作必须另行通过校验 |

历史运行证据在项目根 `build/executable-semantic-05r2/00_EXECUTIVE_SUMMARY.md`、`build/l2g01/evidence/formal-v1/FRESH_SCORES.json`、`build/l2g01/evidence/formal-v1/INTEGRATED_SUMMARY.json` 和同一 Git 树的 `../nlp-knowledge-01/evidence/STUDY_RESULTS.json`。路径以各自工作树为边界，历史回执为冻结口径。

现代标准书面、标准口语、学习者、香港书面中文、粤语和古汉语分 profile。来源与计数按各自公开版本保留，不能把粤语或学习者数据汇入普通话执行评分。词典词义、语法、本体对齐与世界事实分别建模。基线事件与对话状态中的用户输入是当前语境证据。

