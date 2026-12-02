# 既有资源、文言和字体平行层

- 查询 `Universal Dependencies Chinese GSD GSDSimp parallel ID 2.19`、`UD Chinese PUD original sources`、`Classical Chinese Kyoto treebank license HINS`。比较官方树库页面、固定 tag 的 LICENSE 和原生平行 ID，获取三份已有本地版本之外的树库。文言 Kyoto 同时留存总览和随包许可差异。 [UD 树库项目](https://universaldependencies.org/)
- 查询 `古汉语 通假字 CCL 语料 节点 下载 标注`、`古汉语 二十四史 语义依存 图`、`古汉语历时词义标注`。作者通假字包实取。二十四史语义依存全文发布许可未找到。历时消歧的作者项目未声明数据许可。 [通假字论文](https://aclanthology.org/2023.ccl-1.47/) [古汉语语义依存](https://aclanthology.org/2022.ccl-1.40/) [历时词义标注](https://aclanthology.org/2021.ccl-1.50/)
- 查询 `Academia Sinica Ancient Chinese Corpus 文献版本 批量`、`CHANT 汉达 检索 官方 下载`、`Chinese Text Project terms bulk data`。保留 ASACC 的逐书版本清单、汉达文库的正式入口和 CTEXT 查询入口。当前证据支持在线检索与版本线索，批量许可待确认。 [ASACC](https://ancientchinese.ling.sinica.edu.tw/ASACC_version/) [汉达文库](https://www.chant.org/) [CTEXT](https://ctext.org/)
- 查询 `泛亚汉文语料库 版本数据`、`Gujilab ancient Chinese corpus source editions`。留作文本层线索。现有 Kyoto/通假字可直接提供固定的人工标注层。 [泛亚汉文项目](https://github.com/ShiraTheMogul/fanyahanwen-corpus) [Gujilab 数据卡](https://huggingface.co/datasets/gujilab/chinese-classical-corpus)
- 核对项目历史数据、COW 1.1、OpenHowNet 张量之外的显式义原数据、UD 2.19 与 Tatoeba 的官方原资料及本机固定快照，未重复获取。 [COW 许可](https://bond-lab.github.io/cow/LICENSE) [OpenHowNet](https://github.com/thunlp/OpenHowNet) [Tatoeba 条款](https://en.wiki.tatoeba.org/articles/show/terms-of-use-v1)

## 否定、补语与事实性补查

- 2026-12-01，在 ACL Anthology、苏大官方站、作者 GitHub 查 `CNeSp corpus scope Chinese`、`NegPar license`、`Negation Scope Resolution Chinese second language`。CNeSp 论文明确允许科研，作者官方 HTTP 和 HTTPS 入口均返回 410。NegPar 有中文译本和人工修订标签，缺数据许可；二语否定语料另保留。 [CNeSp](https://aclanthology.org/P15-1064/) [NegPar](https://github.com/qianchu/NegPar) [二语标注](https://aclanthology.org/2021.bea-1.1/)
- 2026-12-01，查 `Chinese classifier noun agreement complement aspect corpus CLiMP` 与官方 UD 分词方案。CLiMP 有作者发布包和合成控制设计，缺可核验数据许可。已有 UD Beginner 提供教材层，PKU 短语库仍需许可；未找到同等明确、含自然对话事实性与补语共标注的可直接获取定本。 [CLiMP](https://github.com/beileixiang/CLiMP) [UD 中文组合结构](https://universaldependencies.org/zh/tokenization.html)
- 2026-12-01，在 JCST、ACL Anthology 和作者 GitHub 查 `Chinese document-level factuality ExDLEF`、`DEIE annotation data license`。ExDLEF 论文有类别和计数；DEIE 作者仓库可浏览附档，许可未确认。保留已完成的 DocFEE 重试证据及 FIE2025 正式协议。 [ExDLEF](https://jcst.ict.ac.cn/cn/article/doi/10.1007/s11390-024-2655-1) [DEIE](https://aclanthology.org/2024.lrec-main.410/)
