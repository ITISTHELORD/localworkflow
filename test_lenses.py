import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import unittest,tempfile,json
from unittest.mock import patch
import catalog,flow,lenses,configure

class Lookups(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for mod in (catalog,lenses):
            obj=patch.object(mod,'STATE',self.root/'local')
            obj.start()
            self.addCleanup(obj.stop)
        self.c=catalog.db()
        self.addCleanup(self.c.close)
        self.p=self.root/'fixture'
        self.p.mkdir()
        self.src=self.p/'Unit.cs'
        self.src.write_text('class Unit {\n public void Example() { }\n void Call() { Example(); }\n}\n')
        self.key,self.spec=catalog.project(self.c,str(self.p))
    def runone(self,*args):
        a=flow.parser().parse_args([args[0],self.key,*args[1:],'--file','Unit.cs'])
        return flow.execute(self.c,self.key,self.spec,a,{})
    def test_auto(self):
        for phrase,want in [('list methods','outline'),('refs Example','refs'),('symbol Example','symbol'),('context two words','context'),('context password','plan'),('find Example','find')]:
            a=flow.parser().parse_args(['auto',self.key,phrase,'--file','Unit.cs'])
            self.assertEqual(flow.route(a),want)
    def test_literal_is_not_code(self):
        with patch.object(lenses,'invoke',return_value='selected-source #0: L2: invented content\nL3: Call()'):
            s=self.runone('context','Example')
            self.assertNotIn('invented',s)
            self.assertIn('void Example()',s)
    def test_context_miss(self):
        with patch.object(lenses,'invoke',return_value='L500: bogus'):
            with self.assertRaises(ValueError):self.runone('context','bogus')
    def test_phrase_recovery(self):
        with patch.object(lenses,'invoke',return_value='no matches'):
            s=self.runone('context','void Example','--lines','1')
            self.assertIn('literal recovery',s)
            self.assertIn('2 public void Example',s)
    def test_outlines(self):
        with patch.object(lenses,'invoke',return_value={'code':'public void Example()\npublic void Example()\npublic void Fake()'}):
            s=self.runone('auto','list methods')
            self.assertEqual(s.count('Example'),1)
            self.assertNotIn('Fake',s)
    def test_tuple(self):
        m=lenses.METHOD.match('public IReadOnlyList<(int count, string title)> Items()')
        self.assertEqual(m[1],'Items')
    def test_cache(self):
        with patch.object(lenses,'invoke',return_value=[dict(start=2,end=2,refs=[])]) as mock:
            self.runone('symbol','Example')
            self.runone('auto','symbol Example')
            self.assertEqual(mock.call_count,1)
            self.runone('symbol','Example','--fresh')
            self.src.write_text(self.src.read_text()+'// update\n')
            self.runone('symbol','Example')
            self.assertEqual(mock.call_count,3)
            for f in (lenses.STATE/'lens-cache').glob('*.json'):
                self.assertNotIn('Example',f.read_text())
    def test_references(self):
        (self.p/'Helper.cs').write_text('void Another() { Example(); }')
        with patch.object(lenses,'invoke',return_value=[dict(start=2,end=2,refs=[[0,3],[1,1]])]):
            s=self.runone('refs','Example','--also','Helper.cs')
            self.assertIn('Helper.cs:1',s)
            self.assertIn('2 resolved references',s)
    def test_secret(self):
        self.src.write_text('password=example_only_fake')
        with patch.object(lenses,'invoke') as call:
            with self.assertRaises(ValueError):self.runone('outline')
            call.assert_not_called()
    def test_wrong_path(self):
        with self.assertRaises(ValueError):self.runone('refs','Example','--also','../Other.cs')
        with self.assertRaises(ValueError):self.runone('refs','Example','--also','Unit.cs')
    def test_stale(self):
        def modify(*args):
            self.src.write_text('class Different {}')
            return [dict(start=2,end=2,refs=[])]
        with patch.object(lenses,'invoke',side_effect=modify):
            with self.assertRaises(ValueError):self.runone('symbol','Example')
    def test_no_injection(self):
        with self.assertRaises(ValueError):self.runone('symbol','Example;invalid')
    def test_missing_dependencies(self):
        with patch.object(lenses,'DEPS',self.root/'missing'):
            with self.assertRaises(ValueError):self.runone('outline')
    def test_status_under_pressure(self):
        import contextlib,io
        out=io.StringIO()
        with patch.object(flow,'available',return_value={'ram':1,'vram':0,'busy':100,'veyra':False}),contextlib.redirect_stdout(out):
            self.assertEqual(flow.command(self.c,flow.parser().parse_args(['status'])),0)
        self.assertIn('Qwen paused',out.getvalue())
        self.assertIn('Serena',out.getvalue())
if __name__=='__main__':unittest.main()
