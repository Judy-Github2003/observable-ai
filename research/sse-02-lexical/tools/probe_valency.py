"""Codex, 2026-12-03. Replay public valency, polarity and optional transfer interventions."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sse02.runtime import open_environment, predict
from sse02.valency import REVIEWED_FRAMES, ValencyProvider


PROBES = {
    "coverb_restore": "门卫 用 归属未知 的 盒子 保管 钥匙 。",
    "coverb_standalone": "小王 用 工具 。",
    "novel_svo": "小李 发送 文件 。",
    "unknown_required": "小李 发送 了 。",
    "reviewed_required": "小王 购买 了 。",
    "nominal_category": "机要员 今早 电报 。",
    "nominal_fragment": "仪器室 的 精密 温度计 。",
    "quantity_alternative": "装订员 装订 本 两 画册 。",
    "fused_negative": "仓库 的 控制器 不稳定 。",
    "split_negative": "仓库 的 控制器 不 稳定 。",
    "negative_orthography_control": "不锈钢 很 坚硬 。",
    "typed_resultative": "学生 写完 报告 。",
    "typed_resultative_read": "学生 读完 课本 。",
    "typed_resultative_watch": "学生 看完 影片 。",
    "typed_resultative_inspect": "学生 检查完 文件 。",
    "typed_resultative_interview": "记者 采访完 专家 。",
    "typed_resultative_repair": "工人 修理完 设备 。",
    "typed_resultative_sort": "学员 整理完 资料 。",
    "typed_resultative_treat": "医生 处理完 伤口 。",
    "typed_resultative_pick": "农民 摘完 苹果 。",
    "typed_resultative_intransitive_control": "小王 睡完 书 。",
    "typed_resultative_object_control": "学生 写完 。",
    "typed_resultative_unsupported_control": "小王 归完 课本 。",
}


def view(result):
    syntax = result["syntax"]
    return {"admission": result["admission"], "trace_id": result["trace_id"],
            "rules": syntax["rule_ids"],
            "cores": [{"head":x["predicate"]["head"], "scope":x["scope"],
                       "objects":[y["head"] for y in x["objects"]]} for x in result["cores"] if x["predicate"]],
            "lexical_candidates":{tok["surface"]:tok["pos_candidates"] for tok in result["tokens"]},
            "consumed": [node["features"]["frame_provenance"] for node in syntax["nodes"]
                         if "frame_provenance" in node.get("features",{})],
            "compositions": [node["features"]["predicate_composition"] for node in syntax["nodes"]
                             if "predicate_composition" in node.get("features",{})]}


def main():
    args=ArgumentParser(description=__doc__)
    for name in ("build","lex-index","valency","out"):
        args.add_argument("--"+name,type=Path,required=True)
    opts=args.parse_args()
    with open_environment(opts.build,lex_index=opts.lex_index,valency=opts.valency) as env:
        for mode in ("ud","compose"):
            env.providers[mode]=ValencyProvider(opts.valency,mode=mode)
        payload={}
        for ident, expression in PROBES.items():
            words=expression.split()
            row={"id":ident,"text":"".join(words),"tokens":words}
            evaluated={"L0":view(predict(row,env,profile="L0"))}
            for mode in ("explore","ud","open","compose"):
                evaluated[mode]=view(predict(row,env,profile="L5",valency_mode=mode))
            off=view(predict(row,env,profile="L5",valency_mode="explore"))
            restored=view(predict(row,env,profile="L5",valency_mode="open"))
            if off["trace_id"]!=evaluated["explore"]["trace_id"] or restored["trace_id"]!=evaluated["open"]["trace_id"]:
                raise AssertionError("explicit valency replacement failed to restore canonical result")
            payload[ident]={"input":row, "arms":evaluated, "restore":True}
        live=env.providers["open"]
        assert not env.meta["network_attempts"]
        counts=Counter(frame.authority for form in live.payload["entries"] for frame in live.lookup(form)
                       if frame.authority!="SSE01_REVIEWED")
        result={"scope":"Public or independently development-visible diagnostics. No sealed prompt or reference.",
                "cases":payload,"new_runtime_authorities":counts,
                "new_runtime_forms":sum(bool(live.lookup(k)) and k not in REVIEWED_FRAMES for k in live.payload["entries"]),
                "model_traffic":dict(env.meta["network_attempts"]),
                "optional_resultative_is_default":False}
    opts.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
