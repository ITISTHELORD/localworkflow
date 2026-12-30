from pathlib import Path
import tempfile,unittest,time,sys,os,json,io
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import lw_activity as tr
class Test(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        for obj,n,val in [(tr,'DB',self.root/'temp.sqlite'),(tr,'INDEX',self.root/'index'),(tr,'BASE',self.root)]:
            p=patch.object(obj,n,val);p.start();self.addCleanup(p.stop)
        self.id='01234567-aaaa-4444-bbbb-222222222222'
        p=patch.dict(os.environ,{'CODEX_THREAD_ID':self.id,'LW_CHAT_ID':''});p.start();self.addCleanup(p.stop)
        tr.INDEX.write_text(json.dumps(dict(id=self.id,thread_name='<img src=x> history & examples')))
    def test_startup(self):
        tr.startup('chat',[])
        self.assertEqual(tr.chats(time.time())[0][0]['state'],'Checked')
    def test_actual(self):
        tr.finish(tr.begin('calls'),0,hit=1)
        tr.startup('chat',[])
        row=tr.chats(time.time())[0][0]
        self.assertEqual(row['state'],'Used')
        self.assertIn('1/1 cached',row['detail'])
        self.assertNotIn(self.id.encode(),tr.DB.read_bytes())
        self.assertNotIn(b'history',tr.DB.read_bytes())
    def test_escaped(self):
        tr.startup('chat',[])
        page=tr.decorate('<style></style><section id="pplx">')
        self.assertIn('&lt;img src=x&gt;',page)
        self.assertNotIn('<img src=x>',page)
    def test_running(self):
        t=tr.begin('test')
        self.assertEqual(tr.chats(time.time())[0][0]['state'],'Running')
        tr.finish(t,1)
        self.assertEqual(tr.chats(time.time())[0][0]['state'],'Review')
    def test_untracked(self):
        os.environ['CODEX_THREAD_ID']='missing'
        tr.finish(tr.begin('calls'),0)
        self.assertEqual(tr.chats(time.time()),([],1))
    def test_two(self):
        tr.finish(tr.begin('find'),0)
        os.environ['CODEX_THREAD_ID']=''
        os.environ['LW_CHAT_ID']=self.id.replace('4444','4445')
        tr.finish(tr.begin('compact'),0,raw=100,sent=10)
        r,n=tr.chats(time.time())
        self.assertEqual(len(r),2)
        self.assertTrue(any('90%' in x['detail'] for x in r))
        self.assertEqual(tr.chats(time.time()+86500),([],0))
    def test_hook(self):
        os.environ['CODEX_THREAD_ID']=''
        data=dict(hook_event_name='SessionStart',session_id=self.id)
        with patch.object(sys,'stdin',io.TextIOWrapper(io.BytesIO(json.dumps(data).encode()))):tr.startup('hook',[])
        self.assertEqual(tr.chats(time.time())[0][0]['state'],'Checked')
    def test_exclude(self):
        tr.run(lambda argv:0,['dashboard'])
        self.assertFalse(tr.DB.exists())
    def test_failed(self):
        tr.startup('chat',['catalog'])
        self.assertEqual(tr.chats(time.time())[0][0]['state'],'Review')
if __name__=='__main__':unittest.main()
