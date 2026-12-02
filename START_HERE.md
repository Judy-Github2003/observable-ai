# STCN01 — GitHub 下载版

此分支仅用于任务分发，不是研发分支，不得合并到 main 或历史研究分支。

已保留原任务包的全部 22 个非归档成员（任务书、接口、公开开发探针、测试、工具及 SHA256SUMS）。唯一未上传的是嵌套历史归档 `baseline/FDA_REPAIR_01_RESULT_2026-12-02.zip`，请 Codex 从本机已有的 FR01 交付物中定位并复制至该路径。

原 FR01 ZIP 的 SHA-256 必须为：

`9b05bd5d679f79d9f00d6d7df3610edc64876f081ff339b81e058d16a4895223`

随后在本任务目录运行：

```powershell
python tools/verify_package.py
python -m unittest discover -s tests -v
```

核验通过后读取 `EXECUTE.md`，按原任务书在实际项目的独立工作树 `research/standard-chinese-01` 开展研发（父提交 `5d49aa95e7ce90f5b2ccda0040958559d12998df`），不在本下载分支开发。缺失历史归档时记录阻塞，不得伪造、改写清单或跳过校验。原始 ChatGPT ZIP 的 SHA-256 为 `1575544e79f24cd6958437a954d8b061c618ed9977a2bd868156b3b7b51627a7`；GitHub 下载 ZIP 是重新打包的分发版本，并非相同字节的原始 ZIP。
