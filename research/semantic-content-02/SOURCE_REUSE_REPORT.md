# 复用与许可

本轮选用可定位的训练分片、原始数据定义和实际原生标注。HowNet 与 MiCLS 构建本机私有义项及上下文观察。THUOCL 词表保存源领域收录关系，HowNet 保持原生义原关系和框架角色作用域，通假字应用保留字形关系方向。它们不被自动写入真实世界事实层。

AS-SRL 的读语角色沿原有 PropBank 样式标签。DocFEE 保持金融公告域与角色的真实原生绑定，多个字符串匹配不视为唯一原文位置。GCDT 保留原生 RST 核性与组。CrossWOZ 只生产与实际对话分片相关的结构，抑制联系信息与未授权 POI 数据。香港粤语保留原字形、粤拼和原生标注层。京都古汉语和现代 UD 分 profile。 [RESOURCE-02 许可矩阵](../semantic-resource-02/LICENSE_AND_ACCESS_MATRIX.csv)

半公开或未确认的 SemEval 中文语义依存、LDC Chinese PropBank／AMR、FIE 全量标注、SUDA WSD 与尚未取得的音频载荷不进入激活记录。MCL-WiC 按许可作为独立审计证据，保留分片及干扰控制。HowNet 核心、MiCLS、金融公告、对话文本、可识别的说话人及原始评测题干留在私有区。

学生运行时没有外部教师接入。数据分类按实际生产方式登记。程序作者贡献与模型逐记录的确证教师标注使用分别统计。

RiSAWOZ 补充来源为原作者固定版本的 NLU ZIP。采用原作者的 **CC BY-NC 4.0** 数据条款，代码的 MIT 单独登记。句级视图含原生意图、任务域、槽与 BIO 对齐证据。CrossWOZ 的补充句级层排除了两个既有对话批次涉及的 18,155 个原生轮次，并过滤同一源保留组和 RiSAWOZ 重合文本。 [补充源锁](evidence/SUPPLEMENTARY_SOURCES.json) [CrossWOZ 复核](evidence/crosswoz-residual-sentence.actual-audit.json)

本机核验包含 5,000 条词义与关系的已激活分层样本，以及 5,130 条角色、事件、篇章和对话的已激活分层样本。两组样本均逐项回读对应的源标签和范围。 [词汇关系审计](evidence/LEXICAL_RELATION_AUDIT.json) [已激活结构审计](evidence/native-annotations.active-content-audit.json)
