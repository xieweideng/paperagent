"""Local research projects. Documents and immutable review snapshots live outside the library."""
import base64
import csv
from datetime import datetime
import io
import json
import re
import threading
import uuid

from sources import DATA,CACHE,MAX_SIZE,digest,datafile,norm,pdf_for
import project_graph as graph

ROOT=DATA/'projects'
LOCKS=[threading.Lock() for _ in range(31)]


def folder(ident):
    if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{32}',ident):
        raise ValueError('项目编号无效')
    return ROOT/ident


def load(ident):
    return json.loads((folder(ident)/'project.json').read_text())


def snapshot(ident,n):
    project=load(ident)
    if not 1<=n<=len(project['versions']):raise ValueError('版本不存在')
    return json.loads((folder(ident)/f'{n}.json').read_text())


def path_for(root,p):
    if not re.fullmatch('[a-f0-9]{64}',p['file']):raise ValueError('文档无效')
    path=root/(p['file']+'.pdf')
    if path.is_symlink() or not path.is_file():raise ValueError('原件已不可用')
    return path


def pdf(ident,key):
    p=next((p for p in load(ident)['papers'] if p['id']==key and p.get('file')),None)
    if not p:raise ValueError('没有原件')
    data=path_for(folder(ident),p).read_bytes()
    if digest(data)!=p['file']:raise ValueError('文件版本已变化')
    return data


def text(b,key,size=240):
    s=b.get(key,'')
    if not isinstance(s,str) or len(s)>size:raise ValueError('输入过长或格式错误')
    return s.strip()


def add(project,b,library):
    root=folder(project['id'])
    items=[]
    files=b.get('files',[])
    keys=b.get('keys',[])
    indexes=b.get('indexes',[])
    if not all(isinstance(a,list) for a in (files,keys,indexes)) or not 1<=len(files)+len(keys)+len(indexes)<=10:
        raise ValueError('每次请选择 1 至 10 篇')
    total=0
    for f in files:
        raw=base64.b64decode(f['data'],validate=True)
        total+=len(raw)
        if total>64*1024*1024 or len(raw)>MAX_SIZE or not raw.startswith(b'%PDF-'):
            raise ValueError('请选择有效 PDF，单份 ≤32 MB，合计 ≤64 MB')
        items.append((dict(title=text(f,'name',300) or '本地论文',source='本地上传'),raw))
    if keys:
        saved={p['key']:p for _,_,p in library(set(keys))}
        for key in keys:
            if key not in saved:raise ValueError('文献已变化，请刷新')
            p=saved[key]
            raw=None
            if p.get('local'):
                name=p['local']
                if not re.fullmatch(r'[\w.-]+\.pdf',name) or (CACHE/name).is_symlink():raise ValueError('无效 PDF')
                raw=(CACHE/name).read_bytes()
            items.append((p,raw))
    if indexes and (b.get('consent') is not True or b.get('searchId')!=project.get('searchId')):
        raise ValueError('请重新确认公开候选')
    for i in indexes:
        if type(i)!=int or not 0<=i<len(project['candidates']):raise ValueError('选择已失效')
        p=project['candidates'][i]
        raw=None
        try:
            file=pdf_for(p) if p.get('arxiv') else None
            if file and not file.is_symlink():raw=file.read_bytes()
        except Exception:project['log'].append('公开 PDF 下载失败 · '+p['title'])
        items.append((p,raw))
    added=0
    for paper,raw in items:
        p={k:paper[k] for k in ('title','source','url','year','abstract','arxiv','doi') if paper.get(k)}
        if raw:
            if len(raw)>MAX_SIZE or not raw.startswith(b'%PDF-'):raise ValueError('PDF 不可用')
            p['file']=digest(raw)
        def same(old):
            if old.get('file') and p.get('file'):return p['file']==old['file']
            return (any(p.get(k) and p[k]==old.get(k) for k in ('doi','arxiv')) or
                    bool(norm(p['title'])) and norm(p['title'])==norm(old['title']))
        existing=next((x for x in project['papers'] if same(x)),None)
        if existing and (existing.get('file') or not raw):continue
        if len(project['papers'])>=12 and not existing:raise ValueError('当前每项目最多 12 篇')
        if raw:
            path=root/(p['file']+'.pdf')
            if not path.exists():path.write_bytes(raw)
        if existing:existing.update(p)
        else:
            p['id']=uuid.uuid4().hex
            project['papers'].append(p)
        added+=1
    project['log'].append(f'选择 {len(items)} 篇 · 新增或补全文 {added} · 重复 {len(items)-added}')
    project['dirty']=project['dirty'] or bool(added)


def execute(b,library):
    action=b.get('action')
    if action=='list':
        rows=[]
        for file in ROOT.glob('*/project.json'):
            p=load(file.parent.name)
            rows.append(dict(id=p['id'],question=p['question'],updated=p['updated'],count=len(p['papers'])))
        return {'items':sorted(rows,key=lambda x:x['updated'],reverse=True)}
    ident=uuid.uuid4().hex if action=='create' else b.get('id')
    root=folder(ident)
    if action=='get':return load(ident)
    if action=='version':return snapshot(ident,int(b['version']))
    lock=LOCKS[hash(ident)%len(LOCKS)]
    if not lock.acquire(False):raise ValueError('项目正在运行，完成后刷新查看')
    try:
        if action=='create':
            q=text(b,'question',400)
            if not q:raise ValueError('请填写研究问题')
            root.mkdir(parents=True,mode=0o700)
            p=dict(id=ident,question=q,candidates=[],papers=[],versions=[],log=[],dirty=False,revision=0)
        else:
            p=load(ident)
            if b.get('revision')!=p['revision']:raise ValueError('内容已更新，请刷新后重试')
            if action=='search':
                q=text(b,'query')
                if not q or b.get('consent') is not True:raise ValueError('确认待发送的查询')
                providers=[b['provider']] if b['provider']!='both' else ['arXiv','Crossref']
                p['candidates'],logs=graph.search(q,providers)
                p.update(searchId=uuid.uuid4().hex,query=q)
                p['log'].extend(logs)
            elif action=='add':add(p,b,library)
            elif action=='review':
                if not p['papers']:raise ValueError('请先添加文献')
                reverse=text(b,'reverse')
                if reverse and b.get('consent') is not True:raise ValueError('公开反查需确认')
                idea=text(b,'idea')
                result=graph.run(p['papers'],p['question'],lambda doc:path_for(root,doc),idea,reverse)
                n=len(p['versions'])+1
                result.update(question=p['question'],version=n,history=p['log'][:])
                datafile(root/f'{n}.json',result)
                p['versions'].append(dict(n=n,count=len(p['papers']),time=datetime.now().isoformat(timespec='seconds')))
                p.update(dirty=False,idea=idea)
            else:raise ValueError('操作无效')
        p.update(updated=datetime.now().isoformat(timespec='seconds'),revision=p['revision']+1)
        datafile(root/'project.json',p)
        return p
    finally:lock.release()


def export(ident,n,fmt):
    r=snapshot(ident,n)
    if fmt=='csv':
        out=io.StringIO()
        writer=csv.writer(out)
        writer.writerow(['论文','范围','字段','证据','页','路径','候选原文','核对结论'])
        for row in r['rows']:
            for k in graph.FIELDS:
                e=row['fields'].get(k,{})
                cells=[row['title'],row['status'],k,e.get('id',''),e.get('page',''),e.get('kind',''),e.get('quote',''),r['verdict']]
                writer.writerow([("'"+str(c)) if str(c).lstrip().startswith(('=','+','-','@')) else c for c in cells])
        return out.getvalue().encode('utf-8-sig')
    d=r['direction']
    lines=['# '+r['question'],f'版本 {n} · '+r['verdict']]
    for fact in r['values']:
        lines.append(f"- {fact['id']} · p.{fact['page']} · {fact['quote']}")
    for row in r['rows']:
        lines+=['## '+row['title'],row['status']]
        for k,e in row['fields'].items():
            lines.append(f"- {k}候选 · {e['id']} · p.{e['page']} · {e['quote'][:160]}")
    lines+=['## '+d['status'],d['idea']]+['- '+e['title']+' · '+e['quote'][:150] for e in d['closest']]
    if d.get('challenge'):
        hit=d['challenge']
        lines.append(f"反证线索 · {hit['title']} · p.{hit['page']} · {hit['quote'][:180]}")
    lines+=[d['experiment'],'## 检索轨迹',*r['history'],*r['log']]
    # Avoid remote images or active HTML when rendering untrusted paper text.
    return ('\n\n'.join(lines)).replace('<','&lt;').replace('![',r'\![').encode()
