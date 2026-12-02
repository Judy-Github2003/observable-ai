"""Codex, 2026-12-02. Audit the pinned AS-SRL conversion funnel by native split."""
from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from unicodedata import normalize

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adapters.live import frozen_imports
from tools.run_live import dump, file_hash, records


SOURCE_VERSION = '000c985a968580588176e383dd4767c2d7b2b2ab'
PINNED_FILES = {
    'train': '9914f7bd5f00a1e1bb37ffed0278bf76585b2d28dfe6ebe99fa9b095affdfd8a',
    'dev': '5795b6b92c8ae89fc5aca39ad144e212b4fe9fcf8b60fbd1ba68884b19ae5bef',
    'test': 'f2fcc6caaf781655fb5455e5ed99106f227d11d48b84532cd6ed378b159f1a76',
}
LICENSE_SHA = 'c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4'


def aligned(text, position, value):
    if not isinstance(position, list) or len(position) != 2 or any(type(x) is not int for x in position):
        return None
    begin, end = position
    if not 1 <= begin <= end <= len(text) or text[begin-1:end] != value:
        return None
    return [begin-1, end]


def project(sentence, occurrence, projections):
    form = occurrence['pred']
    args = occurrence['arguments']
    contract = projections.get(form)
    scoped = Counter()
    anchor = aligned(sentence, occurrence['position'], form)
    scoped['native_anchor_aligned'] += anchor is not None
    scoped['arguments'] = len(args)
    scoped['arguments_on_mapped_form'] = len(args) if contract else 0
    scoped['predicate_form_has_teacher_contract'] += contract is not None
    if contract and anchor:
        scoped['aligned_anchor_with_teacher_contract'] += 1
    native_ids = set()
    role_labels = []
    slots = {slot.label:slot for slot in contract.role_projection} if contract else {}
    for arg in args:
        label = arg['role']
        native_ids.add(label)
        span = aligned(sentence, arg['position'], arg['value'])
        scoped['native_argument_span_aligned'] += span is not None
        slot = slots.get(label)
        if slot:
            scoped['native_role_label_mapped'] += 1
        if slot and anchor and span:
            side = 'left' if span[1] <= anchor[0] else 'right' if span[0] >= anchor[1] else 'overlap'
            if side == slot.position:
                role_labels.append({'span':span, 'role':slot.semantic.name, 'native_role':label})
                scoped['role_span_side_compatible'] += 1
            else:
                scoped['mapped_role_span_side_incompatible'] += 1
    labels = {'form':form,'raw_span':anchor,'has_contract':bool(contract),
              'predicate':contract.identity if contract else None,'roles':role_labels,
              'source_frame_identity': occurrence.get('frame_id') or occurrence.get('sense') or occurrence.get('frame'),
              'native_roles':sorted(native_ids)}
    return scoped, labels


def replay_old_screen(research, old_inputs, old_labels, development):
    import importlib.util
    prep_path = research/'semantic-learning-01'/'evaluation'/'prepare_development.py'
    spec = importlib.util.spec_from_file_location('fda_frozen_prep', prep_path)
    prep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prep)
    prompts = {item['id']:item for item in records(old_inputs)}
    earlier = {prep.compact(row['text']).strip('。！？?!') for row in records(development) if not row['local']}
    tally = Counter()
    trace = []
    for row in records(old_labels):
        ref = row['reference']
        if row['split'] != 'dev' or ref.get('mode') != 'as_srl':
            continue
        tally['as_srl_candidates'] += 1
        text = prompts[row['id']]['turns'][0]
        form = prep.compact(text).strip('。！？?!')
        if form in earlier:
            tally['duplicates'] += 1
            continue
        local, rejects = prep.projected_native(ref,text)
        tally.update(rejects)
        if local:
            earlier.add(form)
            tally['local_units'] += 1
            tally['role_labels'] += len(local)
        trace.append({'id':row['id'], 'roles':local, 'rejections':dict(rejects)})
    return dict(tally), trace


def run(args):
    frozen_imports(args.research)
    from solver01.native_frames import PREDICATE_PROJECTIONS
    projections = {c.form:c for c in PREDICATE_PROJECTIONS}
    if file_hash(args.source/'LICENSE') != LICENSE_SHA:
        raise ValueError('AS-SRL license differs from original acquisition')
    for split, expected in PINNED_FILES.items():
        if file_hash(args.source/f'aishell_srl_{split}_data_audio.json') != expected:
            raise ValueError(f'Source differs from pin: {split}')
    baseline = json.loads(args.development_manifest.read_bytes())
    native_old = baseline['source_bundles'][2]
    for path, expected in ((args.old_inputs,native_old['prompts_sha256']),
                           (args.old_labels,native_old['references_sha256']),
                           (args.development,baseline['prompts_sha256'])):
        if file_hash(path) != expected:
            raise ValueError('Historical screening input differs')
    old, witnesses = replay_old_screen(args.research,args.old_inputs,args.old_labels,args.development)
    if old != native_old['counts']:
        raise ValueError(f'Frozen screening diverged: {old}')
    args.out.mkdir(parents=True,exist_ok=False)
    with (args.out/'old_screen.private.jsonl').open('x',encoding='utf-8',newline='\n') as fp:
        for row in witnesses:
            fp.write(dump(row)+'\n')
    source_splits = {}
    for split, expected in PINNED_FILES.items():
        path = args.source/f'aishell_srl_{split}_data_audio.json'
        counts = Counter()
        predicates, unconverted, labeled_frame_ids, role_tallies = Counter(), Counter(), Counter(), Counter()
        native_ids = set()
        members = args.out/f'{split}.private.jsonl'
        prompt_file = args.out/f'{split}.projection-prompts.jsonl'
        with members.open('x',encoding='utf-8',newline='\n') as audit, \
             prompt_file.open('x',encoding='utf-8',newline='\n') as prompts:
            for index, row in enumerate(records(path)):
                counts['sentences'] += 1
                counts['repeated_native_ids'] += row['id'] in native_ids
                native_ids.add(row['id'])
                counts['predicate_occurrences'] += len(row['srl'])
                outcomes = []
                for occurrence in row['srl']:
                    current, label = project(row['sentence'], occurrence, projections)
                    counts.update(current)
                    predicates[label['form']] += 1
                    if not label['has_contract']:
                        unconverted[label['form']] += 1
                    if label['source_frame_identity'] is not None:
                        labeled_frame_ids[str(label['source_frame_identity'])] += 1
                    role_tallies.update(arg['role'] for arg in occurrence['arguments'])
                    outcomes.append(label)
                identity = f'{split}:{index}'
                audit.write(dump({'id':identity,'native_id':row['id'],'observations':outcomes})+'\n')
                if any(label['roles'] for label in outcomes):
                    counts['sentences_with_projectable_roles'] += 1
                    prompts.write(dump({'id':identity,'turns':[row['sentence']]})+'\n')
        source_splits[split] = {'counts':dict(counts), 'dataset_sha256':expected,
             'surface_forms':len(predicates),'unconverted_form_count':len(unconverted),
             'most_frequent_unconverted':unconverted.most_common(12) if split=='train' else None,
             'distinct_native_frame_ids_explicit':len(labeled_frame_ids) if labeled_frame_ids else None,
             'occurrences_with_explicit_native_frame_id':sum(labeled_frame_ids.values()),
             'native_role_tags':dict(sorted(role_tallies.items())),
             'membership_sha256':file_hash(members),'projection_prompts_sha256':file_hash(prompt_file)}
    report = {'source':'AS-SRL', 'publisher_version':SOURCE_VERSION,'license_pin_sha256':LICENSE_SHA,
              'old_screen_exact_reproduction':old,'raw_split_audit':source_splits,
              'teacher_contracts':len(projections),'fit_or_injection_performed':False,
              'scope':'split-preserving audit; raw spans, surface mappings, and role-side projection are distinct units'}
    (args.out/'conversion.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


def main():
    p=ArgumentParser(description=__doc__)
    for name in ('research','old-inputs','old-labels','source','development','development-manifest','out'):
        p.add_argument('--'+name,type=Path,required=True)
    run(p.parse_args())


if __name__ == '__main__':
    main()
