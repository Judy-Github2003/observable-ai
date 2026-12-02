"""Codex, 2026-12-02. Verify FDA02 observation inside the existing SL02 WSL jail."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import redirect_stdout
import errno
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import socket
import subprocess
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from semantic_replay import checksum, records

MODELS = frozenset({'openai', 'anthropic', 'transformers', 'sentence_transformers',
                    'torch', 'tensorflow', 'onnxruntime', 'ollama', 'llama_cpp',
                    'deepseek', 'paddle', 'mindspore'})


def guest():
    if (os.getuid(), os.getgid(), os.getgroups()) != (65534, 65534, [65534]):
        raise RuntimeError('Expected the inherited unprivileged jail identity')
    if any(Path(path).exists() for path in ('/mnt/c', '/mnt/wsl', '/proc', '/sys', '/home')):
        raise RuntimeError('Host mount exposed in the jail')
    if os.access('/app', os.W_OK) or os.access('/state', os.W_OK):
        raise RuntimeError('Writable code or evidence source')
    interfaces = socket.if_nameindex()
    if any(name != 'lo' for _, name in interfaces):
        raise RuntimeError('Unexpected interface in network namespace')
    with socket.socket() as sentinel:
        result = sentinel.connect_ex(('192.0.2.1', 443))
    if result != errno.ENETUNREACH:
        raise RuntimeError('Expected kernel ENETUNREACH')

    events = Counter()

    def audit(event, args):
        if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.exec',
                                                    'os.fork', 'os.posix_spawn'):
            events[event] += 1
            raise RuntimeError('Forbidden runtime action: ' + event)
        if event == 'import' and args[0].split('.', 1)[0] in MODELS:
            events['model_import'] += 1
            raise RuntimeError('Forbidden model import')

    sys.addaudithook(audit)
    from semantic_replay import main
    sys.argv = ['semantic_replay', '--sl02-app', '/app/sl02-app', '--fda', '/app/fda',
                '--release-manifest', '/state/release.json', '--weights', '/state/weights.json',
                '--source-overlay', '/state/native.json', '--overlay', '/state/overlay.sqlite',
                '--context-overlay', '/state/context.json', '--inputs', '/state/prompts.jsonl',
                '--out', '/output/results', '--paired', '--quota', '2', '--run', 'fda02-isolated']
    with redirect_stdout(StringIO()):
        status = main()
    receipt = json.loads(Path('/output/results/RECEIPT.json').read_bytes())
    count = receipt['turns'] * len(receipt['modes'])
    outputs = records(Path('/output/results/answers.jsonl.gz'))
    world = action = 0
    for case in outputs:
        for turn in case['turns']:
            state = turn.get('state') or {}
            world += bool(state.get('verified_world_write'))
            action += bool(state.get('external_action'))
    models = sorted(MODELS & {name.split('.', 1)[0] for name in sys.modules})
    if status or events or models or world or action or receipt['turns'] < 25:
        raise RuntimeError('Invalid observed replay or isolation audit')
    print(json.dumps({
        'status': 'PASS', 'uid': os.getuid(), 'gid': os.getgid(), 'groups': os.getgroups(),
        'network_sentinel': errno.errorcode[result], 'interfaces': interfaces,
        'host_mounts_hidden': True, 'code_and_assets_readonly': True,
        'audited_calls': events, 'models_loaded': models, 'verified_world_writes': world,
        'external_actions': action, 'turns_all_observations': count,
        'python': sys.version.split()[0], 'linux': os.uname().release, 'receipt': receipt,
    }, ensure_ascii=False))


def load_inherited(path):
    spec = spec_from_file_location('inherited_offline_sl02', path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def host():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--build-root', type=Path, required=True)
    parser.add_argument('--inputs', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    sl02 = args.build_root / 'semantic-learning-02'
    fr = sl02 / 'private/release-E3'
    fda = sl02 / 'ref-fda'
    inherited = load_inherited(fr / 'app/tools/offline_sl02.py')
    task_dir = Path(__file__).resolve().parents[1]
    previous = sl02 / 'private/offline/final-E3'
    args.out.mkdir(parents=True, exist_ok=False)
    base, state, packages = (args.out / name for name in ('app', 'state', 'packages'))
    code_pins = {}

    def stage(src, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_symlink() or not src.is_file():
            raise ValueError('Non-regular staging source')
        copyfile(src, dst)

    for item in inherited.verify_fda(fda):
        stage(item, base / 'fda' / item.relative_to(fda))
    manifest = json.loads((fr / 'RELEASE_MANIFEST.json').read_bytes())
    for name, expected in manifest['runtime_and_replay_tools_sha256'].items():
        item = fr / 'app' / name
        if checksum(item) != expected:
            raise ValueError('Frozen code differs')
        stage(item, base / 'sl02-app' / name)
    for name in ('fda2/core.py', 'fda2/__init__.py', 'fda2/semantic.py',
                 'tools/semantic_replay.py', 'tools/semantic_offline.py'):
        item = task_dir / name
        if item.is_file():
            stage(item, base / name)
            code_pins[name] = checksum(item)
    for name, expected in inherited.DEBS.items():
        source = previous / 'packages' / name
        if checksum(source) != expected:
            raise ValueError('Frozen standard library package differs')
        stage(source, packages / name)
    (packages / 'SHA256SUMS').write_text(''.join(f'{pin}  {name}\n' for name, pin in inherited.DEBS.items()),
                                        encoding='ascii', newline='\n')
    for item, name in ((fr / 'RELEASE_MANIFEST.json', 'release.json'),
                       (fr / 'data/release_weights.json', 'weights.json'),
                       (fr / 'data/source_overlay.json', 'native.json'),
                       (previous / 'state/overlay.sqlite', 'overlay.sqlite'),
                       (previous / 'state/context.json', 'context.json'),
                       (args.inputs, 'prompts.jsonl')):
        stage(item, state / name)
    archive = args.out / 'inspection-only.tar'
    with tarfile.open(archive, 'x') as writer:
        for path in (base, state, packages):
            writer.add(path, arcname=path.name)
    transport = inherited.TRANSPORT.replace(
        'chmod 0755 "$jail"', 'chmod 0755 "$jail"\nmkdir "$jail/output"\nchmod 0777 "$jail/output"'
    ).replace('/app/offline_sl02.py guest', '/app/tools/semantic_offline.py guest')
    transport = transport.replace('/tmp/sl02-offline.', '/tmp/fda02-offline.')
    with archive.open('rb') as source, (args.out / 'guest.json').open('xb') as out, \
         (args.out / 'guest.stderr').open('xb') as err:
        subprocess.run(['wsl.exe', '-d', inherited.DISTRIBUTION, '-u', 'root', '--exec', '/bin/bash',
                        '-c', transport], stdin=source, stdout=out, stderr=err, timeout=100, check=True)
    result = json.loads((args.out / 'guest.json').read_bytes())
    namespace = re.search(rb'host=(net:\[\d+\]) guest=(net:\[\d+\])', (args.out / 'guest.stderr').read_bytes())
    if namespace is None or namespace.group(1) == namespace.group(2):
        raise ValueError('Missing distinct network namespace proof')
    result.update(distinct_kernel_network_namespaces=True, source_scope='19 MB overlay and native sidecar; 5.35 GB parent absent',
                  staged_code_pins=code_pins, tar_sha256=checksum(archive), runtime_commit=manifest['candidate_commit'])
    (args.out / 'RECEIPT.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps({key: value for key, value in result.items() if key != 'receipt'}, ensure_ascii=False))


if __name__ == '__main__':
    guest() if sys.argv[1:] == ['guest'] else host()
