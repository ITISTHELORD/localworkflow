"""LocalWorkflow v5. Startup checks never read a prompt, history or project files."""
from pathlib import Path
import sys,os,json,datetime as dt,sqlite3,html,tempfile,tomllib
HOME=Path.home()
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
HINT='Use LocalWorkflow v5 automatically for applicable local work. Follow the project instructions. Use the local flow.py router and check the revision before edits.'
def probe():
    problems=[]
    try:
        import flow,engine,lenses,v4,trim,native5
        if not native5.available() or not native5.MON.is_file():problems.append("Rust services")
        if engine.ROOT!=ROOT or 'calls' not in v4.COMMANDS:raise RuntimeError()
        a=flow.parser().parse_args(['auto','fixture','find calls to Example','--file','Example.cs'])
        if flow.route(a)!='calls':raise RuntimeError()
    except Exception:return ['router']
    if (ROOT/'runtime/python.exe').is_file():
        # A standalone installation can operate without a model, Codex or a
        # Desktop Commander configuration. Check optional adapters with status.
        if native5.request('count_o200k',texts=['hello world'])!=[2]:problems.append('tokenizer')
        return problems
    try:trim.checked_exe()
    except Exception:problems.append('Tokrim')
    try:
        if v4.tools_status().startswith('Missing'):problems.append('v4 tools')
        if 'unavailable' in lenses.status():problems.append('source tools')
        if not all(Path(engine.CFG[k]).is_file() for k in ('model','engine')):problems.append('local model files')
        if not (HOME/'.local/bin/rtk.exe').is_file():problems.append('RTK')
    except Exception:problems.append('local dependencies')
    try:
        db=sqlite3.connect((ROOT/'local/catalog.sqlite').as_uri()+'?mode=ro',uri=True,timeout=.25)
        try:db.execute('select name from projects limit 1').fetchone()
        finally:db.close()
    except Exception:problems.append('catalog')
    try:
        cfg=tomllib.loads((HOME/'.codex/config.toml').read_text(encoding='utf-8-sig'))['mcp_servers']['desktop_commander_self-hosted']
        if not cfg.get('enabled',True) or not all(Path(f).is_file() for f in [cfg['command'],cfg['args'][0]]):raise ValueError()
    except Exception:problems.append('Desktop Commander configuration')
    return problems
def message(problems):
    return 'LocalWorkflow v5 verified' if not problems else 'LocalWorkflow v5 needs attention: '+', '.join(problems)
def record(source,issues):
    row=dict(at=dt.datetime.now().astimezone().isoformat(timespec='seconds'),via=source,issues=issues)
    folder=ROOT/'local/v4'
    try:
        folder.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile('w',dir=folder,delete=False) as t:json.dump(row,t)
        os.replace(t.name,folder/('last-'+source+'.json'))
    except OSError:pass
    return row
def hook(issues):
    content=message(issues)+'. '+HINT
    if issues:content+=' Continue with available tools and disclose any relevant limitation.'
    return {'hookSpecificOutput':{'hookEventName':'SessionStart','additionalContext':content}}
def overview(issues,launch):
    import dashboard,catalog
    c=catalog.db()
    try:page=dashboard.generate(c)
    finally:c.close()
    rows=[]
    for src,label in [('hook','Codex session hook'),('chat','Chat check')]:
        p=ROOT/'local/v4'/('last-'+src+'.json')
        try:
            row=json.loads(p.read_bytes())
            rows.append(label+' • '+str(row['at'])+' • '+('Review' if row['issues'] else 'Passed'))
        except (ValueError,KeyError,OSError):pass
    now=dt.datetime.now().strftime('%d %b %Y, %H:%M:%S')
    card='<section><h2>'+html.escape(message(issues))+'</h2><p>Dashboard check • '+now+'</p><p>'+html.escape('    /    '.join(rows) or 'No previous chat check recorded.')+'</p></section>'
    body=page.read_text(encoding='utf-8').replace('<main>','<main>'+card,1)
    if card not in body:raise ValueError('Dashboard layout changed')
    dashboard.save(page,body)
    if launch:os.startfile(page)
    return page
def main(mode):
    try:issues=probe()
    except Exception:issues=['health check']
    if mode=='health':
        print(message(issues));return int(bool(issues))
    record(mode,issues)
    if mode in ('hook','chat'):
        try:
            import lw_activity
            lw_activity.startup(mode,issues)
        except Exception:pass
    if mode=='hook':
        print(json.dumps(hook(issues)))
        return 0
    if mode in ('open','preview'):
        try:
            page=overview(issues,mode=='open')
            if mode=='preview':print(page)
        except Exception:
            if mode=='open':
                import ctypes
                ctypes.windll.user32.MessageBoxW(0,'The dashboard could not refresh. Run LocalWorkflow status for details.','LocalWorkflow v5',48)
            else:raise
            return 1
    if sys.stdout:print(message(issues))
    return int(bool(issues))
if __name__=='__main__':
    mode=sys.argv[1] if len(sys.argv)==2 else 'chat'
    if mode not in ('hook','chat','open','preview','health'):raise SystemExit(2)
    sys.exit(main(mode))
