# SC01 谓词义项与配价生产

Codex · 2026-12-01

本轮从四个独立教师批次编译了 **508 个有独立类型身份的 PredicateSense Class，覆盖 502 个不同词形**。每个 Class 保留义项、事件类型、表层槽位、角色命名空间、类型约束、适用交替、作用域约定和证据 ID。它继承冻结 SF01 的 `FrameClass`，把约束传入原 GE03 chart 和 Def 执行链。未授权、句法歧义和内容断言保留原语义边界。

| 批次 | 实际 Class | 通过的正负 GE03 调用 |
|---|---:|---:|
| BATCH-PRED-0001 | 50 | 100 |
| BATCH-PRED-0002 | 225 | 450 |
| BATCH-PRED-0003 | 213 | 426 |
| BATCH-PRED-0004 | 20 | 40 |
| 合计 | **508** | **1,016** |

Class 分布为 407 个 VT、96 个 VI 和 5 个 VL。旧版双宾框架仍由 SF01 保留。覆写类型校验只在选中新的 Class 时生效。谓语的类型包括处所转移、工具和机构行为、感知与心理、创作、材料变化、社会交互、机构过程、抽象比较、因果与计算表达。范围由具体词义约束，例如 `泄漏` 的物质流出仅设材料主体，保密内容披露则绑定信息来源与内容两个角色。同形候选分别进入 chart，可由构式和类型消歧。谓语选择产生具体事件 IR，结果不赋予世界状态写入权限。

## 证据层次

- **真实程序类型与配价**。按独立义项 ID 实例化继承 `FrameClass` 的专门类型。选中规则上分别由真实 `OA:SF01:DEF:event`、`OA:SF01:DEF:bind` 分派事件和主语绑定，程序记录 `PredicateDefsMixin` 内部步骤。配价支持带先行信息的省略入口，必要角色在推导中仍需通过上下文与类型检查。
- **完整型控**。每个义项做一次可绑定角色的合成正控和一次主体类型不相容的负控。正控检查选中的 Class ID、角色值和精确 GE03 祖先构式；负控检查 chart 实际尝试过的角色类型拒绝。合成例使用代号对象，提供类型契约证据。另有 6 项机制验证，覆盖多义、单 Class 撤销和恢复、源类型约定以及并列约束。独立自然文本中实际见证到的 Class 集合由主考试另计。
- **来源支持**。本机 NLP-IR COW 词形、POS 和证据行经哈希再校验，匹配 309 个教师词形、874 条 verb 义项观察。匹配仅限词形与词性，不认定两种定义、义项或角色集等价。其余 193 个教师词形由本项目独立维护。CPB 预览保留 1 个角色集，CFN 文档保留 1 个角色框架与 1 个相应例句视图。三个观察保持原生命名空间，在本机作为候选，教师项目角色单独记账。无外部教师 API 调用。
- **能力边界**。检查使用 `person / organization / thing / location / abstract / event` 等类型。它能区分物件和有权行为者，尚不能对每项物品进行完整的域内选择，例如付款角色仍需更细的货币类型证据。型控成绩用于证明实际执行和拒绝分支，真实语言泛化以冻结考试为准。

公开仓库包含自编的四个 .psv、生成程序和聚合回执。由本机源抽出的同形证据与手册观察留在 `build/semantic-content-01/private/predicates-lf/`。Class 记录通过 Draft 2020-12 全量验证，记录工件 SHA-256 见 [验证回执](evidence/PREDICATE_VALIDATION.json)。[生产清单](predicate_manifest.json) 逐个列出已执行型控的稳定 ID 与 trace 摘要。

## 复验

从项目根目录运行并为 `--private` 和 `--manifest` 指定新的路径。

```powershell
$sc = 'build/semantic-content-01/worktree/research/semantic-content-01'
python -X utf8 "$sc/tools/build_predicates.py" --normalized 'build/nlp-foundation-01/normalized' --chart 'build/grammar-engine-03/worktree/experiments/grammar-engine-03/student' --private 'build/semantic-content-01/private/predicates-fresh' --manifest 'build/semantic-content-01/operations/PREDICATE_FRESH.json'
Push-Location $sc
python -X utf8 -m unittest discover -s tests -p test_predicates.py -v
Pop-Location
```
