"""Build a per-user Windows setup from an explicit file list. No code signing or publication."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import tomllib
import urllib.request
import zipfile
import zlib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON = '3.14.11'
EMBED = f'python-{PYTHON}-embed-amd64.zip'
SHA = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
VERSION = tomllib.loads((ROOT/'rust/Cargo.toml').read_text('utf8'))['package']['version']
FILES = '''activation/activate.py activation/commander.py activation/lw5.dll
activation/LocalWorkflowMonitor.exe catalog.py checks.py codex_guide.py dashboard.html
dashboard.py demo.py engine.py flow.py lens_worker.py lenses.py lw_activity.py meter.py
monitor-dark.css native5.py profiles.example.json settings.example.json trim.py usage.py
v4.py v4checks.py v4qa.py v4source.py LICENSE LocalWorkflow.cmd SECURITY.md
THIRD-PARTY-NOTICES.md Tokrim-LICENSE.txt docs/dependencies.md'''.split()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, encoding='utf8')


def metadata():
    return json.loads(command('cargo','metadata','--locked','--offline','--format-version','1',
                              '--filter-platform','x86_64-pc-windows-msvc','--manifest-path','rust/Cargo.toml'))


def dependencies():
    packages = [p for p in metadata()['packages'] if p['source']]
    rows = []
    licences = []
    for package in sorted(packages, key=lambda p:(p['name'],p['version'])):
        name, version = package['name'], package['version']
        label = f"{name} {version}"
        rows.append(f"| [{name}](https://crates.io/crates/{name}/{version}) | {version} | {package['license']} |")
        src = Path(package['manifest_path']).parent
        texts = sorted(p for p in src.iterdir() if p.is_file() and
                       re.match(r'^(LICEN[CS]E|COPYING|NOTICE|UNLICENSE)', p.name, re.I))
        if name == 'tiktoken-rs':
            texts.extend([ROOT/'docs/licenses/tiktoken-rs.txt',ROOT/'docs/licenses/openai-tiktoken.txt'])
        if not texts:
            raise RuntimeError(f'Missing licence for {label}')
        for path in texts:
            licences.append(f'---- {label} / {path.name} ----\n\n{path.read_text("utf-8-sig").strip()}\n')
    header = ('# Windows Rust dependencies\n\n'
              f'The locked Windows x64 graph contains {len(rows)} registry packages, including build tools. '
              'The setup includes upstream notices in <code>licences/</code>. Other target platforms can differ. '
              'See the [source credits](../THIRD-PARTY-NOTICES.md) and [build instructions](release.md).\n\n'
              '| Crate | Version | Declared licence |\n| --- | --- | --- |\n')
    return header+'\n'.join(rows)+'\n', '\n'.join(licences).encode('utf-8')


def icon(size=64):
    """Encode the small branch glyph drawn in the setup sidebar."""
    def chunk(tag, b):
        return struct.pack('>I',len(b))+tag+b+struct.pack('>I', zlib.crc32(tag+b))
    def pixel(x,y):
        x,y=x*64/size,y*64/size
        if max(0,abs(x-32)-20)**2+max(0,abs(y-32)-20)**2>144:
            return bytes(4)
        node = any((x-a)**2+(y-b)**2<27 for a,b in [(16,15),(45,15),(48,48)])
        path = (14<=x<=18 and 14<=y<=50 or 16<=x<=48 and 46<=y<=50 or
                16<=x<=32 and 27<=y<=31 or 29<=x<=46 and abs(x+y-60)<=2.7)
        return bytes((111,232,199,255) if node or path else (21,37,55,255))
    data=b''.join(b'\0'+b''.join(pixel(x,y) for x in range(size)) for y in range(size))
    png = (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',size,size,8,6,0,0,0))+
           chunk(b'IDAT',zlib.compress(data))+chunk(b'IEND',b''))
    return struct.pack('<HHHBBBBHHII',0,1,1,size,size,0,0,1,32,len(png),22)+png


def runtime(cache, download):
    archive=cache/EMBED
    if not archive.is_file():
        if not download:
            raise RuntimeError(f'Provide {archive} or use --download-runtime.')
        with urllib.request.urlopen(f'https://www.python.org/ftp/python/{PYTHON}/{EMBED}',timeout=90) as r:
            data=r.read(32*1024*1024)
        if digest(data)!=SHA:
            raise RuntimeError('Unexpected CPython download checksum')
        archive.write_bytes(data)
    data=archive.read_bytes()
    if digest(data)!=SHA:
        raise RuntimeError('CPython archive failed verification')
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        return {'runtime/'+p:package.read(p) for p in package.namelist()}


def validate_binary(data):
    for path in (str(Path.home()), str(ROOT), str(ROOT.parent), os.environ.get('CARGO_HOME')):
        if not path or len(path)<6:
            continue
        for enc in ['utf-8','utf-16le']:
            for value in (path,path.replace('\\','/')):
                if value.lower().encode(enc) in data.lower():
                    raise ValueError('Developer directory embedded in native output. Use the remap flags documented in docs/release.md.')


def pack(out, cache, download=False):
    files = {f:(ROOT/f).read_bytes() for f in FILES}
    for name in ('activation/lw5.dll','activation/LocalWorkflowMonitor.exe'):
        validate_binary(files[name])
    docs, notices = dependencies()
    if (ROOT/'docs/dependencies.md').read_text('utf8') != docs:
        raise RuntimeError('Dependency list out of date. Review --update-inventory.')
    files['licences/dependencies.txt'] = notices
    docs_root = Path(command('rustc','--print','sysroot').strip())/'share/doc/rust'
    files['licences/rust-library.html'] = (docs_root/'COPYRIGHT-library.html').read_bytes()
    for licence in (docs_root/'licenses').glob('*.txt'):
        if licence.is_file():
            files['licences/rust/'+licence.name]=licence.read_bytes()
    files.update(runtime(cache,download))
    files['Welcome.html'] = (ROOT/'docs/demo.html').read_bytes()
    files['LocalWorkflow.ico'] = icon()
    files['files.sha256'] = ''.join(f'{digest(b)}  {k}\n' for k,b in sorted(files.items())).encode('utf8')
    csc=Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    dest=out/f'LocalWorkflow-Setup-{VERSION}-x64.exe'
    if dest.exists():
        raise FileExistsError('Use a new empty output directory.')
    with tempfile.TemporaryDirectory(dir=out) as folder:
        scratch=Path(folder)
        payload=scratch/'Payload.zip'
        with zipfile.ZipFile(payload,'w') as package:
            for name,data in sorted(files.items()):
                entry=zipfile.ZipInfo(name,(2026,1,1,0,0,0))
                package.writestr(entry,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
        (scratch/'app.ico').write_bytes(files['LocalWorkflow.ico'])
        (scratch/'Digest.cs').write_text('internal static class Expected { public const string Digest = "'+
                                         digest(payload.read_bytes())+'"; }\n',encoding='ascii')
        subprocess.run([csc,'/nologo','/target:winexe','/platform:x64','/optimize+','/debug-','/warnaserror+','/codepage:65001',
                        '/reference:System.Windows.Forms.dll,System.Drawing.dll,System.IO.Compression.dll,Microsoft.CSharp.dll',
                        '/win32manifest:'+str(HERE/'setup.manifest'),'/win32icon:app.ico','/resource:Payload.zip,Payload.zip',
                        '/out:LocalWorkflowSetup.exe',HERE/'Setup.cs','Digest.cs'],check=True,cwd=scratch)
        built = scratch/'LocalWorkflowSetup.exe'
        validate_binary(built.read_bytes())
        built.rename(dest)
    print(f'{digest(dest.read_bytes())}  {dest.name}  ({len(files)} verified inputs)')
    return dest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--download-runtime',action='store_true')
    parser.add_argument('--update-inventory',action='store_true')
    args=parser.parse_args()
    if args.update_inventory:
        (ROOT/'docs/dependencies.md').write_text(dependencies()[0],encoding='utf8',newline='\n')
    else:
        if not args.out or not args.cache:
            parser.error('Choose separate --out and --cache folders.')
        for folder in (args.out,args.cache):
            folder.mkdir(parents=True,exist_ok=True)
        pack(args.out.resolve(),args.cache.resolve(),args.download_runtime)
