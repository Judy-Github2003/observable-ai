# RESUME · SCVC02 续跑

R01、R02、R03 的代码和开发结果分别保留于同一分支，历史基线为 PR #9 的 63500be061efce227b4b7f6aa5f997c15fba73fe。研究候选运行时冻结 ID 为 OA:SCVC02:RELEASE:8d81af99d199f49312a402650ce936d5027b0259172c961eff5e26e6924ae4d3。所测的 R03 代码提交为 1e3d6fbd44f216528651118e649a4e9fd1d532dc。评测、打包与报告的后续提交不修改冻结文件。真实最终远端 SHA 见 ZIP 顶层 SYNC_RECEIPT.md。

## 路径与重放

~~~powershell
Set-Location 'C:/自研逻辑模型'
python tools/research-console/console_cli.py check-workstate
python tools/research-console/console_cli.py preflight --task SEMANTIC-CONVERSION-02

$v='C:/自研逻辑模型/build/semantic-conversion-01-v2'
$run='C:/自研逻辑模型/build/semantic-conversion-02'
Set-Location "$run/worktree/research/semantic-conversion-02"
python -B -X utf8 -m unittest discover -s tests
python -B -X utf8 verify_delivery.py --parent 'C:/自研逻辑模型/build/semantic-content-02/private/release.sqlite' --overlay "$v/private/source_contracts.sqlite" --context "$run/private/micls-context-r02.json"
python -B -X utf8 -m scvc02 --route b --source-db 'C:/自研逻辑模型/build/semantic-content-02/private/release.sqlite' --source-overlay "$v/private/source_contracts.sqlite" --context-overlay "$run/private/micls-context-r02.json" --diagnostic '小王买了书，接着送给了小李。'
~~~

原开发与参考保存在旧 build/private/frozen-exam，冻结后新密封的输入、参考和逐题答卷保存在本轮 private/evaluation/custody-strict 和评估输出目录。公开机器回执锁定内容哈希。运行过程不得把金标目录传入学生；eval 工具负责单独评分。Linux 复验需原隔离 Debian 环境及只读 HowNet 投影，入口为 evaluation/offline_candidate.py。

## 续攻优先级

先保留 R03 的密封成绩。旧 600 总量保留作挑战集，后续更改用公开开发集，下一次独立评估重新冻结样本。解决 R03 新出现的错误完整解析，按谓词锚点存在但根组合没出现、根保留和排位三个层级验证。优先处理连词兼用和递归组合的语义附加歧义，以及真正有原生论元和篇章参考的缺口；不要只扩大展示 K 或降低完整度。新密封的真实多轮、真实近完整语义参考和教师生产规模仍有明确缺口。

恢复部署权限由实际 Console 及审查流程决定。当前交付范围仅研究支线。
