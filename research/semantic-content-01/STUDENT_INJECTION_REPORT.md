# 学生实际注入

正式研究 Release 为 `OA:SC01:RELEASE:e9a7e950606bed48d6209bf1497ac28e6cfead775dac58b4e0107fa110b35996`。原始词典、语料和考试 gold 均在运行进程之外。学生使用经核验的本地派生 Class 包。77 个原生操作注册项包含 73 个可复用语义操作和 4 个布局委托。每个谓词 Class 在原生 Manifest 中独立注册，Grammar 依赖实现其语义行为的 Def，词义 Class 按本机固定批次注册和撤回。

- **首批** `BATCH-LEX-0001` 读入 1,024 个 COW Class。“小王看见了动物”选中 `OA:SC01:CLASS:COW-1.1:cow-00015388-n-w45703`，调用原生 `bind` 和 `event`。撤销词义批次返回 UNKNOWN，恢复原语义结构及 Release。
- **整合** “小王保护了动物”同时选择新 COW Class 与 `OA:SC01:PRED:保护:protect`。撤走词义批次或该单个谓词时，样例返回 UNKNOWN，原样恢复后重新解析。撤销 `OA:SC01:G:possession` 后，存在语义词汇但无法完成拥有问句的推导。无关的开盒子句对照一直一致。
- **原生调用** Chart 搜索阶段的 Def 方法开始、返回与拒绝均记录输入/输出散列。最终树祖先、选中 Class、Grammar、Def、角色、证据和 Release 单列，未被选中的调用不会计为最终语义依据。Class ID 查询落在原生 `by_class_id` 方法，18 个旧来源查询均保留原有义项。
- **安全与回归** 网络探针返回 `ENETUNREACH`，源数据路径均缺失，模型调用为 0。八个上轮反向 ILI 查询隔离，正向留存。冻结生产路线和 GE03 shadow 仍按原角色运行。

调用证据见 [首批注入](evidence/FIRST_INJECTION.json)、[最终评测与撤销恢复](evidence/REAL_INPUT_RESULTS.json)。这个 Release 能实跑受控词义与结构。全域覆盖仍待真实文本验证。
