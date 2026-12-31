"""Run with py -3.14 -I -B test_flow.py. Uses local fixtures and mocked model calls."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import json, tempfile, unittest, datetime as dt, zipfile, time
from unittest.mock import patch
import catalog as cat, checks, flow, configure, engine, usage, dashboard

class Cases(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for mod in (cat,flow,checks,engine,dashboard):
            p=patch.object(mod,'STATE',self.root/'data')
            p.start();self.addCleanup(p.stop)
        self.c=cat.db()
        self.addCleanup(self.c.close)
        self.project=self.root/'a project'
        self.project.mkdir()
        self.file=self.project/'unit.py'
        self.file.write_text('def frame_budget(fps):\n    return fps/1000\n')
        self.key,self.spec=cat.project(self.c,str(self.project))
    def index(self):return cat.index(self.c,self.key,self.spec)
    def test_auto_project(self):
        self.assertEqual(self.index(),(1,1,0))
        self.assertEqual(self.index(),(1,0,0))
        self.assertEqual(cat.project(self.c,str(self.project))[0],self.key)
    def test_incremental(self):
        self.index()
        self.file.write_text('def fresh_name(value):\n    return value * 10\n')
        self.assertEqual(self.index(),(1,1,0))
        self.assertFalse(cat.ranked(self.c,self.key,'frame_budget'))
        self.assertEqual(cat.ranked(self.c,self.key,'fresh_name')[0][1],1)
        self.file.rename(self.project/'renamed.py')
        self.assertEqual(self.index(),(1,1,1))
    def test_filter(self):
        for path in ('.env','password.py','credentials.js','node_modules/dep.js','.git/fake.py','.ssh/auth.py','file.min.js','sub/secrets.txt','target/build.rs'):
            p=self.project/path;p.parent.mkdir(exist_ok=True,parents=True);p.write_text('important')
        self.assertEqual(self.index()[0],1)
    def test_scope(self):
        for name in (str(Path.home()),str(Path.home()/'.codex'),str(Path.home().anchor)):
            with self.assertRaises(ValueError):cat.project(self.c,name)
    def test_clean_home_without_codex(self):
        clean=self.root/'clean-home'
        clean.mkdir()
        with patch.object(Path,'home',return_value=clean):
            for name in (clean/'.codex',clean/'missing'):
                with self.assertRaisesRegex(ValueError,'existing local source directory'):
                    cat.project(self.c,str(name))
                self.assertFalse(name.exists())
            (clean/'.codex').mkdir()
            with self.assertRaisesRegex(ValueError,'specific source project'):
                cat.project(self.c,str(clean/'.codex'))
        # Reproduce different spellings of the same Windows path without
        # requiring short-name support, a junction or administrator rights.
        for child in ('container','Documents','.codex/inner'):
            (clean/child).mkdir()
        private=str(clean/'.codex/inner')
        self.c.execute('insert into projects(name,path,config) values(?,?,?)',
                       ('old-saved-alias',private,json.dumps({'path':private})))
        with patch.object(Path,'home',return_value=clean/'container'/'..'):
            for item in (str(clean),str(clean/'Documents'),str(clean/'.codex'),private,'old-saved-alias'):
                with self.subTest(path=item),self.assertRaisesRegex(ValueError,'specific source project'):
                    cat.project(self.c,item)
            self.assertEqual(cat.project(self.c,self.key)[0],self.key)
    def test_lookup_changed_source(self):
        self.index();data=cat.pick(self.c,self.key,'unit.py')
        self.file.write_text('different')
        with self.assertRaises(ValueError):cat.excerpt(data,1)
    def test_duplicate_files(self):
        (self.project/'src').mkdir();(self.project/'src/unit.py').write_text('pass')
        self.index()
        with self.assertRaises(ValueError):cat.pick(self.c,self.key,'unit.py')
        self.assertEqual(cat.pick(self.c,self.key,'src/unit.py')['size'],4)
    def test_archive(self):
        with zipfile.ZipFile(self.project/'src.zip','w') as z:
            z.writestr('../evil.js','BAD')
            z.writestr('abc.js','function hello(){}')
        rows=list(cat.files(self.spec|{'archive':'src.zip'}))
        self.assertEqual(len(rows),1)
        self.assertIn('hello',cat.read(rows[0][1]))
        self.assertFalse((self.root/'evil.js').exists())
    def test_routing(self):
        for task,mode in [('find frame_budget','find'),('explain helper','docs'),('review code','review'),('fix password flow','plan'),('publish everything','plan'),('fix helper','repair'),('check syntax','check'),('performance bottleneck','plan')]:
            a=flow.parser().parse_args(['auto',self.key,task,'--file','unit.py'])
            self.assertEqual(flow.route(a),mode)
    def test_no_model(self):
        with patch.object(flow,'infer',side_effect=AssertionError):
            a=flow.parser().parse_args(['auto',self.key,'Explain helper','--file','unit.py','--no-ai'])
            self.assertIn('Codex review',flow.execute(self.c,self.key,self.spec,a,{}))
    def test_secret(self):
        with self.assertRaises(ValueError):checks.safe('api_key = "sample-value-only"')
    def test_rollback(self):
        raw=b'@RTK.md\n'
        attached=configure.revised(raw,'attach')
        self.assertEqual(configure.revised(attached+b'\nnew','detach'),raw+b'\nnew')
        self.assertEqual(configure.revised(attached,'attach'),attached)
    def test_script_not_executed(self):
        target=self.root/'never-created'
        self.assertIn('compiled',checks.validate(f'open({str(target)!r},"w")','example.py'))
        self.assertFalse(target.exists())
    def test_repair_two_attempts(self):
        d=checks.job_dir();stats=[]
        with patch.object(checks,'infer',side_effect=[('def frame_budget(fps):\n return 1',{'may_be_partial':False}),
              ('def frame_budget(fps):\n return 1000/fps',{'may_be_partial':False})]):
            ok,rows=checks.runjob('correct','def frame_budget(fps): broken syntax!','unit.py',d,stats,cases=[[[50],20]])
            self.assertTrue(ok)
            self.assertEqual(len(rows),3)
            self.assertEqual(len(stats),2)
            self.assertIn('1000/fps',(d/'candidate.txt').read_text())
            self.assertIn('fps/1000',self.file.read_text())
    def test_bounded_failures(self):
        with patch.object(checks,'infer',return_value=('bad syntax !',{'may_be_partial':False})) as fn:
            path=checks.job_dir()
            ok,_=checks.runjob('draft','','file.py',path,[],tries=2)
            self.assertFalse(ok);self.assertEqual(fn.call_count,2);self.assertFalse((path/'candidate.txt').exists())
    def test_reject_unsafe_examples(self):
        for body in ["return __import__('os')","return f.__class__","return 2**1000","return open('x')"]:
            with self.assertRaises(ValueError):checks.examples('def f(a):\n '+body,[[[1],1]])
    def test_cache(self):
        model=self.root/'mock.gguf';model.write_text('x')
        a=flow.parser().parse_args(['docs',self.key,'help'])
        with patch.dict(engine.CFG,{'model':str(model),'engine':sys.executable}),patch.object(flow,'infer',return_value=('answer',{'device':'cpu','wall_s':1,'may_be_partial':False})) as fn:
            for body in ('same','same','changed'):flow.local_cached('task',body,a,dict(stats=[]))
            self.assertEqual(fn.call_count,2)
    def test_metric_integrity(self):
        usage.log(self.c,'p','read','tiny',100)
        event=self.c.execute('select * from events').fetchone()
        self.assertEqual(event['saved'],96)
        self.assertIsNone(self.c.execute("select 1 from events where project='tiny'").fetchone())
    def test_preserve_line_endings(self):
        for nl in ('\r\n','\n'):
            with self.subTest(nl=nl):
                before='def helper(fps):'+nl
                after=nl+'def other():'+nl+'    return 32'+nl
                d=checks.job_dir()
                with patch.object(checks,'infer',return_value=('return 1000/fps',{'may_be_partial':False})):
                    ok,_=checks.runjob('correct','    return fps/1000'+nl,'helper.py',d,[],force_draft=True,span=(2,2,before,after))
                self.assertTrue(ok)
                self.assertEqual((d/'candidate.txt').read_bytes(),(before+'    return 1000/fps'+nl+after).encode())
    def test_verify_batch(self):
        (self.project/'invalid.py').write_text('def not-valid')
        a=flow.parser().parse_args(['verify',self.key])
        res={}
        self.assertIn('1/2',flow.execute(self.c,self.key,self.spec,a,res))
        self.assertEqual(res['state'],'needs review')
    def test_usage_off_ignores_import(self):
        with patch.dict(usage.CFG, {'codex_usage': False}), patch.object(usage,'ingest') as read:
            self.assertIsNone(usage.usage(self.c, self.root/'empty'))
            read.assert_not_called()

    def test_missing_model_exits_before_inference(self):
        a=flow.parser().parse_args(['docs',self.key,'help'])
        with patch.dict(engine.CFG, {'model':str(self.root/'not-configured.gguf'),'engine':sys.executable}),patch.object(flow,'infer') as run:
            with self.assertRaisesRegex(ValueError,'settings.json'):
                flow.local_cached('test','sample',a,dict(stats=[]))
            run.assert_not_called()

    @patch.dict(usage.CFG, {'codex_usage': True})
    def test_usage_incremental(self):
        folder=self.root/'sessions'
        now=dt.datetime.now(dt.timezone.utc)
        loc=folder/now.strftime('%Y/%m/%d')
        loc.mkdir(parents=True)
        data={'type':'event_msg','timestamp':now.isoformat(),'payload':{'type':'token_count','info':{'last_token_usage':{'input_tokens':22,'cached_input_tokens':12,'output_tokens':7},'total_token_usage':{'total_tokens':29}}}}
        f=loc/'mock.jsonl'
        f.write_text('{"type":"message","text":"private"}\n'+json.dumps(data)+'\n'+json.dumps(data)+'\n')
        for _ in range(2):
            u=usage.usage(self.c,folder)
            self.assertEqual(u['days'][-1]['events'],1)
            self.assertEqual(u['days'][-1]['inp'],22)
            self.assertNotIn('private',str(u))
    def test_dashboard_syntax(self):
        html=(engine.ROOT/'dashboard.html').read_text(encoding='utf-8-sig')
        code=html.split('<script>')[-1].split('</script>')[0]
        self.assertIn('Node syntax passed',checks.validate(code,'dashboard.js'))
    def test_html_safe(self):
        with patch.object(usage,'report',return_value={'text':'</script><img src=x>'}):
            self.assertNotIn('<img src=x>',dashboard.generate(self.c).read_text(encoding='utf-8'))

if __name__=='__main__':unittest.main()
