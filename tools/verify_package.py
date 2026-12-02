"""Check task manifest and nested immutable result archives."""
from pathlib import Path
import hashlib,zipfile,io,json
ROOT=Path(__file__).resolve().parents[1]
def sha(b):return hashlib.sha256(b).hexdigest()
def verify():
    for line in (ROOT/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        if line.strip():
            h,n=line.split(maxsplit=1); assert sha((ROOT/n).read_bytes())==h,n
    chain=json.loads((ROOT/'baseline/CHAIN.json').read_text(encoding='utf-8'))
    blob=(ROOT/'baseline'/chain[0]['name']).read_bytes()
    for item in chain:
        assert sha(blob)==item['sha256'],item['name']
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            assert z.testzip() is None
            assert len([x for x in z.infolist() if not x.is_dir()])==item['members']
            count=0
            for line in z.read('SHA256SUMS.txt').decode('utf-8-sig').splitlines():
                if line.strip():
                    h,n=line.split(maxsplit=1);assert sha(z.read(n.strip().lstrip('*')))==h,(item['name'],n);count+=1
            assert count==item['manifest_members']
            print(item['name'], 'PASS',count,'listed members')
            if item['next']:blob=z.read(item['next'])
    print('TASK MANIFEST AND BASELINE CHAIN PASS')
if __name__=='__main__':verify()
