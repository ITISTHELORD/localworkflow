"""Windows project checks. Run explicitly on trusted source only."""
import os,sys,subprocess as sp,shutil,re,time,json,hashlib,tempfile
from pathlib import Path
from engine import HIDDEN,NICE,STATE,ROOT,sha,store
import trim
KITS=ROOT/'integrations/v4'
def env_for(folder):
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMW6432','PROGRAMDATA','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE','PATHEXT','PATH','DOTNET_ROOT','ALLUSERSPROFILE','PUBLIC'}}
    for k in ('TEMP','TMP','HOME','USERPROFILE','LOCALAPPDATA','APPDATA','DOTNET_CLI_HOME'):env[k]=str(folder)
    env.update(NUGET_PACKAGES=str(Path.home()/'.nuget/packages'),DOTNET_NOLOGO='1',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='1',MSBUILDDISABLENODEREUSE='1',DOTNET_CLI_USE_MSBUILD_SERVER='0',AVALONIA_TELEMETRY_OPTOUT='1')
    return env
def run(argv,cwd,env,seconds=300):
    start=time.monotonic()
    p=sp.run(argv,cwd=cwd,env=env,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=seconds,creationflags=NICE|HIDDEN)
    return p.returncode,p.stdout.decode('utf-8-sig',errors='replace'),round((time.monotonic()-start)*1000)
