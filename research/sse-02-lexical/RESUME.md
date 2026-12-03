# SSE-02 复现入口

项目分支从 SSE-01 的冻结提交派生，正式生产默认路由和历史代码使用原版本。学生输入为规范中文文本，A 提供词界，B 仅提供文本。运行目录、训练与数据的相对路径以本机 build 目录为根。源数据和完整侧车保留本机。ZIP 收录源索引的构建器、许可和核验散列。

## 本机运行

以下为 PowerShell 示例。请在项目根目录执行。新输出目录需不存在。

```powershell
$build = (Resolve-Path -LiteralPath './build').Path
$task = Join-Path $build 'sse02/worktree/research/sse-02-lexical'
$local = Join-Path $build 'sse02/private'
$panel = Join-Path $local 'panels'
$probe = Join-Path $task 'examples/public_inputs.jsonl'
$run = Join-Path $local ('rerun-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))

python -B -X utf8 -m unittest discover -s "$task/tests" -q
python -B -X utf8 "$task/tools/predict.py" --portable --arm A --profile L5 --input $probe --out "$run/portable.jsonl.gz"

python -B -X utf8 "$task/tools/predict.py" --build $build --arm A --profile L5 --input $probe --out "$run/live.jsonl.gz" --observe --lex-index "$local/lexical.sqlite" --pos-model "$local/pos-fit/POS_WEIGHTS.json" --valency "$local/valency.json"
```

便携复跑使用继承的少量公开词汇与规则。全量词法、独立模型和语料配价分数使用本机冻结资产。版本与 SHA-256 在候选冻结清单。

## 全量资产重建

审计、侧车构建、配价抽取和学习均读取原资产。目标路径必须指定为新文件或目录。授权的训练分区与新封存题面隔离。

```powershell
New-Item -ItemType Directory -Path "$run/assets" | Out-Null
python -B -X utf8 "$task/tools/audit_assets.py" --build $build --out "$run/assets/raw-audit.json"
python -B -X utf8 "$task/tools/build_lexical.py" --build $build --output "$run/assets/lexical.sqlite" --report "$run/assets/lexical-report.json"
python -B -X utf8 "$task/tools/build_valency.py" --build $build --output "$run/assets/valency.json" --report "$run/assets/valency-report.json" --observations "$run/assets/valency-observations.jsonl.gz"
python -B -X utf8 "$task/tools/train_pos.py" --build $build --tuning "$panel/tuning.inputs.jsonl" --tuning-reference "$panel/tuning.reference.jsonl" --out "$run/pos"
```

## 独立预测与评分

WSL 使用已核验的本机 Debian 工具包。隔离环境内仅能见到代码、发布资产、只读单文件绑定和预测输入。没有源磁盘可见的目录。原有 5.349 GB 文件与新词法侧车绑定，传输 tar 不包含它们的第二份副本。分词权重固定继承 SSE-01 的最终版。C、V、D、D2、E 用于诊断，正式预测只运行 A 和 B。

```powershell
python -B -X utf8 "$task/tools/offline.py" --build $build --input "$panel/sealed.inputs.jsonl" --out "$run/official" --lex-index "$local/lexical.sqlite" --pos-model "$local/pos-fit/POS_WEIGHTS.json" --valency "$local/valency.json"
foreach ($arm in @('L0A','L5A','L5B')) {
    python -B -X utf8 "$task/tools/grade.py" --input "$panel/sealed.inputs.jsonl" --reference "$panel/sealed.reference.jsonl" --prediction "$run/official/$arm.jsonl.gz" --out "$run/official/$arm.grade.json"
}
```

结果 ZIP 内的评分可直接在解压目录执行，输入、参考和答卷位于顶层 evidence 目录。打包器已通过干净解压后的重新评分核验发布分数。公开验证文件的 CRC、清单和回执可单独下载。
