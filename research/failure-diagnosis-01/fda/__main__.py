"""FDA offline interface for aggregate census and trace integrity checks."""
# Codex, 2026-12-02: expose versioned operations without engine imports.
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from . import __version__
from .census import summarize
from .core import digest


def verify_trace(receipt):
    if receipt.get('schema_version') != 'fda.trace.v1' or receipt.get('privacy') != 'LOCAL_ONLY':
        raise ValueError('unsupported trace schema or privacy classification')
    events = receipt['events']
    if digest(events) != receipt['events_sha256']:
        raise ValueError('trace event SHA-256 mismatch')
    context = receipt.get('context')
    if context is not None and digest(context) != receipt.get('context_sha256'):
        raise ValueError('trace context SHA-256 mismatch')
    if len({event['event_id'] for event in events}) != len(events):
        raise ValueError('duplicate event ID')
    retained = Counter(event['stage'] for event in events)
    retained.update(receipt['dropped'])
    retained.update(receipt.get('omitted', {}))
    if dict(retained) != receipt['totals']:
        raise ValueError('inconsistent trace totals')
    mode = receipt.get('mode', 'full' if receipt.get('enabled', True) else 'off')
    if mode not in {'full', 'counters', 'off'}:
        raise ValueError('unknown capture mode')
    if mode != 'full' and (events or receipt['dropped']):
        raise ValueError('events or cap drops outside full mode')
    if mode != 'counters' and receipt.get('omitted'):
        raise ValueError('intentional omissions outside counters mode')
    if mode == 'off' and (receipt['totals'] or receipt['completed'] or receipt['limits']):
        raise ValueError('nonempty trace while off')
    if 'cap' in receipt and len(events) > receipt['cap']:
        raise ValueError('retained events exceed cap')
    return {'schema_version': 'fda.trace.v1', 'valid': True, 'mode': mode,
            'retained_event_count': len(events), 'completed_stage_count': len(receipt['completed'])}


def _open(path):
    return (gzip.open(path, 'rt', encoding='utf-8') if path.suffix == '.gz'
            else path.open(encoding='utf-8'))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m fda', description=__doc__)
    parser.add_argument('--version', action='version', version=__version__)
    command = parser.add_subparsers(dest='command', required=True)
    command.add_parser('census', help='aggregate local JSONL or JSONL.GZ').add_argument('input', type=Path)
    command.add_parser('trace-check', help='check one local receipt JSON').add_argument('input', type=Path)
    args = parser.parse_args(argv)
    try:
        with _open(args.input) as stream:
            result = (summarize(json.loads(line) for line in stream if line.strip())
                      if args.command == 'census' else verify_trace(json.load(stream)))
    except (OSError, KeyError, TypeError, ValueError) as error:
        # Detailed input may contain private names; error output stays coarse.
        parser.exit(2, f'FDA input invalid ({type(error).__name__})\n')
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
