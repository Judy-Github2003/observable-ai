"""Codex, 2026-12-02. Offline exact-source audit and reviewed slot projection."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sl02.native import aligned, occurrence_id
from sl02.source_frames import (EVIDENCE_PREFIX, LICENSE_PIN, SCHEME, SEPARATORS,
                                  SOURCE_VERSION, TRAIN_PIN, select_contract)
from sl02.source_specs import BY_FORM, CONTRACTS, Contract, Slot
from tools.audit_native import PINS, hash_file, records

RELEASE_PIN='42904e1a6b079d1635359253c8eac5bbd90dae3d9a4b98242da436c622e68991'
UD_TRAIN_PIN='956636fe612a1166e8b19e7413fee2e73d68231aca2f0455be2c616b947d629d'
UD_LICENSE_PIN='899b1804a12ebc090b96339614eede1b64b686721b650a71430b55b5235f7f79'
NAMESPACE='AS-SRL/Chinese PropBank 1.0'
SOURCE='AS-SRL'


def json_dump(row):
    return json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'))


def hash_text(text):
    return sha256(text.encode('utf-8')).hexdigest()


def native_identity(text_hash, form, anchor, roles):
    return text_hash, form, tuple(anchor), tuple(sorted((label,tuple(span)) for label,span in roles))


def read_release(path):
    """Resolve source witness IDs by exact normalized corpus record, locally."""
    if path is None:
        return {},None
    pin=hash_file(path)
    if pin!=RELEASE_PIN:
        raise ValueError('SC02 Release does not match frozen FDA asset')
    witnesses={}
    connection=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        connection.execute('PRAGMA query_only=ON')
        rows=connection.execute("SELECT body FROM knowledge WHERE source=? AND kind='PREDICATE_OCCURRENCE' AND origin='SOURCE_NORMALIZED'",
                                (SOURCE,))
        for encoded, in rows:
            record=json.loads(encoded)
            data=record['semantic_payload']
            lineage=[r for r in record['source_lineage'] if r.get('source_id')==SOURCE and
                     r.get('source_file_sha256')==TRAIN_PIN and r.get('source_version')==SOURCE_VERSION and
                     r.get('source_split')=='train' and r.get('native_record_id')]
            if len(lineage)!=1 or data.get('annotation_scheme')!=NAMESPACE:
                continue
            p=data['predicate_span']
            roles=[(r['native_role'],(r['span']['start'],r['span']['end'])) for r in data['roles']]
            key=native_identity(data['text_sha256'],data['predicate'],(p['start'],p['end']),roles)
            refs=tuple(ref for ref in record['evidence_ids'] if ref.startswith(EVIDENCE_PREFIX))
            if refs:
                witnesses[key]=(lineage[0]['native_record_id'],record['record_id'],refs)
    finally:
        connection.close()
    return witnesses,pin


def inherited_contracts(research):
    path=research/'semantic-solver-01'
    sys.path.insert(0,str(path))
    sys.path.insert(0,str(research/'semantic-conversion-02'))
    from solver01.native_frames import PREDICATE_PROJECTIONS
    return tuple(Contract(c.identity,(c.form,),c.scope,'inherited-ss01','保留原角色方向及角色先后条件',
                          tuple(Slot(r.label,r.semantic.name,r.semantic.types,r.position,r.semantic.optional)
                                for r in c.role_projection),True) for c in PREDICATE_PROJECTIONS)


def native_compact(text,start,end):
    """Boundaries match frozen SCVC02's whitespace-removing codepoint map."""
    from scvc02.engine import SPAN_TRANSLATION
    start_out=sum(not c.isspace() for c in text[:start]); end_out=start_out+sum(not c.isspace() for c in text[start:end]);
    if start_out==end_out:
        return None
    surface=''.join(c for c in text[start:end] if not c.isspace()).translate(SPAN_TRANSLATION)
    return (start_out,end_out),surface


def decide(text, form, anchor, args, spec):
    """Check roles, stop at unsupported extra core slots, and preserve ambiguity."""
    roles={}
    for label,value,span in args:
        if label.startswith('ARG') and label[3:].isdigit():
            if label in roles or span is None:
                return None,'UNALIGNED_OR_DUPLICATED_CORE'
            roles[label]=(value,span)
    native={s.native for s in spec.slots}
    required={s.native for s in spec.slots if not s.optional}
    if not required<=roles.keys() or roles.keys()-native:
        return None,'CORE_TOPOLOGY_UNSUPPORTED'
    if not roles:
        return None,'NO_OVERT_LABELED_ROLE'
    lo,hi=anchor
    last_pos={'left':-1,'right':-1}
    left=[];right=[];out=[]
    for slot in spec.slots:
        if slot.native not in roles:
            continue
        value,span=roles[slot.native]
        a,b=span
        if (b>lo if slot.side=='left' else a<hi) or a<last_pos[slot.side]:
            return None,'ARGUMENT_DIRECTION_OR_ORDER'
        if any(c in SEPARATORS for c in text[a:b]):
            return None,'ROLE_CROSSES_EXPLICIT_CLAUSE'
        last_pos[slot.side]=b
        (left if slot.side=='left' else right).append((a,b,value))
        out.append((slot,value,span))
    first=min([lo,*[a for a,_,_ in left]])
    end=max([hi,*[b for _,b,_ in right]])
    if any(c in SEPARATORS for c in text[first:end]):
        return None,'ENVELOPE_CROSSES_EXPLICIT_CLAUSE'
    left_raw=text[first:lo].strip(); right_raw=text[hi:end].strip()
    if not select_contract(spec,form,left_raw,right_raw,strict_native=True):
        return None,'SENSE_CONTEXT_UNSUPPORTED'
    return (out,(first,end)),'COMPARABLE_LOCAL'


def topology_only(path, forms):
    """UD agrees/disagrees about syntax; dependency roles remain UD labels."""
    if path is None:
        return None
    language=path.parent/'LICENSE.txt'
    if hash_file(path)!=UD_TRAIN_PIN or hash_file(language)!=UD_LICENSE_PIN:
        raise ValueError('UD GSDSimp train/license does not match local pin')
    counts=Counter(); tagged=Counter(); patterns=defaultdict(Counter)
    def sentence(rows):
        by_head=defaultdict(list)
        for _,_,_,_,head,dep in rows:
            by_head[head].append(dep)
        for ident,form,lemma,pos,_,_ in rows:
            if pos not in ('VERB','AUX','ADJ'):
                continue
            counts['verb_aux_adjective_tokens']+=1
            form=lemma if lemma!='_' else form
            if form not in forms:
                continue
            counts['frame_form_hits']+=1
            tagged[form]+=1
            selected=tuple(sorted({dep for dep in by_head[ident] if dep.split(':')[0] in
                                  ('nsubj','obj','iobj','csubj','ccomp','xcomp','obl','cop','aux','advcl')}))
            patterns[form][selected]+=1
    with path.open(encoding='utf-8-sig') as stream:
        batch=[]
        for line in stream:
            if not line.strip():
                if batch:
                    counts['sentences']+=1; sentence(batch); batch=[]
            elif not line.startswith('#'):
                columns=line.rstrip('\r\n').split('\t')
                if len(columns)==10 and columns[0].isdigit():
                    batch.append((*columns[:4],columns[6],columns[7]))
        if batch:
            counts['sentences']+=1; sentence(batch)
    return {'source':'UD Chinese GSDSimp','version':'2.17','split':'train','license':'CC BY-SA 4.0',
            'source_sha256':UD_TRAIN_PIN,'license_sha256':UD_LICENSE_PIN,'counts':dict(counts),
            'surface_types':len(tagged),'for_transfer':'topology-only; no mapping of nsubj/obj to semantic roles',
            'common_patterns':{form:[{'relations':roles,'count':n} for roles,n in hist.most_common(4)]
                               for form,hist in sorted(patterns.items()) if tagged[form]>=3}}


def same_semantics(alternatives):
    keys={(spec.key,tuple((s.role,span) for s,_,span in roles)) for spec,roles,clause in alternatives}
    return len(keys)==1


def emit_labels(text, anchor, spec, evidence, roles, clause, labels):
    compact_anchor=native_compact(text,*anchor)
    compact_clause=native_compact(text,*clause)
    if compact_anchor is None or compact_clause is None:
        return
    for slot,_,span in roles:
        actual=native_compact(text,*span)
        if actual is None:
            continue
        compact_span,value=actual
        labels.append({'kind':'role','predicate':spec.key,'role':slot.role,'anchor':compact_anchor[0],
                       'span':compact_span,'clause':compact_clause[0],'references':[{'name':value}],
                       'observed_layers':['value'],'source':NAMESPACE,'native_role':slot.native,
                       'raw_anchor':anchor,'raw_span':span,'raw_clause':clause,'contract':spec.identity,
                       'evidence':evidence})


def run(args):
    if hash_file(args.source/'LICENSE')!=LICENSE_PIN:
        raise ValueError('AS-SRL license pin mismatch')
    inherited=inherited_contracts(args.research)
    forms={k:list(v) for k,v in BY_FORM.items()}
    for spec in inherited:
        for form in spec.forms:
            forms.setdefault(form,[]).append(spec)
    from sl02.source_review import EXCLUSIONS
    old_witnesses,release_pin=read_release(args.release)
    ud=topology_only(args.ud_train,forms)
    pinned={split:args.source/f'aishell_srl_{split}_data_audio.json' for split in PINS}
    for split,path in pinned.items():
        if hash_file(path)!=PINS[split]:
            raise ValueError('pinned official split differed: '+split)
    args.out.mkdir(parents=True,exist_ok=False)
    aggregate={}
    train_witnesses=defaultdict(dict)
    for split,path in pinned.items():
        seen=Counter(); tally=Counter(); reasons=Counter(); candidate_ids=Counter(); comparable_ids=Counter()
        pair_stats=Counter(); role_metrics=Counter(); sentence_ids=set()
        split_file=args.out/f'{split}.private.jsonl'
        prompts_file=args.out/f'{split}.prompts.jsonl'
        labels_file=args.out/f'{split}.labels.jsonl'
        with split_file.open('x',encoding='utf-8',newline='\n') as out, \
             prompts_file.open('x',encoding='utf-8',newline='\n') as prompts, \
             labels_file.open('x',encoding='utf-8',newline='\n') as labels:
            for row in records(path):
                row_id=row['id']; text=row['sentence']; content_hash=hash_text(text)
                if row_id in sentence_ids:
                    raise ValueError('duplicate official native row')
                sentence_ids.add(row_id)
                tally['sentences']+=1
                row_labels=[]
                for j,occurrence in enumerate(row['srl']):
                    form=occurrence['pred']; seen[form]+=1
                    anchor=aligned(text,occurrence.get('position'),form)
                    sense=next((occurrence.get(k) for k in ('frame_id','sense','frame') if occurrence.get(k) is not None),None)
                    args_in=[(a['role'],a['value'],aligned(text,a['position'],a['value'])) for a in occurrence['arguments']]
                    tally['predicate_occurrences']+=1
                    tally['predicate_anchor_aligned']+=anchor is not None
                    tally['occurrence_with_native_sense_id']+=sense is not None
                    tally['native_arguments']+=len(args_in)
                    tally['argument_span_aligned']+=sum(span is not None for _,_,span in args_in)
                    tally['form_has_scoped_teacher_mapping']+=bool(forms.get(form))
                    tally['form_has_explicit_exclusion']+=form in EXCLUSIONS
                    if not anchor or any(span is None for _,_,span in args_in):
                        reasons['RAW_OFFSETS_UNALIGNED']+=1
                        continue
                    exact_key=native_identity(content_hash,form,anchor,[(tag,span) for tag,_,span in args_in])
                    evidence=old_witnesses.get(exact_key)
                    tally['normalized_release_matches']+=evidence is not None
                    all_options=[]; rejected=[]
                    for spec in forms.get(form,()):
                        candidate_ids[spec.identity]+=1
                        projection,reason=decide(text,form,anchor,args_in,spec)
                        if projection:
                            roles,clause=projection
                            all_options.append((spec,roles,clause))
                            if split=='train' and evidence is not None and not spec.identity.endswith(':inherited-ss01:1'):
                                train_witnesses[spec.identity].setdefault(content_hash,evidence[2][0])
                        else:
                            rejected.append(reason)
                    outcome='UNMAPPED_FORM'
                    if not all_options and forms.get(form):
                        outcome='UNSUPPORTED_SCOPE_OR_TOPOLOGY'
                    elif not all_options and form in EXCLUSIONS:
                        outcome='EXPLICITLY_DEFERRED'
                    if all_options:
                        if same_semantics(all_options):
                            spec,role_set,clause=all_options[0]
                            outcome='COMPARABLE_LOCAL'
                            tally['comparable_local_occurrences']+=1
                            tally['comparable_local_roles']+=len(role_set)
                            comparable_ids[spec.identity]+=1
                            role_metrics.update(x.role for x,_,_ in role_set)
                            emit_labels(text,anchor,spec,evidence,role_set,clause,row_labels)
                        else:
                            outcome='AMBIGUOUS_PROJECTED_SENSE'
                    reasons[outcome]+=1
                    pair_stats.update(set(rejected))
                    out.write(json_dump({'id':occurrence_id(SOURCE,split,row_id,j),'official_row_id':row_id,
                                         'form':form,'anchor':anchor,'source_native_sense':sense,'outcome':outcome,
                                         'options':[{'contract':c.identity,'key':c.key,'roles':[(s.role,p) for s,_,p in rr],
                                                     'clause':clause} for c,rr,clause in all_options],
                                         'exact_normalized_source_evidence':evidence})+'\n')
                if row_labels:
                    ident=occurrence_id(SOURCE,split,row_id,-1)
                    tally['sentences_with_local_reference']+=1
                    prompts.write(json_dump({'id':ident,'text':text,'local':True})+'\n')
                    labels.write(json_dump({'id':ident,'local_labels':row_labels,'references':[],
                                            'observed_layers':[],'split':split,'origin':'SL02 reviewed native projection'})+'\n')
        aggregate[split]={'counts':dict(tally),'surface_forms':len(seen),'forms_with_reviewed_mapping':sum(k in forms for k in seen),
                          'forms_with_deferred_review':sum(k in EXCLUSIONS for k in seen),
                          'outcomes':dict(reasons),'rejected_topology_or_scope_evidence':dict(pair_stats),
                          'distinct_contracts_with_local_labels':len(comparable_ids),'comparable_roles':dict(role_metrics),
                          'native_sha256':PINS[split],'private_sha256':hash_file(split_file),
                          'prompts_sha256':hash_file(prompts_file),'labels_sha256':hash_file(labels_file),
                          'train_first_350_forms':seen.most_common(350) if split=='train' else None}
    metadata={'schema':SCHEME,'source_version':SOURCE_VERSION,'train_sha256':TRAIN_PIN,'license_sha256':LICENSE_PIN,
              'origins':{'source':'AS-SRL','license':'Apache-2.0 (publisher data audit, local lineage)',
                         'sc02_release_sha256':release_pin,'definition_origin':'TEACHER_RULE_DERIVED'},
              'contracts':{k:{'documents':len(v),'witnesses':sorted(v.values())[:8]} for k,v in sorted(train_witnesses.items())
                           if k in {c.identity for c in CONTRACTS}}}
    compiled=args.out/'reviewed_mappings.json'
    compiled.write_text(json_dump(metadata)+'\n',encoding='utf-8')
    aggregate['source_contracts']={'authored_new_frames':sum(not a.reuse for a in CONTRACTS),
                                   'authored_reuse_contracts':sum(a.reuse for a in CONTRACTS),
                                   'inherited_frame_contracts':len(inherited),
                                   'authored_surface_forms':len(BY_FORM),'explicit_exclusions':len(EXCLUSIONS),
                                   'attested_contracts':len(metadata['contracts']),'overlay_sha256':hash_file(compiled),
                                   'pinned_train_witnesses_union':len({item for row in metadata['contracts'].values() for item in row['witnesses']})}
    aggregate['ud_train_topology']=ud
    report=args.out/'NATIVE_FUNNEL.json'
    report.write_text(json.dumps(aggregate,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json_dump({'splits':{s:aggregate[s]['counts'] for s in PINS},'source_contracts':aggregate['source_contracts'],
                     'ud_train_topology':ud['counts'] if ud else None}))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--research',type=Path,required=True)
    parser.add_argument('--release',type=Path)
    parser.add_argument('--ud-train',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    run(parser.parse_args())


if __name__=='__main__':
    main()
