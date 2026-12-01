# 理论对照与实现决策

OA-Treebank 保留原生标签与命名空间。构式、论元、事件和篇章是分别可验证的视图，通过原生 ID、字符跨度和显式有向映射互相链接。一条来源记录缺少某个视图时，该视图为空并保留成因。以下来源支持表示选择，实验结论见实际回执。

| 理论 | 可用机制 | 本轮决策及代价 |
|---|---|---|
| 构式语法 | 形式和意义的配对，论元角色可受整体构式约束 | 把字、被字和主动语序的规则各自保留，调用共享的谓词 Def。每个新构式仍需独立反例。[Goldberg](https://books.google.co.uk/books?id=0k0pSppxbaEC) |
| CCG | 词汇化的范畴与组合约束 | 采用可组成的有类型子节点。暂未加入完整范畴演算，开放歧义消解受限。[Steedman](https://mitpress.mit.edu/9780262692687/the-syntactic-process/) |
| HPSG | 有类型的特征结构及统一约束 | 用受限变量统一保留角色和选择限制。受控词汇的明确类型能帮助剪枝，词表外输入召回较低。[Pollard 与 Sag](https://press.uchicago.edu/ucp/books/book/chicago/H/bo3618318.html) |
| LFG | 表面结构与语法功能分开 | UD `nsubj`、构式的主语槽及语义的体验者/受事保留为各自字段。跨视图认证需另立证据。[Bresnan](https://web.stanford.edu/~bresnan/bresnan.LI.1982.pdf) |
| TAG | 小型树的替换及嫁接 | 嵌套内容用 chart 中的子结构表达。暂未实现 TAG 的嫁接操作，长距离依存缺少专项能力。[Joshi 与 Schabes](https://www.cs.cmu.edu/afs/cs/project/cmt-55/lti/Courses/722/Spring-04/readings/Joshi-Schabes-TAGs.pdf) |
| DS/TTR | 解析过程中的增量语境更新、记录类型 | 轮次解析后通过明确提交规则更新有限对话状态，保留候选和澄清。词到词增量修订留待独立实验。[Purver 等](https://aclanthology.org/W11-0144/) |
| 组合语义 | 子项语义按类型和结构合成，算子作用域分层 | 父节点接收子事件或命题，条件和否定形成嵌套对象，状态写入走独立边界。暂未完整实现广义量词及多作用域备选。[Heim 与 Kratzer](https://www.wiley-vch.de/en/areas-interest/humanities-social-sciences/linguistics-12lg/theoretical-linguistics-12lg/semantics-in-generative-grammar-978-0-631-19713-3) |
| DRT/SDRT | 话语指称与篇章关系受语境、结构和作用域约束 | 只在有充分证据时解析指代，另存条件、因果、让步的子结构。篇章边界与说话人状态不隐式升级为事实。[Asher 与 Lascarides](https://assets.cambridge.org/97805216/59512/frontmatter/9780521659512_frontmatter.pdf) |
| AMR | 用图表示谓词角色及跨节点联系 | 采用可追溯事件结构，保留源 CAMR/AMR 图身份与角色命名空间。跨句指代和语用在对话视图表达。[Banarescu 等](https://aclanthology.org/W13-2322/) |

## 跨资源合同

- UD 以词元与句法为主，按语言 profile、版本和许可保存；保留重复形式对应的不同跨度。CTB 与 SPS 的成分、句式及篇章标签各有边界。[UD v2](https://aclanthology.org/2020.lrec-1.497/)
- PropBank 在 roleset 内解释 ARG，FrameNet 角色按框架解释，VerbNet 按动词类及交替解释。代码需要通过具体谓词与构式计算角色。[PropBank](https://aclanthology.org/J05-1004/) [FrameNet](https://aclanthology.org/P98-1013/)
- COW 义项与 HowNet 义原树保留各自身份。新代码只走有证正向的词义映射。相同表面词形、相同英译、句法类相同或 ILI 端点排序都不足以自动合并。
- 事件表现与真值分别输出。以本轮测试为例，`知道` 与 `以为` 的嵌入内容结构可以完全一致，事实性标签仍需区分。预设状态保留为解释证据，完成解析本身不发生世界写入。
- 将多个表示视图纳入同一事件链会增加标注、对齐和复核成本。保留原生标签在本轮使错误可以定位在导入、映射、构式匹配、角色绑定、作用域或会话解释阶段。

