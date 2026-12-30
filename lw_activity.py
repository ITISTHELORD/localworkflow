"""Local chat receipts. No prompts, commands, results, paths, or titles in storage."""
import native5
import time,os,json,sys,hashlib,sqlite3,re,statistics,contextlib,ctypes,html,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BASE=ROOT/'local'
DB=BASE/'v4/chat-activity.sqlite'
INDEX=Path.home()/'.codex/session_index.jsonl'
OPS=set('brief resume changes calls structure test plan-tests pulse pulse-test watch issues resolve compare lint pester binlog bench auto start find read review docs ask draft repair check log build verify symbol refs context outline run compact recall refresh plan'.split())
LOOKUPS=('calls','structure','symbol','refs','context','outline')
def identify(value):
    if not isinstance(value,str) or not re.fullmatch(r'(?i)[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}',value):return ''
    return hashlib.sha256(value.lower().encode()).hexdigest()[:24]
def session():
    return identify(os.environ.get('CODEX_THREAD_ID')) or identify(os.environ.get('LW_CHAT_ID'))
def labels(keys):
    if not keys:return {}
    found={}
    try:
        if INDEX.is_symlink():return {}
        with INDEX.open('rb') as f:
            for line in f:
                try:
                    row=json.loads(line)
                    who=identify(row.get('id'))
                    if who in keys:
                        name=' '.join(str(row.get('thread_name') or '').split())
                        name=re.sub(r'https?://([^/?#\s]+)([^?#\s]*)[?#]\S+',r'\1\2',name)
                        name=re.sub(r'[\x00-\x1f\u202a-\u202e\u2066-\u2069]','',name)
                        if name:found[who]=name[:104]
                except (ValueError,TypeError,AttributeError):continue
    except OSError:pass
    return found
def connect():
    DB.parent.mkdir(exist_ok=True,parents=True)
    c=sqlite3.connect(DB,timeout=.3)
    c.execute('create table if not exists actions(id integer primary key,stamp real,chat text,op text,ms integer,rc integer,hit integer,pid integer,raw integer,sent integer)')
    c.execute('create table if not exists estimates(id integer primary key,saved_us integer)')
    return c
def begin(op,key=None):
    if op not in OPS and op!='startup':return
    who=session() if key is None else key
    rid=native5.request('begin',db=str(DB),chat=who,op=op)
    if rid:return rid,time.perf_counter(),op
    try:
        with contextlib.closing(connect()) as c,c:
            now=time.time()
            row=c.execute('insert into actions values(null,?,?,?,0,null,0,?,0,0)',(now,session() if key is None else key,op,os.getpid())).lastrowid
            if row%50==1:
                c.execute('delete from actions where stamp<?',(now-7*86400,))
                c.execute('delete from estimates where id not in (select id from actions)')
            return row,time.perf_counter(),op
    except Exception:return None
def finish(task,code,op=None,hit=0,raw=0,sent=0,saved_us=None):
    if not task:return
    try:
        i,t,initial=task
        used=native5.request('finish',db=str(DB),id=i,op=op if op in OPS else initial,ms=round(1000*(time.perf_counter()-t)),rc=int(code or 0),hit=int(hit),raw=raw,sent=sent,saved_us=saved_us)
        if used==1:return
        with contextlib.closing(connect()) as c,c:
            updated=c.execute('update actions set stamp=?,op=?,ms=?,rc=?,hit=?,raw=?,sent=? where id=? and pid=?',(time.time(),op if op in OPS else initial,round(1000*(time.perf_counter()-t)),int(code or 0),int(hit),raw,sent,i,os.getpid()))
            if updated.rowcount and not code and hit and saved_us is not None:
                c.execute('insert or replace into estimates values(?,?)',(i,int(saved_us)))
    except Exception:pass
details={}
def cache_sample(hit,compute_us,elapsed_us,baseline=0):
    """Count only the reusable stage. Never extrapolate across different tasks."""
    if isinstance(baseline,int) and baseline>0:details['raw']=baseline
    if hit and isinstance(compute_us,(float,int)) and 0<compute_us<86400000000:
        details['saved_us']=round(compute_us-elapsed_us)

def output_size(text):
    if details.get('raw',0):details['sent']=len(text.encode('utf-8'))

def time_label(us):
    v=abs(us)
    if not v:return '0 ms'
    if v<1000:return '<1 ms'
    if v<1000000:return f'{v/1000:.0f} ms'
    if v<60000000:return f'{v/1000000:.2f} s'
    return f'{v/60000000:,.1f} min'

def estimate(done):
    measured=[r for r in done if r['raw']>0]
    net=sum(r['raw']-r['sent'] for r in measured)
    tokens=round(net/4) if measured else None
    samples=[r['saved_us'] for r in done if r['saved_us'] is not None]
    us=sum(samples) if samples else None
    tok='Tokens —' if tokens is None else f'~{abs(tokens):,} tokens '+('saved' if tokens>=0 else 'extra')
    sec='Time —' if us is None else '~'+time_label(us)+(' saved' if us>=0 else ' slower')
    notes=f"{len(measured)} measured output{'' if len(measured)==1 else 's'} · {len(samples)} timed cache hit{'' if len(samples)==1 else 's'}"
    return dict(tokens=tokens,saved_us=us,tokenLabel=tok,timeLabel=sec,savings=tok+'     ·     '+sec,basis=notes)

def run(fn,args):
    if os.getenv('LW_INTERNAL_BENCH')=='1' or not args or args[0] not in OPS or '--help' in args:return fn(args)
    details.clear()
    task=begin(args[0]);rc=1
    try:
        rc=fn(args)
        return rc
    finally:finish(task,rc,**details)
def startup(mode,issues):
    try:
        who=session()
        if mode=='hook' and not who and not sys.stdin.isatty():
            event=json.loads(sys.stdin.buffer.read(65536))
            if event.get('hook_event_name')=='SessionStart':who=identify(event.get('session_id'))
        if who:finish(begin('startup',who),bool(issues))
    except Exception:pass
def alive(pid):
    k=ctypes.windll.kernel32
    k.OpenProcess.restype=ctypes.c_void_p
    h=k.OpenProcess(0x100000,False,pid)
    if not h:return False
    try:return k.WaitForSingleObject(ctypes.c_void_p(h),0)==258
    finally:k.CloseHandle(ctypes.c_void_p(h))
def rows(db,sql,*params):
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=.25)) as c:
        c.row_factory=sqlite3.Row
        return c.execute(sql,params).fetchall()
def chats(now):
    if not DB.exists():return [],0
    try:
        data=rows(DB,'select a.*,e.saved_us from actions a left join estimates e on a.id=e.id where stamp between ? and ? order by stamp desc,a.id desc',now-86400,now)
    except sqlite3.OperationalError as ex:
        if 'no such table: estimates' not in str(ex):raise
        data=rows(DB,'select *,null as saved_us from actions where stamp between ? and ? order by stamp desc,id desc',now-86400,now)
    groups={};anon=0
    for r in data:
        if r['rc'] is None and not alive(r['pid']):continue
        if not r['chat']:anon+=1;continue
        groups.setdefault(r['chat'],[]).append(r)
    names=labels(groups)
    result=[]
    for who,group in groups.items():
        started=next((x for x in group if x['op']=='startup'),None)
        jobs=[x for x in group if x['op']!='startup']
        running=next((x for x in jobs if x['rc'] is None),None)
        done=[x for x in jobs if x['rc']==0]
        recent=running or next(iter(jobs),started)
        status='Running' if running else 'Review' if recent['rc'] or (started and started['rc']) else 'Used' if done else 'Checked'
        title=names.get(who,'Unnamed chat')
        checks=[r for r in done if r['op'] in LOOKUPS]
        size=sum(r['raw'] for r in done)
        out=sum(r['sent'] for r in done)
        latency=round(statistics.median(r['ms'] for r in checks)) if checks else None
        stats=[f"{len(done)} successful" if jobs else 'Startup check only']
        if checks:stats.extend([f"{latency:,} ms median",f"{sum(x['hit'] for x in checks)}/{len(checks)} cached"])
        if size and all(x['op'] in ('run','compact') for x in done):stats.append(f"{(size-out)/size:.0%} smaller" if size>=out else f"{(out-size)/size:.0%} larger")
        if started and jobs:stats.append('Check failed' if started['rc'] else 'Check passed')
        stamp=datetime.datetime.fromtimestamp(recent['stamp']).strftime('%H:%M:%S')
        result.append(dict(name=title,tag=who[:6],state=status,op=recent['op'],stamp=stamp,detail='   ·   '.join(stats),sort=recent['stamp'],**estimate(done)))
    return sorted(result,key=lambda r:(r['state']=='Running',r['sort']),reverse=True),anon
def report():
    # The monitor uses the standard database relative to BASE.
    if DB != BASE/"v4/chat-activity.sqlite":return python_report()
    result=native5.request('report',base=str(BASE),index=str(INDEX),now=time.time())
    if result is not None and not result.get('warning'):return result
    return python_report()
def python_report():
    val=dict(chats=[],anonymous=0,speed='—',cache='—',saving='—',detail='No measured lookups',trim='No compressed output recorded',warning='')
    try:val['chats'],val['anonymous']=chats(time.time())
    except Exception:val['warning']='Could not read chat history'
    try:
        samples=rows(BASE/'catalog.sqlite',"""select stamp,ms,hit from activity4 where op in ('calls','structure') and rc=0
        union all select stamp,round(seconds*1000),cached from events where state='ok' and action in ('calls','structure','refs','symbol','outline','context')
        order by stamp desc limit 100""")
        if samples:
            t=sorted(x['ms'] for x in samples);n=len(t);hits=sum(x['hit'] for x in samples)
            val.update(speed=f'{statistics.median(t):,.0f} ms',cache=f'{hits/n:.0%}',detail=f'{hits} cache hits in {n} recent lookups   ·   p95 {t[(95*n-1)//100]:,.0f} ms')
    except Exception:val['detail']='Lookup statistics unavailable'
    try:
        n,raw,sent=rows(BASE/'trim.sqlite','select sum(n),sum(raw),sum(sent) from runs')[0]
        if raw:
            val.update(saving=f'{(raw-sent)/raw:.1%}',trim=f'{raw-sent:,} bytes saved over {n:,} outputs   ·   all time')
    except Exception:val['trim']='Output statistics unavailable'
    return val
def decorate(page):
    v=report()
    e=html.escape
    cards=''.join('<div><small>'+label+'</small><b>'+e(v[k])+'</b></div>' for k,label in [('speed','Median lookup'),('cache','Cache hits'),('saving','Output reduction')])
    lines=''.join('<tr><td>'+e(x['name'])+' <small> · '+x['tag']+'</small></td><td class="'+x['state']+'">'+x['state']+'</td><td>'+x['op']+' · '+x['stamp']+'</td><td class="est">'+e(x['tokenLabel'])+'<br>'+e(x['timeLabel'])+'</td><td>'+e(x['detail'])+'<br><small>'+e(x['basis'])+'</small></td></tr>' for x in v['chats'])
    table='<div class="tbl"><table><thead><tr><th>Chat</th><th>Status</th><th>Latest action</th><th>Est. savings</th><th>Results in this chat</th></tr></thead><tbody>'+lines+'</tbody></table></div>' if lines else '<p>No chat-linked checks or operations in the last 24 hours.</p>'
    box=f"""<section id="chatpulse"><div class="row"><h2>Workflow across chats</h2><span class="muted">Last 24 hours · local time</span></div>
    {table}<p>{e(v['warning'])} {v['anonymous']} operations without a chat ID. Checked means only a startup check was recorded. Used means a command succeeded.</p>
    <details><summary>How savings are estimated</summary>
    <p>Each chat covers the past 24 hours. Terminal output is compared with the uncompressed result. Selected C# lookups compare compact results with the same numbered source lines. Four UTF-8 bytes approximate one token. This measures output volume only.</p>
    <p>Timed cache hits compare retrieval with the original computation for that same cache entry. Slower hits reduce the total. These figures exclude chat response time, developer time and unrelated checks. A dash means no comparable sample. Repeated work counts each time.</p></details>
    <div class="pulse">{cards}</div><p>{e(v['detail'])}<br>{e(v['trim'])}</p></section>"""
    css=(ROOT/'monitor-dark.css').read_text(encoding='utf-8')
    return page.replace('</style>',css+'</style>',1).replace('<section id="pplx">',box+'<section id="pplx">',1)
