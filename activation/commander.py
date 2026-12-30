"""Manual local console for the existing Desktop Commander stdio server."""
import os,subprocess,sys,threading,queue,json,ctypes,tomllib,re
from pathlib import Path
HOME=Path.home()
class Connection:
    def __init__(self):
        cfg=tomllib.loads((HOME/'.codex/config.toml').read_text(encoding='utf-8-sig'))['mcp_servers']['desktop_commander_self-hosted']
        if not cfg.get('enabled',True):raise ValueError('Disabled')
        node=Path(cfg['command'])
        entry=Path(cfg['args'][0])
        if node!=Path(os.environ['ProgramFiles'])/'nodejs/node.exe' or not node.is_file():raise ValueError('Node path changed')
        if not entry.is_file() or entry.parts[-4:]!=('@wonderwhy-er','desktop-commander','dist','index.js'):raise ValueError('Server path changed')
        self.p=subprocess.Popen([node,entry,'--no-onboarding'],cwd=cfg['cwd'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        self.n=0
        self.q=queue.Queue()
        threading.Thread(target=self.read,daemon=True).start()
    def read(self):
        try:
            for line in self.p.stdout:
                try:obj=json.loads(line)
                except ValueError:continue
                if isinstance(obj,dict) and 'id' in obj:self.q.put(obj)
        finally:self.q.put(None)
    def rpc(self,method,params,notify=False):
        self.n+=1
        data=dict(jsonrpc='2.0',method=method,params=params)
        if not notify:data['id']=self.n
        self.p.stdin.write((json.dumps(data)+'\n').encode())
        self.p.stdin.flush()
        if notify:return
        while True:
            msg=self.q.get(timeout=25)
            if msg is None:raise ConnectionError()
            if msg.get('id')!=self.n:continue
            if 'error' in msg:raise ValueError('Server error')
            return msg['result']
    def init(self):
        info=self.rpc('initialize',dict(protocolVersion='2025-03-26',capabilities={},clientInfo=dict(name='Local-Desktop-Commander-Console',version='1.0')))
        self.rpc('notifications/initialized',{},True)
        self.tools=sorted(x['name'] for x in self.rpc('tools/list',{})['tools'])
        if 'start_process' not in self.tools:raise RuntimeError('No command tool')
        print('Desktop Commander  |  Connected locally  |  '+str(len(self.tools))+' tools')
        return info
    def execute(self,command):
        data=self.rpc('tools/call',dict(name='start_process',arguments=dict(command=command,shell='powershell.exe',timeout_ms=6000)))
        return '\n'.join(c['text'] for c in data['content'] if c.get('type')=='text')
    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=3)
        except (OSError,subprocess.TimeoutExpired):
            if self.p.poll() is None:self.p.terminate()
            self.p.wait(timeout=5)
def main(test):
    ctypes.windll.kernel32.SetConsoleTitleW('Desktop Commander | Local')
    print('Connecting to your self-hosted Desktop Commander...')
    link=Connection()
    try:
        link.init()
        if test:
            msg=link.execute('Get-Location | Select-Object -ExpandProperty Path')
            if str(HOME).lower() not in msg.lower():raise RuntimeError('Working directory probe failed')
            print('PowerShell probe passed')
            return
        print('\nEnter a short PowerShell command to run it on this PC.')
        print('Each command starts a new process. Use full paths. Long jobs can outlive the window.')
        print('  :tools   List available tools\n  :shell   Open a persistent PowerShell window\n  :exit    Disconnect this console\n')
        while True:
            cmd=input('Local > ').strip()
            if not cmd:continue
            if cmd.lower() in (':exit','exit','quit'):break
            if cmd==':shell':
                subprocess.Popen([Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NoExit'],cwd=HOME,creationflags=subprocess.CREATE_NEW_CONSOLE)
            elif cmd==':tools':print('\n'.join(link.tools))
            elif cmd.startswith(':'):print('Use :tools, :shell or :exit.')
            else:print(re.sub(r'\x1b\[[0-9;]*[a-zA-Z]','',link.execute(cmd)))
    finally:link.close()
if __name__=='__main__':
    test=sys.argv[1:]==['--test']
    try:main(test)
    except (EOFError,KeyboardInterrupt):pass
    except Exception as error:
        if test:raise
        print('Check the self-hosted Desktop Commander configuration and Node installation. Error:',type(error).__name__)
        input('Press Enter to close.')
