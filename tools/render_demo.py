"""Build the offline walkthrough using only checked-in, public fixtures."""
from pathlib import Path
import argparse
import json
import hashlib

ROOT=Path(__file__).resolve().parents[1]


def build():
    logs=ROOT/'docs/evidence'
    report=json.loads((logs/'report.json').read_text('utf-8'))
    for i, example in enumerate(report['rows'], 1):
        for field in ('raw','result','recall'):
            part=example['parts'][field]
            body=b''
            if part['file']:
                name=f'{i:02d}-{field}.txt'
                if part['file']!=name:
                    raise ValueError('File mismatch')
                body=(logs/name).read_bytes()
            if hashlib.sha256(body).hexdigest()!=part['sha256']:
                raise ValueError('Capture changed')
            part['text']=body.decode('utf-8')
    payload=json.dumps(report,ensure_ascii=True,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template=(ROOT/'tools/walkthrough.html').read_text('utf-8')
    if template.count('%%RECORDING%%')!=1:
        raise ValueError('Recording slot missing')
    return template.replace('%%RECORDING%%',payload)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args=parser.parse_args()
    dest=ROOT/'docs/demo.html'
    page=build()
    if args.check:
        if dest.read_text('utf8')!=page:
            raise SystemExit('Regenerate docs/demo.html with tools/render_demo.py')
    else:
        dest.write_text(page,encoding='utf-8',newline='\n')
    print('Walkthrough matches the evidence.')
