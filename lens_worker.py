"""Local subprocess adapters. Inputs arrive over stdin, never as command arguments."""
import sys,json,os,subprocess as sp,logging
from pathlib import Path
logging.disable(logging.CRITICAL)

def symbols(req,deps):
    from solidlsp.ls import SolidLanguageServer
    from solidlsp.ls_config import LanguageServerConfig,LanguageServerId
    from solidlsp.settings import SolidLSPSettings
    cache=deps/'ls'
    dll=cache/'language_servers/static/CSharpLanguageServer/roslyn-language-server.win-x64.5.5.0-2.26078.4/Microsoft.CodeAnalysis.LanguageServer.dll'
    if not dll.is_file():raise RuntimeError('Missing offline Roslyn runtime')
    root=Path.cwd()/'snapshot'
    root.mkdir()
    for i,source in enumerate(req['texts']):
        (root/f'Unit{i}.cs').write_text(source,encoding='utf-8',newline='')
    (root/'Snapshot.csproj').write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net9.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings><NuGetAudit>false</NuGetAudit><RestoreSources>$(MSBuildProjectDirectory)</RestoreSources><EnableNETAnalyzers>false</EnableNETAnalyzers></PropertyGroup></Project>')
    (root/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    settings=SolidLSPSettings(solidlsp_dir=str(cache),project_data_path=str(root.parent/'state'))
    cfg=LanguageServerConfig(ls_id=LanguageServerId.CSHARP,start_independent_lsp_process=False)
    server=SolidLanguageServer.create(cfg,str(root),timeout=30,solidlsp_settings=settings)
    result=[]
    with server.start_server_context():
        doc=server.request_document_symbols('Unit0.cs')
        for s in doc.iter_symbols():
            if s['name'].split('(')[0].split('<')[0]!=req['query']:continue
            r=s['location']['range']
            loc=s.get('selectionRange',r)['start']
            item=dict(start=r['start']['line']+1,end=r['end']['line']+1,name=s['name'],refs=[])
            if req['mode']=='refs':
                for ref in server.request_references('Unit0.cs',loc['line'],loc['character']):
                    f=ref['uri'].split('/')[-1]
                    if f.startswith('Unit') and f[4:-3].isdigit() and f.endswith('.cs'):
                        item['refs'].append([int(f[4:-3]),ref['range']['start']['line']+1])
            result.append(item)
    return result

def outline(req,deps):
    sys.path.insert(0,str(deps/'code'))
    from headroom.transforms.code_compressor import CodeAwareCompressor,CodeCompressorConfig
    cfg=CodeCompressorConfig(enable_ccr=False,fallback_to_kompress=False,max_body_lines=1,
                             preserve_imports=False,semantic_analysis=False)
    out=CodeAwareCompressor(cfg).compress(req['texts'][0],language='csharp')
    return dict(code=out.compressed,valid=out.syntax_valid)

def context(req,deps):
    home=Path.cwd()
    cm=deps/'context/node_modules/context-mode'
    env=dict(os.environ,CONTEXT_MODE_DATA_DIR=str(home/'index'),USERPROFILE=str(home),HOME=str(home),
             APPDATA=str(home),LOCALAPPDATA=str(home),NO_UPDATE_NOTIFIER='1')
    exe=Path(os.environ['ProgramFiles'])/'nodejs/node.exe'
    argv=[exe,'--permission','--allow-worker','--allow-fs-read='+str(cm),'--allow-fs-read='+str(home),
          '--allow-fs-write='+str(home),cm/'server.mjs','--agent','codex']
    proc=sp.Popen(argv,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sys.stderr,env=env,creationflags=sp.CREATE_NO_WINDOW)
    def call(i,method,params):
        msg=dict(jsonrpc='2.0',method=method,params=params)
        if i:msg['id']=i
        proc.stdin.write((json.dumps(msg)+'\n').encode())
        proc.stdin.flush()
        if not i:return
        while line:=proc.stdout.readline():
            reply=json.loads(line)
            if reply.get('id')==i:
                if 'error' in reply or reply.get('result',{}).get('isError'):raise RuntimeError('Context Mode call failed: '+str(reply)[:320])
                return reply['result']
        raise RuntimeError('Context Mode exited')
    try:
        call(1,'initialize',dict(protocolVersion='2025-11-25',capabilities={},clientInfo=dict(name='LocalWorkflow',version='3.1')))
        call(None,'notifications/initialized',{})
        def tool(i,name,args):
            r=call(i,'tools/call',dict(name=name,arguments=args))
            return '\n'.join(x['text'] for x in r['content'] if x['type']=='text')
        body='\n'.join(f'L{i}: {line}' for i,line in enumerate(req['texts'][0].splitlines(),1))
        tool(2,'ctx_index',dict(content=body,source='selected-source'))
        query=req['query']
        queries=['"'+query+'"',query] if ' ' in query and '"' not in query else [query]
        return tool(3,'ctx_search',dict(queries=queries,source='selected-source',scope='session'))
    finally:
        proc.stdin.close()
        try:proc.wait(timeout=3)
        except sp.TimeoutExpired:proc.kill();proc.wait()

if __name__=='__main__':
    req=json.loads(sys.stdin.buffer.read())
    deps=Path(sys.argv[1])
    fn={'symbol':symbols,'refs':symbols,'outline':outline,'context':context}[req['mode']]
    print(json.dumps(fn(req,deps),ensure_ascii=True))
