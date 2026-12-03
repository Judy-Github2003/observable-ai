# 实际资产与 SSE-01 接口审计

SSE-01 完整原包和 STCN01、FR01、FDA03、FDA02、SL02 五个嵌套原包通过 CRC 与成员 SHA-256。E3 的 36 个运行时文件及 5 个只读状态资产逐项核验。正式路由 770 个结构案例和 39 个对话逐题重放。参见 [基线清单](evidence/BASELINE.json) 和 [原路线回归](evidence/HISTORICAL_REGRESSION.json)。

全量数据库盘点读取 semantic-content-02/private/release.sqlite 的来源、语言与记录类别，旧 source-contract 的词法和构式分布，12 个本机原始索引的真实 SQL 表、行数、词形、源引用、标签和关系分布，以及 COW、HowNet、UD 的 NLP-IR 全行统计。源 SQLite 只读读取。统一仓库的副本、平行传统字形及多次编译结果属于同底层来源，在覆盖清单分别标注。原始数据依许可证保留本机。参见 [完整盘点](evidence/RAW_ASSET_CENSUS.json)。

古文、口语及无训练分区证据的资源可列入盘点。运行时现代规范中文能力以合法来源为限。旧 COW 105,175 条源义项和旧配套 104,895 条编译候选保持各自己的标识。HowNet NLP-IR 中存在未核准再使用范围的记录，当前活动版本由既有本机 Release 的已许可使用路径复用。UD-GSDSimp 训练分区作为词性和依存证据，开发和测试分区只做审计。AS-SRL 的角色观察和确切位置可作局部佐证，语义角色不自动证明教学语法中的必需成分。

旧 SSE-01 grammar.py 将 FRAMES 用于 lexical_senses、_leaf_options、_node_frames、允许的配价族、属性污染约束和负例诊断。图表与独立重放共享构式和配价约束。只放开叶子会得到探索候选，最终许可仍需来源合同。旧 runtime.py 由语法选出的 POS 覆盖词性字段。冻结 459 题重放中，候选召回 2,600/2,775，词法首选 2,227/2,775，最终选择正确 553/2,775。未决句 1,933 个标注词均缺最终选择。参见 [曝光题基线](evidence/L0_EXPOSED_REPLAY.json)。

WSL 探针以独立内核网络命名空间和非特权身份执行冻结 L0。其只读挂载原 5.349 GB 源文件并核验 SHA-256。教师答案与宿主目录不可见。传入的 tar 约 30 MB。参见 [隔离预检](evidence/BASELINE_JAIL_PROBE.json)。
