# NLP-KNOWLEDGE-01 数据完整性核验

核验日期 2026-12-01。上一轮交付提交为 `cb84ff1b5bcf2a16b36fc1c6dfd556a31c8802ce`，转换器冻结提交为 `bb9108a1dd34077e1d12f9e129874c87ccfd6da6`，NLP-IR 版本为 0.2.0。

| 本机目录 | 核验范围 | 字节 | 结果 |
|---|---:|---:|---|
| build/nlp-foundation-01/normalized | 11 个 JSONL 文件 | 3,734,849,642 | 逐文件尺寸和 SHA-256 通过 |
| build/nlp-foundation-01/normalized-replay | 11 个 JSONL 文件 | 3,734,849,642 | 逐文件尺寸和 SHA-256 通过 |
| build/nlp-foundation-01/raw | 7,922 个清单文件 | 185,147,514 | 逐文件尺寸和 SHA-256 通过 |

| 文件 | 每份字节数 | 两份验证一致的 SHA-256 |
|---|---:|---|
| COW-1.1.jsonl | 377,097,971 | `17558fa34235d18892078158dac05c915cf9623510a5e2169f022dc176afbe79` |
| OMW-EN-2.0.jsonl | 974,508,932 | `cf1a799f6283efefeb9006fbf01ad0eb48fb75829f3957362d5741635d5c841e` |
| HOWNET-OPEN.jsonl | 551,161,565 | `c8802e4220fd073fe449c5742007a4f6a7c86e362c0086d1c61cb8b09ab9d3e0` |
| PWN-3.0.jsonl | 773,324,660 | `f4a2dc8d2ca1407138a1c6acf3332eb94277077e3f644814e0a90ce09e475910` |
| PWN-3.1.jsonl | 767,972,022 | `7790e95ca82754fc5b10e4b1aed849d2fac4cc3362cad90337fefb2f7a0f8cdd` |
| PROPBANK-3.4.jsonl | 145,334,281 | `e26cfbce2bc58e398ac03caaa22c9ef9e8e92d972b4693eb453eec9869bdb856` |
| PROPBANK-3.1-ANN.jsonl | 62,907,378 | `0b4ce5de50729f38204a728553cc060e129e64f97ca8843cc19b8cff6c7b213b` |
| VERBNET-3.4.jsonl | 11,471,950 | `90da6d0cc751e510274cb9b0d0f0fffd49fe5db3f8c875fab0101f599161c0fd` |
| CPB-1.0-PREVIEW.jsonl | 2,625 | `225c3c388af9eaceb6ed2a619ba6d1cedb1fa4726868e8a74dc2c6c51d684a8c` |
| UD-ZH-GSDSIMP.jsonl | 71,058,447 | `13213f2fe2d4340c7d45fbd7b77dafeb2748a874b6f71b0fc3743a995c460b95` |
| CFN-1.0-DOC-SAMPLES.jsonl | 9,811 | `e5e97fb1b596aa10d0cbd6b5f8b59d96a451bb05d1543bd0d0254c53dbe68171` |

原始文件逐项哈希保存在上一轮 `resource_manifest.json`。上一轮结果 ZIP 的 CRC、外层 SHA-256 与 62 个归档成员哈希均通过，成员字节与冻结 Git 对象逐项一致。两个 JSONL 副本都在 C 盘，已核验范围仍存在同盘故障风险。本轮未重新下载、转换或清理原件。
