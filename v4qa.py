"""Offline review of two QA captures. A changed image is a review flag, not proof of a defect."""
from pathlib import Path
import json,re,math,sys,csv,statistics
from v4checks import KITS

def pixels(before,after):
    sys.path.insert(0,str(KITS/'pixel'))
    from PIL import Image,ImageChops,ImageStat
    with Image.open(before) as a, Image.open(after) as b:
        if a.size!=b.size:return {'review':True,'reason':'resolution changed','before':a.size,'after':b.size}
        if a.width*a.height>36000000:raise ValueError('Image exceeds 36 MP.')
        d=ImageChops.difference(a.convert('RGB'),b.convert('RGB'))
        r,g,b=d.split()
        h=ImageChops.lighter(r,ImageChops.lighter(g,b)).histogram()
        changed=sum(h[17:])/sum(h)
        mean=statistics.mean(ImageStat.Stat(d).mean)
        return dict(width=a.width,height=a.height,changed_pct=round(100*changed,3),mean_rgb_error=round(mean,3),review=changed>0.02 or mean>3)

def metrics(p):
    rows={}
    if p.suffix.lower()=='.csv':
        with p.open(encoding='utf-8-sig',newline='') as f:
            for item in csv.DictReader(f):
                key=item['scenario']
                if key in rows:raise ValueError('Duplicate scenario')
                rows[key]={k:float(v) if k not in ('resolution','scenario','screen') else v for k,v in item.items() if v}
                if 'resolution' in item:rows[key]['screen']=item['resolution']
        return rows
    with p.open(encoding='utf-8-sig',errors='replace') as f:
        for line in f:
            m=re.search(r'\bOC213_PERF\s+(\w+)\s+(.*)',line)
            if not m:continue
            key=m[1]
            if key in rows:raise ValueError('Duplicate performance marker '+key)
            v=dict(re.findall(r'(\w+)=([^\s]+)',m[2]))
            entry={k:v[k] for k in ('screen','camera','colour','effect') if k in v}
            for k in ('n','avg','p95','p99','mainCpuMs','cameraGpuSpanMs','mainBytesPerFrame','max','over16','over33'):
                if k in v and float(v[k])>=0:entry[k]=float(v[k])
            rows[key]=entry
    return rows

def compare(a,b,threshold=5):
    if not 0<=threshold<=100:raise ValueError('Choose a percentage between 0 and 100.')
    if a.is_dir()!=b.is_dir():raise ValueError('Compare files of the same kind or two capture directories.')
    result={'comparison':a.name+' -> '+b.name,'threshold_pct':threshold,'metrics':{},'screenshots':{},'issues':[]}
    problems=result['issues']
    if a.is_dir():
        if not a.is_dir() or not b.is_dir():raise ValueError('Missing capture directory')
        for p in (a,b):
            f=p/'report.json'
            if f.exists():
                data=json.loads(f.read_text(encoding='utf-8-sig'))
                if data.get('passed') is not True or data.get('code')!=0:problems.append('QA result missing or failed in '+p.parent.name)
        if a.name!=b.name:problems.append('Different directory labels. Check camera and scenario.')
        one={f.name:f for f in a.glob('*.png')}
        two={f.name:f for f in b.glob('*.png')}
        for n in sorted(one.keys()^two.keys()):problems.append('Unpaired image '+n)
        for n in sorted(one.keys()&two.keys()):result['screenshots'][n]=pixels(one[n],two[n])
        a,b=a/'player.log',b/'player.log'
        if a.exists()!=b.exists():problems.append('Missing player log')
    elif a.suffix.lower()==b.suffix.lower()=='.png':
        result['screenshots'][a.name]=pixels(a,b)
        a=b=None
    elif a.suffix.lower() not in ('.csv','.log') or b.suffix.lower()!=a.suffix.lower():raise ValueError('Expected paired .csv, .log or .png files.')
    if a and a.is_file() and b.is_file():
        left,right=metrics(a),metrics(b)
        for key in left.keys()^right.keys():problems.append('Unpaired timing '+key)
        for key in sorted(left.keys()&right.keys()):
            x,y=left[key],right[key]
            if any(x.get(k)!=y.get(k) for k in ('screen','camera','colour','effect','n')):
                problems.append('Incompatible resolution or sample size for '+key);continue
            vals={}
            for k in ('avg','p95','p99','mainCpuMs','cameraGpuSpanMs','mainBytesPerFrame','memoryMB','loadingMs','fps','low1fps'):
                if k not in x or k not in y:continue
                old,new=x[k],y[k]
                if not all(math.isfinite(v) and v>=0 for v in (old,new)):raise ValueError('Invalid timing value')
                pct=(new-old)/old*100 if old else None
                less=k in ('fps','low1fps')
                review=(pct is not None and (pct < -threshold if less else pct>threshold)) or (old==0 and new>0 and not less)
                vals[k]=dict(before=old,after=new,change_pct=None if pct is None else round(pct,2),review=review)
            if vals:result['metrics'][key]=vals
    if not result['screenshots'] and not result['metrics']:problems.append('No comparable evidence')
    result['flags']=len(problems)+sum(i['review'] for i in result['screenshots'].values())+sum(t['review'] for v in result['metrics'].values() for t in v.values())
    return result
