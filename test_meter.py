import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_guide
import demo
import flow
import meter
import native5
import trim
import usage


class Measurement(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(trim, 'STATE', self.root))
        self.enterContext(patch.object(trim, 'EXE', self.root/'missing.exe'))
        self.enterContext(patch.dict(os.environ, {'LW_COUNT_TOKENS': '0', 'LW_RAW': '0'}))
        self.enterContext(patch.dict(meter.CFG, {'measure_tokens': False}))
        self.raw = next(demo.cases())[1]

    def test_existing_ledgers_do_not_invent_token_counts(self):
        with contextlib.closing(trim.ledger()) as db, db:
            db.execute("INSERT INTO runs VALUES(date('now'),'Tokrim',20,50000,40)")
        data = trim.summary()
        self.assertEqual(data['runs'], 20)
        self.assertEqual(data['tokens']['pairs'], 0)
        self.assertIsNone(data['tokens']['net'])

    def test_scoped_counter_reads_latest_snapshot_once(self):
        thread='01234567-aaaa-bbbb-cccc-123456789012'
        folder=self.root/'sessions'/'2026'/'12'/'31'
        folder.mkdir(parents=True)
        path=folder/f'rollout-check-{thread}.jsonl'
        def line(second,value):
            total=dict(input_tokens=value,cached_input_tokens=5,output_tokens=9,total_tokens=value+9)
            return json.dumps(dict(timestamp=f'2026-12-31T12:00:{second:02d}Z',type='event_msg',
                              payload=dict(type='token_count',info=dict(total_token_usage=total))))+'\n'
        path.write_text('{"type":"message","text":"hidden"}\n'+line(8,10)*3+line(9,30)+line(10,2)+line(11,75)[:-1])
        (folder/f'rollout-other-{thread.replace("aaaa","dddd")}.jsonl').write_text(line(11,500))
        with patch.dict(os.environ, {'CODEX_THREAD_ID':thread,'CODEX_HOME':str(self.root)}):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(flow.main(['usage','--current-chat','--json']),0)
        result=json.loads(out.getvalue())
        self.assertEqual((result['total_tokens'],result['uncached_input_tokens']),(39,25))
        self.assertNotIn(thread,out.getvalue())
        self.assertNotIn('hidden',out.getvalue())
        self.assertFalse(list(self.root.rglob('*.sqlite')))

    def test_scoped_counter_fails_closed(self):
        for value in ('*','', '../unsafe','00000000-0000-0000-0000-000000000000'):
            with patch.dict(os.environ,{'CODEX_THREAD_ID':value}),self.assertRaises(ValueError):
                usage.current_counts(self.root)

    def test_disabled_has_no_tokenization_cost(self):
        with patch.object(meter, 'counts') as count:
            trim.deliver(self.raw.encode(), 'log')
            count.assert_not_called()
        self.assertEqual(trim.summary()['tokens']['pairs'], 0)

    def test_incomplete_measurement_suppresses_total(self):
        with patch.object(meter, 'counts', return_value=None):
            output = trim.deliver(self.raw.encode(), 'log', measure=True)
        self.assertIn('warning:', output)
        data = trim.summary()['tokens']
        self.assertEqual((data['net'], data['missed']), (None, 1))

    def test_token_count_validation(self):
        for bad in (None, False, '9', [], [True], [-1], [1,2], [1.0]):
            with patch.object(native5, 'request', return_value=bad):
                self.assertIsNone(meter.counts('x'))
        with patch.object(native5, 'request') as api:
            self.assertIsNone(meter.counts('é'*(meter.LIMIT//2+1)))
            api.assert_not_called()

    def test_recall_includes_line_numbers_and_repeat_cost(self):
        with patch.object(meter, 'counts', side_effect=lambda *txt: tuple(map(len, txt))):
            out = trim.deliver(self.raw.encode(), 'log', measure=True)
            self.assertTrue(out.endswith(']\n'))
            tag = out.split('recall ')[1][:16]
            with patch.object(trim, 'output') as display:
                for _ in range(2):
                    trim.cli(['recall', tag, '--match', 'case_042'])
            value = display.call_args.args[0]
            self.assertIn('44: test', value)
            t = trim.summary()['tokens']
            self.assertEqual(t['after'], len(out))
            self.assertEqual(t['recalls'], 2)
            self.assertEqual(t['net'], len(self.raw) - len(out) - len(value)*2)
            ledger = (self.root/'trim.sqlite').read_bytes()
            self.assertNotIn(tag.encode(), ledger)
            self.assertNotIn(b'case_042', ledger)

    def test_negative_net_is_visible(self):
        with contextlib.closing(trim.ledger()) as db, db:
            meter.save(db, (100, 25), 'a'*16, 1000)
        with patch.object(meter,'counts',return_value=(100,)):
            meter.recall(trim.ledger, 'a'*16, 'some text')
        data = trim.summary(1)['tokens']
        self.assertEqual(data['net'], -25)
        self.assertIn('25 extra', meter.describe(data))

    def test_missed_recall_is_reported(self):
        with contextlib.closing(trim.ledger()) as db, db:
            meter.save(db, (100, 25), 'b'*16, 1000)
        with patch.object(meter,'counts',return_value=None):
            meter.recall(trim.ledger, 'b'*16, 'sample')
        self.assertIsNone(trim.summary()['tokens']['net'])

    def test_expired_link_cleanup_keeps_aggregate(self):
        with contextlib.closing(trim.ledger()) as db, db:
            meter.save(db, (100, 25), 'c'*16, -100)
        trim.clean()
        with contextlib.closing(trim.ledger()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM token_links').fetchone()[0], 0)
        self.assertEqual(trim.summary()['tokens']['net'],75)

    def test_failed_checks_are_measured_at_zero_reduction(self):
        with patch.object(meter,'counts',return_value=(122,)):
            out = trim.deliver(self.raw.encode(), 'log', 2, measure=True)
        self.assertEqual(out, self.raw)
        self.assertEqual(trim.summary()['tokens']['net'], 0)

    def test_refuses_secrets(self):
        with patch.object(meter,'counts') as count:
            with self.assertRaises(ValueError):
                trim.deliver(b'authorization: test-only', 'log', measure=True)
            count.assert_not_called()
        self.assertFalse((self.root/'trim.sqlite').exists())

    def test_json_is_machine_readable(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(flow.main(['savings','--json']), 0)
        self.assertEqual(json.loads(out.getvalue())['tokens']['encoding'], 'o200k_base')

    def test_generate_guidance_only(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(flow.main(['codex']), 0)
        self.assertIn('run --tokens',out.getvalue())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_offline_demo_without_dll(self):
        with patch.object(native5,'api',None):
            report=demo.run()
        self.assertIsNone(report['net'])
        self.assertEqual(len(report['cases']),6)
        self.assertIn('case_042',report['cases'][0]['recall'])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_zone_filter(self):
        with contextlib.closing(trim.ledger()) as db,db:
            meter.prepare(db)
            db.execute("INSERT INTO token_days VALUES(date('now','-7 days'),1,40,20,1,5,0)")
            meter.save(db, (50,20),None,200)
        self.assertEqual(trim.summary(7)['tokens']['net'],30)
        self.assertEqual(trim.summary(30)['tokens']['net'],45)

    @unittest.skipUnless(native5.api is not None, 'Build the Rust library to check the reference vectors')
    def test_independent_reference_vectors(self):
        for text, count in [('hello world',2), ('<|endoftext|>',7), ('Café € — hi 🧩 日本語\r\n',11), ('',0)]:
            self.assertEqual(meter.counts(text), (count,))
        self.assertIsNone(meter.counts('x' * 8193))
        report=demo.run()
        self.assertEqual(report['before'],5993)
        self.assertGreater(report['net'],2900)
        self.assertEqual(report['cases'][3]['tokens']['net'],0)


if __name__ == '__main__':
    unittest.main()
