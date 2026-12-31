"""Local counts of tool text, distinct from Codex usage and from byte estimates."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

import native5
from engine import CFG

ENCODING = 'o200k_base'
LIMIT = 1024 * 1024


def enabled(requested=False):
    return requested or os.getenv('LW_COUNT_TOKENS') == '1' or CFG.get('measure_tokens') is True


def counts(*texts):
    """Count ordinary Unicode text. Never send text off the device or approximate on failure."""
    if not 1 <= len(texts) <= 2 or any(len(s.encode('utf-8')) > LIMIT for s in texts):
        return None
    result = native5.request('count_o200k', texts=texts)
    if (isinstance(result, list) and len(result) == len(texts)
            and all(type(n) is int and n >= 0 for n in result)):
        return tuple(result)
    return None


def prepare(db):
    db.execute('''CREATE TABLE IF NOT EXISTS token_days(
        day TEXT PRIMARY KEY, pairs INTEGER, before INTEGER, after INTEGER,
        recalls INTEGER, returned INTEGER, missed INTEGER)''')
    db.execute('''CREATE TABLE IF NOT EXISTS token_links(
        digest TEXT PRIMARY KEY, day TEXT, expires INTEGER)''')


def key(receipt):
    return hashlib.sha256(receipt.encode('ascii')).hexdigest()


def save(db, pair, receipt, ttl):
    """Store counts only. Attribute recalls back to the original UTC day, including repeats."""
    prepare(db)
    now = int(time.time())
    db.execute('DELETE FROM token_links WHERE expires <= ?', (now,))
    a, b = pair or (0, 0)
    db.execute('''INSERT INTO token_days VALUES(date('now'),?,?,?,0,0,?)
        ON CONFLICT(day) DO UPDATE SET pairs=pairs+excluded.pairs,
        before=before+excluded.before, after=after+excluded.after, missed=missed+excluded.missed''',
        (int(pair is not None), a, b, int(pair is None)))
    if receipt and pair is not None:
        db.execute("INSERT INTO token_links VALUES(?,date('now'),?)", (key(receipt), now + ttl))


def recall(open_db, receipt, text):
    """Never block a successful recall when the optional ledger is unavailable."""
    try:
        with contextlib.closing(open_db()) as db, db:
            prepare(db)
            row = db.execute('SELECT day FROM token_links WHERE digest=? AND expires>?',
                             (key(receipt), int(time.time()))).fetchone()
            if not row:
                return
            result = counts(text)
            db.execute('''UPDATE token_days SET recalls=recalls+1, returned=returned+?,
                          missed=missed+? WHERE day=?''',
                       (result[0] if result else 0, int(result is None), row[0]))
    except (OSError, sqlite3.Error):
        pass


def totals(db, days):
    prepare(db)
    row = db.execute("""SELECT sum(pairs),sum(before),sum(after),sum(recalls),sum(returned),
                        sum(missed) FROM token_days WHERE ?=0 OR day >= date('now',?)""",
                     (days, f'-{max(0, days-1)} days')).fetchone()
    pairs, before, after, recalls, returned, missed = (n or 0 for n in row)
    net = before - after - returned
    return dict(encoding=ENCODING, pairs=pairs, before=before, after=after, recalls=recalls,
                returned=returned, missed=missed, net=net if pairs and not missed else None)


def describe(data):
    if data['net'] is None:
        return (f"{data['missed']} counts unavailable. Net not reported." if data['missed'] else
                "No measured pairs yet. Use compact --tokens or run --tokens before --.")
    delta = data['net']
    return (f"{ENCODING} | {data['pairs']:,} outputs | {data['before']:,} raw -> "
            f"{data['after']:,} returned + {data['returned']:,} from {data['recalls']} recalls | "
            f"{abs(delta):,} {'fewer' if delta >= 0 else 'extra'} tool-text tokens")


def cli(argv):
    import trim
    parser = argparse.ArgumentParser(prog='flow.py tokens', description='Count local text without saving it.')
    parser.add_argument('--file', type=Path, help='Non-sensitive UTF-8/UTF-16 text or log. Defaults to stdin.')
    args = parser.parse_args(argv)
    if args.file is not None:
        if (args.file.is_symlink() or not args.file.is_file()
                or trim.checks.catalog.excluded(args.file.name)
                or args.file.suffix.lower() not in ('.log', '.txt', '.diff', '.patch')):
            raise ValueError('Choose a non-sensitive text file.')
        with args.file.open('rb') as src:
            data = src.read(LIMIT+1)
    else:
        data = sys.stdin.buffer.read(LIMIT+1)
    if len(data) > LIMIT:
        raise ValueError('Token measurement is limited to 1 MiB per sample.')
    text = trim.decode(data)
    if trim.private(text):
        raise ValueError('Possible sensitive data. Skipped counting.')
    result = counts(text)
    if result is None:
        raise ValueError('Count unavailable. Check the v5.1 Rust library and the sample size.')
    print(json.dumps(dict(encoding=ENCODING, tokens=result[0], utf8_bytes=len(text.encode()))))
    return 0
