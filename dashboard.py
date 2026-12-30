from pathlib import Path
import sys, os, json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import catalog, usage
from engine import STATE, ROOT, save, CFG

def generate(c):
    content=usage.report(c)
    import v4
    content['runs4']=v4.history(c,n=120)
    content['sources']=[dict(r) for r in c.execute("""select action,count(*) runs,sum(cached) hits,sum(sent) sent
        from events where state='ok' and action in ('refs','symbol','outline','context') group by action""")]
    import trim, sqlite3
    try:content['trim']=trim.summary()
    except (OSError,sqlite3.Error):content['trim']=None
    data=json.dumps(content,ensure_ascii=True,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    html=(ROOT/'dashboard.html').read_text(encoding='utf-8-sig').replace('%%PAYLOAD%%',data)
    try:
        import lw_activity
        html=lw_activity.decorate(html)
    except (OSError,ValueError,sqlite3.Error,ImportError):pass
    report=STATE/'Overview.html' 
    save(report,html)
    return report

if __name__=='__main__':
    try:
        path=generate(catalog.db())
        if '--save-only' not in sys.argv:os.startfile(path)
        else:print(path)
    except Exception as e:
        if sys.stderr is None:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0,str(e),'LocalWorkflow',16)
        else:raise
