"""Fast local C# parsing and source selection."""
from pathlib import Path
import os,json,re,hashlib,sys,subprocess as sp,time,tempfile,shutil
import catalog,engine,trim,lenses
from engine import ROOT,STATE,sha,store,head,HIDDEN,NICE
from v4checks import KITS,run,env_for

def bytesig(body):return hashlib.sha256(body.encode()).hexdigest()
def revision(spec):
    version=spec.get('version','working tree')
    return version

def unity_manifest(spec):
    path=Path(spec['pinned4'])
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=spec['checksum']:raise ValueError('Revision manifest changed. Review before repinning.')
    text=raw.decode('utf-8-sig')
    if len(re.findall(r'(?m)^-out:',text))!=1:raise ValueError('Expected one compiler output')
    return text
def unity_files(spec):
    project=Path(spec['game_root'])/'UnityProject'
    import native5
    used=set()
    names=re.findall(r'(?m)^"([^"\r\n]+\.cs)"\r?$',unity_manifest(spec))
    paths=[project/name for name in names]
    batch=native5.request('inventory',paths=list(map(str,paths)))
    for i,p in enumerate(paths):
        if p.name.lower() in used:raise ValueError('Ambiguous source '+p.name)
        used.add(p.name.lower())
        if batch is not None:
            if catalog.allowed(p.name):yield p.name,str(p),batch[i][0],batch[i][1]
            continue
        if not p.is_file() or not catalog.regular(p):raise ValueError('Missing source '+p.name)
        if catalog.allowed(p.name):
            st=p.stat()
            yield p.name,str(p),str(st.st_mtime_ns)+'/'+str(st.st_size),st.st_size
    if len(used)!=spec['units']:raise ValueError('Compiler input count changed.')
def unity_build(spec,job):
    project=Path(spec['game_root'])/'UnityProject'
    base=Path(os.environ['ProgramFiles'])/'Unity/Hub/Editor'/spec['editor']/'Editor/Data/DotNetSdk'
    dll=base/'sdk/8.0.318/Roslyn/bincore/csc.dll'
    rsp=job/'scratch.rsp'
    lines=unity_manifest(spec).splitlines()
    rsp.write_text('\n'.join('-out:"'+str(job/'Assembly-CSharp.dll')+'"' if l.startswith('-out:') else l for l in lines),encoding='utf-8-sig')
    rc,log,ms=run([base/'dotnet.exe',dll,'@'+str(rsp)],project,env_for(job))
    (job/'build.log').write_text(log,encoding='utf-8')
    return dict(exit=rc or int(not (job/'Assembly-CSharp.dll').is_file()),ms=ms)
def manifest(c,key):
    return {f['path']:f['digest'] for f in c.execute('select path,digest from files where project=? order by path',(key,))}
def identity(rows):
    return bytesig(json.dumps(rows,sort_keys=True))[:16]
def delta(previous,current):
    return {k:'added' if k not in previous else 'removed' if k not in current else 'modified' for k in sorted(previous.keys()|current.keys()) if current.get(k)!=previous.get(k)}
def snapshot(c,key,spec,tag='snapshot',accept=False,note=''):
    current=manifest(c,key)
    dest=STATE/'v4'/tag/(bytesig(str(spec['path'])+key)+'.json')
    last=json.loads(dest.read_bytes()) if dest.exists() else {}
    updates=delta(last.get('files',{}),current) if last else {}
    if note:lenses.require_ok(note)
    doc=dict(project=key,version=revision(spec),files=current,identity=identity(current),time=int(time.time()),note=note or last.get('note',''))
    if accept or not last:store(dest,doc)
    return doc,updates,last
def parser():
    path = str(ROOT/'integrations/v31/code')
    if path not in sys.path:
        sys.path.insert(0,path)
    try:
        from tree_sitter import Parser,Language
        import tree_sitter_c_sharp
    except ImportError as exc:
        raise ValueError('The calls command needs tree-sitter and tree-sitter-c-sharp. See docs/setup.md.') from exc
    return Parser(Language(tree_sitter_c_sharp.language()))
def direct(tree,name):
    nodes=[tree.root_node];hits=[]
    while nodes:
        n=nodes.pop()
        if n.type=='invocation_expression':
            fn=n.child_by_field_name('function')
            while fn and fn.type in ('member_access_expression','member_binding_expression'):
                fn=fn.child_by_field_name('name')
            if fn and fn.type=='generic_name':fn=fn.named_children[0]
            if fn and fn.type=='identifier' and fn.text.decode()==name:
                hits.append((fn.start_point.row+1,fn.start_point.column+1))
        nodes.extend(reversed(n.named_children))
    return hits

def files_for(c,key,q,files):
    if files:
        return [catalog.pick(c,key,p) for p in files]
    rows=c.execute("select * from files where project=? and lower(path) like '%.cs' order by path",(key,)).fetchall()
    if len(rows)>1500:raise ValueError('Specify --file for large projects.')
    return rows

def lookup(c,key,mode,q,files,fresh=False):
    if not q or len(q)>320:raise ValueError('Use a short identifier or pattern.')
    lenses.require_ok(q)
    if mode=='calls' and not re.fullmatch(r'[A-Za-z_]\w*',q):raise ValueError('Expected a method name.')
    rows=files_for(c,key,q,files)
    if not rows:raise ValueError('No C# sources to inspect.')
    cache=STATE/'v4/locations'/(bytesig(json.dumps([key,mode,q,[(r['path'],r['digest']) for r in rows],sha(Path(__file__))]))+'.json')
    started=time.perf_counter_ns()
    hit=cache.is_file() and not fresh
    if hit:data=json.loads(cache.read_bytes())
    else:
        matches=[];skips=0;bad=0;par=None;raw=0;accounting_ns=0
        if mode=='calls':par=parser()
        for f in rows:
            if not f['path'].lower().endswith('.cs'):raise ValueError('Select C# source.')
            try:body=lenses.checked(f)
            except ValueError as exc:
                if files or 'changed' in str(exc):raise
                skips+=1;continue
            if mode=='calls':
                if q not in body:continue
                tree=par.parse(body.encode())
                if tree.root_node.has_error:bad+=1
                hits=direct(tree,q)
            else:
                helper=KITS/'ast-grep.exe'
                if not helper.is_file():
                    raise ValueError('The structure command needs integrations/v4/ast-grep.exe. See docs/setup.md.')
                p=sp.run([helper,'run','--lang','csharp','--pattern',q,'--stdin','--json=stream'],input=body.encode(),cwd=KITS,capture_output=True,timeout=12,creationflags=HIDDEN|NICE)
                if p.returncode not in (0,1) or p.stderr.strip():raise ValueError('Check the C# ast-grep pattern.')
                hits=[(x['range']['start']['line']+1,x['range']['start']['column']+1) for x in map(json.loads,p.stdout.splitlines())]
            if hits:
                matches.append([f['path'],hits])
                measuring=time.perf_counter_ns()
                if len(matches)<=25:
                    source=body.splitlines()
                    prefix=f['path']+':' if len(rows)>1 else ''
                    for n in {line for line,col in hits[:28]}:
                        if 1<=n<=len(source):raw+=len(f'{prefix}{n}:{source[n-1]}'.encode())+1
                accounting_ns+=time.perf_counter_ns()-measuring
        data=dict(matches=matches,skips=skips,partial=bad,baseline=max(0,raw-1),compute_us=(time.perf_counter_ns()-started-accounting_ns)//1000)
        store(cache,data)
    if 'lw_activity' in sys.modules:
        sys.modules['lw_activity'].cache_sample(hit,data.get('compute_us'),(time.perf_counter_ns()-started)//1000,data.get('baseline',0))
    label='calls' if mode=='calls' else 'structural hits'
    num=sum(len(h) for _,h in data['matches'])
    lines=[f"{num} {label} | {len(rows)-data['skips']}/{len(rows)} files"]
    if data['partial']:lines.append(f"Partial parse in {data['partial']} files. Check original.")
    for name,hits in data['matches'][:25]:
        lines.append(name+' '+','.join(str(n) for n,_ in hits[:28])+(' ...' if len(hits)>28 else ''))
    if len(data['matches'])>25:lines.append('More files omitted. Restrict with --file.')
    return '\n'.join(lines),hit

def syntax(files):
    problems=[];count=0;skips=0;par=None
    for f in files:
        name=f['path'];ext=Path(name).suffix.lower()
        if ext not in ('.cs','.py','.js','.cjs','.mjs','.json'):skips+=1;continue
        source=catalog.read(f['ref'])
        if bytesig(source)!=f['digest']:raise ValueError('Source changed.')
        count+=1
        if ext=='.cs':
            if not par:par=parser()
            tree=par.parse(source.encode())
            if tree.root_node.has_error:problems.append(name+' | C# syntax needs compiler review')
        else:
            import checks
            try:checks.validate(source,Path(name).name)
            except (ValueError,TypeError,SyntaxError):problems.append(name+' | validation failed')
    return count,skips,problems
