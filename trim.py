"""Human-readable terminal output only. No shell rewrites, hooks or model calls."""
import argparse, contextlib, os, re, secrets, shutil, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
import checks, meter
from engine import ROOT, STATE, HIDDEN, sha

EXE = ROOT/'tkr.exe'
DIGEST = 'ae6cd50bfbc74abb8b75919d8f80df93ff553012a204361cbb75c84d1c67e3d2'
LIMIT = 16*1024*1024
TTL = 86400
SECRET = re.compile(r'(?i)bearer\s+\S{8,}|(?:set-cookie|cookie|authorization|x-api-key)\s*:|(?:password|token|secret|api[_-]?key|sessionid|signature|sig)[\x22\x27]?\s*[:=]\s*[\x22\x27]?[^\s,;\x22\x27]{6,}|(?:gh[opsur]_|github_pat_|sk-)[A-Za-z0-9_-]{16,}|-----BEGIN .*PRIVATE KEY')
SIGNAL = re.compile(r'(?i)\b(?:error|fatal|warning|panic|panicked|failure|failed|traceback|exception|assertion|not ok|fail|ignored|skipped|exit code|return code|exit status|build result|build succeeded|succeeded|finished|test result|tests passed|tests run|cancelled|aborted)\b|Exception\b|^\s*-->\s|^\s*at .+\:\d+|^# (?:tests|suites|pass|todo|duration_ms)\s+\d|^\s*(?:\d+\s+)?(?:passed|skipped)\b|^running \d+ tests|^Exiting batchmode')
PASS = re.compile(r'^(?:test .{1,450} \.\.\. ok|test\w+ \([\w.]{1,450}\) \.\.\. ok|(?:# )?PASS [^\n]{1,600}|[ \t]+(?:Compiling|Checking|Fresh) [\w.-]+ v[\w.+-]+(?: \(.+\))?)\s*$')
POINTER = re.compile(r'(?m)^\[tkr: [^\n]*\| raw: [^\n]*\.raw\]\s*\Z')
TAP = re.compile(r"(?m)^# Subtest: ([^\r\n]+)\r?\nok (\d+) - \1\r?\n  ---\r?\n  duration_ms: [\d.]+\r?\n  type: 'test'\r?\n  \.\.\.\r?\n")
def private(text):
    return bool(checks.BLOCK.search(text) or SECRET.search(text))

def decode(data):
    enc='utf-16' if data.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
    text=data.decode(enc)
    if '\0' in text: raise ValueError('Binary data is outside compact mode.')
    return text

def checked_exe():
    if not EXE.is_file() or EXE.is_symlink() or sha(EXE)!=DIGEST:
        raise OSError('Tokrim integrity check failed')
    return EXE

def tokrim(text,kind):
    # A clean checkout still supports deterministic passing-line removal. If
    # an executable is present, all original integrity checks remain mandatory.
    if not EXE.exists() and not EXE.is_symlink():
        return text
    exe=checked_exe()
    STATE.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STATE,prefix='tkr-') as tmp:
        env={k:v for k,v in os.environ.items() if not k.startswith('TOKRIM_')}
        env.update(TOKRIM_SPILL_DIR=tmp,TOKRIM_MAX_BYTES='3600',TOKRIM_DEDUP='0',
                   TOKRIM_NO_UPDATE_CHECK='1',XDG_STATE_HOME=tmp,LOCALAPPDATA=tmp,NO_COLOR='1')
        p=subprocess.run([exe,'pipe','--'+kind],cwd=ROOT,input=text.encode(),
                         capture_output=True,timeout=12,env=env,creationflags=HIDDEN,check=True)
        if p.stderr.strip():raise ValueError('Unexpected Tokrim message')
        s=POINTER.sub('',p.stdout.decode()).rstrip()
        if not s or tmp in s:raise ValueError('Invalid Tokrim response')
        return s+'\n'

def guard(text,candidate):
    # Reinsert every distinct signal line that disappeared, including source locations.
    visible={l.strip() for l in candidate.splitlines()}
    missing=dict.fromkeys(l for l in text.splitlines() if l.strip() not in visible and SIGNAL.search(l))
    return candidate+('\n[restored diagnostics]\n'+'\n'.join(missing)+'\n' if missing else '')

def reduce_text(text,kind='log'):
    if private(text): raise ValueError('Possible sensitive data. Skipped filtering and recovery storage.')
    if len(text.encode())<900 or text.lstrip().startswith(('{','[')) and looks_json(text):
        return text,'original'
    if '[LW3 ' in text or '[tkr:' in text or re.search(r'(?mi)^(\s*error(?:[ :\[]|$)|fatal[: ]|not ok |test result: FAILED|fail(?:ed)?[: ]|Traceback \(|.*\bpanicked at |# fail [1-9])',text):
        return text,'original'
    try:
        # Keep only verified progress patterns out of Tokrim's limited display window.
        rows=text.splitlines(keepends=True)
        kept=[l for l in rows if not (kind=='log' and PASS.fullmatch(l.rstrip()) and not SIGNAL.search(l))]
        n=len(rows)-len(kept)
        filtered=''.join(kept) if n>=4 and kept else text
        if kind=='log' and text.startswith('TAP version ') and re.search(r'(?m)^# fail 0\s*$',text):
            filtered=TAP.sub(r'ok \2 - \1\n',filtered)
        shortened=filtered!=text
        s=tokrim(filtered,kind)
        method='Tokrim' if not shortened else 'progress + Tokrim'
        if len(s.encode())>=len(filtered.encode())*.98:
            s=filtered
            method='progress' if shortened else 'original'
        if shortened:s=f'[{len(rows)-len(filtered.splitlines())} passing or build progress lines hidden]\n'+s
        if kind=='list' and method!='original':
            # A window can cut through a filename. Only show whole original rows.
            visible=set(s.splitlines())
            shown=[l for l in text.splitlines() if l in visible]
            if not shown:return text,'original'
            s=f'[Preview: {len(shown)} of {len(rows)} rows. Search all with recall ID --match TEXT]\n'+'\n'.join(shown)+'\n'
        else:
            s=guard(text,s)
        if private(s) or len(s.encode())+110>len(text.encode())*.90:return text,'original'
        return s,method
    except (OSError,ValueError,subprocess.SubprocessError):
        return text,'fallback'

def looks_json(text):
    import json
    try:json.loads(text)
    except (ValueError,RecursionError):return False
    return True

def ledger():
    STATE.mkdir(exist_ok=True,parents=True)
    c=sqlite3.connect(STATE/'trim.sqlite',timeout=4)
    c.execute('create table if not exists runs(day text,method text,n integer,raw integer,sent integer,primary key(day,method))')
    return c

def record(method,raw,sent,measured=False,pair=None,receipt=None):
    if 'lw_activity' in sys.modules:
        sys.modules['lw_activity'].details.update(raw=raw,sent=sent)
    try:
        with contextlib.closing(ledger()) as c,c:
            c.execute("""insert into runs values(date('now'),?,1,?,?) on conflict(day,method)
             do update set n=n+1,raw=raw+excluded.raw,sent=sent+excluded.sent""",(method,raw,sent))
            if measured:
                meter.save(c,pair,receipt,TTL)
    except (OSError,sqlite3.Error):pass

def summary(days=0):
    with contextlib.closing(ledger()) as c:
        sql="select method,sum(n),sum(raw),sum(sent) from runs where ?=0 or day>=date('now',?) group by method"
        rows=c.execute(sql,(days,f'-{max(0,days-1)} days')).fetchall()
        tokens=meter.totals(c,days)
    n,a,b=[sum(row[i] for row in rows) for i in (1,2,3)]
    return dict(runs=n,raw=a,sent=b,cut=round(100*(a-b)/max(1,a),1),by_method=sorted(rows),tokens=tokens)

def clean():
    folder=STATE/'raw-v3'
    if folder.is_symlink() or folder.is_junction():raise ValueError('Unexpected recovery folder.')
    folder.mkdir(exist_ok=True,parents=True)
    now=time.time()
    for f in folder.glob('*.raw'):
        if re.fullmatch('[a-f0-9]{16}[.]raw',f.name) and not f.is_symlink():
            with contextlib.suppress(OSError):
                if f.stat().st_mtime<now-TTL:f.unlink()
    if (STATE/'trim.sqlite').exists():
        with contextlib.suppress(sqlite3.Error),contextlib.closing(ledger()) as c,c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='token_links'").fetchone():
                c.execute('DELETE FROM token_links WHERE expires <= ?', (int(now),))
    return folder

def deliver(data,kind,rc=0,measure=False):
    text=decode(data)
    token=None
    if private(text):raise ValueError('Possible sensitive data. No recovery copy saved. Inspect locally.')
    if rc or os.environ.get('LW_RAW')=='1':s,method=text,'original'
    else:s,method=reduce_text(text,kind)
    if s!=text:
        try:
            token=secrets.token_hex(8)
            path=clean()/(token+'.raw')
            with path.open('xb') as f:f.write(data)
            if path.read_bytes()!=data:raise OSError('Recovery verification failed')
            s=s.rstrip()+'\n[LW3 '+method+' | recall '+token+']\n'
        except (ValueError,OSError):s,method,token=text,'fallback',None
    measured=meter.enabled(measure)
    pair=None
    if measured:
        if s==text:
            n=meter.counts(text)
            if n:pair=(n[0],n[0])
        else:
            pair=meter.counts(text,s)
    record(method,len(text.encode()),len(s.encode()),measured,pair,token)
    return s

def output(s):
    sys.stdout.buffer.write(s.encode('utf-8'))
    sys.stdout.buffer.flush()

def run_command(cmd,kind,measure=False):
    if cmd[:1]==['--']:cmd=cmd[1:]
    if not cmd:raise ValueError('Use run -- PROGRAM arguments')
    exe=shutil.which(cmd[0])
    if not exe or Path(exe).suffix.lower()!='.exe' or Path(exe).stem.lower() in ('tkr','rtk','cmd'):
        raise ValueError('Select a native executable directly. No nested wrappers or batch files.')
    if private(' '.join(cmd)):raise ValueError('Keep credentials out of command arguments.')
    # The caller selects an authorized command. Never interpret arguments in a shell.
    with tempfile.TemporaryFile() as out:
        p=subprocess.run([exe,*cmd[1:]],stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT)
        out.seek(0)
        data=out.read(LIMIT+1)
        try:
            if len(data)>LIMIT:raise ValueError('Output exceeded 16 MiB. Use a project log.')
            output(deliver(data,kind,p.returncode,measure))
        except (OSError,ValueError) as err:
            print('LocalWorkflow |',err,file=sys.stderr)
            return p.returncode or 2
        return p.returncode

def cli(argv):
    parser=argparse.ArgumentParser(prog='flow.py '+argv[0])
    op=argv[0]
    if op=='savings':
        parser.add_argument('--days',type=int,choices=(0,1,7,30),default=0)
        parser.add_argument('--json',action='store_true',help='Print aggregate totals without paths or source text')
        a=parser.parse_args(argv[1:])
        clean()
        r=summary(a.days)
        if a.json:
            import json
            print(json.dumps(r))
            return 0
        print(f"LocalWorkflow 5.1 | {r['runs']} outputs | {r['raw']:,} -> {r['sent']:,} UTF-8 bytes | {r['cut']}% less before recalls")
        print(meter.describe(r['tokens']))
        print('Measured outputs only. Codex usage, billing and quota changes are separate.')
        for name,n,i,o in r['by_method']:print(f'{name}: {n} runs, {i-o:,} bytes saved')
    elif op=='recall':
        parser.add_argument('id')
        parser.add_argument('--line',type=int,default=1)
        parser.add_argument('--lines',type=int,default=40)
        parser.add_argument('--match')
        parser.add_argument('--all',action='store_true')
        a=parser.parse_args(argv[1:])
        if not re.fullmatch('[a-f0-9]{16}',a.id) or a.line<1 or not 1<=a.lines<=500:raise ValueError('Invalid recovery ID or range.')
        path=clean()/(a.id+'.raw')
        if not path.is_file() or path.is_symlink() or path.stat().st_nlink!=1 or path.stat().st_size>LIMIT:raise ValueError('Missing or expired raw output.')
        data=path.read_bytes()
        s=decode(data)
        if private(s):raise ValueError('Inspect privately.')
        if a.all:
            sys.stdout.buffer.write(data)
            meter.recall(ledger,a.id,s)
        else:
            import itertools
            rows=(f'{i}: {l}\n' for i,l in enumerate(s.splitlines(),1) if i>=a.line and (not a.match or a.match.casefold() in l.casefold()))
            shown=''.join(itertools.islice(rows,a.lines)) or 'No matching lines.\n'
            output(shown)
            meter.recall(ledger,a.id,shown)
    else:
        parser.add_argument('--kind',choices=['log','list','diff'],default='log')
        parser.add_argument('--tokens',action='store_true',help='Measure the raw and returned text in the local savings ledger')
        if op=='run':parser.add_argument('command',nargs=argparse.REMAINDER)
        else:parser.add_argument('--file',type=Path)
        a=parser.parse_args(argv[1:])
        clean()
        if op=='run':return run_command(a.command,a.kind,a.tokens)
        if a.file:
            if not a.file.is_file() or a.file.suffix.lower() not in ('.log','.txt','.diff','.patch') or checks.catalog.excluded(a.file.name):
                raise ValueError('Select a non-sensitive text log, list or diff.')
            with a.file.open('rb') as f:data=f.read(LIMIT+1)
        else:data=sys.stdin.buffer.read(LIMIT+1)
        if len(data)>LIMIT:raise ValueError('Use a smaller excerpt (16 MiB maximum).')
        output(deliver(data,a.kind,measure=a.tokens))
    return 0
