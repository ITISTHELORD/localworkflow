"""Reproduce the two real test logs and six fixed controls. Inspect before publishing."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import demo
import meter
import trim


def run(command, include_stderr):
    env = dict(os.environ)
    for key in ('LW_INTERNAL_BENCH','LW_RAW','LW_V4_FALLBACK','LW_COUNT_TOKENS'):
        env.pop(key, None)
    job = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT if include_stderr else subprocess.PIPE, timeout=600)
    if job.returncode:
        raise RuntimeError(f'{Path(command[0]).name} failed. Run the tests manually before capturing evidence.')
    text = job.stdout.decode('utf-8-sig')
    if any(fragment.lower() in text.lower() for fragment in
           (str(ROOT),str(Path.home()),':\\','/Users/','/home/','@','https://','http://')) or trim.private(text):
        raise RuntimeError('A log needs review. No capture is written.')
    return text


def generate():
    if trim.EXE.exists() or trim.EXE.is_symlink() or os.environ.get('LW_RAW') == '1':
        raise RuntimeError('Use the built-in formatter from a clean checkout and unset LW_RAW.')
    python = run([sys.executable,'-I','-B','-X','utf8','-m','unittest','discover','-v'],True)
    rust = run(['cargo','test','--offline','--locked','--release','--manifest-path','rust/Cargo.toml',
                '--lib','--','--test-threads=1'],False)
    if 'Ran ' not in python or 'OK' not in python or 'test result: ok.' not in rust:
        raise RuntimeError('Test summaries missing.')
    a = ('Python suite', python, 0, 'test_negative_net_is_visible', ['Ran ', 'OK'])
    b = ('Rust library', rust, 0, '', ['test result: ok.'])
    return [demo.example(*case) for case in (a,b,*demo.cases())]


def archive(rows, dest):
    if any(r['tokens']['net'] is None for r in rows):
        raise RuntimeError('A measurement is missing. Build the v5.1 Rust library first.')
    dest.mkdir(exist_ok=True, parents=True)
    manifest = {'version':1,'encoding':meter.ENCODING,'rows':[]}
    for i, row in enumerate(rows):
        data = row['tokens']
        record = dict(label=row['name'],kind='suite' if i < 2 else 'generated',
                      exit_code=row['exit_code'],net=data['net'],parts={})
        for field, column in [('raw','before'),('result','after'),('recall','returned')]:
            value = row[field].encode('utf-8')
            name = f'{i+1:02d}-{field}.txt'
            if value:
                (dest/name).write_bytes(value)
            record['parts'][field] = dict(file=name if value else None,tokens=data[column],
                                         sha256=hashlib.sha256(value).hexdigest(),bytes=len(value))
        manifest['rows'].append(record)
    (dest/'report.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8',newline='\n')


def verify(dest, reference=False):
    report=json.loads((dest/'report.json').read_text('utf-8'))
    if report['encoding']!=meter.ENCODING or len(report['rows'])!=8:
        raise ValueError('Unexpected evidence set')
    if reference:
        import tiktoken
        encoder=tiktoken.get_encoding(meter.ENCODING)
    expected={'report.json'}
    for i,rec in enumerate(report['rows']):
        counts=[]
        for part in ('raw','result','recall'):
            item=rec['parts'][part]
            body=b''
            if item['file']:
                name=f'{i+1:02d}-{part}.txt'
                if item['file']!=name:
                    raise ValueError('Unexpected evidence file name')
                expected.add(name)
                body=(dest/name).read_bytes()
            if len(body)!=item['bytes'] or hashlib.sha256(body).hexdigest()!=item['sha256']:
                raise ValueError('Evidence file changed')
            text=body.decode('utf-8')
            count=item['tokens']
            if meter.counts(text)!=(count,):
                raise ValueError('Native count mismatch')
            if reference and len(encoder.encode_ordinary(text))!=count:
                raise ValueError('Independent vocabulary count mismatch')
            counts.append(count)
        if counts[0]-counts[1]-counts[2]!=rec['net']:
            raise ValueError('Net mismatch')
        print(f"{rec['label']:<18} {counts[0]:5d} -> {counts[1]:5d} + {counts[2]:3d} recall | {rec['net']:5d} net")
    if {p.name for p in dest.iterdir()}!=expected:
        raise ValueError('Unexpected material in the evidence directory')
    return report['rows']


def verify_replay(dest, rows):
    """Re-run the release formatter on the recorded inputs, varying only the receipt ID."""
    original_exe = trim.EXE
    with tempfile.TemporaryDirectory(prefix='lw-replay-') as tmp:
        trim.EXE = Path(tmp)/'no-external-formatter.exe'
        try:
            for row, needle in zip(rows, ['test_negative_net_is_visible', '', *[c[3] for c in demo.cases()]], strict=True):
                def part(key):
                    name = row['parts'][key]['file']
                    return (dest/name).read_bytes().decode('utf8') if name else ''
                def normalise(text):
                    return re.sub(r'\| recall [a-f0-9]{16}\]\n\Z', '| recall ID]\n', text)
                fresh = demo.example(row['label'], part('raw'), row['exit_code'], needle, [])
                if normalise(fresh['result']) != normalise(part('result')) or fresh['recall'] != part('recall'):
                    raise ValueError('The built-in formatter or retrieval no longer matches the recording.')
        finally:
            trim.EXE = original_exe
    print('Replayed all eight inputs and verified the retrieved lines.')


def verify_comparison(rows):
    """Cross-check published medians and per-round arithmetic against the two real inputs."""
    report = json.loads((ROOT/'docs/benchmarks/tool-output.json').read_text('utf8'))
    first, short = [r['parts']['raw']['tokens'] for r in rows[:2]]
    total = first + short
    expected = {
        '5.0 clean': (1982,1982,1982,296.25,288.91),
        '5.0 Tokrim': (1157,1156,1160,346.96,295.43),
        '5.1 built-in': (319,316,322,302.67,290.80),
        '5.1 measured': (319,318,322,438.35,433.13),
        '5.1 Tokrim': (319,317,322,352.69,293.19),
    }
    if report['raw']!=total or report['rounds']!=9 or report['samples'].keys()!=expected.keys():
        raise ValueError('Mismatched workload or configurations')
    for label, samples in report['samples'].items():
        if len(samples)!=report['rounds']:
            raise ValueError('Mismatched replay count')
        counts = []
        for sample in samples:
            if any(type(sample[key]) is not int or sample[key]<0
                   for key in ('returned','requested','short','combined')):
                raise ValueError('Invalid token count')
            if any(not math.isfinite(sample[k]) or sample[k]<=0 for k in ('compact_ms','short_ms')):
                raise ValueError('Invalid duration')
            value = sample['returned'] + sample['requested']
            if value!=sample['combined'] or sample['short']!=short or sample['net']!=total-value-short:
                raise ValueError('Mismatched per-round arithmetic')
            counts.append(value+short)
        times = tuple(statistics.median(r[k] for r in samples) for k in ('compact_ms','short_ms'))
        if (statistics.median(counts),min(counts),max(counts),*times)!=expected[label]:
            raise ValueError(f'Update the release comparison for {label}')
    print('Checked five configurations, 45 paired samples, all medians, timings and ranges.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture',type=Path,help='New folder for a fresh recording, outside any worktree')
    parser.add_argument('--reference',action='store_true',help='Also verify using optional OpenAI tiktoken')
    args=parser.parse_args()
    dest=args.capture or ROOT/'docs/evidence'
    if args.capture:
        if dest.exists() or dest.resolve().is_relative_to(ROOT):
            parser.error('Choose an unused path outside the source directory.')
        archive(generate(),dest)
    rows = verify(dest,args.reference)
    if not args.capture:
        verify_replay(dest,rows)
        verify_comparison(rows)
