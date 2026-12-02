"""Scope executors to audited split and release inputs. Codex, 2026-12-02."""
from csv import DictReader, QUOTE_NONE
import unicodedata

from sources_lexical import _known_file, hownet_frame_relations, micls_contexts
from sc02.store import BUILD, connect


def folded(text):
    return "".join(char for char in unicodedata.normalize("NFC", text)
                   if not char.isspace() and not unicodedata.category(char).startswith("P"))


def micls_train(root):
    excluded = set()
    directory = root / "build/semantic-resource-02/private/downloads/MICLS"
    for split in ("val", "test"):
        path = directory / (split + ".tsv")
        _known_file(root, path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            excluded.update(folded(r["context"]) for r in DictReader(stream, delimiter="\t", quoting=QUOTE_NONE)
                            if r.get("context"))
    for row in micls_contexts(root, ("train",)):
        if folded(row["payload"]["context"]) not in excluded:
            yield row


def active_hownet_relations(root):
    # Open and close the reader before the writer starts inserting from this iterator.
    with connect(root / BUILD / "private/release.sqlite") as connection:
        prior = {row[0] for row in connection.execute(
            "SELECT json_extract(body, '$.source_lineage[0].native_record_id') FROM knowledge "
            "WHERE source='HOWNET-OPEN' AND kind='LEXICAL_SENSE_CLASS'")}
    connection.close()
    yield from hownet_frame_relations(root, prior)


def grammar_material(root):
    from sources_grammar import ud_views
    remaining = 107_304
    for row in ud_views(root):
        if row["kind"] == "GRAMMAR_ABSTRACTION":
            yield row
        elif row["kind"] == "GRAMMAR_APPLICATION" and remaining:
            remaining -= 1
            yield row


def relation_tail(root):
    from itertools import islice
    from sources_lexical import (active_hownet_frame_relations, hownet_taxonomy,
                                thuocl_memberships, tongjiazi_relations)
    # Previous three receipts prove the same complete 150,000-row prefix.
    yield from islice(thuocl_memberships(root), 150_000, None)
    yield from hownet_taxonomy(root)
    yield from tongjiazi_relations(root)
    yield from active_hownet_frame_relations(root)


def relation_extension(root):
    from itertools import islice
    # The verified REL-0004 is the first 50,000 distinct rows from relation_tail.
    yield from islice(relation_tail(root), 50_000, None)
