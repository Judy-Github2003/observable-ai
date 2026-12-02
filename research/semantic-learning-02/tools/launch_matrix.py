"""Codex, 2026-12-02. Execute checked SL02 replay jobs with timeout and per-job receipts."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import which
import json
import os
import subprocess
import sys
from time import perf_counter


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--jobs',type=Path,required=True)
    p.add_argument('--logs',type=Path,required=True)
    p.add_argument('--workers',type=int,default=6)
    p.add_argument('--timeout',type=int,default=600)
    args=p.parse_args()
    entries=json.loads(args.jobs.read_bytes())
    labels=[row['id'] for row in entries]
    if not labels or len(set(labels))!=len(labels) or any(not s.replace('-','').replace('_','').isalnum() for s in labels):
        raise ValueError('Invalid job list')
    launcher=sys.executable if Path(sys.executable).is_file() else which('python')
    args.logs.mkdir(parents=True,exist_ok=False)

    def execute(row):
        begin=perf_counter()
        ident=row['id']
        argv=[launcher,'-B','-X','utf8',*row['arguments']]
        with (args.logs/(ident+'.log')).open('xb') as stream:
            try:
                completed=subprocess.run(argv,cwd=args.root,env={**os.environ,'PYTHONUTF8':'1'},
                                         stdout=stream,stderr=subprocess.STDOUT,timeout=args.timeout,check=False)
                code=completed.returncode
            except subprocess.TimeoutExpired:
                code='TIMEOUT'
        print(ident,code,round(perf_counter()-begin,2),flush=True)
        return {'id':ident,'exit':code,'seconds':perf_counter()-begin}

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        result=list(executor.map(execute,entries))
    (args.logs/'MATRIX_REPLAY.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    return any(row['exit']!=0 for row in result)


if __name__=='__main__':
    raise SystemExit(main())
