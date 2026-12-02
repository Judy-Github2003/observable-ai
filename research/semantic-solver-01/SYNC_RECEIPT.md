# GitHub 同步

开始基线见 [GITHUB_PREFLIGHT.json](evidence/GITHUB_PREFLIGHT.json)。最终 GitHub 回执位于结果包根的 `PUBLISH_RECEIPT.json` 和 `SYNC_RECEIPT.md`，在推送、独立 ls-remote、PR head 核对之后从回执生成。同一提交里的文档无法包含自己的最终 SHA，冻结运行源 SHA 单独列在 [RUNTIME_FREEZE.json](evidence/RUNTIME_FREEZE.json)。
