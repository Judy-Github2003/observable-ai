# 中文句法与框架资源核验

## UD Chinese GSDSimp 2.17

按任务矩阵采用官方 `r2.17`。标签解析到 `7b61ed473f963e911788efdf1f478154bc1053e4`。从该提交的官方交付地址获取 ZIP，CRC 通过，SHA-256 为 `e4bd48bfeed98dddbf57bcca22117c3f39d020a92e0e675ff8ff69e3e6d7bb8c`。资源清单记录每个成员的路径、字节数和哈希。固定版本的 `stats.xml` 为下表上游统计依据。[官方数据仓库](https://github.com/UniversalDependencies/UD_Chinese-GSDSimp) · [官方统计](https://universaldependencies.org/treebanks/zh_gsdsimp/)

| 划分 | 上游句数／实测句数 | 上游词数／实测词数 | 精确字符跨度 | 基本依存弧 |
|---|---:|---:|---:|---:|
| train | 3,997／3,997 | 98,614／98,614 | 98,614 | 98,614 |
| dev | 500／500 | 12,665／12,665 | 12,665 | 12,665 |
| test | 500／500 | 12,010／12,010 | 12,010 | 12,010 |
| 总数 | 4,997／4,997 | 123,289／123,289 | 123,289 | 123,289 |

所有原始注释与 CoNLL-U 十列保留为按顺序排列的原行，精确来源用分区文件 SHA-256 与起止行定位。字形、词性、形态特征和基本依存弧进入独立句法层。强化依存边保持自身方案。对多词词元保留整块表面跨度，组成词只有在顺序拼接与原表面一致时才有跨度。空节点的字符跨度为空。缺原文或顺序对齐失败时保留原行和诊断。本版本没有多词词元、强化弧或空节点，相应分支由原创夹具覆盖。全量转换记录 0 个格式错误、0 条未对齐词和 0 条重复 ID。依存标签仅提供句法观察。语料转换的 4,997 条语义状态均为 `UNKNOWN`。[CoNLL-U 官方格式](https://universaldependencies.org/format.html)

上游工具仓库的 `r2.17` 标签解析到 `26e6c87a2f518322d15901a351199b6be6569062`。用系统 Python 3.13.15 和独立本地依赖目录运行官方验证器。安装的验证器依赖为 `udapi==0.5.1`、`regex==2026.5.9`、`colorama==0.4.6`、`termcolor==3.3.0`。以下命令在本机运行，官方报告为 `Warnings: 3106` 和 `*** PASSED ***`，退出码 0。日志示例涉及源语料中代词、限定词缺 `PronType`。官方通过允许警告，转换保留上游特征，不补推属性。[官方验证文档](https://universaldependencies.org/contributing/validation.html) · [官方验证器](https://github.com/UniversalDependencies/tools/tree/26e6c87a2f518322d15901a351199b6be6569062)

```powershell
$udPath = 'C:/自研逻辑模型/build/nlp-foundation-01/raw/ud-gsdsimp-r2.17'
$validator = 'C:/自研逻辑模型/build/nlp-foundation-01/raw/ud-tools-r2.17/validate.py'
$env:PYTHONPATH = 'C:/自研逻辑模型/build/nlp-foundation-01/raw/ud-validator-deps'
$env:PYTHONIOENCODING = 'utf-8'
python $validator --lang zh --level 5 (Join-Path $udPath 'zh_gsdsimp-ud-train.conllu') (Join-Path $udPath 'zh_gsdsimp-ud-dev.conllu') (Join-Path $udPath 'zh_gsdsimp-ud-test.conllu')
```

原验证器日志含上游语料词形，仅在本机 `build/nlp-foundation-01/operations/UD_2.17_VALIDATOR.txt` 保存，SHA-256 为 `8675c94b5275cdb0bdc9850cd3ddedace33adc9b1cd1fe89686ea072042993b5`。转换器也在两个独立目录完整运行，生成的 JSONL 和转换回执哈希一致。应向 Peng Qi、Koichi Yasuoka 及 UD Chinese GSD 的贡献者署名。上游以 CC BY-SA 4.0 发布树库，关于撤除 NC 的说法针对 UD 标注，README 特别区分底层内容的权属。本轮将包含原文的原始语料及派生记录保存在本机。第三方验证器的 GPL 许可证独立于数据，验证器和依赖均在本机工具目录使用。[固定版本许可证](https://raw.githubusercontent.com/UniversalDependencies/UD_Chinese-GSDSimp/7b61ed473f963e911788efdf1f478154bc1053e4/LICENSE.txt) · [固定版本说明](https://github.com/UniversalDependencies/UD_Chinese-GSDSimp/blob/7b61ed473f963e911788efdf1f478154bc1053e4/README.md)

## Chinese FrameNet 1.0

山西大学中文信息处理团队与 CCL2023 评测组织者在官方 README 将数据许可标为 CC BY-NC 4.0。官方数据页可访问，比赛入口将登录和下载绑定，README 指定在天池注册，向组织者报名并由其回信提供解压密码。README 记载的比赛报名期限已经过去，当前应向组织者确认研究访问渠道。正式数据集标记 `ACCESS_PENDING`，归档哈希和实测语料规模为空。组织者 README 报告约 700 框架和 20,000 个示例，四个划分分别为 10,000、2,000、4,000、4,000。同一评测的天池总览页报告 16,000 个示例。获取正式数据后才能核对统计范围。[固定组织者说明](https://github.com/SXUNLP/Chinese-Frame-Semantic-Parsing/blob/17c1a668e180c18a0be95ee331a292fd0ffd9899/README.md) · [官方数据页](https://tianchi.aliyun.com/dataset/149079) · [官方评测总览](https://tianchi.aliyun.com/cfsp)

从公开说明提交 `17c1a668e180c18a0be95ee331a292fd0ffd9899` 定位两段实际 JSON。README SHA-256 为 `215d194d4c61ae89dbbdd2323438ad5e98a91834152d99a808e87f0d313b6921`。已转成 **1 条带 10 个来源词性跨度及 2 个框架元素的注释**，以及 **1 条包含 6 个元素定义的框架记录**。两个输出以 `CFN-1.0-DOC-SAMPLES` 单独登记。根据公开示例里起点与终点相同的合法单字目标，以及组织者代码对字符串的字符索引和含尾端标注循环，适配器用 Unicode 码点闭区间，将右端加一生成半开跨度。来源字段、框架名、元素缩写、元素名及缺失状态均保存。元素的规范身份受资源版本、框架和源缩写共同约束。真实数据授权后可直接运行相同 JSON 读取器，用 `cfn_sentences` 和 `cfn_frames` 分别处理分区和 `frame_info.json`。完整数据中的编号边界与分区覆盖仍待核验。[官方读取代码](https://github.com/SXUNLP/Chinese-Frame-Semantic-Parsing/blob/17c1a668e180c18a0be95ee331a292fd0ffd9899/dataset.py)

保留 CC BY-NC 4.0 来源说明和组织者署名。公开样例、实际派生文本和阅读的上游代码仅存本机。组织者代码、模型与权重的许可分别处理，没有调用任何模型或上游训练脚本。[CFN 数据许可说明](https://creativecommons.org/licenses/by-nc/4.0/)

## 转换器测试

在研究目录运行 `python -m unittest discover -s tests -p test_syntax.py -v`，6 项均通过。覆盖繁简字形、重复词、全角标点、补充平面字符、组合附加符号、精确空格、强化依存、多词词元、空节点、缺失原文、重复 ID、异常段和包含式端点。两次独立目录转换的入口均为 `python convert.py --raw RAW --manifest manifests/syntax.json --out NEW_DIR --converter-commit pre-integration-working-tree`。本次局部运行使用工作树标签，最终集成回执使用实际冻结提交。
