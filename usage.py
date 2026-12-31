"""Local-only metrics. Parse only structured Codex token_count records."""
import datetime as dt, json, re, hashlib, time, sqlite3, os
from pathlib import Path
from engine import CFG, STATE

def current_counts(folder=None):
    """Read the latest cumulative counter for this thread only. No imports or DB writes."""
    thread=os.environ.get('CODEX_THREAD_ID','')
    if not re.fullmatch(r'(?i)[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',thread):
        raise ValueError('Run inside a Codex terminal that provides CODEX_THREAD_ID.')
    base=Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')
    root=Path(folder) if folder is not None else base/'sessions'
    if not root.is_absolute() or str(root).startswith('\\\\') or root.is_symlink() or root.is_junction():
        raise ValueError('Choose a local Codex sessions folder.')
    latest=None
    fields=('input_tokens','cached_input_tokens','output_tokens','total_tokens')
    for path in root.glob('????/??/??/*-'+thread+'.jsonl'):
        if not path.name.startswith('rollout-') or not path.is_file() or path.stat().st_nlink!=1:
            continue
        if any(p.is_symlink() or p.is_junction() for p in (path,*list(path.parents)[:3])):
            continue
        with path.open('rb') as stream:
            limit=path.stat().st_size
            while stream.tell()<limit:
                line=stream.readline(32769)
                if not line:
                    break
                if len(line)>32768 or not line.endswith(b'\n'):
                    while line and not line.endswith(b'\n'):
                        line=stream.readline(32769)
                    continue
                if not re.search(rb'"type"\s*:\s*"event_msg".*?"type"\s*:\s*"token_count"',line[:256]):
                    continue
                try:
                    item=json.loads(line)
                    if item['type']!='event_msg' or item['payload']['type']!='token_count':
                        continue
                    stamp=dt.datetime.fromisoformat(item['timestamp']).timestamp()
                    counter=item['payload']['info']['total_token_usage']
                    values={k:counter[k] for k in fields}
                    if any(type(n) is not int or n<0 for n in values.values()):
                        continue
                    if values['cached_input_tokens']>values['input_tokens']:
                        continue
                    if latest is None or stamp>=latest[0]:
                        latest=stamp,values
                except (KeyError,ValueError,TypeError,OverflowError,OSError):
                    continue
    if latest is None:
        raise ValueError('No cumulative token count found for the current thread. No estimate substituted.')
    stamp,counter=latest
    return dict(**counter, uncached_input_tokens=counter['input_tokens']-counter['cached_input_tokens'],
                as_of=dt.datetime.fromtimestamp(stamp,dt.timezone.utc).isoformat())

def current_cli(argv):
    import argparse
    parser=argparse.ArgumentParser(prog='flow.py usage', description='Show only this chat’s latest saved token counts.')
    parser.add_argument('--current-chat',action='store_true',required=True)
    parser.add_argument('--json',action='store_true')
    args=parser.parse_args(argv)
    result=current_counts()
    if args.json:
        print(json.dumps(result))
    else:
        print(f"Codex | current chat | {result['as_of']}")
        print(f"Input {result['input_tokens']:,} (cached {result['cached_input_tokens']:,}, uncached {result['uncached_input_tokens']:,})")
        print(f"Output {result['output_tokens']:,} | reported total {result['total_tokens']:,}")
        print('Cumulative usage. Savings require a separate baseline.')
    return 0

def log(c,key,action,report,source=0,stats=None,hit=False,start=None,status='ok'):
    rows=stats or []
    sent=len(report.encode('utf-8'))
    c.execute('insert into events(stamp,project,action,size,sent,saved,local_in,local_out,cached,seconds,state) values(?,?,?,?,?,?,?,?,?,?,?)',
        (time.time(),key,action,source,sent,source-sent if source else 0,
        sum(x.get('prompt_tokens') or 0 for x in rows),sum(x.get('eval_steps') or 0 for x in rows),int(hit),
        round(time.monotonic()-start,3) if start else 0,status))
    c.commit()

def prepare(c):
    c.executescript('''create table if not exists cursors(file text primary key,offset integer,previous integer);
    create table if not exists observed(event text primary key,stamp real,n_in integer,n_cached integer,n_out integer);
    create table if not exists weekly(stamp real primary key,used real,resets real,minutes integer);
    ''')
def sample(line):
    if b'token_count' not in line[:210] or len(line)>32768:return None
    data=json.loads(line)
    raw=data.get('payload',{})
    if data.get('type')!='event_msg' or raw.get('type')!='token_count':return None
    stamp=dt.datetime.fromisoformat(data['timestamp']).timestamp()
    info=raw.get('info') or {}
    last=info.get('last_token_usage') or {}
    total=(info.get('total_token_usage') or {}).get('total_tokens')
    lim=raw.get('rate_limits') or {}
    w=None
    if lim.get('limit_id') in (None,'codex'):
        for name in ('primary','secondary'):
            x=lim.get(name) or {}
            if x.get('window_minutes')==10080 and x.get('used_percent') is not None:
                w=(stamp,float(x['used_percent']),x.get('resets_at'),10080)
    return stamp,total,tuple(int(last.get(n) or 0) for n in ('input_tokens','cached_input_tokens','output_tokens')),w

def ingest(c,folder):
    prepare(c)
    now=dt.datetime.now(dt.timezone.utc)
    for days in range(15):
        path=folder/(now-dt.timedelta(days=days)).strftime('%Y/%m/%d')
        for f in path.glob('*.jsonl'):
            if f.is_symlink():continue
            key=hashlib.sha256(str(f).encode()).hexdigest()
            row=c.execute('select offset,previous from cursors where file=?',(key,)).fetchone()
            start,prev=(row[0],row[1]) if row else (0,None)
            try:
                n=f.stat().st_size
                if n==start:continue
                if n<start:start,prev=0,None
                with f.open('rb') as src:
                    src.seek(start)
                    readings=[];weeks=[]
                    while src.tell()<n:
                        pos=src.tell()
                        ln=src.readline(32769)
                        if not ln.endswith(b'\n'):
                            while ln and not ln.endswith(b'\n'):ln=src.readline(32769)
                            if not ln:
                                src.seek(pos);break
                            continue
                        try:r=sample(ln)
                        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):continue
                        if not r:continue
                        stamp,total,vals,w=r
                        if w:weeks.append(w)
                        if total is None or total==prev or not any(vals):continue
                        prev=total
                        dedup=hashlib.sha256(str((stamp,total,vals)).encode()).hexdigest()
                        readings.append((dedup,stamp,*vals))
                    end=src.tell()
            except OSError:continue
            with c:
                c.executemany('insert or ignore into observed values(?,?,?,?,?)',readings)
                c.executemany('insert or ignore into weekly values(?,?,?,?)',weeks)
                c.execute('insert or replace into cursors values(?,?,?)',(key,end,prev))
    with c:
        for t in ('observed','weekly'):c.execute(f'delete from {t} where stamp<?',(time.time()-16*86400,))

def usage(c,sessions=None):
    if not CFG.get('codex_usage'):return None
    folder=sessions if sessions is not None else Path.home()/'.codex/sessions'
    ingest(c,folder)
    q=c.execute('select * from weekly order by stamp desc limit 1').fetchone()
    out={'limit':dict(q) if q else None,'days':[]}
    today=dt.date.today()
    for i in range(13,-1,-1):
        day=today-dt.timedelta(days=i)
        start=dt.datetime.combine(day,dt.time()).timestamp()
        end=dt.datetime.combine(day+dt.timedelta(days=1),dt.time()).timestamp()
        vals=c.execute('select count(*) events,sum(n_in) inp,sum(n_cached) cache,sum(n_out) output from observed where stamp>=? and stamp<?',(start,end)).fetchone()
        out['days'].append(dict(day=day.isoformat(),**dict(vals)))
    return out

def report(c):
    rows=[dict(x) for x in c.execute('''select p.name,p.path,p.updated,p.config, count(f.id) as count,coalesce(sum(f.size),0) as bytes
      from projects p left join files f on p.name=f.project group by p.name order by p.name''')]
    for r in rows:
        meta=json.loads(r.pop('config'))
        r['version']=meta.get('version','Source')
        r['archive']=bool(meta.get('archive'))
        r['available']=Path(r['path']).is_dir()
    recent=[dict(x) for x in c.execute('select * from events order by id desc limit 2000')]
    return dict(projects=rows,jobs=recent,codex=usage(c),generated=time.time())
