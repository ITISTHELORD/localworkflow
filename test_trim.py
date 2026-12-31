import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import os, time, unittest, tempfile, subprocess, io
from unittest.mock import patch
import trim,flow,configure

RUST='running 100 tests\n'+''.join(f'test mod::item_{i} ... ok\n' for i in range(100))+'test result: ok. 100 passed; 0 failed; 0 ignored\n'
LONG=''.join(f'Assets/Levels/Example{i}.cs\n' for i in range(1100))
class Cases(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        p=patch.object(trim,'STATE',self.root)
        p.start()
        self.addCleanup(p.stop)
    @unittest.skipUnless(trim.EXE.exists() or trim.EXE.is_symlink(), 'Optional Tokrim is absent')
    def test_hash_version(self):
        p=subprocess.check_output([trim.checked_exe(),'--version'])
        self.assertIn(b'1.27.0',p)
    @unittest.skipUnless(trim.EXE.exists() or trim.EXE.is_symlink(), 'Optional Tokrim is absent')
    def test_ledger_and_restore(self):
        data=RUST.replace('\n','\r\n').encode('utf-16')
        s=trim.deliver(data,'log')
        self.assertIn('100 passed',s)
        token=s.split('recall ')[1][:16]
        self.assertEqual((self.root/'raw-v3'/(token+'.raw')).read_bytes(),data)
        with patch.object(trim,'output') as result:
            flow.main(['recall',token,'--match','item_66'])
            self.assertIn('item_66',result.call_args.args[0])
        self.assertGreater(trim.summary(7)['cut'],80)
    def test_restore_deleted_signal(self):
        s='warning CS9999: ABC\n --> src/abc.rs:412:15\n# pass 5\n'
        self.assertIn(s,trim.guard(s,'unrelated\n'))
    @unittest.skipUnless(trim.EXE.exists() or trim.EXE.is_symlink(), 'Optional Tokrim is absent')
    def test_tokrim_used(self):
        raw=LONG+'warning CS6099: verify\n'+LONG
        s,method=trim.reduce_text(raw,'log')
        self.assertEqual(method,'Tokrim')
        self.assertIn('warning CS6099: verify',s)
        self.assertNotIn('.raw]',s)
        self.assertLess(len(s),len(raw)//3)
    @unittest.skipUnless(trim.EXE.exists() or trim.EXE.is_symlink(), 'Optional Tokrim is absent')
    def test_list_partial(self):
        s,method=trim.reduce_text(LONG,'list')
        self.assertIn('of 1100 rows',s)
        self.assertTrue(set(s.splitlines()[1:]).issubset(LONG.splitlines()))
    @unittest.skipUnless(trim.EXE.exists() or trim.EXE.is_symlink(), 'Optional Tokrim is absent')
    def test_tap(self):
        s='TAP version 13\n'+''.join(f'# PASS example case {i}\n' for i in range(80))+'# tests 80\n# pass 80\n# fail 0\n'
        out=trim.reduce_text(s)[0]
        self.assertIn('# pass 80',out)
        self.assertNotIn('example case',out)
    def test_failed_checks(self):
        for suffix in ('error[E0499]: detail','not ok 3 - name','test result: FAILED','Traceback (most recent call last):','FAIL fixture','# fail 3'):
            self.assertEqual(trim.reduce_text(RUST+suffix)[0],RUST+suffix)
    def test_exit_and_stderr(self):
        with patch.object(trim,'output') as writer:
            rc=flow.main(['run','--',sys.executable,'-I','-c',"import sys;print('out');print('err',file=sys.stderr);sys.exit(37)"])
            self.assertEqual(rc,37)
            self.assertIn('err',writer.call_args.args[0])
            self.assertIn('out',writer.call_args.args[0])
    def test_private(self):
        for field in ('Authorization: Bearer abcdef1234','password=abcdef12345','"token":"abcdefghijk"','Cookie: example','-----BEGIN OPENSSH PRIVATE KEY-----'):
            with self.assertRaises(ValueError):trim.deliver((RUST+field).encode(),'log')
        self.assertFalse(list(self.root.rglob('*.raw')))
    def test_shape(self):
        import json
        for s in ('short',json.dumps({'data':LONG}),json.dumps(['array',LONG]),'[LW3 x]'+RUST,'[tkr: saved]'+RUST):
            self.assertEqual(trim.reduce_text(s)[0],s)
        with self.assertRaises(ValueError):trim.deliver(b'ab\0','log')
    def test_clean_checkout_progress_only(self):
        with patch.object(trim,'EXE',self.root/'not-installed.exe'):
            for text,kind in [(LONG,'list'),(LONG+'warning: read this\n','log')]:
                self.assertEqual(trim.reduce_text(text,kind),(text,'original'))
                self.assertEqual(trim.deliver(text.encode(),kind),text)
            self.assertFalse(list(self.root.rglob('*.raw')))
            result=trim.deliver(RUST.encode(),'log')
            self.assertIn('100 passed',result)
            self.assertIn('progress | recall ',result)
            self.assertNotIn('mod::item_42',result)
    def test_unverified_formatter_not_executed(self):
        fake=self.root/'fake.exe'
        fake.write_bytes(b'fixture')
        with patch.object(trim,'EXE',fake),patch.object(subprocess,'run') as invoke:
            with self.assertRaises(OSError):
                trim.checked_exe()
            self.assertEqual(trim.reduce_text(RUST),(RUST,'fallback'))
            invoke.assert_not_called()
    def test_restore_with_controlled_formatter(self):
        raw=RUST.encode('utf-16')
        with patch.object(trim,'tokrim',side_effect=lambda text,kind:text):
            result=trim.deliver(raw,'log')
        self.assertIn('100 passed',result)
        self.assertIn('recall ',result)
        tag=result.split('recall ')[-1][:16]
        self.assertEqual((self.root/'raw-v3'/(tag+'.raw')).read_bytes(),raw)
        with patch.object(trim,'output') as printer:
            flow.main(['recall',tag,'--match','item_66'])
            self.assertIn('item_66',printer.call_args.args[0])
    def test_errors_fallback(self):
        for e in (OSError(),subprocess.TimeoutExpired('tkr',1),ValueError()):
            with patch.object(trim,'tokrim',side_effect=e):
                self.assertEqual(trim.reduce_text(RUST),(RUST,'fallback'))
        with patch.object(trim,'clean',side_effect=OSError()):
            self.assertEqual(trim.deliver(RUST.encode(),'log'),RUST)
    def test_raw(self):
        with patch.dict(os.environ,LW_RAW='1'):
            self.assertEqual(trim.deliver(RUST.encode(),'log'),RUST)
        self.assertEqual(trim.deliver(RUST.encode(),'log',13),RUST)
    def test_expire(self):
        p=trim.clean()/('a'*16+'.raw')
        p.write_bytes(b'old')
        q=p.with_name('unrelated.raw')
        q.write_bytes(b'stay')
        for f in (p,q):os.utime(f,(time.time()-90000,)*2)
        trim.clean()
        self.assertFalse(p.exists())
        self.assertTrue(q.exists())
    def test_bad_path(self):
        for part in ('../bad','missing','1234567812345678'):
            with self.assertRaises(ValueError):trim.cli(['recall',part])
    def test_no_stack(self):
        for name in ('rtk','tkr','cmd.exe'):
            with self.assertRaises(ValueError):trim.run_command([name],'log')
    def test_no_v2_double_attach(self):
        with self.assertRaises(ValueError):configure.revised(b'<!-- LocalWorkflow v2 -->','attach')
    def test_bad_digest(self):
        marker=self.root/'formatter.exe'
        marker.write_text('fixture')
        with patch.object(trim,'EXE',marker),patch.object(trim,'DIGEST','unexpected'):
            self.assertEqual(trim.reduce_text(RUST),(RUST,'fallback'))
if __name__=='__main__':unittest.main()
