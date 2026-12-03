# GSC-01-PILOT / FDA-04A 接口与隔离规格

作者：Antigravity（Gemini 4 Neon），2026-12-03。

本文档描述 `research/gsc-01-pilot/` 内两个可独立调用、独立版本化的模块：`gsc01`（`gsc01.pilot.v1`）与 `fda04a`（`fda04a.v1`）。所有旧源码、数据、评分器、模型权重、生产默认路由、历史分支均为只读。

## 1. 四层职责分离

| 阶段 | 模块 | 核心函数 | 职责 | 禁止行为 |
|---|---|---|---|---|
| 1. 候选生成与排序 | `gsc01.constructor` | `construct(raw_text, tokens, ...)` | 基于词性类别与通用规则构建有界 top-k 候选森林（含完整分句与部分短语），记录预算、剪枝、去重、截断 | 禁止查询旧 `FRAMES` 或 `ValencyProvider.lookup`；禁止按题号/动词逐词硬编码 |
| 2. 独立结构验证 | `gsc01.validator` | `validate_structure(raw_text, tokens, syntax_obj, ...)` | 独立重放检验根节点、全词覆盖、跨度、子跨度划分、必要槽、无环/单父节点、中心词边界、修饰归属、显式范围与边一致性 | 禁止调用旧 `_apply` 或配价门；禁止轻信构造器标记；D/D2 注入时 `search_attempts == 0` |
| 3. 后置只读配价对照 | `gsc01.compatibility` | `check_compatibility(core, structural_validation, env, ...)` | 只读比对冻结 SSE-02 `ValencyProvider`（`open` 模式）及可选旧 SSE-02 输出，区分 `LICENSED_MATCH`、`UNLICENSED_PREDICATE`、`MISSING_REQUIRED_SLOT`、`VALENCY_MISMATCH`、`ADJECTIVAL_PROPERTY`、`NOT_APPLICABLE` | 禁止修改冻结索引；禁止反向写入构造器 |
| 4. 最终准入边界 | `gsc01.runtime` | `predict(row, env, ...)` | 汇总结构裁决与准入状态，强制 `gsc_grants_final_accept == False`、`status != "ACCEPT"`、`world_fact_writes == 0`、`def_invocations == 0` | 禁止由 GSC-01 直接授予最终 `ACCEPT`、写入世界事实或调用 `Def` |

## 2. 适配器边界（`gsc01.adapter`）

- `open_gsc_environment(build=None, *, portable=False, lex_index=None, pos_model=None, valency=None, seg_weights=None)`：只读打开冻结 SSE-02 环境并继承网络审计钩子。
- `adapt_request(row, env, *, arm="A", morphology=True, observe_pos=False)`：仅执行冻结 SSE-02 的词界对齐（A/C/D/D2）或冻结自主分词（B）、词法侧车增强与独立词性模型（`PosModel.analyze` + `guarded_context`），不执行旧语法图表。
- `adapt_tokens(raw_text, sse_tokens, *, forced_pos=None)`：直接接收冻结 SSE-02 token 字典列表与原文，完整保留 `span`、`lexeme_id`、`sense_candidates` / `sense_refs`、`semantic_types`、`pos_candidates`、`pos_contextual`、`pos_context_scores`、`pos_route`。在学生臂（`forced_pos=None`）主动剥离任何上游旧语法回写的 `pos_selected`。
- `stem_evidence(surface, env)`：只读查询词法词干词性证据，仅用于词内否定极性验证（例如以冻结词库中 `牢靠: ADJ` 证明 `不牢靠` 的否定作用域，而不对名词 `不锈钢` 机械判否）。

## 3. `gsc01.runtime.predict` 返回对象契约

```json
{
  "id": "string",
  "request_id": "gsc01:req:<24-hex>",
  "arm": "A | B | C | D | D2",
  "runtime_version": "gsc01.runtime.v1",
  "raw_text": "原始中文输入",
  "tokens": [{"id": "t0", "index": 0, "surface": "...", "span": [0, 2], "lexeme_id": "...", "sense_refs": ["..."], "semantic_types": ["..."], "pos_candidates": ["..."], "pos_contextual": "...", "pos_selected": "...", "pos_confidence": 0.9, "pos_route": "...", "pos_forced": null}],
  "spans": [[0, 2]],
  "candidate_forest": [
    {
      "candidate_id": "gsc01:cand:<24-hex>",
      "rank": 1,
      "completeness": "COMPLETE | PARTIAL",
      "verdict": "COMPLETE_CLAUSE | PHRASE_ONLY | MISSING_SUBJECT | ILL_FORMED | OUT_OF_SCOPE",
      "score": 6.42,
      "syntax_candidate": {"version": "gsc01.syntax.v1", "status": "UNVERIFIED_CANDIDATE", "root": "...", "nodes": [], "edges": [], "rule_ids": [], "coverage": [], "token_pos": []},
      "verified_syntax": "验证通过时为完整语法树对象，否则 null",
      "core": {"id": "core:...", "kind": "TRANSITIVE", "voice": "ACTIVE", "subject": {}, "predicate": {}, "objects": [], "commitment": "textual_assertion | non_asserted", "verified_fact": false},
      "modifiers": [{"target": "...", "target_head": "...", "target_span": [0, 2], "kind": "...", "value": "...", "source_spans": [[0, 1]], "source_node": "...", "rule_id": "..."}],
      "scopes": [{"id": "scope:...", "kind": "ASSERTED | NEGATION | VOLITION | MODAL | SCOPE_UNKNOWN", "target": "...", "source_spans": [[0, 2]], "commitment": "textual_assertion | non_asserted", "verified_fact": false, "evidence": {}}],
      "structural_validation": {"validator_version": "gsc01.validator.v1", "valid": true, "verified_syntax": true, "verdict": "VALID_COMPLETE_CLAUSE", "checks": {}, "issues": [], "search_attempts_used": 18, "bypassed_search": false}
    }
  ],
  "selected_structure": "首选候选对象或 null",
  "core_candidates": [],
  "modifiers": [],
  "scopes": [],
  "coverage": {"token_count": 5, "covered_tokens": 5, "full_span_covered": true, "completeness": "COMPLETE", "complete_clause_candidates_total": 2, "candidate_count_retained": 2, "top_k": 5, "budget": 2048, "width": 8, "attempts": 18, "nodes_generated": 15, "width_pruned": 0, "duplicates_merged": 0, "truncated": false, "truncation_reasons": [], "out_of_scope_cues": []},
  "structural_validation": {},
  "license_status": {"checked": true, "status": "UNLICENSED_PREDICATE", "predicate": "查验", "surface_family": "TRANSITIVE", "overt_slots": ["object"], "missing_slots": [], "legacy_frames_registered": false, "licensed_frames": [], "residual_collocation": false, "blocks_complete_claim": false},
  "admission": {"gsc_structural_verdict": "COMPLETE_CLAUSE", "gsc_complete_claim": true, "gsc_grants_final_accept": false, "status": "UNRESOLVED", "reason_codes": [], "world_fact_writes": 0, "def_invocations": 0},
  "evidence": {"constructor_version": "gsc01.constructor.v1", "validator_version": "gsc01.validator.v1", "rules_applied": [], "disabled_rules": [], "budget_receipt": {}, "determinism": "deterministic_score_and_id_tiebreak", "search_attempts": 18, "bypassed_search": false},
  "trace_id": "64-hex SHA-256（仅对功能字段哈希，不含 observation 与 latency_ms）",
  "latency_ms": 2.4,
  "observation": "仅 observe=True 时存在，含 raw_events 与 fda04a_ledger"
}
```

关键区分：
- `syntax_candidate` 始终标记 `status: "UNVERIFIED_CANDIDATE"`；只有经过独立结构验证器通过后，`verified_syntax` 才非空且 `structural_validation.verified_syntax == true`。
- `admission.gsc_complete_claim` 表示独立结构候选有效且未被只读审定配价证明缺必要槽且无 `SCOPE_UNKNOWN`；`admission.gsc_grants_final_accept` 恒为 `false`。

## 4. `fda04a` 独立接口（`fda04a.v1`）

`fda04a` 不重写 FDA-03，不构成 GSC-01 生成的前置权限（`observe=False` 时完全不调用 `fda04a`，且 `trace_id` 功能完全等价）：

- `fda04a.ledger.build_ledger(result, raw_events)`：从真实执行事件生成 7 阶段结构机会账本（`gsc01_boundary_pos` → `gsc01_rule_applicability` → `gsc01_composition` → `gsc01_retention_pruning` → `gsc01_selection` → `gsc01_structural_validation` → `gsc01_legacy_valency_compat`）。
- `fda04a.diagnose.diagnose(result, *, legacy_result=None, reference=None)`：区分 `execution_diagnosis`（仅基于观测轨迹；无观测记 `RECORD_MISSING`，不把未观测当不存在）与 `reference_diagnosis`（仅评估/干预对照用；不倒填轨迹）。
- `fda04a.injection.build_reference_bundle(tokens, tree_spec, *, stem_lookup=None)` & `tamper_bundle(bundle, fault_kind)` & `run_d_d2_suite(d_specs, env)`：直接编译教师参考树进入独立验证器（`search_attempts == 0`），并生成 12 类篡改结构（D2）做真实验证对照。
- `fda04a.interventions.run_paired_interventions(cohorts, refs_by_id, env)` & `run_trace_parity(rows, env)`：执行固定词界/POS/预算的配对反事实干预（旧 SSE-02 L5 vs GSC 无配价 vs GSC+只读许可、通用规则停用/恢复、配价诊断隔离、错误 POS 探针、trace 开关等价与耗时）。
