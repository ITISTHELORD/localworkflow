"""LocalWorkflow 4 orchestration. Each activity is on demand."""
import sys,os,re,datetime as dt,json,sqlite3,time,subprocess as sp,tempfile,hashlib,argparse,statistics,shutil,contextlib
from pathlib import Path
import catalog,trim,lenses,usage,engine,v4source as src
from engine import ROOT,STATE,head,sha,store,HIDDEN,NICE
from v4checks import KITS
DATA=STATE/'v4'
COMMANDS={'brief':'Project summary and revision','changes':'Changes since last accepted snapshot','calls':'Tree-sitter C# calls','structure':'ast-grep pattern in selected C# files','test':'Run isolated tests or C# compilation','plan-tests':'Select checks for changed files','watch':'Watch indexed inputs until stopped','pulse':'Run a change-triggered check','issues':'Deduplicate a diagnostic log','resolve':'Associate a verified run and fix note','compare':'Compare screenshots and performance','lint':'PowerShell analysis','pester':'Run reviewed PowerShell tests','binlog':'Summarize private MSBuild targets','bench':'Benchmark a source lookup with Hyperfine','history':'Local operation timings and results','resume':'Persistent source summary and recent checks'}
def parser(op):
    p=argparse.ArgumentParser(prog='flow.py '+op,description=COMMANDS[op])
    if op=='compare':
        p.add_argument('before',type=Path);p.add_argument('after',type=Path)
        p.add_argument('--threshold',type=float,default=5)
    elif op in ('lint','pester','binlog'):
        p.add_argument('path',type=Path,nargs='?' if op=='pester' else None)
        if op=='binlog':p.add_argument('--open',action='store_true')
        if op=='lint':p.add_argument('--strict',action='store_true')
    else:
        p.add_argument('project',nargs='?' if op=='history' else None)
        if op in ('calls','structure','bench'):p.add_argument('query');p.add_argument('--fresh',action='store_true')
        if op in ('calls','structure','bench','test','plan-tests'):p.add_argument('--file',action='append',default=[])
        if op in ('changes','brief'):p.add_argument('--accept',action='store_true');p.add_argument('--note',default='')
        if op=='issues':p.add_argument('--file',type=Path,required=True)
        if op=='resolve':p.add_argument('issue');p.add_argument('--note',required=True);p.add_argument('--run',type=int,required=True)
        if op in ('test','plan-tests'):p.add_argument('--full',action='store_true')
        if op in ('watch','pulse'):p.add_argument('--tests',action='store_true')
        if op=='bench':p.add_argument('--runs',type=int,default=3)
    return p

def tables(c):
    c.executescript('''create table if not exists activity4(id integer primary key,stamp real,project text,rev text,op text,ms integer,bytes integer,hit integer,rc integer);
    create table if not exists issues4(project text, fingerprint text, last_seen real, occurrences integer, note text, checked integer, primary key(project,fingerprint));''')
def history(c,key=None,n=12):
    tables(c)
    return [dict(r) for r in c.execute('select * from activity4 where (? is null or project=?) order by id desc limit ?',(key,key,n))]
def jobdir():
    path=DATA/'reports';path.mkdir(parents=True,exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=dt.datetime.now().strftime('%Y%m%d-%H%M%S-'),dir=path))
def admission(kind,info,render=False):
    if kind=='light':return True
    minimum={'test':2350,'bench':1400,'compile':3000}.get(kind,1100)
    return info['ram']>=minimum and not render and not info.get('veyra')
def gate(kind):
    for delay in (0,3,7):
        if delay:time.sleep(delay)
        info=engine.available()
        try:
            names=sp.check_output(['tasklist.exe','/fo','csv','/nh'],timeout=5,creationflags=HIDDEN,stderr=sp.DEVNULL).decode(errors='replace').lower()
        except (OSError,sp.SubprocessError):names=''
        rendering=any('"'+n+'"' in names for n in ('unity.exe','blender.exe','ffmpeg.exe')) and info['busy']>=75
        if admission(kind,info,rendering):return
    raise ValueError(f"Deferred {kind} for resource headroom. Available RAM {info['ram']} MiB. No new job launched.")
@contextlib.contextmanager
def heavy(kind):
    import msvcrt
    DATA.mkdir(parents=True,exist_ok=True)
    with (DATA/'task.lock').open('a+b') as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('Another workflow build or benchmark is running. No overlapping job started.')
        try:gate(kind);yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def tools_status():
    paths={'ast-grep':'ast-grep.exe','Watchexec':'watchexec.exe','Hyperfine':'hyperfine.exe','MSBuild':'viewer/StructuredLogViewer.exe','Pester':'Pester/Pester.psd1','PSScriptAnalyzer':'PSScriptAnalyzer/PSScriptAnalyzer.psd1','Pillow':'pixel/PIL/Image.py'}
    missing=[k for k,p in paths.items() if not (KITS/p).is_file()]
    if not (ROOT/'integrations/v31/code/tree_sitter_c_sharp').is_dir():missing.append('Tree-sitter C#')
    return 'Missing: '+', '.join(missing) if missing else 'Tree-sitter, ast-grep, Watchexec, Hyperfine, Pester, PSScriptAnalyzer, MSBuild viewer and Pillow present'
def ps(op,path=None,strict=False):
    args=[Path(os.environ['ProgramFiles'])/'PowerShell/7/pwsh.exe','-NoProfile','-NonInteractive','-File',ROOT/'WorkflowChecks.ps1',op]
    if path:
        p=path.resolve(strict=True)
        if not p.is_file() or str(p).startswith('\\\\'):raise ValueError('Choose a local file.')
        args+=['-Target',p]
    if strict:args.append('-StrictChecks')
    r=sp.run(args,timeout=140,creationflags=HIDDEN|NICE,capture_output=True)
    return r.returncode,r.stdout.decode(errors='replace').strip() or 'PowerShell tool failed. Review the selected file locally.'
def diagnostics(c,key,path):
    if path.suffix.lower() not in ('.txt','.log') or not path.is_file() or path.stat().st_size>trim.LIMIT or catalog.excluded(path.name):raise ValueError('Choose a non-sensitive local text log under 16 MiB.')
    text=lenses.require_ok(trim.decode(path.read_bytes()))
    groups={}
    for i,l in enumerate(text.splitlines(),1):
        if not trim.SIGNAL.search(l) or not re.search(r'(?i)error|warning|exception|fatal|panic|fail|assertion',l) or re.search(r'(?i)\b0 failed\b|^# fail 0$',l):continue
        detail=' '.join(l.split())
        normalized=re.sub(r'^\[?\d{2}:\d\d:\d\d(?:\.\d+)?\]?\s*','',detail)
        fid=src.bytesig(normalized)[:16]
        groups.setdefault(fid,[i,detail,0])[2]+=1
    out=[]
    with c:
        for fid,(i,detail,count) in groups.items():
            prior=c.execute('select note,checked from issues4 where project=? and fingerprint=?',(key,fid)).fetchone()
            c.execute('insert into issues4 values(?,?,?,?,null,null) on conflict(project,fingerprint) do update set last_seen=excluded.last_seen,occurrences=occurrences+excluded.occurrences',(key,fid,time.time(),count))
            if len(out)<8:out.append(f"{fid} L{i} x{count} {head(detail,190)}"+(f" | previous fix #{prior['checked']} {prior['note']}" if prior and prior['note'] else ''))
    return f"{sum(x[2] for x in groups.values())} diagnostics in {len(groups)} groups. Check the original log for full context.\n"+'\n'.join(out)
def resolution(c,key,a,revision):
    note=lenses.require_ok(a.note.strip())
    if not 1<=len(note)<=240 or '\n' in note:raise ValueError('Supply a short non-sensitive fix note.')
    test=c.execute("select * from activity4 where project=? and rev=? and op in ('test','verify','build','pulse-test') and rc=0 and id=?",(key,revision,a.run)).fetchone()
    if not test:raise ValueError('Need a successful check of this revision.')
    with c:
        if c.execute('update issues4 set note=?,checked=? where project=? and fingerprint=? and last_seen<=?',(note,a.run,key,a.issue,test['stamp'])).rowcount!=1:raise ValueError('Check must follow the latest occurrence of a known issue.')
    return 'Stored local fix note with check ID. Recurrences remain visible.'
def test_job(key,spec,files,full=False):
    if spec.get('pinned4'):
        with heavy('compile'):
            job=jobdir()
            result=src.unity_build(spec,job)
            store(job/'compile.json',result)
            return int(bool(result['exit'])),f"Unity {spec['version']} scratch compile exit {result['exit']} in {result['ms']} ms. No player launched.\n{job}"
    raise ValueError('Only a configured pinned Unity compile is available here. Use verify for general projects.')
def bench(a,key):
    if not re.fullmatch(r'[A-Za-z_]\w*',a.query) or not 2<=a.runs<=15:raise ValueError('Use a method name and 2–15 runs.')
    job=jobdir();output=job/'timings.json'
    parts=[sys.executable,'-I','-B',ROOT/'flow.py','calls',key,a.query]
    for f in a.file:parts+=['--file',f]
    if a.fresh:parts.append('--fresh')
    if any(re.search(r"""['"\r\n{}]""",str(x)) for x in parts):raise ValueError('Invalid benchmark argument.')
    cmd=' '.join("'"+str(s).replace('\\','/')+"'" for s in parts)
    with heavy('bench'):
        p=sp.run([KITS/'hyperfine.exe','--warmup','1','--runs',str(a.runs),'--export-json',output,cmd],cwd=ROOT,env=dict(os.environ,LW_INTERNAL_BENCH='1'),capture_output=True,timeout=300,creationflags=NICE|HIDDEN)
    if p.returncode:raise ValueError('Hyperfine failed. Verify the calls command first.')
    result=json.loads(output.read_text())['results'][0]
    values=[v['time_wall_clock']['value'] for v in result['measurements']]
    return f"Hyperfine {len(values)} runs | median {1000*statistics.median(values):.1f} ms | min {1000*min(values):.1f} ms\n{output}"
def watch_args(spec,key,tests):
    cmd=[KITS/'watchexec.exe','--postpone','--quiet','--shell=none','--on-busy-update=queue','--debounce','900ms','--exts','cs,shader,ps1,js,py,csproj,json,axaml,ts,rs','--ignore','**/bin/**','--ignore','**/obj/**','--ignore','**/node_modules/**']
    dirs={Path(spec['path'])}
    if spec.get('pinned4'):
        dirs={Path(f[1]).parent for f in src.unity_files(spec)}
    for folder in sorted(dirs):cmd+=['--watch',folder]
    return cmd+['--',sys.executable,'-I','-B',ROOT/'flow.py','pulse',key]+(['--tests'] if tests else [])
def project(c,key,spec,op,a,r):
    r['key']=key
    if op=='issues':return 0,diagnostics(c,key,a.file)
    catalog.index(c,key,spec)
    hashes=src.manifest(c,key)
    r['rev']=src.identity(hashes)
    if op=='resolve':return 0,resolution(c,key,a,r['rev'])
    if op in ('calls','structure'):
        if op=='structure' and not a.file:raise ValueError('Scope structural search to --file. Use calls for project-wide call sites.')
        msg,r['hit']=src.lookup(c,key,op,a.query,a.file,a.fresh)
        return 0,msg
    if op=='bench':return 0,bench(a,key)
    if op in ('test','plan-tests'):
        for f in a.file:catalog.pick(c,key,f)
        selection=[] if a.full else a.file
        if op=='plan-tests':
            if spec.get('pinned4'):return 0,'Scratch compile all manifest inputs. QA comparisons use compare.'
            return 0,'Static checks for selected sources.'
        return test_job(key,spec,selection,a.full)
    if op in ('watch','pulse'):
        if a.tests and not spec.get('pinned4'):raise ValueError('No reviewed test harness for this project.')
        doc,updates,last=src.snapshot(c,key,spec,'watch',op=='watch')
        if op=='watch':
            print('Watching '+key+' until stopped. Ctrl+C ends this session.',flush=True)
            import native5
            return native5.watch(spec,key,a.tests,watch_args(spec,key,a.tests)), 'Watcher ended.'
        if not updates:return 0,'No indexed source changes.'
        if a.tests:
            r['op']='pulse-test'
            rc,msg=test_job(key,spec,list(updates))
        else:
            targets=[catalog.pick(c,key,p) for p,v in updates.items() if v!='removed']
            count,skip,bad=src.syntax(targets)
            for f in targets:
                if f['path'].lower().endswith('.ps1'):
                    code,res=ps('lint',Path(f['ref']))
                    if code:bad.append(res)
                    count+=1;skip-=1
            rc,msg=int(bool(bad)),f'{len(updates)} changes | {count} static checks | {skip} unsupported | {len(bad)} issues\n'+'\n'.join(bad[:4])
        if not rc:src.snapshot(c,key,spec,'watch',True)
        return rc,msg
    if len(getattr(a,'note',''))>260:raise ValueError('Keep project notes short.')
    accept=getattr(a,'accept',False)
    note=getattr(a,'note','')
    if note and not accept:raise ValueError('Save a note with --accept.')
    doc,updates,last=src.snapshot(c,key,spec,accept=accept,note=note)
    s=[f"{key} | {doc['version']} | {len(hashes)} sources | {r['rev']}",spec['path']]
    if doc['note']:s.append('Checkpoint note: '+doc['note'])
    s.append(('Baseline created' if not last else f'{len(updates)} changes')+(' | accepted' if accept else ''))
    limit=40 if op=='changes' else 6
    s.extend(v+' '+p for p,v in list(updates.items())[:limit])
    if len(updates)>limit:s.append(f'{len(updates)-limit} more')
    if op in ('brief','resume'):
        for row in history(c,key,5):
            if row['op'] not in ('brief','resume','changes'):s.append(f"#{row['id']} {row['op']} exit {row['rc']} {row['ms']} ms")
    return 0,'\n'.join(s)

def cli(c,argv):
    op=argv[0];a=parser(op).parse_args(argv[1:])
    tables(c);r=dict(op=op,key='LocalWorkflow',rev='',hit=False)
    t=time.perf_counter()
    if op=='history':
        for row in history(c,a.project,20):
            print(f"#{row['id']} {row['project']} {row['op']} exit {row['rc']} {row['ms']} ms ~{row['bytes']//4} tokens"+(' cached' if row['hit'] else ''))
        return 0
    try:
        if op in ('binlog','lint','pester'):
            if op=='binlog' and a.open:
                if a.path.suffix.lower()!='.binlog':raise ValueError('Expected .binlog')
                sp.Popen([KITS/'viewer/StructuredLogViewer.exe',a.path.resolve(strict=True)])
                return 0
            rc,msg=ps('test' if op=='pester' else op,a.path,getattr(a,'strict',False))
        elif op=='compare':
            import v4qa
            val=v4qa.compare(a.before,a.after,a.threshold)
            report=jobdir()/'comparison.json';store(report,val)
            rc=1 if val['flags'] else 0
            msg=f"{len(val['metrics'])} timing pairs, {len(val['screenshots'])} image pairs, {val['flags']} review flags\n{report}"
        else:rc,msg=project(c,*catalog.project(c,a.project),op,a,r)
    except (OSError,ValueError,RuntimeError,sp.SubprocessError,ImportError) as err:
        rc=2;msg=head(str(err),380)
    if trim.private(msg):msg='Details withheld. Inspect locally.';rc=2
    ms=round((time.perf_counter()-t)*1000)
    with c:
        ident=c.execute('insert into activity4(stamp,project,rev,op,ms,bytes,hit,rc) values(?,?,?,?,?,?,?,?)',(time.time(),r['key'],r['rev'],r['op'],ms,len(msg.encode()),int(r['hit']),rc)).lastrowid
    if 'lw_activity' in sys.modules:sys.modules['lw_activity'].output_size(msg)
    print(msg)
    if op in ('test','pulse-test','pulse'):print('Check #'+str(ident))
    return rc
