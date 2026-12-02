"""Run frozen student integration, Class dispatch, and ablation/restore checks.

Codex, 2026-12-02. Publish aggregate receipts; raw source payloads remain private.
"""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import sys

from .runtime import PriorStudent, Student, inherited_paths, publish_prior, research_release
from .store import connect, digest, write


def offline_python_boundary():
    def reject_network(event, args):
        if event in {"socket.__new__", "socket.connect", "socket.getaddrinfo", "socket.bind",
                     "subprocess.Popen", "os.system", "os.posix_spawn", "os.exec"}:
            raise RuntimeError("offline student boundary blocked " + event)
    sys.addaudithook(reject_network)


def proof(root, database):
    prior = publish_prior(*inherited_paths(root))
    receipt = prior.receipt()
    baseline_counts = {
        "grammar": receipt["active_grammar"], "defs": receipt["active_defs"],
        "predicate_classes": receipt["active_predicate_classes"],
        "restricted_lexical": prior.lexical.db.execute("SELECT COUNT(*) FROM senses").fetchone()[0],
    }
    offline_python_boundary()
    open_release = research_release(prior, database)
    try:
        study = Student(open_release)
        store = open_release.store
        groups = store.connection.execute(
            "SELECT query FROM knowledge WHERE source='HOWNET-OPEN' AND kind='LEXICAL_SENSE_CLASS' "
            "GROUP BY query HAVING COUNT(*) >= 2 AND COUNT(*) < 12 ORDER BY query LIMIT 300").fetchall()
        selected = None
        for row in groups:
            form = row[0]
            ambiguous = study.lexical_senses(form)
            if ambiguous["result"]["status"] != "AMBIGUOUS":
                continue
            classes = ambiguous["result"]["classes"]
            for data in classes:
                others = {k for c in classes if c != data for k in c["sememe_names"]}
                difference = sorted(set(data["sememe_names"]) - others)
                if difference:
                    selected = (form, tuple(difference[:1]), data["class_id"], ambiguous)
                    break
            if selected:
                break
        if not selected:
            raise ValueError("no distinct contextual sememe comparison available")
        form, constraints, identity, ambiguous = selected
        actual = study.lexical_senses(form, sememes=constraints)
        assert actual["result"]["status"] == "RESOLVED"
        assert actual["result"]["selected"]["class_id"] == identity
        row = study.knowledge_by_id(identity)
        assert row["result"]["record_id"] == identity and row["result"]["status"] == "ACTIVE"
        assert row["result"]["semantic_payload"]["definition"]
        assert any(item["kind"] == "lexical_sememe_contract" for item in actual["native_trace"])
        disabled = tuple(batch for batch in store.batches if batch != row["result"]["batch_id"])
        ablated = research_release(prior, database, batches=disabled, db_hash=open_release.hashes["activation_db"])
        try:
            assert Student(ablated).knowledge_by_id(identity)["result"] is None
        finally:
            ablated.store.connection.close()
        restored = research_release(prior, database, db_hash=open_release.hashes["activation_db"])
        try:
            same = Student(restored).lexical_senses(form, sememes=constraints)
            assert same == actual and restored.identity == open_release.identity
        finally:
            restored.store.connection.close()
        texts = ("小王保护了动物。", "如果下雨，小王就回家。", "我不是说他完成了任务。")
        old = PriorStudent(prior)
        old_status = [old.analyze(text)["status"] for text in texts]
        current_status = [study.analyze(text)["status"] for text in texts]
        assert current_status == old_status
        db_rows = store.connection.execute("SELECT COUNT(*),COUNT(DISTINCT signature) FROM knowledge").fetchone()
        counts = store.counts()
        assert db_rows[0] == db_rows[1] == sum(counts.values())
        return {"prior": {"release_id": receipt["release_id"], "active_measured": baseline_counts},
                "active": open_release.receipt(), "total_distinct_assertions": db_rows[1],
                "lexical_status_before_constraints": ambiguous["result"]["status"],
                "lexical_candidates_before_constraints": len(ambiguous["result"]["classes"]),
                "lexical_status_after_constraints": actual["result"]["status"],
                "lexical_invocation_events": dict(Counter(r["kind"] for r in actual["native_trace"])),
                "exact_restore": True, "ablation_absence": True,
                "comparison_identity_sha256": digest(identity), "runtime_model_calls": 0,
                "python_socket_subprocess_audit_guard": True, "prior_chinese_smoke_status": old_status,
                "same_chinese_smoke_status": current_status}
    finally:
        open_release.store.connection.close()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    receipt = proof(args.root, args.db)
    write(args.out, receipt)
    print(json.dumps({k: receipt[k] for k in ("prior", "total_distinct_assertions",
                                               "lexical_status_after_constraints", "exact_restore",
                                               "runtime_model_calls")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
