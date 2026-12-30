"""Install or detach the on-demand coding guidance. Does not change hooks or trust settings."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import os,datetime,hashlib
from engine import ROOT,STATE,store

TAG=b'<!-- LocalWorkflow v5 -->'
def block():
    line=r"""<!-- LocalWorkflow v5 -->
For local coding, prefer self-hosted Desktop Commander with PowerShell. Start with the on-demand router when available.
    $flow = "$env:LOCALAPPDATA\LocalWorkflow\flow.py"
    rtk proxy py -3.14 -I -B $flow auto '<project alias or absolute code folder>' '<short non-sensitive task>'
Prefer indexed find/read, verify, log for diagnostic triage, and local Qwen docs/review/repair --file for routine work. Check drafts and tests. Keep planning, sensitive work and final review in Codex. Project guidance still applies.
Check revision with brief PROJECT. Use changes PROJECT for edits. For C# direct calls use calls PROJECT NAME [--file FILE]. With --file use structure PROJECT PATTERN, outline PROJECT, context PROJECT QUERY, symbol PROJECT NAME or refs PROJECT NAME [--also FILE]. Verify previews against source. Prefer direct reads or rg for short ranges and literals.
Use plan-tests PROJECT --file FILE for selection, test PROJECT for trusted offline checks and --full for final checks. Use compare BEFORE AFTER for QA, lint FILE for PowerShell. Watchers are opt-in.
For long non-sensitive build/test output, automatically use rtk proxy py -3.14 -I -B $flow run -- PROGRAM ARGS from the working directory. Tokrim runs inside. Use compact --file LOG for saved output, recall ID --match TEXT for omitted lines. Never stack filters. Keep short, structured, sensitive, interactive and exact-output jobs on the original raw path. Skip unnecessary calls.
<!-- end LocalWorkflow v5 -->"""
    return b'\r\n'+line.replace('\n','\r\n').encode('ascii')+b'\r\n'
def revised(old,op):
    if op=='attach':
        if old.count(block())==1:return old
        if TAG in old or b'<!-- LocalWorkflow v4 -->' in old or b'<!-- LocalWorkflow v2 -->' in old or b'<!-- LocalWorkflow v3 -->' in old:raise ValueError('A previous or modified guidance section exists. Review it first.')
        old.decode('utf-8-sig')
        return old+block()
    if op=='detach' and old.count(block())==1:return old.replace(block(),b'',1)
    raise ValueError('Guidance section missing or modified, no write performed.')
def manage(op):
    if ROOT!=Path(os.environ['LOCALAPPDATA'])/'LocalWorkflow':raise ValueError('Use the installed copy.')
    home=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')
    path=home/'AGENTS.md'
    if (home/'AGENTS.override.md').exists():raise ValueError('A global override needs review.')
    if not path.is_file() or path.is_symlink() or path.stat().st_nlink!=1: raise ValueError('Check the existing global instructions.')
    old=path.read_bytes()
    new=revised(old,op)
    if new==old: print('Already configured.');return
    if len(new)>32768:raise ValueError('Global guidance would be too long.')
    repo=STATE/'guidance'/datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    repo.mkdir(parents=True)
    backup=repo/'original.md'
    backup.write_bytes(old)
    if backup.read_bytes()!=old:raise IOError('Backup mismatch')
    with path.open('r+b') as out:
        if out.read()!=old:raise ValueError('Original changed. Try again.')
        if op=='attach':out.write(block())
        else:out.seek(0);out.write(new);out.truncate()
        out.flush()
        out.seek(0)
        if out.read()!=new:raise IOError('Check backup '+str(backup))
    store(repo/'receipt.json',dict(action=op,original=hashlib.sha256(old).hexdigest(),after=hashlib.sha256(new).hexdigest()))
    print(op,'verified, original at',backup)
if __name__=='__main__':
    if len(sys.argv)!=2 or sys.argv[1] not in ('attach','detach'):raise SystemExit('Specify attach or detach.')
    manage(sys.argv[1])
