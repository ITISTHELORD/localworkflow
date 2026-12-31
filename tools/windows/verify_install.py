"""Exercise a freshly built setup in temporary directories, without UI or shell changes."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from package import VERSION


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def test(exe, base, metered):
    env = {k:v for k,v in os.environ.items() if not k.startswith('LW_')}
    env.update(LW_INTERNAL_BENCH='1')
    root = base / ('LocalWorkflow-'+VERSION)
    switch = '--verify-metered' if metered else '--verify'
    def run(*cmd, expect=0):
        job = subprocess.run(cmd,cwd=base,env=env,timeout=140,capture_output=True)
        if job.returncode != expect:
            raise RuntimeError(f'{Path(cmd[0]).name} exited with {job.returncode}.\n{job.stderr.decode("utf8","replace")[-500:]}')
        return job.stdout.decode('utf-8-sig')
    base.mkdir()
    run(exe,switch,base)
    listed = set()
    for row in (root/'files.sha256').read_text('utf8').splitlines():
        expected,rel = row.split('  ',1)
        file=root/rel
        require(file.resolve().is_relative_to(root.resolve()) and not file.is_symlink(),'Invalid install path')
        require(hashlib.sha256(file.read_bytes()).hexdigest()==expected,'Installed file mismatch')
        listed.add(rel)
    found = {f.relative_to(root).as_posix() for f in root.rglob('*') if f.is_file()}
    extra = {'files.sha256','settings.json'} if metered else {'files.sha256'}
    require(found==listed|extra, 'Unexpected files written by setup')
    cfg=json.loads((root/('settings.json' if metered else 'settings.example.json')).read_text('utf-8-sig'))
    require(cfg['measure_tokens']==metered and not cfg['codex_usage'],'Unexpected privacy choices')
    marker = root/'leave-alone.txt'
    marker.write_text('keep this',encoding='utf-8')
    run(exe,switch,base,expect=1)
    require(marker.read_text('utf8')=='keep this','Reinstall changed an existing folder')
    python=root/'runtime/python.exe'
    def cli(*args):
        return run(python,'-I','-B','-X','utf8',root/'flow.py',*args)
    require('verified' in run(python,'-I','-B',root/'activation/activate.py','health'),'Health check failed')
    require(json.loads(cli('demo','--json'))['net']>0,'Missing offline meter')
    launcher = root/'LocalWorkflow.cmd'
    launched = run(launcher,'codex','--check')
    require('delivery_total' in launched and 'o200k_base' in launched,'Search demonstration failed')
    require(json.loads(cli('savings','--json'))['runs']==0,'Demo affected local measurements')
    fixture=base/'passing tests (sample).txt'
    raw=''.join(f'test mod::item_{i} ... ok\n' for i in range(120))+'test result: ok. 120 passed\n'
    fixture.write_bytes(raw.encode())
    compact=run(launcher,'compact','--file',fixture)
    require('120 passed' in compact and 'item_19' not in compact,'Unexpected progress handling')
    recorded=json.loads(cli('savings','--json'))
    require(recorded['tokens']['pairs']==int(metered),'Measurement toggle ignored')
    if not metered:
        compact=cli('compact','--tokens','--file',fixture)
    receipt=compact.split('recall ')[-1][:16]
    require(cli('recall',receipt,'--all')==raw,'Round-trip mismatch')
    metrics=json.loads(run(launcher,'savings','--json'))['tokens']
    require(metrics['net']==-metrics['after'] and metrics['recalls']==1,'Retrieval accounting error')
    require('Measured tool text' in Path(cli('dashboard').strip()).read_text('utf-8-sig'),'Dashboard smoke test failed')
    print(f"Verified {len(listed)} files, meter {'on' if metered else 'on request'}, no-clobber, health, search, demo, full recovery, totals and dashboard.")


if __name__=='__main__':
    executable=Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='lw-qa-',dir=executable.parent) as tmp:
        test(executable,Path(tmp)/'Clean install',False)
        test(executable,Path(tmp)/'Métrique + space',True)
