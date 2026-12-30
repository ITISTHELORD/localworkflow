from pathlib import Path
import tempfile,json,os,sys,sqlite3,time,unittest,contextlib
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import lw_activity as tr
class Savings(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        for obj,n,val in [(tr,'DB',self.root/'temp.sqlite'),(tr,'INDEX',self.root/'index'),(tr,'BASE',self.root)]:
            p=patch.object(obj,n,val);p.start();self.addCleanup(p.stop)
        self.id='01234567-aaaa-4444-bbbb-222222222222'
        p=patch.dict(os.environ,{'CODEX_THREAD_ID':self.id,'LW_CHAT_ID':''});p.start();self.addCleanup(p.stop)
    def row(self):return tr.chats(time.time())[0][0]
    def test_old_log(self):
        with contextlib.closing(sqlite3.connect(tr.DB)) as c,c:
            c.execute('create table actions(id integer primary key,stamp real,chat text,op text,ms integer,rc integer,hit integer,pid integer,raw integer,sent integer)')
            c.execute("insert into actions values(1,?,?,'compact',100,0,0,0,600,200)",(time.time(),tr.session()))
        self.assertEqual(self.row()['tokens'],100)
        self.assertIsNone(self.row()['saved_us'])
        tr.startup('chat',[])
        self.assertEqual(self.row()['tokens'],100)
    def test_no_fake_credit(self):
        tr.startup('chat',[])
        tr.finish(tr.begin('calls'),0,hit=1)
        tr.finish(tr.begin('run'),1,raw=1000,sent=10)
        self.assertEqual(self.row()['savings'],'Tokens —     ·     Time —')
    def task(self,hit,us,elapsed):
        def do(args):
            tr.cache_sample(hit,us,elapsed,201)
            tr.output_size('Z'*41)
            tr.details.update(hit=hit)
            return 0
        tr.run(do,['calls'])
    def test_cold_and_warm(self):
        self.task(0,200000,200000)
        self.assertIsNone(self.row()['saved_us'])
        self.task(1,200000,1000)
        self.assertEqual(self.row()['tokens'],80)
        self.assertEqual(self.row()['saved_us'],199000)
        self.assertIn('~199 ms saved',self.row()['savings'])
    def test_net(self):
        self.task(1,1000,4000)
        tr.finish(tr.begin('run'),0,raw=100,sent=400)
        self.assertEqual(self.row()['tokens'],-35)
        self.assertEqual(self.row()['saved_us'],-3000)
        self.assertIn('slower',self.row()['savings'])
        self.assertIn('extra',self.row()['savings'])
    def test_unmatched(self):
        self.task(1,None,1000)
        self.assertIsNone(self.row()['saved_us'])
    def test_bench(self):
        with patch.dict(os.environ,{'LW_INTERNAL_BENCH':'1'}):self.task(1,3000,500)
        self.assertFalse(tr.DB.exists())
    def test_isolation(self):
        self.task(1,90000,5000)
        os.environ['CODEX_THREAD_ID']=self.id.replace('4444','4445')
        tr.finish(tr.begin('compact'),0,raw=500,sent=100)
        groups,_=tr.chats(time.time())
        self.assertEqual(set((x['tokens'],x['saved_us']) for x in groups),{(100,None),(40,85000)})
    def test_dashboard(self):
        self.task(1,2500000,500000)
        val=tr.decorate('<style></style><section id="pplx">')
        for s in ('~40 tokens saved','~2.00 s saved','1 timed cache hit','Est. savings'):self.assertIn(s,val)
if __name__=='__main__':unittest.main()
