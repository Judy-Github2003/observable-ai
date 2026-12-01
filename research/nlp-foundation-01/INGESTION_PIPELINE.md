# 构建与复现

使用 Python 3.11 或更高版本，从本目录执行。例子中的 `WORKDIR` 表示本轮 worktree 外独立输出根目录，`CONVERTER_COMMIT` 取 `conversion_manifest.json` 中的值。

```text
python fetch.py --raw WORKDIR/raw
python -m pip install -r validation-requirements.txt
python -m unittest discover -s tests -v
python audit_offline.py WORKDIR/offline.json convert.py --raw WORKDIR/raw --out WORKDIR/normalized --converter-commit CONVERTER_COMMIT --schema-check
python audit_offline.py WORKDIR/mapping_offline.json mapping_probe.py --normalized WORKDIR/normalized --report WORKDIR/mapping_receipt.json --private-details WORKDIR/mapping_local_only.json
```

可用 `--source SOURCE_ID` 重复选择数据源以缩小复跑范围。网络获取和离线转换是不同入口。获取器只使用冻结清单中的 HTTPS 官方地址和经核验的重定向地址。已有文件先过 SHA-256 与字节数校验。为确保原始资料完整，转换始终写入独立新目录。任何更换上游字节的操作都需要新版本和清单。

对于需用户协议、口令或自备树库的资源，请通过各自的官方渠道取得授权。当前分支含公开资源适配器及 CPB 框架预览和 CFN 说明示例的读取入口。来源特定说明见 `docs/`。任务范围内实际取得的数据集都保存于本机 `build/nlp-foundation-01/raw`。

`convert.py` 按清单顺序及文件原生顺序流式输出稳定排序的 JSONL。转换时按来源验证全部原始文件的 SHA-256 与尺寸，逐条检查引用、跨度、原文与证据。可选 `--schema-check` 在每种记录类型首次出现及每个输入文件每第 200 条记录执行 Draft 2020-12 验证。转换清单保存全部语义验证计数和实际 JSON Schema 验证计数。单文件上游诊断、未处理或歧义结构由对应适配器报告。任何唯一身份冲突或无法通过引用校验的 IR 会阻止发布该次结果。

`audit_offline.py` 通过 Python 审计钩子记录并拒绝 socket 和进程启动。原始来源下载和官方 UD 验证使用独立调用，分别留回执。项目运行时没有这个目录的导入入口。

完整正文、词义、授权材料和逐记录映射输出都属于本轮本地证据。分发文件只含代码、合成示例、来源哈希、聚合摘要、报告和必要的许可证引用。

全量精确结构校验可以使用默认 Python 引擎，也可以先按 `validation-exhaustive-requirements.txt` 安装冻结的 `jsonschema-rs`，再运行 `python validate_normalized.py --engine rust --receipt WORKDIR/exact_schema.json WORKDIR/normalized/SOURCE.jsonl`。测试时用环境变量 NLP_FOUNDATION_RAW 指定冻结原件根目录，以启用真实 COW/OMW 的图测试。
