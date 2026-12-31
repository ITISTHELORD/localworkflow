"""Reproduce the included demonstration. No model calls, session import or user project."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import re
import tempfile

import meter
import trim


def cases():
    tests = ''.join(f'test shelf::checks::case_{i:03d} ... ok\n' for i in range(120))
    warning = 'warning: deprecated field in src/items.rs:42:8\n'
    yield 'Rust tests', 'running 120 tests\n'+tests+warning+'test result: ok. 120 passed; 0 failed\n', 0, 'case_042', [warning, '120 passed']
    rust = ''.join(f'   Compiling library-{i:03d} v1.2.3\n' for i in range(80))
    yield 'Build', rust+'    Finished release profile in 6.30s\n', 0, '', ['Finished release']
    checks = ''.join(f'test_group_{i:03d} (test_example.SourceTests) ... ok\n' for i in range(60))
    yield 'Python tests', checks+'Ran 60 tests in 0.81s\n\nOK\n', 0, '', ['Ran 60 tests', 'OK']
    fail = 'test shelf::broken ... FAILED\nerror: expected 5, got 4\n --> src/lib.rs:19:3\ntest result: FAILED\n'
    yield 'Failing tests', tests+fail, 1, '', [fail]
    yield 'Structured JSON', json.dumps({'log': tests}, sort_keys=True)+'\n', 0, '', []
    yield 'Short result', 'No changes.\n', 0, '', []


def example(label, source, rc, needle, required):
    """Run the real delivery and recall paths in a disposable, isolated ledger."""
    previous = trim.STATE
    with tempfile.TemporaryDirectory(prefix='lw-demo-') as tmp:
        try:
            trim.STATE = Path(tmp)
            returned = trim.deliver(source.encode(), 'log', rc, measure=True)
            if not all(s in returned for s in required):
                raise RuntimeError('A diagnostic disappeared.')
            if (rc or label in ('Structured JSON', 'Short result')) and returned != source:
                raise RuntimeError('A pass-through case changed.')
            receipt = re.search(r'\| recall ([a-f0-9]{16})\]\n$', returned)
            recall = ''
            if returned != source:
                if not receipt or (trim.clean() / (receipt[1]+'.raw')).read_bytes() != source.encode():
                    raise RuntimeError('Failed to recover the exact original.')
                if needle:
                    with io.BytesIO() as raw:
                        with io.TextIOWrapper(raw, encoding='utf-8', write_through=True) as stream:
                            with contextlib.redirect_stdout(stream):
                                trim.cli(['recall', receipt[1], '--match', needle])
                            recall = raw.getvalue().decode('utf-8')
                    if not any(needle in line and line in recall for line in source.splitlines()):
                        raise RuntimeError('Failed to retrieve the requested line.')
            totals = trim.summary()['tokens']
            return dict(name=label, raw=source, result=returned, recall=recall, exit_code=rc,
                        tokens=totals, bytes_before=len(source.encode()),
                        bytes_after=len(returned.encode())+len(recall.encode()))
        finally:
            trim.STATE = previous


def run():
    rows = [example(*case) for case in cases()]
    measured = all(row['tokens']['net'] is not None for row in rows)
    before = sum(r['tokens']['before'] for r in rows) if measured else None
    net = sum(r['tokens']['net'] for r in rows) if measured else None
    return dict(encoding=meter.ENCODING, before=before, net=net,
                after=before-net if measured else None, cases=rows)


def cli(argv):
    parser = argparse.ArgumentParser(prog='flow.py demo', description=__doc__)
    parser.add_argument('--json', action='store_true', help='Print generated samples and results')
    args = parser.parse_args(argv)
    report = run()
    if args.json:
        print(json.dumps(report))
        return 0
    print('LocalWorkflow 5.1 | Offline demo | Six generated logs')
    for row in report['cases']:
        data = row['tokens']
        if data['net'] is None:
            result = f"{row['bytes_before']:,} -> {row['bytes_after']:,} UTF-8 bytes"
        else:
            result = f"{data['before']:,} -> {data['after']:,} + {data['returned']:,} recalled tokens"
        print(f"{row['name']:<18} {result}")
    if report['net'] is not None:
        print(f"{meter.ENCODING} | {report['net']:,} fewer tool-text tokens including recall")
    else:
        print('Build the Rust library to see token counts.')
    print('Diagnostics and raw recovery checked. No Codex session, billing or quota measured.')
    return 0
