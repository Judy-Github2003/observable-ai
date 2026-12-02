# SEMANTIC-RESOURCE-02

本轮从本机冻结资产和发布方渠道盘点、核验、获取中文语言学资源。目录含可下载的资料、暂不可取的资料、实际收到的文件、许可冲突和获取记录。

- [研究结果](RESOURCE_DISCOVERY_REPORT.md) · [资源总目录](RESOURCE_CATALOG.md) · [搜索记录](SEARCH_LOG.md)
- [本机库存](LOCAL_RESOURCE_INVENTORY.md) · [下载、大小与哈希](DOWNLOAD_MANIFEST.json) · [获取日志](ACQUISITION_LOG.md)
- [质量表](RESOURCE_QUALITY_MATRIX.csv) · [许可及访问表](LICENSE_AND_ACCESS_MATRIX.csv) · [重叠与划分](OVERLAP_AND_GAP_REPORT.md)
- [申请路线](ACCESS_REQUEST_DRAFTS.md) · [后续获取顺序](PRIORITIZED_NEXT_ACQUISITIONS.md) · [局限](LIMITATIONS.md) · [GitHub 回执](SYNC_RECEIPT.md)

原始文件统一留在项目根下的 `build/semantic-resource-02/private/downloads`。清单中路径相对项目根。任务包、旧数据、新闻原文、词典全文、逐轮对话、录音和学习运行文件没有进入公开交付。

## 验证

从本目录用 Python 3.11 或以上版本运行。离线复核两份 JSON Schema 和两张 CSV 需已有 `jsonschema_rs`，可传 `--validation-deps` 指定本机依赖目录。以下为本机路径示例。

```powershell
python -B tools/consolidate.py --verify-only --validation-deps "C:/自研逻辑模型/build/nlp-foundation-01/validation-deps"
python -B tools/consolidate.py --verify-only --root "C:/自研逻辑模型" --validation-deps "C:/自研逻辑模型/build/nlp-foundation-01/validation-deps"
python -B tools/overlap.py --root "C:/自研逻辑模型" --out "overlap-replay.json"
```

首条可在解压目录运行。第二条逐一复核原项目的文件字节和 SHA-256。第三条从许可范围内已读取的私有投影及冻结数据重算交集，输出到不存在的路径。完整本机发现证据的路径和哈希见 [本机库存摘要](evidence/LOCAL_INVENTORY_SUMMARY.json) 与 [下载目录摘要](evidence/ACQUISITION_FILE_SUMMARY.json)。已取得的官方来源脚本保留在 `tools/`。受门槛约束的资源仅通过清单中的人工步骤处理。
