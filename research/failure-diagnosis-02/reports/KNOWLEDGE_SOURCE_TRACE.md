# 来源编译、激活与实际调用

本轮用冻结的 SL02 编译器，从原有 AS-SRL train/dev/test、许可文件与只读 SC02 来源 Release 实际重编。重编的私有映射覆盖层 SHA-256 为 `cb568d8d2e7642471aab8248ef3269f02a828fe061cb88293793957415ee8413`，与 SL02 E3 的冻结资产一致。运行时保持 route B、预算 2048、beam 16 和冻结权重。

在一条 AS-SRL train 见证上，原始码点的谓词和角色半开跨度，与 SC02 Release 相同文本散列、谓词锚点和每个角色跨度逐项一致。实际 SQLite 查询按主键取到 1 条，使用主键索引，连接为只读和 immutable。不存在主键对照命中 0。编译出的见证进入原生配价覆盖层，随后通过真实运行时 anchor、源布局和局部事件方法，出现在严格按图身份关联的 retained 候选证据中。该私有证据图通过校验，12 个对象、9 个操作、22 条边。

| 同一公开探针的条件 | 锚点数 | 源局部事件调用产出 | 留存源图 | 源见证进入留存证据 |
| --- | ---: | ---: | ---: | --- |
| 冻结源映射 | 1 | 4 | 4 | 是 |
| 删除目标有效映射 | 1 | 0 | 0 | 否 |
| 删除尺寸相同的无关映射 | 1 | 4 | 4 | 是 |
| 恢复有效映射 | 1 | 4 | 4 | 是 |
| 替换成错误方向的配价映射 | 1 | 0 | 0 | 否 |
| 仅移除目标映射的见证引用 | 1 | 4 | 4 | 否 |

输入为自创普通句「教室有桌子」，源位置谓词被观察。异义控制「老师有桌子」同样命中“有”的锚点，未生成位置谓词的源局部候选。证据表明有效映射是这个探针产生位置事件的必要依赖，源见证提供可追溯证据，而同一探针的事件生成不依赖见证引用本身。有效映射的撤销与激活各有独立 sham 和恢复收据。影响范围限定在所测合同和请求。

SC02 更早的原始知识转换沿精确主键、内容和跨度连接至现有来源记录，本轮未重放历史完整生产链。正向影响以新运行中的查找和生成收据界定。历史语料、原生 ID、逐题记录及可回溯正文保留在本机，公开汇总仅含 SHA、探针和聚合收据。 [机器收据](../evidence/KNOWLEDGE_CAUSAL.json)

## 复跑

在 FDA-02 工作目录启动。编译器来自 SL02 E3 冻结 app。UD 只作布局拓扑审计，复跑需传入本机许可资产目录中的 `zh_gsdsimp-ud-train.conllu`。编译和原始题复盘写入新的私有目录。

```powershell
$b='C:/自研逻辑模型/build'
$s="$b/semantic-learning-02"
$k="$b/failure-diagnosis-02/private/knowledge"
$ud=Get-ChildItem "$b/semantic-resource-02/private/downloads/UD-CHINESE-GSD" -Recurse -Filter zh_gsdsimp-ud-train.conllu | Select-Object -First 1 -ExpandProperty FullName
python -B -X utf8 "$s/private/release-E3/app/tools/b_compile.py" --source "$b/semantic-resource-02/private/downloads/AS-SRL" --research "$s/ref-fda/frozen/research" --release "$b/semantic-content-02/private/release.sqlite" --ud-train $ud --out "$k/recompile-replay"
python -B -X utf8 tools/knowledge_probe.py --build $b --compiled "$k/recompile-replay" --output "$k/probe-replay"
```
