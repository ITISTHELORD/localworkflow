"""LocalWorkflow 5. Run with py -3.14 -I -B flow.py auto PROJECT 'short task'."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import argparse, datetime as dt, json, os, re, time, hashlib, subprocess, sqlite3
import catalog as cat, checks, usage, lw_activity
from engine import *
def parser():
    p=argparse.ArgumentParser(description='Project search, offline review and isolated coding checks')
    sub=p.add_subparsers(dest='op',required=True)
    import v4
    for op,desc in v4.COMMANDS.items():sub.add_parser(op,help=desc)
    for op,desc in [('run','Run a non-interactive check with Tokrim'),('compact','Trim a log, list or diff'),('recall','Look up the original by ID'),('savings','Show local output savings')]:
        sub.add_parser(op,help=desc)
    sub.add_parser('tokens',help='Count ordinary text locally with the Rust tokenizer')
    sub.add_parser('demo',help='Run an offline demonstration using generated logs')
    sub.add_parser('codex',help='Show project guidance or test the integration offline')
    sub.add_parser('usage',help='Show local usage or use usage --current-chat for a one-time saved counter')
    for s in ('list','refresh','dashboard','status'):sub.add_parser(s)
    for s in ('start','auto','find','read','review','docs','ask','draft','repair','check','log','build','verify','symbol','refs','context','outline'):
        details={'symbol':'Serena C# declaration and body','refs':'Serena references in selected C# files','outline':'Headroom C# method preview','context':'Context Mode ranked source lines'}
        a=sub.add_parser(s,**({'help':details[s]} if s in details else {}))
        a.add_argument('project',help='Name, absolute source directory or . for current directory')
        a.add_argument('task',nargs='?',default='')
        a.add_argument('--file',help='Project-relative path to an indexed file. For log, use an absolute log path.')
        a.add_argument('--line',type=int)
        a.add_argument('--lines',type=int,default=28)
        a.add_argument('--name',help='File name of new draft, such as helper.py')
        a.add_argument('--device',choices=['auto','cpu','gpu'],default='auto')
        a.add_argument('--cases',help='Pure numeric Python tests as JSON, e.g. [[[2],4]]')
        a.add_argument('--tries',type=int,default=3)
        a.add_argument('--tokens',type=int)
        a.add_argument('--no-ai',action='store_true')
        a.add_argument('--fresh',action='store_true')
        if s in ('auto','refs','context','symbol','outline'):a.add_argument('--also',action='append',default=[],help='Additional indexed C# file for refs')
    return p

def route(a):
    s=a.task.lower()
    if a.op!='auto':return a.op
    if not s:return 'start'
    if a.file and Path(a.file).suffix.lower()=='.log':return 'log'
    if re.search(r'\b(deploy|publish|upload|delete|destructive|credentials?|tokens?|password|authentication|oauth|payments?|security|signing|migrat\w+|architecture|redesign|production|release|cross.file|refactor|performance|profil\w+|multi.file|changes across|optimi[sz]\w+)\b',s):return 'plan'
    if re.fullmatch(r'(?:find |list )?(?:direct )?calls(?: to)? \w+(?:\(\))?',s.strip()):return 'calls'
    if a.file:
        if s.startswith('pattern ') and a.file.lower().endswith('.cs'):return 'structure'
        if s.strip() in ('outline','method outline','list methods') and a.file.lower().endswith('.cs'):return 'outline'
        if re.fullmatch(r'(?:symbol|refs|context) .+',s) and (s.startswith('context ') or a.file.lower().endswith('.cs')):return s.split()[0]
    if re.search(r'\b(where|locate|find|search|list|which)\b',s):return 'find'
    if re.search(r'\b(document\w*|docstrings?|comments?|summari[sz]\w*|explain)\b',s):return 'docs'
    if re.search(r'\b(repair|fix|correct)\b',s):return 'repair' if a.file else 'plan'
    if re.search(r'\b(write|draft|generate|implement|create|add)\b',s):return 'draft' if a.name or a.file else 'plan'
    if re.search(r'\b(syntax|lint|compile|validate)\b',s):return 'check' if a.file else 'verify'
    if re.search(r'\b(review|inspect|audit|diagnose|triage)\b',s):return 'review'
    return 'plan'

def describe(c,key,spec,counts):
    n,changed,removed=counts
    languages=c.execute('select path from files where project=?',(key,)).fetchall()
    from collections import Counter
    types=Counter(Path(r['path']).suffix for r in languages)
    desc=f"{key} | {spec.get('version','Source')} | {n} files, {changed} indexed, {removed} removed | "+', '.join(k+' '+str(v) for k,v in types.most_common(5))
    desc+='\n'+spec['path']
    if spec.get('archive'):desc+='\nRead-only source archive. Stage changes separately.'
    return desc

def local_cached(question,material,a,result):
    material=checks.safe(material)
    checks.safe(question)
    if not all(Path(CFG[k]).is_file() for k in ('engine','model')):
        raise ValueError('Set local engine and model paths in settings.json to enable model commands.')
    seed=[a.project,question,material,str(CFG['model']),Path(CFG['model']).stat().st_mtime_ns,a.tokens or 200,sha(ROOT/'engine.py')]
    k=hashlib.sha256(json.dumps(seed,ensure_ascii=False).encode()).hexdigest()
    dest=STATE/'answers'/(k+'.json')
    started=time.perf_counter_ns()
    if dest.exists() and not a.fresh:
        val=json.loads(dest.read_text(encoding='utf-8'));result['hit']=True
        wall=(val.get('stats') or {}).get('wall_s')
        if isinstance(wall,(float,int)):lw_activity.cache_sample(True,wall*1000000,(time.perf_counter_ns()-started)//1000)
        return val['text'],'cache',dest
    answer,stat=infer(question,material,a.device,a.tokens or 200)
    result['stats'].append(stat)
    answer=checks.safe(answer)
    label=stat['device']+' '+str(stat['wall_s'])+'s'
    if stat['may_be_partial']:
        dest=checks.job_dir()/'incomplete.json';label+=' truncated'
    store(dest,dict(text=answer,stats=stat))
    return answer,label,dest

def execute(c,key,spec,a,res):
    mode=route(a)
    if a.no_ai and mode in ('docs','draft','review','repair','ask'):mode='plan'
    res['action']=mode
    if mode=='log':
        path=Path(a.file or a.task)
        if not path.is_absolute():path=Path(spec['path'])/path
        if not path.is_relative_to(Path(spec['path'])) or not path.resolve().is_relative_to(Path(spec['path']).resolve()) or path.suffix.lower() not in ('.log','.txt') or path.stat().st_size>64*1024*1024 or cat.excluded(path.name):
            raise ValueError('Select a text log inside this project of at most 64 MiB.')
        text=path.read_text(encoding='utf-8-sig',errors='replace')
        res['size']=path.stat().st_size
        return checks.safe(path.name+' | '+show_issues(summarize_log(text),4))
    if mode in ('build','verify') and spec.get('pinned4'):
        import v4
        code,msg=v4.test_job(key,spec,[])
        if code:res['state']='needs review'
        return msg
    if mode=='build':
        raise ValueError('Use the reviewed project build or check a single file.')
    counts=cat.index(c,key,spec)
    if mode in ('calls','structure'):
        import v4source
        query=a.task.split(' ',1)[1] if mode=='structure' else a.task.strip().split()[-1].removesuffix('()')
        result,res['hit']=v4source.lookup(c,key,mode,query,([a.file] if a.file else [])+a.also,a.fresh)
        return result
    if mode in ('symbol','refs','outline','context'):
        import lenses,copy
        job=copy.copy(a)
        if a.op=='auto':
            job.op=mode
            job.task='' if mode=='outline' else a.task.split(' ',1)[1]
        return lenses.execute(c,key,job,res)
    if mode=='verify':
        if 'rsp' in spec:
            a.op='build'
            return execute(c,key,spec,a,res)
        rows=c.execute('select * from files where project=? order by path',(key,)).fetchall()
        candidates=[f for f in rows if Path(f['path']).suffix.lower() in ('.py','.js','.cjs','.mjs','.json')]
        if not candidates:
            res['state']='needs review'
            return 'No supported standalone Python, JS or manifest files. Use the reviewed project build.'
        if len(candidates)>130:raise ValueError('Choose a smaller source folder to batch check up to 130 files.')
        bad=[]
        for f in candidates:
            try: checks.validate(cat.read(f['ref']),Path(f['path']).name)
            except (ValueError,TypeError,SyntaxError,RecursionError) as err:
                bad.append(f['path']+' | '+head(one_line(str(err)),155))
        if bad:res['state']='needs review'
        header=f'{key} | Syntax {len(candidates)-len(bad)}/{len(candidates)} passed | {len(rows)-len(candidates)} other files skipped. No runtime tests.'
        if len(bad)>3:header+=' '+str(len(bad)-3)+' more failures.'
        return checks.safe('\n'.join([header]+bad[:3]))
    if mode=='start':
        summary=describe(c,key,spec,counts)
        return summary
    if not 1<=a.lines<=120 or (a.line is not None and a.line<1):raise ValueError('Line range is invalid.')
    if a.tokens is not None and not 16<=a.tokens<=1024: raise ValueError('Request 16 to 1024 tokens.')
    if len(a.task)>850:raise ValueError('Keep the task below 850 characters.')
    f=None;hits=[]
    if a.file:
        f=cat.pick(c,key,a.file)
        hits=[(f,a.line or 1,'')]
    elif a.task and mode not in ('ask','draft'):
        hits=cat.ranked(c,key,a.task,6)
        if hits:f=hits[0][0]
    if mode in ('find','plan'):
        summary=f'{key} | '+('Codex review' if mode=='plan' else 'Index')+' | ranked matches'
        if not hits:return summary+'\nNo indexed matches. Check search wording or project path.'
        lines=[]
        for file,n,s in hits:
            lines.append(f"{file['path']}:{n} {s}")
        if mode=='plan':
            lines.append('Inspect the relevant code and tests before changes.')
        return summary+'\n'+'\n'.join(lines)
    if mode in ('check','repair','draft'):
        if mode!='draft' and not a.file:raise ValueError('Pass --file for checked work.')
        if a.line and '--lines' not in getattr(a,'_raw',[]): raise ValueError('Explicit --line and --lines are required together for a range edit.')
        if a.file and a.name: raise ValueError('Choose --name for a new file or --file for an existing file.')
        if a.no_ai and mode!='check':raise ValueError('Local inference disabled.')
        body=cat.read(f['ref']) if f else ''
        name=Path(f['path']).name if f else a.name
        if not name or Path(name).name!=name:raise ValueError('Supply --name helper.py for a new file.')
        cases=json.loads(a.cases) if a.cases else None
        if mode=='check':
            try: msg=checks.validate(body,name,spec if f else None,cases)
            except (ValueError,TypeError,ArithmeticError) as e:
                res['state']='needs review';return checks.safe('Check failed | '+head(one_line(str(e)),500))
            return msg+'. No game or generated program launched.'
        span=None
        if a.line:
            if not f or cases is not None:raise ValueError('Select a file for a range edit. Use numeric cases with entire functions only.')
            rows=body.splitlines(True)
            if a.line>len(rows): raise ValueError('Selected range is outside the source file.')
            end=min(len(rows),a.line+a.lines-1)
            span=(a.line,end,''.join(rows[:a.line-1]),''.join(rows[end:]))
            body=''.join(rows[a.line-1:end])
        if len(body)>5600 or (a.file and len(body)>3600 and not a.tokens):
            res['action']='plan'
            return f'{key} | Codex review | {name} has {len(body)} chars. Select a smaller helper or use review --line and --lines.'
        folder=checks.job_dir()
        ok,hist=checks.runjob(a.task,body,name,folder,res['stats'],a.device,spec if f else None,cases,
                            True,a.tries,a.tokens or 600,force_draft=(mode=='draft' or span is not None or (mode=='repair' and cases is None and bool(a.task))),span=span)
        if not ok:
            res['state']='needs review'
            return f"Review needed after {len(res['stats'])} local attempts. "+hist[-1]['issue']+f"\n{folder}"
        if len(res['stats'])==0:return hist[-1]['passed']+'. Existing file passed. No draft made.'
        if f and hashlib.sha256(cat.read(f['ref']).encode()).hexdigest()!=f['digest']:
            res['state']='needs review'
            return f'Source changed during the job. Discard stale candidate in {folder}.'
        return f"Review candidate | {hist[-1]['passed']} | {len(res['stats'])} local attempts. No installation.\n{folder/'candidate.txt'}"
    if mode!='ask' and not f:
        res['state']='needs review'
        return 'No matching source. Pass --file and an indexed path.'
    text=''
    if f:
        line=a.line or hits[0][1]
        text=checks.safe(f['path']+'\n'+cat.excerpt(f,line,a.lines))
        res['size']=f['size']
    if mode=='read':return head(text,3100)
    if a.no_ai:return head(text,1500)
    prefixes={'docs':'Document just the visible source. Use exact identifiers. ',
       'review':'Review only the excerpt. Cite line numbers, give one risk and one targeted check. ',
       'ask':'Give a short answer. '}
    q=prefixes[mode]+a.task
    answer,kind,dest=local_cached(q,head(text,5400),a,res)
    return head(f"Qwen {kind} | advisory | {f['path'] if f else key}\n"+answer,890)+(('\n'+str(dest)) if len(answer)>790 else '')

def main(argv):
    if argv and argv[0]=='usage' and len(argv)>1:
        return usage.current_cli(argv[1:])
    if argv and argv[0]=='codex':
        import codex_guide
        return codex_guide.cli(argv[1:])
    if argv and argv[0]=='tokens':
        import meter
        return meter.cli(argv[1:])
    if argv and argv[0]=='demo':
        import demo
        return demo.cli(argv[1:])
    import v4
    if argv and argv[0] in v4.COMMANDS:
        c=cat.db()
        try:
            rc=v4.cli(c,argv)
            if argv[0] in ('calls','structure') and not rc:
                row=c.execute('select hit from activity4 where id=last_insert_rowid()').fetchone()
                if row:lw_activity.details.update(hit=row[0])
            return rc
        finally:c.close()
    if argv and argv[0] in ('run','compact','recall','savings'):
        import trim
        return trim.cli(argv)
    a=parser().parse_args(argv)
    a._raw=argv
    c=cat.db()
    try:return command(c,a)
    finally:c.close()

def command(c,a):
    import v4
    if a.op in v4.COMMANDS:raise ValueError('Use the v4 command directly')
    if a.op=='list':
        for row in c.execute('select name,path from projects order by name'): print(row['name']+' | '+row['path'])
        return 0
    if a.op=='status':
        info=available()
        import trim
        try:trim.checked_exe();health='Tokrim 1.27.0 verified'
        except OSError:health='Unverified formatter, raw fallback' if trim.EXE.exists() or trim.EXE.is_symlink() else 'Built-in log compaction'
        import lenses
        try:device=choose(info).upper()
        except RuntimeError as err:device='Qwen paused. '+str(err)
        import native5
        import meter
        print('LocalWorkflow 5.1 |',native5.health(),'|',health,'|',device,info)
        print('Tool token measurement:', 'enabled' if meter.enabled() else 'on request', '| Codex usage import:', 'on' if CFG.get('codex_usage') else 'off')
        print(v4.tools_status())
        print(lenses.status())
        print(*list(c.execute('select count(distinct project),count(*) from files').fetchone()),'projects / sources')
        return 0
    if a.op=='usage':
        report=usage.report(c)
        print('Latest local weekly snapshot:',(report['codex'] or {}).get('limit'))
        print('Local jobs since setup:',len(report['jobs']))
        import trim
        return trim.cli(['savings'])
    if a.op=='dashboard':
        import dashboard
        print(dashboard.generate(c));return 0
    if a.op=='refresh':
        failed=0
        for row in c.execute('select * from projects order by name').fetchall():
            try:
                n,new,removed=cat.index(c,row['name'],json.loads(row['config']))
                print(f"{row['name']} | {n} files, {new} changed, {removed} removed")
            except Exception as e:
                print(row['name'],head(one_line(str(e)),150));failed+=1
        return int(bool(failed))
    key,spec=cat.project(c,a.project)
    start=time.monotonic()
    res=dict(stats=[],size=0,hit=False,action=a.op,state='ok')
    try:
        msg=execute(c,key,spec,a,res)
        if a.op=='auto' and ('rsp' in spec or 'pinned4' in spec):
            import v4source
            msg=v4source.revision(spec)+' | '+msg
    except Exception as err:
        msg=head(one_line(str(err)),500)
        if checks.BLOCK.search(msg):msg='Details omitted. Check the local source for sensitive fields.'
        res.update(state='error',size=0)
    lw_activity.output_size(msg)
    lw_activity.details.update(op=res["action"],hit=res["hit"])
    usage.log(c,key,res['action'],msg,res['size'],res['stats'],res['hit'],start,res['state'])
    print(msg)
    return 0 if res['state']=='ok' else 1

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(errors='replace')
    try: sys.exit(lw_activity.run(main,sys.argv[1:]))
    except (ValueError,KeyError,OSError,RuntimeError,sqlite3.Error,subprocess.SubprocessError) as exc:
        print('LocalWorkflow | '+head(one_line(str(exc)),450));sys.exit(2)
