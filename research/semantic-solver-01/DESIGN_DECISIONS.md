# 架构决策与参考代码适配

参考实现的 42 项测试、三种演示和 schema 检查全部运行。包内校验器第一次在 Windows 子进程启动时返回 WinError 5，因为 LibreOffice Python 提供的 `sys.executable` 指向目录。通过 PATH 找到真实 python.exe 后，原校验脚本通过。其 TypedGraph、森林与决策合同用于指导实现。

SCVC02 用递归字典图、`Frame`、`Role`、`Candidate` 和 session 保存状态。研究入口复用这些接口。A 的结构分割保持冻结实现。B 接入 anchor-led 槽域和可撤销求解，最终阶段有预算内的旧 B 提案补充。来源编译从不可变 SC02 库读取谓语局部角色和位置证据。候选生成、全局验证和结果决定独立执行，跨路来源分别验证。

冻结代码的角色接受器允许宽类型作为局部线索。新 B 搜索先过滤硬类型和非法跨度，独立验证再检查整图和作用域。直达证据由实际 nominal/bound 操作关联，无法唯一定位的证据注明 candidate-wide。本轮保留冻结 SCVC02 的名词局部上限和字符预算，通过饱和或裁剪回执限制唯一性声明。
