import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import unittest,json,time,tempfile,argparse
from unittest.mock import patch
import v4,flow,catalog,configure,v4source as src,v4qa as qa

class TestV4(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p=Path(tmp.name)
        for mod in (catalog,src):
            m=patch.object(mod,'STATE',self.p/'local')
            m.start()
            self.addCleanup(m.stop)
        self.c=catalog.db()
        self.addCleanup(self.c.close)
        d=self.p/'fixture4'
        d.mkdir()
        self.f=d/'Unit.cs'
        self.f.write_text('class A {\n void One(){ One(); a.One(); a.One<int>(); e+=One; /* One(); */ }\n}')
        self.key,self.spec=catalog.project(self.c,str(d))
        catalog.index(self.c,self.key,self.spec)
        v4.tables(self.c)
    def test_missing_csharp_parser(self):
        with patch.dict(sys.modules,{'tree_sitter':None,'tree_sitter_c_sharp':None}):
            with self.assertRaisesRegex(ValueError,'tree-sitter-c-sharp'):
                src.lookup(self.c,self.key,'calls','One',[],fresh=True)
    def test_missing_structure_command(self):
        with patch.object(src,'KITS',self.p/'empty'):
            with self.assertRaisesRegex(ValueError,'ast-grep.exe'):
                src.lookup(self.c,self.key,'structure','a.One()', ['Unit.cs'],fresh=True)
    def test_calls(self):
        from importlib.util import find_spec
        code=src.ROOT/'integrations/v31/code'
        with patch.object(sys,'path',[str(code),*sys.path]):
            if not all(find_spec(m) for m in ['tree_sitter','tree_sitter_c_sharp']):
                self.skipTest('Optional Tree-sitter C# parser is absent')
        msg,hit=src.lookup(self.c,self.key,'calls','One',[])
        self.assertIn('3 calls',msg)
        self.assertFalse(hit)
        self.assertTrue(src.lookup(self.c,self.key,'calls','One',[])[1])
    @unittest.skipUnless((src.KITS/'ast-grep.exe').exists(), 'Optional ast-grep is absent')
    def test_structure(self):
        self.assertIn('1 structural hits',src.lookup(self.c,self.key,'structure','a.One()', ['Unit.cs'])[0])
    def test_watch_queue(self):
        cmd=v4.watch_args(self.spec,self.key,False)
        self.assertIn('--on-busy-update=queue',cmd)
        self.assertIn('--postpone',cmd)
        self.assertNotIn('--tests',cmd)
    def test_revision(self):
        with self.assertRaises(ValueError):src.unity_manifest({'pinned4':self.f,'checksum':'bad'})
    def test_delta(self):
        self.assertEqual(src.delta({'a':1,'b':2},{'a':2,'c':3}),{'a':'modified','b':'removed','c':'added'})
    def test_snapshot(self):
        src.snapshot(self.c,self.key,self.spec,accept=True,note='here')
        self.f.write_text('class A {}')
        catalog.index(self.c,self.key,self.spec)
        doc,updates,last=src.snapshot(self.c,self.key,self.spec)
        self.assertEqual(doc['note'],'here')
        self.assertEqual(updates,{'Unit.cs':'modified'})
        self.assertNotEqual(doc['identity'],last['identity'])
    def test_gate(self):
        self.assertFalse(v4.admission('test',{'ram':300}))
        self.assertFalse(v4.admission('test',{'ram':4000},True))
        self.assertTrue(v4.admission('test',{'ram':4000}))
    def test_unconfigured_test_job_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'verify'):
            v4.test_job('Sample',{},[])
    def test_router(self):
        for phrase,want in [('calls One','calls'),('refs One','refs'),('pattern One()','structure'),('find password','plan')]:
            self.assertEqual(flow.route(flow.parser().parse_args(['auto',self.key,phrase,'--file','Unit.cs'])),want)
    def test_fixes(self):
        p=self.p/'test.log'
        p.write_text('error CS1122: Bad input\n'*2)
        self.assertIn('2 diagnostics in 1 groups',v4.diagnostics(self.c,self.key,p))
        issue=self.c.execute('select fingerprint from issues4').fetchone()[0]
        a=argparse.Namespace(note='Corrected input',run=1,issue=issue)
        self.c.execute("insert into activity4 values(1,?,?,'rev','test',1,1,0,0)",(time.time(),self.key))
        with self.assertRaises(ValueError):v4.resolution(self.c,self.key,a,'other')
        v4.resolution(self.c,self.key,a,'rev')
        self.assertIn('previous fix #1',v4.diagnostics(self.c,self.key,p))
    def test_flags(self):
        a,b=self.p/'old.csv',self.p/'new.csv'
        hdr='scenario,resolution,fps,avg\n'
        a.write_text(hdr+'walk,1080p,60,10\n')
        b.write_text(hdr+'walk,1080p,55,11\n')
        self.assertEqual(qa.compare(a,b)['flags'],2)
        self.assertEqual(qa.compare(a,a)['flags'],0)
        b.write_text(hdr+'walk,4k,55,11\n')
        self.assertFalse(qa.compare(a,b)['metrics'])
    def test_attach(self):
        with self.assertRaises(ValueError):configure.revised(b'<!-- LocalWorkflow v3 -->','attach')
if __name__=='__main__':unittest.main()
