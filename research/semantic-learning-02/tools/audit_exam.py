"""Codex, 2026-12-02. Audit prerelease seam for membership and text overlap."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from difflib import SequenceMatcher
import json
from pathlib import Path
import unicodedata

from run_research import read_records,checksum


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',text).casefold()
                   if not c.isspace() and not unicodedata.category(c).startswith(('P','Z')))


def grams(text):
    return frozenset(text[i:i+3] for i in range(len(text)-2))


def text(row):
    if 'turns' in row:
        return '\u241E'.join(fold(t) for t in row['turns'])
    if 'sentence' in row:
        return fold(row['sentence'])
    return fold(row['text'])


def audit(args):
    previous=set()
    by_source={}
    for source in args.previous:
        lines={text(row) for row in read_records(source)}
        by_source[source.name]={'sha256':checksum(source),'distinct_normalized_full_inputs':len(lines)}
        previous.update(lines)
    index=defaultdict(set)
    for prior in previous:
        if len(prior)>=12:
            for g in grams(prior):
                index[g].add(prior)
    exam=list(read_records(args.inputs))
    refs={row['id']:row for row in read_records(args.references)}
    if len(exam)!=len(refs) or {r['id'] for r in exam}!=refs.keys():
        raise ValueError('Unsealed reference membership differs')
    identities=set()
    exact=[]
    repeats=[]
    near=[]
    blueprint=Counter()
    for row in exam:
        form=text(row)
        ident=row['id']
        label=refs[ident]
        blueprint[(label['group'],label['source'])]+=1
        if form in identities:
            repeats.append(ident)
        identities.add(form)
        if form in previous:
            exact.append(ident)
        if len(form)>=12:
            tally=Counter(v for g in grams(form) for v in index[g] if .80*len(form)<=len(v)<=1.25*len(form))
            maximum=max((SequenceMatcher(None,form,r,autojunk=False).ratio()
                         for r,_ in tally.most_common(20)),default=0)
            if maximum>=.91:
                near.append({'id':ident,'similarity':maximum})
    report={'input_sha256':checksum(args.inputs),'reference_sha256':checksum(args.references),
            'exam_cases':len(exam),'exam_blueprint':{'/'.join(k):n for k,n in blueprint.items()},
            'prior_distinct_inputs':len(previous),'prior_scopes':by_source,
            'exact_overlaps':len(exact),'exam_internal_exact_duplicates':len(repeats),'near_review_candidates':len(near),
            'near_rule':'current and prior complete contexts, >=12 chars, trigram shortlist, character ratio >=0.91; no candidate predictions read',
            'novelty_limit':'no claim of disjoint grammar categories; tags and raw similarity scoped to compared sources'}
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    args.out.with_suffix('.private.json').write_text(json.dumps({'exact':exact,'repeat':repeats,'near':near},ensure_ascii=False)+'\n',encoding='utf8')
    print(json.dumps(report,ensure_ascii=False))


def main():
    p=ArgumentParser(description=__doc__)
    for key in ('inputs','references','out'):
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--previous',type=Path,nargs='+',required=True)
    audit(p.parse_args())


if __name__=='__main__':
    main()
