"""In-process v5 native bridge. Legacy code paths remain available on load failure."""
from pathlib import Path
import os,json,ctypes,subprocess as sp,threading,queue,sys
ROOT=Path(__file__).resolve().parent
DLL=ROOT/'activation/lw5.dll'
MON=ROOT/'activation/LocalWorkflowMonitor.exe'
api=None
if not os.environ.get('LW_V4_FALLBACK'):
    try:
        lib=ctypes.CDLL(str(DLL))
        lib.lw_json.argtypes=[ctypes.c_char_p]
        lib.lw_json.restype=ctypes.c_void_p
        lib.lw_free.argtypes=[ctypes.c_void_p]
        lib.lw_free.restype=None
        api=lib
    except (OSError,AttributeError):pass
def request(method,**data):
    if api is None:return
    try:
        raw=json.dumps(dict(method=method,**data),ensure_ascii=False,separators=(',',':')).encode()
        out=api.lw_json(raw)
        if not out:return
        try:return json.loads(ctypes.string_at(out))
        finally:api.lw_free(out)
    except (OSError,UnicodeError,TypeError,ValueError):return
def available():return request('version')==5
def health():
    return 'Rust v5 active' if available() else 'Rust v5 unavailable, Python fallback'
def watch(spec,key,tests,legacy):
    if not available() or not MON.exists():return sp.call(legacy,cwd=spec['path'])
    folders=[legacy[i+1] for i,v in enumerate(legacy) if v=='--watch']
    args=legacy[legacy.index('--')+1:]
    proc=sp.Popen([MON,'--watch',str(os.getpid()),*folders],cwd=spec['path'],stdin=sp.DEVNULL,stdout=sp.PIPE,creationflags=sp.CREATE_NO_WINDOW)
    pending=threading.Event()
    ready=threading.Event()
    def read():
        for line in proc.stdout:
            if line.strip()==b'READY':ready.set()
            elif line.strip()==b'CHANGE':pending.set()
    threading.Thread(target=read,daemon=True).start()
    try:
        if not ready.wait(12):
            if proc.poll() is None:proc.terminate()
            proc.wait()
            print('Native watch unavailable. Starting Watchexec.',flush=True)
            return sp.call(legacy,cwd=spec['path'])
        print('Rust watch ready.',flush=True)
        while proc.poll() is None:
            if pending.wait(.25):
                pending.clear()
                sp.run(args,cwd=spec['path'])
        return proc.returncode or 0
    except KeyboardInterrupt:return 0
    finally:
        if proc.poll() is None:proc.terminate()
        proc.wait()