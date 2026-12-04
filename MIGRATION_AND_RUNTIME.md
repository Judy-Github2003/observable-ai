# 全量非神经迁移与统一运行时
## 权威分母与逐项结案
原 MECHANISM_INVENTORY.csv 62行：REUSE_KOTLIN11、EXTRACT_SHARED19、PORT_JVM15、ALTERNATIVE11、REFERENCE_ONLY3、DEFERRED_NEURAL1、BLOCKED_ASSET1、NOT_IMPLEMENTED1。56项为直接/共享/移植/备选融合候选，不是56项已证明能力。以实际机制ID与源码入口为权威，不能只按研究名称推断功能。原 PYTHON_MIGRATION_MATRIX 2,046路径版本（2,026不同路径）原列保留；生成追加/更新账本。每行最终有真实源blob/sha、调用者、许可、行为合同、所归能力ID、目标文件/symbol、状态、等价证据、默认/替代路由、FDA消费/因果、例外/退出条件。分类可为 JVM_REUSED/PORTED/SHARED/ALTERNATIVE/ARCHIVE_ONLY/MERGED_DUPLICATE/DEFERRED_NEURAL/BLOCKED_ASSET/NOT_IMPLEMENTED/EXCEPTION_PENDING；有依据的静态归类不等于运行完成。待核或未接入写明理由及下一步。混合神经文件提取独立非神经部分。未知VAULT不伪造接口实现，ABSTRACT-OPEN未实现则保留真实阴性；不把FMPS已知对象128/128当未见组合成功。分布式能力共享以同一版本引用、不是复制代码为准。
## F1 基础核心、统一合同
就地复用 B0-IR/INTERPRET/REG/COMBINE、IOC-REG等历史源码，真实修复 If/Let 组合缺口并与旧版对照。建立统一类型、身份、证据、候选、能力注册及版本快照/预算/权限/撤销。历史实现逐文件溯源。一个 UnifiedRuntime、一套知识访问、一个能力解析器；Spring只装配稳定服务，纯Kotlin核心不依赖Spring/JDBC。数据规则/Typed IR/计算子图动态注册，提案→独立验证→激活→真实调用→撤销→新请求拒用，整个过程不重启JVM。固定能力版本、依赖、快照、上下文、作用域、预算和安全隔离；JVM同进程不是沙箱。保留历史明确权限及事务语义。公共合同明确 Class/Sense/ClassUse、EntityRef、Span/Unicode codepoint/UTF16、SyntaxCandidate、Event/Proposition、Def/TypedGoal、Evidence/Provenance、LearningUpdate、CapabilityRef。领域对象保持各自合适类型，非巨型Map/万能对象。局部成果、未决/失败/资源耗尽、事实许可、语法准入和能力状态分开。旧知识只读，新状态事务增量。缓存依赖含版本、规则、作用域、预算等，禁用/恢复后检查污染。
## F2 知识、表征、输入及语法
B1：SSE02词法侧车、词性与形态、STCN词格/分词、SC02源索引与store、Classizer/BMNV/ABDMNV/NLP等按源实际能力接入共享读取与类型映射，避免复制5GB旧库。许可/证据版本独立，查询含空结果、编译与消费。B2：GSC/SSE/GE/SCVC共享候选构造、图表与验证，保留竞争实现；STCN真实学习状态可用、SSE全词库负增益保留。先固定旧规则、等价复验，再修 POS映射、C臂侧车旁路、OOV、ADJ_ADV/DEADV、组合NP/限额等证据支持的问题。语法与词义配价分离，规范中文须明示必要结构，短语/裸谓语不是完整句，非规范退回，不自动猜测补全；合法不及物/存在/被动等保留表层与规范事件角色。局部词性不能随句法失败清空。未知信息显式保留；候选完备不等于许可、真实事实或执行权限。主干+修饰+子结构+作用域，核心概念抽象保留原义和差异。复杂长难句、自由口语非主验收，不再反复新造语法体系。
## F3 四域实际计算
B3迁移 SCVC/SL02 角色、事件、scope、state/commitment、ES ClassDef/Use、EM、X01、L2G、CMP、SOLVER等。四域独立入口 SemanticRequest（可给结构/规范文本）、MathRequest（精确数值/单位）、LogicRequest（类型表达式/约束）、CodeRequest（受限IR），共享运行ID、快照与能力引用。统一精确算术/逻辑/程序执行；不能只把输出转文本后交给旧进程。保留许可UNKNOWN、角色未定、未发生事件和作用域，不能将想、否定、条件、转述当已发生。实际纵切：
A 给定开发态事件夹具“甲拥有5个同单位物品→给乙2个”，语义→事件→GoalProjection→B0类型/精确运算→状态/语义结果；用独立账本核对3。夹具成功不算自然语言成功，后用真实SSE/GSC→SCVC/SL02入口接通，结构失败保留而不是回退猜答案。
B 同一已学有限计算程序由逻辑/数学/代码入口真实引用同一版本，随后撤销、恢复。不同输入视图到统一能力有可验证映射，不预设跨域迁移。
C 真实词法→结构候选→ClassUse/Def绑定→权限验证；对缺上下文、同字异义及未知证据保留歧义。拒绝不授权执行。以上示例仅开发，不是独立考试。
## F4 学习、策略、经验
C批复用 V1/V2、E3、MRX、SD、GNJV、BMNV、DMRV、PG、EL、FMPS、SL1/2稀疏优化、PR2/SEMP等实际历史机制及有限策略；按原可用域和阴性证据接入。真实小合同学习：从同一初始状态、候选生成/归纳、独立未见验证、激活、其他领域真实消费、撤销和回放。开发者原语/教师注入/学生组合/学生归纳/参数更新分开；没有监督就报告无更新，不制造损失。比较单域与多域的必要小面板（同预算、随机/sham更新），不启动正式大规模课程。不宣称开放抽象已实现。
## F5 观测与工具收尾
D批迁移 FDA、数据处理、评分/开发工具等范围内实际有效功能，独立评分不得复用被测构造器。历史评分冻结可单独运行，新评卷实现独立JVM。正式运行和构建的入口无Python进程、解释器、模块、服务依赖，含动态路径和负控审计。临时离线对照桥与永久例外单列，不能永久包装旧Python引擎冒充融合。保留源文件与历史可复现入口，绝不原地重写。
## 等价标准
同源版本/输入/知识/随机/预算、候选分布与实际选择、数值精度、Unicode跨度、角色/作用域、同名身份、UNKNOWN/拒绝/错误、事务/幂等、权重、撤销与权限。拆分旧Python、Kotlin等价、明确修复/新规则、共享合同、真正融合；并行复用旧Kotlin。允许有证据的语义差异，不以迁移前后单个正确率替代等价。性能同机同预算冷/热测量及成本，不能混淆语言迁移和算法改善。