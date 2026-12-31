"""Static validation, scratch builds and a bounded Qwen correction loop."""
import operator, shutil, tempfile, hashlib, subprocess, ast, math, sys, json, re, time
from pathlib import Path
from engine import *
import catalog
FORMAT={'python':'.py','js':'.js','javascript':'.js','csharp':'.cs','c#':'.cs','json':'.json','rust':'.rs'}
BLOCK=re.compile(r'(?i)-----BEGIN [\w ]*PRIVATE KEY|(?:password|client_secret|api[_-]?key|access[_-]?token|authorization)\s*[:=]\s*["\x27]?[^\s"\x27,;]{9,}|(?:ghp_|github_pat_|sk-proj-)\w{10,}')
def safe(s):
    if BLOCK.search(s): raise ValueError('Possible sensitive material. Use a smaller sanitized source excerpt.')
    return s
def strip_code(s):
    m=re.fullmatch(r'\s*\x60\x60\x60[^\n]*\n([\s\S]*?)\n?\x60\x60\x60\s*',s)
    return (m[1] if m else s).strip()+'\n'

def limited_num(x):
    if type(x) not in (int,float) or abs(x)>1e18 or not math.isfinite(x): raise ValueError('Expected finite numeric data.')
    return x
def expression(node,values):
    if isinstance(node,ast.Constant): return limited_num(node.value)
    if isinstance(node,ast.Name) and node.id in values: return values[node.id]
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Div:operator.truediv,ast.Mult:operator.mul,ast.Mod:operator.mod,ast.FloorDiv:operator.floordiv}
    if isinstance(node,ast.BinOp) and type(node.op) in ops: return limited_num(ops[type(node.op)](expression(node.left,values),expression(node.right,values)))
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
        return (-1 if isinstance(node.op,ast.USub) else 1)*expression(node.operand,values)
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in ('abs','min','max','round') and not node.keywords:
        args=[expression(x,values) for x in node.args]
        if node.func.id=='round' and len(args)>1 and abs(args[1])>20: raise ValueError('Rounding out of bounds.')
        return limited_num({'abs':abs,'min':min,'max':max,'round':round}[node.func.id](*args))
    raise ValueError('Use one numeric return expression, without imports or other calls.')
def examples(code,cases):
    tree=ast.parse(code)
    if not cases or len(cases)>30 or len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        raise ValueError('Supply one pure function and 1 to 30 cases.')
    fn=tree.body[0]
    if len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return) or fn.decorator_list or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs or fn.args.posonlyargs or fn.args.defaults:
        raise ValueError('Expected one function with simple arguments and one return statement.')
    for args,expected in cases:
        vals={k.arg:limited_num(v) for k,v in zip(fn.args.args,args,strict=True)}
        got=expression(fn.body[0].value,vals)
        if not math.isclose(got,limited_num(expected),rel_tol=1e-6,abs_tol=1e-7): raise ValueError(f'{fn.name}{args} expected {expected}, got {got}.')
    return f'{len(cases)} restricted numeric examples passed'

def tool(args,folder,timeout=45):
    env={k:v for k,v in os.environ.items() if k not in ('NODE_OPTIONS','DOTNET_STARTUP_HOOKS','NODE_PATH') and not k.startswith('COR_')}
    r=sp.run(args,cwd=folder,env=env,stdin=sp.DEVNULL,stderr=sp.STDOUT,stdout=sp.PIPE,timeout=timeout,creationflags=NICE|HIDDEN)
    log=r.stdout.decode(errors='replace')
    if r.returncode:
        lines=[l for l in log.splitlines() if 'error' in l.lower()]
        raise ValueError(head(one_line('\n'.join(lines[:4]) or log or 'check exited '+str(r.returncode)),650))
    return log

def validate(body,name,spec=None,cases=None):
    if name!=Path(name).name or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9. _-]{0,135}',name) or os.path.isreserved(name):
        raise ValueError('Use a plain file name.')
    if not body.strip(): raise ValueError('Empty draft.')
    ext=Path(name).suffix.lower()
    if cases is not None and ext!='.py': raise ValueError('Numeric cases require Python.')
    try:
        if ext=='.py':
            compile(body,name,'exec',dont_inherit=True)
            return 'Python compiled, '+examples(body,cases) if cases is not None else 'Python compiled'
        if ext=='.json':
            json.loads(body);return 'JSON parsed'
        with tempfile.TemporaryDirectory(dir=STATE,prefix='check-') as tmp:
            d=Path(tmp); file=d/name
            file.write_text(body,encoding='utf-8')
            if ext in ('.js','.mjs','.cjs'):
                node=Path(os.environ.get('LW_NODE_EXE') or Path(os.environ['ProgramFiles'])/'nodejs/node.exe')
                if not node.is_absolute() or node.name.lower()!='node.exe':
                    raise ValueError('LW_NODE_EXE must identify an absolute node.exe path.')
                tool([node,'--check',file],d);return 'Node syntax passed'
            if ext=='.cs':
                home=Path(os.environ['ProgramFiles'])/'dotnet'
                csc=sorted((home/'sdk').glob('*/Roslyn/bincore/csc.dll'))[-1]
                lib=sorted((home/'packs/Microsoft.NETCore.App.Ref').glob('*/ref/net*'))[-1]
                refs=['/r:'+str(p) for p in lib.glob('*.dll')]
                tool([home/'dotnet.exe',csc,'/noconfig','/nostdlib+','/nologo','/t:library','/out:'+str(d/'check.dll'),*refs,file],d)
                return 'Standalone C# library compiled'
            if ext=='.rs':
                exe=shutil.which('rustfmt')
                if not exe: raise OSError('Rust formatter unavailable.')
                tool([exe,'--edition','2021','--emit','stdout','--config','skip_children=true',file],d)
                return 'Rust syntax parsed'
            raise ValueError('No automatic compiler here for '+ext+'. Send the excerpt to Codex for review.')
    except SyntaxError as e: raise ValueError(f'line {e.lineno}: {e.msg}') from None

def job_dir():
    import uuid,datetime
    p=STATE/'jobs'/(datetime.datetime.now().strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:6])
    p.mkdir(parents=True)
    return p
def runjob(task,initial,name,folder,stats,device='auto',spec=None,cases=None,repair=True,tries=3,tokens=550,force_draft=False,span=None):
    safe(task);safe(initial)
    if not 1<=tries<=3: raise ValueError('One to three drafts supported.')
    if len(initial)>5600: raise ValueError('Choose a smaller self-contained file or draft just the helper.')
    ext=Path(name).suffix.lower()
    if ext not in ('.cs','.py','.js','.cjs','.mjs','.json','.rs'): raise ValueError('Review this language manually.')
    prompt=f'Output the entire corrected {name} as code only, without commentary or fences. Preserve the requested interface. '+task
    if cases is not None:
        prompt+=' Write one Python function with one numeric return expression. No imports, defaults, annotations or comments. Use arithmetic or min/max/abs/round. Match these [arguments, expected] pairs: '+json.dumps(cases)
    if span:
        prompt=f'Output ONLY the replacement code for lines {span[0]} to {span[1]} of {name}. Preserve its original indentation and interface. Do not include surrounding code, line numbers or markdown fences. '+task
    attempt=initial
    history=[]
    for number in range(tries+1):
        err=''
        if number>0:
            text='Current draft:\n'+attempt if attempt else ''
            if history: text+='\nValidation failed:\n'+history[-1]['issue']
            attempt,m=infer(prompt,text,device,tokens)
            stats.append(m)
            if span:
                import textwrap
                code=attempt.strip('\r\n')
                attempt=(strip_code(code) if code.lstrip().startswith(chr(96)*3) else code+'\n')
                prefix=initial[:len(initial)-len(initial.lstrip(' \t'))]
                attempt=textwrap.indent(textwrap.dedent(attempt),prefix)
            else:
                attempt=strip_code(attempt)
            if initial:
                attempt=attempt.replace('\r\n','\n')
                if '\r\n' in initial:attempt=attempt.replace('\n','\r\n')
                if not initial.endswith('\n'):attempt=attempt.rstrip('\r\n')
            save(folder/f'draft-{number}.txt',attempt)
            if m['may_be_partial']: err='Output length reached. Return shorter complete code.'
        if number or (initial and not force_draft):
            try:
                if err: raise ValueError(err)
                safe(attempt)
                full=span[2]+attempt+span[3] if span else attempt
                msg=validate(full,name,spec,cases)
            except (ValueError,TypeError,ArithmeticError,RecursionError) as e:
                history.append(dict(step=number,issue=head(one_line(str(e)),540)))
            else:
                history.append(dict(step=number,passed=msg))
                if number:
                    import difflib
                    save(folder/'candidate.txt',full)
                    before=span[2]+initial+span[3] if span else initial
                    diff=''.join(difflib.unified_diff(before.splitlines(True),full.splitlines(True),fromfile='original/'+name,tofile='draft/'+name))
                    save(folder/'review.diff',diff)
                    store(folder/'source.json',dict(file=name,original_sha256=hashlib.sha256(before.encode()).hexdigest(),
                        candidate_sha256=hashlib.sha256(full.encode()).hexdigest(),lines=[span[0],span[1]] if span else None))
                store(folder/'checks.json',history)
                return True,history
            store(folder/'checks.json',history)
        if not repair:break
    return False,history
