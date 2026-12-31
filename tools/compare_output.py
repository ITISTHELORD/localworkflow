"""Replay the captured Python suite through 5.0 and 5.1, with and without Tokrim.

Run against clean, trusted source directories. Only the two public fixtures are read.
Each scenario gets an isolated copy. No network or Codex session is needed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import meter
import trim


def isolated(src, target, formatter):
    target.mkdir()
    for path in src.glob('*.py'):
        if not path.name.startswith('test_'):
            shutil.copyfile(path,target/path.name)
    for name in ('settings.example.json','profiles.example.json'):
        shutil.copyfile(src/name,target/name)
    if src==ROOT:
        (target/'activation').mkdir()
        shutil.copyfile(src/'activation/lw5.dll',target/'activation/lw5.dll')
    if formatter:
        shutil.copyfile(formatter,target/'tkr.exe')
        if hashlib.sha256((target/'tkr.exe').read_bytes()).hexdigest()!=trim.DIGEST:
            raise ValueError('The optional Tokrim executable failed its digest check.')


def replay(root, raw, needle, measured):
    env={k:v for k,v in os.environ.items() if not k.startswith('LW_')}
    env['LW_INTERNAL_BENCH']='1'
    def run(*cmd):
        job=subprocess.run([sys.executable,'-I','-B','-X','utf8',root/'flow.py',*cmd],
                           cwd=root,env=env,capture_output=True,timeout=60,check=True)
        return job.stdout.decode('utf-8-sig')
    a=time.perf_counter_ns()
    output=run('compact',*(['--tokens'] if measured else []),'--file',raw)
    ms=round((time.perf_counter_ns()-a)/1e6,2)
    src=raw.read_bytes().decode('utf8')
    match=re.search(r'\| recall ([a-f0-9]{16})\]\n$',output)
    recalled=''
    if output!=src:
        if not match or run('recall',match[1],'--all')!=src:
            raise RuntimeError('Unexpected recovery mismatch')
        if needle:
            recalled=run('recall',match[1],'--match',needle)
            if needle not in recalled:
                raise RuntimeError('Missing expected line')
    if any(line not in output for line in src.splitlines() if 'skipped ' in line or 'Ran ' in line or 'OK (' in line):
        raise RuntimeError('A test summary or skip disappeared')
    counts=meter.counts(output,recalled)
    if not counts:
        raise RuntimeError('Native tokenizer unavailable')
    return dict(compact_ms=ms,returned=counts[0],requested=counts[1],combined=sum(counts))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous',required=True,type=Path,help='Trusted 5.0.0 tag checkout')
    parser.add_argument('--tokrim',type=Path,help='Optional 1.27.0 executable, digest checked')
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--rounds',type=int,default=7,choices=range(3,31))
    a=parser.parse_args()
    if a.out.exists():
        raise FileExistsError(a.out)
    if not meter.counts('ready'):
        raise RuntimeError('Build the 5.1.0 Rust library first.')
    spec=[('5.0 clean',a.previous,None,False),('5.1 built-in',ROOT,None,False),
          ('5.1 measured',ROOT,None,True)]
    if a.tokrim:
        spec.extend([('5.0 Tokrim',a.previous,a.tokrim,False),('5.1 Tokrim',ROOT,a.tokrim,False)])
    results={name:[] for name,*_ in spec}
    with tempfile.TemporaryDirectory(prefix='lw-ab-') as tmp:
        base=Path(tmp)
        for label,src,formatter,_ in spec:
            isolated(src.resolve(),base/label,formatter)
        python=ROOT/'docs/evidence/01-raw.txt'
        rust=ROOT/'docs/evidence/02-raw.txt'
        originals=sum(meter.counts(python.read_bytes().decode(),rust.read_bytes().decode()))
        for i in range(-1,a.rounds):
            order=spec[i%len(spec):]+spec[:i%len(spec)]
            for name,_,_,measure in order:
                row=replay(base/name,python,'test_negative_net_is_visible',measure)
                small=replay(base/name,rust,'',measure)
                if i>=0:
                    row.update(short_ms=small['compact_ms'],short=small['combined'],
                               net=originals-row['combined']-small['combined'])
                    results[name].append(row)
    for name,rows in results.items():
        median=lambda key:statistics.median(r[key] for r in rows)
        print(f"{name:<15} {median('combined')+median('short')} returned | {median('net')} saved | "
              f"median {median('compact_ms')} ms (suite), {median('short_ms')} ms (short)")
    a.out.write_text(json.dumps(dict(raw=originals,rounds=a.rounds,samples=results),indent=2)+'\n',
                     encoding='utf8',newline='\n')


if __name__=='__main__':
    main()
