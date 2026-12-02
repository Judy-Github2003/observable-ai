"""Codex, 2026-12-02. Atomically stage the exact SL02 runtime, assets and blind exam."""
from argparse import ArgumentParser
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from collections import Counter

from run_research import checksum,read_records
from sl02.runtime import verify_environment

PREFIX='research/semantic-learning-02/'
BASE='bcbac8388698be671bc51d8afce1939fbc3afba6'


def git(repo,*cmd):
    return subprocess.check_output(['git','-C',str(repo),*cmd],timeout=45)


def main():
    p=ArgumentParser(description=__doc__)
    for option in ('repo','fda','source','overlay','context-overlay','source-overlay','weights','exam','review','overlap','out'):
        p.add_argument('--'+option,type=Path,required=True)
    for option in ('commit','source-overlay-sha256','review-sha256'):
        p.add_argument('--'+option,required=True)
    a=p.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if len(a.commit)!=40 or git(a.repo,'rev-parse',a.commit).decode().strip()!=a.commit:
        raise ValueError('Freeze requires exact commit')
    subprocess.run(['git','-C',str(a.repo),'merge-base','--is-ancestor',BASE,a.commit],check=True,timeout=15)
    changed=git(a.repo,'diff','--name-only','-z',BASE,a.commit).decode().strip('\0').split('\0')
    if not all(name.startswith(PREFIX) for name in changed):
        raise ValueError('Research baseline changed outside SL02 scope')
    _,assets,old=verify_environment(a.fda,a.source,a.overlay,a.context_overlay)
    overlay_hash=checksum(a.source_overlay)
    if overlay_hash!=a.source_overlay_sha256 or checksum(a.review)!=a.review_sha256:
        raise ValueError('Overlay/independent review receipt differs')
    pins=json.loads(a.overlap.read_bytes())
    if pins['exact_overlaps'] or pins['exam_internal_exact_duplicates'] or pins['near_review_candidates']:
        raise ValueError('Resolve prefreeze overlap findings')
    inputs,refs=(a.exam/k for k in ('inputs.jsonl','references.jsonl'))
    inp,ref=checksum(inputs),checksum(refs)
    if (inp,ref)!=(pins['input_sha256'],pins['reference_sha256']):
        raise ValueError('Blind corpus differs from overlap audit')
    source_review=a.review.read_text(encoding='utf8')
    if inp not in source_review or ref not in source_review:
        raise ValueError('Review does not attest the exact blind files')
    types=Counter(row['group'] for row in read_records(refs))
    if any(types[key]<n for key,n in (('graph',400),('dialogue',150),('control',100))):
        raise ValueError('Blind corpus below declared minima')
    prefix=PREFIX+'sl02/release_weights.json'
    remote=git(a.repo,'show',a.commit+':'+prefix)
    installed=a.weights.read_bytes()
    if sha256(remote).digest()!=sha256(installed.replace(b'\r\n',b'\n')).digest():
        raise ValueError('Runtime checkpoint differs from committed weights')
    staging=a.out.with_name(a.out.name+'.pending')
    staging.mkdir(parents=True,exist_ok=False)
    for key in ('predict-only','grading-only','data','app'):
        (staging/key).mkdir()
    (staging/'predict-only/inputs.jsonl').write_bytes(inputs.read_bytes())
    (staging/'grading-only/references.jsonl').write_bytes(refs.read_bytes())
    (staging/'data/source_overlay.json').write_bytes(a.source_overlay.read_bytes())
    (staging/'data/release_weights.json').write_bytes(remote)
    manifest={}
    for name in changed:
        local=name[len(PREFIX):]
        if local.startswith(('sl02/','tools/')) and (local.endswith('.py') or local=='sl02/release_weights.json'):
            raw=git(a.repo,'show',a.commit+':'+name)
            path=staging/'app'/local
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(raw)
            manifest[local]=sha256(raw).hexdigest()
    report={'candidate_commit':a.commit,'parent_commit':BASE,'frozen_sl01_runtime':old,
            'runtime_and_replay_tools_sha256':manifest,'runtime_hash':sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest(),
            'assets_sha256':assets,'private_source_overlay_sha256':overlay_hash,
            'weights_sha256':sha256(remote).hexdigest(),'review_sha256':a.review_sha256,
            'blind':{'inputs_sha256':inp,'references_sha256':ref,'groups':dict(types),'overlap_receipt_sha256':checksum(a.overlap)},
            'route':'b','budget':2048,'beam':16,'arms':['stock','ABCD'],
            'accepted_reference':'fixed judge, report strict graph/correct and wrong acceptance/paired coverage/locative safety',
            'freeze_utc':datetime.now(timezone.utc).isoformat(),'sealed_predictions_read':False}
    (staging/'RELEASE_MANIFEST.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    staging.rename(a.out)
    print(json.dumps({key:report[key] for key in ('candidate_commit','runtime_hash','weights_sha256','blind','freeze_utc')},ensure_ascii=False))


if __name__=='__main__':
    main()
