# GitHub 交付核验

研究主线从 [PR #12](https://github.com/Judy-Github2003/observable-ai/pull/12) 冻结头 `cdfe43a2c043197383927130290f757560634817` 分出。研究分支为 `research/semantic-learning-01`，冻结运行时见 [清单](RELEASE_MANIFEST.json)。发布器验证根提交、每轮 Git tree 和 commit SHA，经非强制更新后从 GitHub 读取目标 ref。最终交付 commit、远程 SHA、草稿 PR 和确认时间记录于结果 ZIP 顶层的 `PUBLISH_RECEIPT.json`。该外置回执解决归档自身发布 SHA 的引用问题。
