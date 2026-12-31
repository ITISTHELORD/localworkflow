"""Incremental, source-only symbol and term index. Source text stays in the original file."""
from engine import *
import sqlite3, zipfile, stat, ast, time, collections, math
from pathlib import PurePosixPath

SOURCE=set('py pyw cs js ts mjs cjs jsx tsx rs c cc cpp h hpp hlsl shader glsl go java kt css html vue svelte ps1 swift lua rb php dart sql fs sh gd csproj'.split())
EXCLUDE=set('bin obj target node_modules vendor packages dist build out coverage temp tmp private auth keys secrets assets-cache library logs cache runtime runtimes thirdparty third_party generated testsnapshots backups saves uploads cookies backup credentials sessions history .venv venv venvs archive'.split())
SENSITIVE=re.compile(r'(?i)(?:^|[_. -])(secrets?|private[_-]?key|passwords?|credentials?|cookies?|access[_-]?token|api[_-]?key|auth[_-]?data|\.env)(?:[_. -]|$)')
MAX=2_000_000
STOP=set('the you can please to and project add want how when does files is an with where all in this on find about summarize docs debug write review check fix error from have here use explain method function code working change improve file for using that there get class return true false var new int public private if import else void self let string const static'.split())
SYMBOL=re.compile(r'(?m)^[ \t]*(?:(?:public|sealed|abstract|partial|export|export default|private|internal|async|static|protected|unsafe|pub|final|readonly|virtual|override|extern|inline|open|mut|default|suspend|const|new)\s+)*(?:(?:class|def|record|struct|interface|enum|trait|fn|func|fun|function|type|mod|namespace|impl)\s+([A-Za-z_$][\w$]*)|(?:[\w.<>?,\[\]:]+\s+)?([A-Za-z_$]\w*)\s*(?:<[^>\n]*>)?\s*\([^;\n]{0,400}\)\s*(?:\{|=>|:|$)|(?:let\s+|var\s+)?([A-Za-z_$]\w*)\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>))')
def db():
    STATE.mkdir(exist_ok=True,parents=True)
    c=sqlite3.connect(STATE/'catalog.sqlite',timeout=25)
    c.row_factory=sqlite3.Row
    c.executescript('''pragma journal_mode=WAL;
    create table if not exists projects(name text primary key collate nocase,path text unique collate nocase,config text,updated real default 0);
    create table if not exists files(id integer primary key, project text, path text, ref text, signature text, size integer, digest text, symbols text, unique(project,path));
    create virtual table if not exists terms using fts5(hashes,detail=none);
    create table if not exists events(id integer primary key, stamp real, project text, action text, size integer, sent integer, saved integer, local_in integer, local_out integer, cached integer, seconds real, state text);
    ''')
    config=ROOT/'profiles.json'
    for name,p in (json.loads(config.read_text(encoding='utf-8-sig')) if config.is_file() else {}).items():
        c.execute('insert or ignore into projects(name,path,config) values(?,?,?)',(name,p['path'],json.dumps(p)))
    c.commit()
    return c

def project(c,name):
    name=name or str(Path.cwd())
    row=c.execute('select * from projects where name=?',(name,)).fetchone()
    spec=json.loads(row['config']) if row else None
    requested=spec['path'] if row else name
    if requested!='.' and not Path(requested).is_absolute(): raise ValueError('Unknown project. Use list or pass its absolute project directory.')
    try:
        p=Path(requested).resolve(strict=True)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise ValueError('Select an existing local source directory.') from exc
    if not p.is_dir() or str(p).startswith('\\\\'): raise ValueError('Select a local source directory.')
    # A Windows home can use a short path such as RUNNER~1. Compare the
    # resolved directories on both sides, including when reopening a saved alias.
    u=Path.home().resolve()
    broad=[Path(p.anchor),u,u/'Documents',u/'Downloads',u/'Desktop',u/'Documents/Codex',*(Path(p.anchor)/n for n in ('GameDev','Downloads','Desktop','Users')),u/'AppData',u/'AppData/Local',ROOT]
    if p in broad or any(p.is_relative_to(x) for x in (u/'.codex',(u/'.codex').resolve(),Path(os.environ['SystemRoot']),ROOT,Path('C:/Program Files'),Path('C:/Program Files (x86)'))):
        raise ValueError('Select a specific source project instead of a system, personal or container folder.')
    if any(x.lower() in {'auth','credentials','secrets','.ssh','.aws','.git','.gnupg'} for x in p.parts):
        raise ValueError('Excluded location.')
    if row:
        return row['name'],dict(spec,path=str(p))
    for saved in c.execute('select * from projects order by length(path) desc'):
        if p==Path(saved['path']): return saved['name'],dict(json.loads(saved['config']),path=str(p))
    key=p.name
    if c.execute('select 1 from projects where name=?',(key,)).fetchone(): key+='-'+hashlib.sha256(str(p).encode()).hexdigest()[:7]
    spec={'path':str(p),'version':'Local folder'}
    c.execute('insert into projects(name,path,config) values(?,?,?)',(key,str(p),json.dumps(spec)))
    c.commit()
    return key,spec

def excluded(n):
    n=n.lower()
    return n.startswith(('.','backup-','__pycache__','node_modules','~')) or n in EXCLUDE or bool(SENSITIVE.search(n))

def allowed(n):
    if n.lower().endswith('.axaml'):return not excluded(n)
    return not excluded(n) and not n.lower().endswith(('.min.js','.min.css','.g.cs','.designer.cs','.generated.cs')) and (n.lower().rsplit('.',1)[-1] in SOURCE or n.lower()=='manifest.json')

def regular(p):
    return not (p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)

def files(p):
    if 'pinned4' in p:
        from v4source import unity_files
        yield from unity_files(p)
        return
    base=Path(p['path'])
    if not base.is_dir(): raise FileNotFoundError(base)
    if 'rsp' in p:
        data=Path(p['rsp']).read_bytes()
        if hashlib.sha256(data).hexdigest()!=p['checksum']: raise ValueError('Pinned Unity manifest changed. Review it before re-indexing.')
        for name in re.findall(r'(?m)^"([^"\r\n]+\.cs)"\r?$',data.decode('utf-8-sig')):
            f=base/'UnityProject'/name
            if not f.is_file(): raise FileNotFoundError(f)
            if allowed(f.name) and regular(f): yield f.name,str(f),str(f.stat().st_mtime_ns)+'/'+str(f.stat().st_size),f.stat().st_size
        return
    if 'archive' in p:
        arc=base/p['archive']
        with zipfile.ZipFile(arc) as z:
            seen=set()
            for item in z.infolist():
                f=PurePosixPath(item.filename)
                if (f.is_absolute() or '..' in f.parts or '\\' in item.filename or ':' in item.filename or
                    not allowed(f.name) or any(map(excluded,f.parts)) or item.file_size>MAX or item.is_dir()): continue
                if item.filename.lower() in seen: raise ValueError('Archive contains duplicate source names.')
                seen.add(item.filename.lower())
                yield item.filename,'zip:'+str(arc)+'|'+item.filename,str(item.CRC)+'/'+str(item.file_size),item.file_size
        return
    import native5
    batch=native5.request('inventory',base=str(base),types=sorted(SOURCE|{'axaml'}),skip=sorted(EXCLUDE))
    if batch is not None:
        for path,ref,sig,size in batch:
            local=PurePosixPath(path)
            if allowed(local.name) and not any(excluded(part) for part in local.parts[:-1]):
                yield path,ref,sig,size
        return
    for folder,dirs,names in os.walk(base,followlinks=False):
        root=Path(folder)
        dirs[:]=sorted(n for n in dirs if not excluded(n) and regular(root/n))
        for n in sorted(names):
            if not allowed(n): continue
            f=root/n
            if not regular(f): continue
            st=f.stat()
            if 0<st.st_size<=MAX: yield f.relative_to(base).as_posix(),str(f),str(st.st_mtime_ns)+'/'+str(st.st_size),st.st_size

def read(ref):
    if ref.startswith('zip:'):
        path,key=ref[4:].split('|',1)
        with zipfile.ZipFile(path) as z:
            with z.open(key) as f: data=f.read(MAX+1)
    else:
        path=Path(ref)
        if not regular(path): raise ValueError('Linked file skipped.')
        with path.open('rb') as f: data=f.read(MAX+1)
    if len(data)>MAX: raise ValueError('Source exceeds the text limit.')
    return data.decode('utf-16' if data[:2] in (b'\xff\xfe',b'\xfe\xff') else 'utf-8-sig',errors='replace')

def words(s):
    out=[]
    for token in re.findall(r'[A-Za-z][A-Za-z0-9_]{1,63}',s):
        for x in [token]+re.sub('([a-z0-9])([A-Z])',r'\1 \2',token).replace('_',' ').split():
            if len(x)>1 and x.lower() not in STOP: out.append(x.lower())
    return list(dict.fromkeys(out))

def term(w): return hashlib.blake2s(w.encode(),digest_size=8).hexdigest()

def symbols(data,suffix):
    if suffix in ('.py','.pyw'):
        try:
            t=ast.parse(data)
            return sorted([(n.lineno,n.name) for n in ast.walk(t) if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef))])[:2000]
        except (SyntaxError,ValueError,RecursionError): pass
    out=[]
    for i,line in enumerate(data.splitlines(),1):
        m=SYMBOL.match(line[:560])
        if m:
            w=next(w for w in m.groups() if w)
            if w.lower() not in STOP|{'while','catch','switch','foreach','lock','try','for','using','super','base'}:
                out.append((i,w))
        if len(out)>=2000: break
    return out

def index(c,key,spec):
    old={x['path']:x for x in c.execute('select id,path,signature,ref from files where project=?',(key,))}
    pending=[];size=0;limit=False
    for row in files(spec):
        size+=row[3]
        if len(pending)>=12000 or size>180*1024*1024: limit=True;break
        pending.append(row)
    if limit: raise ValueError('Large workspace. Choose the active source subfolder (limit 12,000 files or 180 MiB).')
    if not pending: raise ValueError('No supported source files here. Choose a project root containing code.')
    changed=0
    with c:
        for path,ref,sig,n in pending:
            entry=old.pop(path,None)
            if entry and entry['signature']==sig and entry['ref']==ref: continue
            if entry:
                c.execute('delete from terms where rowid=?',(entry['id'],))
                c.execute('delete from files where id=?',(entry['id'],))
            s=read(ref)
            if '\0' in s: continue
            syms=symbols(s,Path(path).suffix.lower())
            cur=c.execute('insert into files(project,path,ref,signature,size,digest,symbols) values(?,?,?,?,?,?,?)',
                (key,path,ref,sig,n,hashlib.sha256(s.encode()).hexdigest(),json.dumps(syms,separators=(',',':'))))
            vals=words(path+' '+' '.join(a[1] for a in syms)+' '+s)
            c.execute('insert into terms(rowid,hashes) values(?,?)',(cur.lastrowid,' '.join(term(x) for x in vals[:28000])))
            changed+=1
        for row in old.values():
            c.execute('delete from terms where rowid=?',(row['id'],))
            c.execute('delete from files where id=?',(row['id'],))
        c.execute('update projects set updated=? where name=?',(time.time(),key))
    return c.execute('select count(*) from files where project=?',(key,)).fetchone()[0],changed,len(old)

def pick(c,key,name):
    rows=[f for f in c.execute('select * from files where project=?',(key,)) if f['path'].lower()==name.replace('\\','/').lower() or Path(f['path']).name.lower()==name.lower()]
    if len(rows)!=1: raise ValueError('File absent or ambiguous. Use its indexed project-relative path.')
    return rows[0]

def ranked(c,key,query,cap=6):
    ws=words(query)[:18]
    if not ws:return []
    sql='select files.*,bm25(terms) rankval from terms join files on files.id=terms.rowid where terms match ? and project=? order by rankval limit 300'
    found=c.execute(sql,(' OR '.join(term(x) for x in ws),key)).fetchall()
    # Prefer identifiers over their component words when a specific identifier is present.
    primary=[x.lower() for x in re.findall(r'[A-Za-z][A-Za-z0-9_]{2,62}',query) if '_' in x or re.search('[a-z][A-Z]|[0-9]',x)]
    if primary:
        focus=c.execute(sql,(' OR '.join(term(x) for x in primary),key)).fetchall()
        if focus:found=focus
    results=[]
    for f in found:
        filewords=set(words(f['path']))
        base=sum(8 for x in ws if x in filewords)
        syms=json.loads(f['symbols'])
        best=max([(0,0,'')]+[(sum(24 if x==s.lower() else 6 if x in s.lower() else 0 for x in ws),-ln,s) for ln,s in syms])
        score=base+best[0]-f['rankval']
        results.append((score,f,-best[1] if best[0] else 0,best[2] if best[0] else ''))
    results.sort(key=lambda t:-t[0])
    out=[]
    for score,f,line,symbol in results[:cap]:
        if primary and not any(w in symbol.lower() for w in primary):line=0;symbol=''
        if not line:
            lines=read(f['ref']).splitlines()
            line=max(range(1,len(lines)+1),key=lambda i:sum((5 if w in primary else 1) for w in ws if w in lines[i-1].lower()),default=1)
        out.append((f,line,symbol))
    return out

def excerpt(f,n,limit=26):
    data=read(f['ref'])
    if hashlib.sha256(data.encode()).hexdigest()!=f['digest']: raise ValueError('Source changed during lookup. Retry.')
    rows=data.splitlines()
    if not 1<=n<=len(rows): raise ValueError('Line is outside file.')
    lo=max(1,n-min(4,limit//3));hi=min(len(rows),lo+limit-1)
    return '\n'.join(f'{i} {head(rows[i-1],290)}' for i in range(lo,hi+1))
