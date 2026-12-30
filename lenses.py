"""On-demand read-only helpers for indexed sources. Store line numbers, never tool output."""
import hashlib, json, os, re, subprocess as sp, sys, tempfile
from pathlib import Path
import catalog,trim
from engine import ROOT,STATE,HIDDEN,NICE,head,sha,store

DEPS=ROOT/'integrations/v31'
WORKER=ROOT/'lens_worker.py'
HEAD=Path(os.environ['APPDATA'])/'uv/tools/headroom-ai/Scripts/python.exe'
MODES={'symbol':'Serena','refs':'Serena','outline':'Headroom','context':'Context Mode'}
GUARD=re.compile(r'(?i)auth(?:entication|orization)?|password|credential|privatekey|secret|cookie|sessiontoken|signing|oauth|keyvault')
METHOD=re.compile(r'^\s*(?!(?:if|else|throw|return|while|for|foreach|using|switch|catch|lock|await|yield|case|new)\b)(?:(?:[\w.,\[\]?]+(?:<[^;{}=]{1,250}>)?)\s+){1,9}([A-Za-z_]\w*)\s*(?:<[^>]+>)?\s*\(')
def require_ok(s):
    if trim.private(s) or '\0' in s:raise ValueError('Possible sensitive material. Use a sanitized excerpt.')
    return s
def executable(mode):
    if mode=='outline':return HEAD
    if mode=='context':return Path(sys.executable)
    return DEPS/'serena313/Scripts/python.exe'
def status():
    checks={'Serena':[executable('symbol'),DEPS/'ls/language_servers/static/CSharpLanguageServer/roslyn-language-server.win-x64.5.5.0-2.26078.4/Microsoft.CodeAnalysis.LanguageServer.dll'],
            'Headroom':[HEAD,DEPS/'code/tree_sitter_language_pack/__init__.py'],
            'Context Mode':[DEPS/'context/node_modules/context-mode/server.mjs',Path(os.environ['ProgramFiles'])/'nodejs/node.exe']}
    return ' | '.join(k+(' installed' if all(p.is_file() for p in paths) else ' unavailable') for k,paths in checks.items())
def invoke(mode,query,texts):
    exe=executable(mode)
    if not exe.is_file() or not DEPS.is_dir():raise ValueError('Local integration unavailable. Use find or read.')
    STATE.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lens-',dir=STATE) as folder:
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMW6432','PROGRAMDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE','PATHEXT','PATH','DOTNET_ROOT'}}
        for k in ('TEMP','TMP','HOME','USERPROFILE','LOCALAPPDATA','APPDATA','SERENA_HOME','DOTNET_CLI_HOME','NUGET_PACKAGES'):env[k]=folder
        env.update(DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',MSBUILDDISABLENODEREUSE='1',DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='1',HF_HUB_OFFLINE='1')
        try:
            p=sp.run([exe,'-I','-B',WORKER,DEPS],input=json.dumps(dict(mode=mode,query=query,texts=texts)).encode(),cwd=folder,
                     capture_output=True,env=env,timeout=85 if mode in ('symbol','refs') else 25,creationflags=HIDDEN|NICE)
        except sp.TimeoutExpired:raise ValueError('Local integration timed out. Use find or read.') from None
        if p.returncode:raise ValueError(MODES[mode]+' failed locally. Use find or read.')
        return json.loads(p.stdout)

def spans(mode,query,texts):
    rows=texts[0].splitlines()
    result=invoke(mode,query,texts)
    if mode in ('symbol','refs'):
        if not result:raise ValueError('Symbol not resolved. Use find to check spelling and source.')
        return [dict(start=r['start'],end=r['end'],refs=r['refs']) for r in result]
    if mode=='outline':
        # Map declarations from the compressed code to the unmodified source.
        names={m[1] for l in result['code'].splitlines() if (m:=METHOD.match(l))}
        hits=[n for n,l in enumerate(rows,1) if (m:=METHOD.match(l)) and m[1] in names]
        if not hits:raise ValueError('No verified method declarations. Use read.')
        return hits
    # Return only numbered hits found by ctx_search, with source context restored locally.
    ids=list(dict.fromkeys(int(n) for n in re.findall(r'(?:^|#\d+: )L(\d+):',result,re.M) if 1<=int(n)<=len(rows)))
    phrase=query.casefold()
    exact=[i for i,l in enumerate(rows,1) if phrase in l.casefold()]
    if exact:
        # A phrase composed of stop words can be absent from an FTS result.
        return dict(hits=exact[:5],supplemented=any(i not in ids for i in exact[:5]),total=len(exact))
    terms=re.findall(r'[\w]+',phrase)
    def score(i):
        s=rows[i-1].casefold()
        return sum(t in s for t in terms)+10*(query.casefold() in s)
    hits=[i for i in ids if score(i)>=max(1,(len(terms)+1)//2)]
    if not hits:raise ValueError('No verified source hits from Context Mode. Try find.')
    return dict(hits=sorted(hits,key=lambda i:-score(i))[:5],supplemented=False,total=len(hits))

def checked(f):
    if GUARD.search(f['path']) or f['size']>512*1024:raise ValueError('Select a non-sensitive source under 512 KiB.')
    body=require_ok(catalog.read(f['ref']))
    if hashlib.sha256(body.encode()).hexdigest()!=f['digest']:raise ValueError('Source changed, retry.')
    return body

def display(mode,query,names,texts,where,limit):
    rows=[s.splitlines() for s in texts]
    out=[f'{MODES[mode]} | {names[0]}']
    if mode=='outline':
        out[0]+=f' | {len(where)} method signatures (preview)'
        for i in where[:limit]:
            line=rows[0][i-1].strip()
            out.append(f'{i} '+head(re.split(r'\{|=>',line,maxsplit=1)[0].strip(),150))
        if len(where)>limit:out.append(f'{len(where)-limit} more. Increase --lines.')
    elif mode=='context':
        if where['supplemented']:out[0]+=' + literal recovery'
        hits=where['hits'][:limit]
        if where['total']>len(hits):out[0]+=f" | {len(hits)} of {where['total']} hits"
        nums=dict.fromkeys(hits)
        for i in hits:
            for n in (i-1,i+1):
                if 1<=n<=len(rows[0]) and len(nums)<limit:nums[n]=None
        for n in sorted(nums):
            line=rows[0][n-1].strip()
            pos=max(0,line.casefold().find(query.casefold())-100) if len(line)>390 else 0
            out.append(f'{n} '+('...' if pos else '')+head(line[pos:],390))
    else:
        if mode=='refs':out[0]+=f' | snapshot of {len(names)} file(s)'
        for item in where[:6]:
            a,b=item['start'],item['end']
            if not (1<=a<=b<=len(rows[0])):raise ValueError('Invalid symbol location.')
            if mode=='symbol':
                out.append(f'{query} L{a}-{b}')
                out.extend(f'{i} '+head(rows[0][i-1].rstrip(),550) for i in range(a,min(a+limit,b+1)))
                if b-a+1>limit:out.append('Partial body. Use read at line '+str(a+limit))
            else:
                refs=sorted(set(tuple(x) for x in item['refs']))
                out.append(f'{query} defined L{a}-{b} | {len(refs)} resolved references')
                for k,n in refs[:limit]:
                    line=rows[k][n-1].strip()
                    pos=max(0,line.find(query)-58)
                    label=Path(names[k]).name+':' if len(names)>1 else ''
                    out.append(f'{label}{n} '+('...' if pos else '')+head(line[pos:],125))
                if len(refs)>limit:out.append('More references. Increase --lines.')
    return require_ok(head('\n'.join(out),6000))

def execute(c,key,a,res):
    mode=a.op
    query=a.task.strip()
    if not a.file or mode not in MODES:raise ValueError('Use --file with an indexed source.')
    if mode in ('refs','symbol') and not re.fullmatch(r'[A-Za-z_]\w{0,95}',query):raise ValueError('Give one C# symbol name.')
    if mode=='context' and not (1<=len(query)<=130 and re.search(r'\w',query)):raise ValueError('Use a short search query.')
    if mode=='outline' and query:raise ValueError('Use outline PROJECT --file FILE.')
    if mode!='refs' and a.also:raise ValueError('--also is only for refs.')
    if not 1<=a.lines<=120 or len(a.also)>7:raise ValueError('Choose up to 120 lines and seven additional files.')
    require_ok(query)
    files=[catalog.pick(c,key,n) for n in [a.file,*a.also]]
    names=[f['path'] for f in files]
    if len(set(names))!=len(names):raise ValueError('Duplicate source file.')
    if mode!='context' and any(not n.lower().endswith('.cs') for n in names):raise ValueError('This tool expects C# source.')
    texts=[checked(f) for f in files]
    if sum(len(s.encode()) for s in texts)>2_000_000:raise ValueError('Reduce snapshot size.')
    spec=[mode,query,key,names,[f['digest'] for f in files],sha(WORKER),sha(Path(__file__))]
    dest=STATE/'lens-cache'/(hashlib.sha256(json.dumps(spec).encode()).hexdigest()+'.json')
    import time
    start_ns=time.perf_counter_ns()
    cached=dest.is_file() and not a.fresh
    if cached:
        try:
            saved=json.loads(dest.read_bytes())
            where=saved['result']
            us=saved['compute_us']
        except (ValueError,OSError,KeyError,TypeError):cached=False
    if not cached:
        where=spans(mode,query,texts)
        us=(time.perf_counter_ns()-start_ns)//1000
    elapsed=(time.perf_counter_ns()-start_ns)//1000
    for f in files:checked(f)
    try:reply=display(mode,query,names,texts,where,a.lines)
    except (IndexError,KeyError,TypeError):raise ValueError('Invalid cached range. Retry with --fresh.') from None
    if not cached:store(dest,dict(result=where,compute_us=us))
    if 'lw_activity' in sys.modules:
        base=0
        if mode=='outline':
            source=texts[0].splitlines()
            base=len(('\n'.join(f'{i}:{source[i-1]}' for i in where[:a.lines])).encode())
        sys.modules['lw_activity'].cache_sample(cached,us,elapsed,base)
    res.update(hit=cached,size=sum(len(s.encode()) for s in texts))
    return reply
