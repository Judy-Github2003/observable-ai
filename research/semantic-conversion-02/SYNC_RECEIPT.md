# 同一研究 PR 的逐轮发布

研究分支 research/semantic-conversion-02 基于已核验 PR #9。R01、R02、R03 为不同提交，发布走同一 [PR #10](https://github.com/Judy-Github2003/observable-ai/pull/10)，不重写历史或自动合并。

| 轮次 | 技术提交 |
| --- | --- |
| R01 | f7809890ba7ce96947ad49236b58cabffb04459c |
| R02 | 4ba33373abe4a1491063ec7df24162ea0025157a |
| R03 冻结运行时 | 1e3d6fbd44f216528651118e649a4e9fd1d532dc |

最终报告提交可能比冻结运行体多一层。ZIP 顶层的发布回执由本机 Git、独立远端读取和 PR 真实状态形成，记录最终相等 SHA、差异范围、未推送数。治理实际回执与最终 ZIP 一起保留于本机。
