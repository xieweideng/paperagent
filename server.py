import base64, json, mimetypes, os, re, shutil, sqlite3, threading, uuid, webbrowser
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit,parse_qs
from datetime import datetime
from agent import OUT, FILES, run
import knowledge, models, research, publishing, zotero_local, insights, close_reading
import agent_flow, agent_tasks, translation, projects, sources, inline_zh
from sources import ASSETS, ROOT, DATA, CACHE, SOURCES, MAX_SIZE, digest, datafile, error, expand, merge, score
from examples import EXAMPLES

class LocalServer(ThreadingHTTPServer):
    request_queue_size=64

PORT=int(os.getenv('PAPER_PORT',8771))
HOSTS={f'127.0.0.1:{PORT}',f'localhost:{PORT}'}
JOBS={}
CONTROLS={}
PENDING={}
AGENT_BODIES={}
AGENT_ACTIVE=set()
JOB_LOCK=threading.Lock()
LIBRARY_LOCK=threading.RLock()
POOL=ThreadPoolExecutor(max_workers=2)
INDEX=ThreadPoolExecutor(max_workers=1)
GUIDES=[x[0] for x in EXAMPLES]
def valid_run_id(i):
    return isinstance(i,str) and re.fullmatch('[a-z0-9-]{1,64}',i) and not i.startswith('library-')

def record(i):
    if isinstance(i,str) and re.fullmatch(r'library-[a-z0-9-]{1,64}-\d{1,2}',i):
        saved=knowledge.saved_papers(i)
        if saved is None:raise FileNotFoundError(i)
        return dict(id=i,libraryOnly=True,papers=[json.loads(saved['paper'])],review=[])
    if not valid_run_id(i):raise ValueError('无效的研读编号')
    if knowledge.run_deleted(i):raise FileNotFoundError(i)
    return json.loads((OUT/i/'run.json').read_text())

def report_records():
    deleted=knowledge.deleted_runs()
    paths=sorted(OUT.glob('*/run.json'),key=lambda f:f.parent.name,reverse=True)
    for path in paths:
        if path.parent.name not in deleted:
            try:yield json.loads(path.read_text())
            except FileNotFoundError:continue

def paper_occurrences(reports):
    purged=knowledge.purged_papers()
    occurrences=[(r['id'],i,r['id'],i,p) for r in reports for i,p in enumerate(r['papers'])
                 if (r['id'],p['key']) not in purged]
    occurrences.extend((row['origin'],row['idx'],row['id'],0,json.loads(row['paper']))
                       for row in knowledge.saved_papers())
    for _,_,origin,i,paper in sorted(occurrences,key=lambda x:(x[0],-x[1]),reverse=True):
        yield origin,i,paper

def display_record(report):
    removed=knowledge.purged_papers(report['id'])
    for paper in report['papers']:
        if paper['key'] in removed:
            paper.pop('local',None)
            paper['purged']=True
        elif paper.get('local') and paper['level']=='前 150 页':
            paper['level']='全文'
    return report

def visual_paper(ident,index):
    paper=display_record(record(ident))['papers'][index]
    if not paper.get('local') or paper.get('purged'):raise FileNotFoundError('没有本地 PDF')
    return paper

def visual_item(ident,index,visual_id):
    paper=visual_paper(ident,index)
    item=next((item for item in knowledge.paper_layout(paper)['visuals'] if item['id']==visual_id),None)
    if item is None:raise FileNotFoundError('图表不存在')
    return paper,item

def catalog():
    with LIBRARY_LOCK:
        reports=list(report_records())
        runs=[{**{k:r[k] for k in ['id','query','created','mode','source']},'count':len(r['papers']),
               'evidence':sum(len(p['claims']) for p in r['papers'])} for r in reports]
        papers={}
        for origin,j,p in paper_occurrences(reports):
            level='全文' if p.get('local') and p['level']=='前 150 页' else p['level']
            papers.setdefault(p['key'],dict(key=p['key'],title=p['title'],year=p.get('year'),authors=p['authors'][:3],level=level,source=p['source'],run=origin,index=j,local=bool(p.get('local'))))
        removed=knowledge.removed_keys()
        visible=[paper for key,paper in papers.items() if key not in removed]
        trash=[paper for key,paper in papers.items() if key in removed]
        return dict(examples=[dict(id=x,title=t,desc=d) for x,t,d,_ in EXAMPLES],runs=runs,papers=visible,libraryTrash=trash,scholar=sources.scholar_status(),projects=True,baselineQuery=True,compareConditions=True,qaVersion='3.5',insights=True,researchFlow=True,historyDeletion=True,visualEvidence=True,agentFlow=True,tasks=[dict(id=k,status=v['status'],label=v.get('label',''),agent=v.get('agent',False)) for k,v in list(JOBS.items()) if v['status'] in ('working','paused','saving','selecting') or v.get('agent') and v['status']=='error'],**models.public())

def entries(keys=None):
    loaded={}
    for ref in catalog()['papers']:
        if keys is not None and ref['key'] not in keys:continue
        origin=ref['run']
        if origin not in loaded:
            try:loaded[origin]=record(origin)['papers']
            except FileNotFoundError:continue
        yield origin,ref['index'],loaded[origin][ref['index']]

def clean_deleted_run(ident):
    try:
        shutil.rmtree(OUT/ident)
    except FileNotFoundError:
        pass
    except OSError as exc:
        print('History cleanup:',ident,type(exc).__name__,flush=True)
        return False
    return True

def delete_history(ident):
    if not valid_run_id(ident) or ident in GUIDES:
        raise ValueError('请选择可以删除的研读记录')
    with LIBRARY_LOCK, JOB_LOCK:
        if JOBS.get(ident,{}).get('status') in ('working','paused','selecting','saving'):
            raise ValueError('该研读仍在进行，请在完成后删除')
        if not knowledge.run_deleted(ident):
            try:report=record(ident)
            except FileNotFoundError:raise ValueError('找不到该研读记录')
            if report['source']=='示例' or report['id']!=ident:
                raise ValueError('请选择可以删除的研读记录')
            keys=knowledge.delete_run(report)
            JOBS.pop(ident,None)
            CONTROLS.pop(ident,None)
            agent_tasks.erase(ident)
            AGENT_BODIES.pop(ident,None)
            if keys:INDEX.submit(knowledge.build,entries(keys))
        return dict(ok=True,cleanupPending=not clean_deleted_run(ident))

def update_library(action, keys):
    if action not in ('remove','restore','purge'):
        raise ValueError('文献操作无效')
    if not isinstance(keys,list) or not keys or any(not isinstance(key,str) for key in keys):
        raise ValueError('请选择需要操作的文献')
    keys=set(keys)
    with LIBRARY_LOCK:
        state=catalog()
        known={paper['key'] for paper in state['papers']+state['libraryTrash']}
        if not keys<=known:
            raise ValueError('有文献已不在库中，请刷新后重试')
        if action=='purge':
            if not keys<={p['key'] for p in state['libraryTrash']}:
                raise ValueError('只能彻底删除回收站中的文献')
            cleanup_pending=purge_library(keys)
            return dict(catalog(),cleanupPending=cleanup_pending)
        remove=action=='remove'
        knowledge.update_removed_papers(keys,remove)
        if not remove:
            INDEX.submit(knowledge.build,entries(keys))
        return catalog()

def purge_library(keys):
    """Delete cached files only when no remaining library entry uses them."""
    with JOB_LOCK, ExitStack() as locks:
        if any(state['status'] in ('working','saving','paused') for state in JOBS.values()):
            raise ValueError('有研读任务可能正在读取本地 PDF，请在任务结束后彻底删除')
        selected=[]
        remaining=[]
        for origin,_,paper in paper_occurrences(report_records()):
            pair=(origin,paper['key'])
            (selected if paper['key'] in keys else remaining).append((pair,paper))
        selected_fingerprints={close_reading.reading_fingerprint(paper) for _,paper in selected}
        remaining_fingerprints={close_reading.reading_fingerprint(paper) for _,paper in remaining}
        fingerprints={f for f in selected_fingerprints-remaining_fingerprints
                      if re.fullmatch('[0-9a-f]{64}',f)}
        stripes={int(f[:6],16)%len(close_reading.LOCKS) for f in fingerprints}
        for stripe in sorted(stripes):
            lock=close_reading.LOCKS[stripe]
            if not lock.acquire(blocking=False):
                raise ValueError('有精读正在写入相关缓存，请在生成结束后彻底删除')
            locks.callback(lock.release)
        names={paper.get('local') for _,paper in selected}-{paper.get('local') for _,paper in remaining}
        files={CACHE/name for name in names if name and name==os.path.basename(name) and name.endswith('.pdf')}
        for fingerprint in fingerprints:
            folder=close_reading.DATA/'reading'
            files.add(folder/(fingerprint+'.json'))
            files.update(folder.glob(fingerprint+'.v[0-9]*.json'))

        moved=[]
        try:
            for path in sorted(files):
                if not (path.is_file() or path.is_symlink()):continue
                staged=path.with_name('.'+path.name+'.purge-'+uuid.uuid4().hex)
                path.rename(staged)
                moved.append((path,staged))
            knowledge.purge_paper_references({pair for pair,_ in selected},keys)
        except Exception:
            for path,staged in reversed(moved):
                staged.rename(path)
            raise
        pending=0
        for _,staged in moved:
            try:staged.unlink(missing_ok=True)
            except OSError:
                pending+=1
        return pending

def is_agent_request(body):
    return body.get('deep') is True and body.get('source','综合检索') in (*SOURCES,'综合检索','本地文献') and not any(
        body.get(name) for name in ('files','zotero','select','direction'))


def persist_agent(ident):
    # Caller serializes mutations of the in-memory task record.
    agent_tasks.save(ident,AGENT_BODIES[ident],JOBS[ident])


def restore_agent_tasks():
    for ident,body,state in agent_tasks.active():
        if not valid_run_id(ident) or not state.get('agent'):continue
        if (OUT/ident/'run.json').is_file():
            state['status']='done'
            agent_tasks.save(ident,body,state)
            agent_flow.delete_checkpoint(ident,agent_tasks.CHECKPOINTS)
            continue
        if state['status'] in ('working','saving'):
            state['status']='paused'
            state['message']='上次应用退出，已保留工作流。点击继续恢复。'
        JOBS[ident]=state
        CONTROLS[ident]=research.Control(state)
        AGENT_BODIES[ident]=body
        persist_agent(ident)


def agent_job(ident,body,config,selection=None):
    state=JOBS[ident]
    control=CONTROLS[ident]
    ctx=None
    try:
        def progress():
            with JOB_LOCK:
                if ctx is not None:state['usage']=dict(ctx.meter)
                persist_agent(ident)
        local=[p for _,_,p in entries()] if body.get('source')=='本地文献' else []
        ctx=agent_flow.Context(config,control,state['trace'],state.get('usage'),progress,local)
        result=agent_flow.run_research(ident,body,ctx,agent_tasks.CHECKPOINTS,selection)
        if result.get('__interrupt__'):
            with JOB_LOCK:
                if state['status']=='cancelled':raise research.Stopped()
                state['candidates']=[dict(id=j,title=p['title'],year=p.get('year'),
                    abstract=(p.get('abstract') or '')[:420],discovery=p.get('discovery','关键词检索'),
                    relevance=p.get('relevance'),reason=p.get('reason','')) for j,p in enumerate(result['candidates'])]
                state['selectionLimit']=result['n']
                state['status']='selecting'
                state['usage']=dict(ctx.meter)
                state.pop('error',None)
                state.pop('message',None)
                state.pop('pendingSelection',None)
                persist_agent(ident)
            return
        report=result['report']
        INDEX.submit(knowledge.build,[(ident,j,p) for j,p in enumerate(report['papers'])])
        with JOB_LOCK:
            state['status']='done'
            state.pop('pendingSelection',None)
            state['usage']=dict(ctx.meter)
            state.pop('error',None)
            state.pop('message',None)
            persist_agent(ident)
        agent_flow.delete_checkpoint(ident,agent_tasks.CHECKPOINTS)
    except research.Stopped:
        with JOB_LOCK:
            state['status']='cancelled'
            persist_agent(ident)
        agent_flow.delete_checkpoint(ident,agent_tasks.CHECKPOINTS)
    except Exception as exc:
        with JOB_LOCK:
            if state['status']!='cancelled':
                state.update(status='error',error=str(exc)[:240] or type(exc).__name__)
            if ctx is not None:state['usage']=dict(ctx.meter)
            persist_agent(ident)
    finally:
        with JOB_LOCK:AGENT_ACTIVE.discard(ident)


def start_agent(ident,body,config,selection=None):
    # Must be called under JOB_LOCK. A single worker owns one task at a time.
    if ident in AGENT_ACTIVE:raise ValueError('任务正在执行，请稍候')
    AGENT_ACTIVE.add(ident)
    POOL.submit(agent_job,ident,body,config,selection)


def confirm_agent(ident,selected):
    state=JOBS[ident]
    candidates=state.get('candidates',[])
    if (state['status']!='selecting' or not isinstance(selected,list)
        or not 1<=len(selected)<=state.get('selectionLimit',0)
        or any(type(i)!=int or not 0<=i<len(candidates) for i in selected)
        or len(set(selected))!=len(selected)):
        raise ValueError('请检查选择的论文和篇数')
    config=models.current()
    if AGENT_BODIES[ident].get('model') and not config.ready:raise ValueError('请先重新配置模型，再确认选文')
    if ident in AGENT_ACTIVE:raise ValueError('选文任务正在保存，请稍后再试')
    state['status']='working'
    state.pop('error',None)
    state.pop('message',None)
    # Persist the human decision until the graph checkpoints its selection node.
    state['pendingSelection']=selected
    persist_agent(ident)
    start_agent(ident,AGENT_BODIES[ident],config,selected)
    return {'status':'working'}


def control_agent(ident,action):
    state=JOBS[ident]
    if action not in ('pause','resume','cancel'):raise ValueError('无效任务操作')
    if action=='resume' and ident not in AGENT_ACTIVE and state['status'] in ('paused','error'):
        if state['status']=='error':
            state['retries']=state.get('retries',0)+1
            if state['retries']>2:raise ValueError('已达到恢复重试上限，请创建新的研究任务')
        config=models.current()
        if AGENT_BODIES[ident].get('model') and not config.ready:raise ValueError('请先重新配置模型，再继续任务')
        state['status']='working'
        state.pop('error',None)
        state.pop('message',None)
        persist_agent(ident)
        start_agent(ident,AGENT_BODIES[ident],config,state.get('pendingSelection'))
        return 'working'
    if action=='cancel' and ident not in AGENT_ACTIVE and state['status'] in ('paused','selecting','error'):
        state['status']='cancelled'
        state.pop('candidates',None)
        state.pop('pendingSelection',None)
        persist_agent(ident)
        agent_flow.delete_checkpoint(ident,agent_tasks.CHECKPOINTS)
        return 'cancelled'
    status=CONTROLS[ident].set(action)
    if status=='cancelled':
        state.pop('candidates',None)
        state.pop('pendingSelection',None)
    persist_agent(ident)
    return status


def job(i,b,config,selection=None):
    state=JOBS[i]
    control=CONTROLS[i]
    try:
        control.check()
        topic=str(b.get('topic','')).strip()[:400]
        src=b.get('source','综合检索')
        n=max(1,min(10,int(b.get('n',5))))
        year=max(0,min(2100,int(b.get('year',0))))
        items=None
        prior_usage=None
        if selection is not None:
            items,prior_usage=selection
        elif b.get('zotero'):
            src='Zotero'
            items=zotero_local.selected(b['zotero'])
            topic=topic or (items[0]['title'] if len(items)==1 else f'Zotero 文献对比（{len(items)} 篇）')
        elif b.get('files'):
            if len(b['files'])>10:raise ValueError('最多选择 10 份 PDF')
            src='本地 PDF'
            items=[]
            seen=set()
            total=0
            for f in b['files']:
                raw=base64.b64decode(f['data'],validate=True)
                if len(raw)>MAX_SIZE or not raw.startswith(b'%PDF-'):raise ValueError('请上传不超过 32 MB 的有效 PDF')
                total+=len(raw)
                if total>64*1024*1024:raise ValueError('PDF 合计不能超过 64 MB')
                name=digest(raw)+'.pdf'
                if name in seen:continue
                seen.add(name)
                (CACHE/name).write_bytes(raw)
                items.append(dict(title=f['name'][:200],local=name,authors=[],source=src))
            state['importCount']=len(items)
            topic=topic or items[0]['title']+(' 等文献对比' if len(items)>1 else '')
        elif b.get('select'):
            src='文献库'
            items=[]
            removed=knowledge.removed_keys()
            for ref in b['select'][:10]:
                p=record(ref['run'])['papers'][int(ref['index'])]
                if p['key'] in knowledge.purged_papers(ref['run']):raise ValueError('所选文献已彻底删除')
                if p['key'] in removed:raise ValueError('所选文献已移入回收站')
                items.append(p)
            topic=topic or (items[0]['title'] if len(items)==1 else '多篇文献对比')
        elif b.get('direction') in ['citations','references']:
            p=record(b['run'])['papers'][int(b['index'])]
            src='OpenAlex'
            topic=('引用该文的论文' if b['direction']=='citations' else '参考文献')+' · '+p['title']
            state['trace'].append(dict(step='引文扩展',detail=topic,seconds=0,warning=False))
            items=merge(expand(p,b['direction']),p['title'],n)
        elif src not in [*SOURCES,'综合检索','本地文献']:raise ValueError('未知数据源')
        elif not topic:raise ValueError('请输入研究主题')
        if src=='本地文献':
            from sources import translate
            q=translate(topic)
            index={}
            items=[]
            for a in catalog()['papers']:
                if a['run'] not in index:index[a['run']]=record(a['run'])['papers']
                p=index[a['run']][a['index']]
                if max(score(q,p),score(topic,p))>0:items.append(p)
            items=merge(items,q,n,year)
        online_deep=b.get('deep') is True and src in (*SOURCES,'综合检索') and not b.get('direction')
        if online_deep and selection is None and items is None:
            from time import monotonic
            started=monotonic()
            stats=models.start_meter()
            def log(step,detail,warning=False):
                state['trace'].append(dict(step=step,detail=detail,warning=warning,seconds=round(monotonic()-started,2)))
            items=research.discover(topic,src,n,year,config if b.get('model') is True else None,log,control.check)
            if not items:raise ValueError('未找到符合条件的候选论文')
            prior_usage=dict(stats)
            if b.get('confirm') is True:
                control.check()
                with JOB_LOCK:
                    if state['status']=='cancelled':raise research.Stopped()
                    state['candidates']=[dict(id=j,title=p['title'],year=p.get('year'),
                                              abstract=(p.get('abstract') or '')[:420],discovery=p['discovery'])
                                         for j,p in enumerate(items)]
                    state['selectionLimit']=n
                    PENDING[i]=(b,config,items,prior_usage)
                    state['status']='selecting'
                return
            items=items[:n]
        library_analysis=src=='文献库' and bool(b.get('select')) and b.get('view') in ('matrix','gaps')
        if library_analysis:
            if len({p['key'] for p in items if p.get('level')!='题录'})<2:
                raise ValueError('请至少选择两篇有全文或摘要的不同论文')
            state['view']=b['view']
        result=run(i,topic,src,n,year,items,b.get('model') is True and not library_analysis,state['trace'],config,
                   deep=b.get('deep') is True,control=control,prepared=library_analysis,
                   prior_usage=prior_usage)
        INDEX.submit(knowledge.build,[(i,j,p) for j,p in enumerate(result['papers'])])
        state['status']='done'
    except research.Stopped:
        state['status']='cancelled'
    except Exception as exc:
        if state['status']=='cancelled':return
        state.update(status='error',error=error(exc) if not isinstance(exc,FileNotFoundError) else '找不到相应的本地文件')
    finally:
        for k in list(JOBS)[:-60]:
            if JOBS.get(k,{}).get('status') in ('done','error','cancelled'):
                JOBS.pop(k,None)
                CONTROLS.pop(k,None)

def confirm_selection(ident,selected):
    with JOB_LOCK:
        if ident in AGENT_BODIES:return confirm_agent(ident,selected)
        if ident not in PENDING or JOBS[ident]['status']!='selecting':
            raise ValueError('该任务已确认或已取消')
        body,config,items,stats=PENDING[ident]
        state=JOBS[ident]
        if (not isinstance(selected,list) or not 1<=len(selected)<=state['selectionLimit']
                or any(type(i) is not int or not 0<=i<len(items) for i in selected)
                or len(set(selected))!=len(selected)):
            raise ValueError('请检查选择的论文和篇数')
        chosen=[items[i] for i in selected]
        del PENDING[ident]
        state.pop('candidates',None)
        state['trace'].append(dict(step='选文确认',detail=f'用户确认 {len(chosen)} 篇',warning=False,seconds=0))
        state['status']='working'
        POOL.submit(job,ident,body,config,(chosen,stats))
        return {'status':'working'}


class Handler(BaseHTTPRequestHandler):
    def reply(self,body,code=200,mime='application/json; charset=utf-8',filename=None):
        if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; object-src 'self'; base-uri 'none'")
        if filename:self.send_header('Content-Disposition','attachment; filename="'+filename+'"')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.headers.get('Host') not in HOSTS:return self.reply({},403)
        path=urlsplit(self.path).path
        try:
            if re.fullmatch(r'/project/[a-f0-9]{32}/[a-f0-9]{32}\.pdf',path):
                _,_,ident,key=path.split('/')
                return self.reply(projects.pdf(ident,key[:-4]),mime='application/pdf')
            if re.fullmatch(r'/project/[a-f0-9]{32}/[0-9]{1,6}\.(md|csv)',path):
                _,_,ident,name=path.split('/')
                n,fmt=name.split('.')
                return self.reply(projects.export(ident,int(n),fmt),mime='application/octet-stream',filename='review-'+name)
            if path=='/api/version':return self.reply({'app':'Paper Agent','version':4,'release':'4.0.0','agentGraph':'LangGraph'})
            if path=='/api/zotero':
                try:return self.reply({'items':zotero_local.listing()})
                except ValueError as exc:return self.reply({'error':str(exc)},400)
            if path=='/api/catalog':return self.reply(catalog())
            if path=='/api/index':return self.reply(knowledge.status())
            if re.fullmatch(r'/api/visuals/[a-z0-9-]+/\d+',path):
                _,_,_,ident,index=path.split('/')
                paper=visual_paper(ident,int(index))
                layout=knowledge.paper_layout(paper)
                return self.reply({k:layout[k] for k in ('visuals','pages','ocrPages','unreadablePages')})
            if re.fullmatch(r'/visual/[a-z0-9-]+/\d+/\d+-\d+\.png',path):
                _,_,ident,index,name=path.split('/')
                paper,item=visual_item(ident,int(index),name[:-4])
                return self.reply(knowledge.visual_png(paper,item),mime='image/png')
            if path.startswith('/api/jobs/'):
                ident=path.split('/')[-1]
                if ident in JOBS:return self.reply(JOBS[ident])
                saved=agent_tasks.get(ident)
                if saved:return self.reply(saved[1])
                raise KeyError(ident)
            if path.startswith('/api/runs/'):
                item=display_record(record(path.split('/')[-1]))
                query=parse_qs(urlsplit(self.path).query)
                if query.get('analysis')==['1']:
                    selected=int(query['paper'][0]) if 'paper' in query else None
                    if selected is not None and not 0<=selected<len(item['papers']):raise ValueError('无效论文编号')
                    item=insights.enrich(item,selected)
                    if not item.get('libraryOnly'):
                        path_to_gaps=OUT/item['id']/'model-gaps.json'
                        if path_to_gaps.is_file():item['modelGaps']=json.loads(path_to_gaps.read_text())
                return self.reply(item)
            if re.fullmatch('/download/[a-z0-9-]+/[a-z_.0-9]+',path):
                _,_,i,name=path.split('/')
                if not valid_run_id(i) or knowledge.run_deleted(i):raise FileNotFoundError(i)
                if name in publishing.OFFICE:
                    item=display_record(record(i))
                    if name in ('comparison.xlsx','office.zip'):item=insights.enrich(item)
                    try:raw=publishing.export(item,name)
                    except Exception:
                        import traceback
                        traceback.print_exc()
                        return self.reply({'error':'生成报告失败，请查看服务日志'},500)
                    return self.reply(raw,mime=publishing.OFFICE[name],filename=name)
                if name in FILES+['report.zip']:
                    return self.reply((OUT/i/name).read_bytes(),mime='application/octet-stream',filename=name)
            if re.fullmatch(r'/pdf/[a-z0-9-]+/\d+',path):
                _,_,i,j=path.split('/')
                f=CACHE/display_record(record(i))['papers'][int(j)]['local']
                return self.reply(f.read_bytes(),mime='application/pdf')
            if path=='/':path='/index.html'
            if re.fullmatch(r'/[\w.-]+\.(css|html|svg|js|ico)',path):
                return self.reply((ASSETS/'web'/path[1:]).read_bytes(),mime=mimetypes.guess_type(path)[0]+'; charset=utf-8')
        except (FileNotFoundError,ValueError,IndexError,KeyError):pass
        return self.reply({'error':'内容不存在'},404)
    def do_POST(self):
        host=self.headers.get('Host')
        if host not in HOSTS or self.headers.get('Origin','http://'+host)!='http://'+host or self.headers.get_content_type()!='application/json':return self.reply({},403)
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<92*1024*1024:raise ValueError('请求过大，文件总计请控制在 64 MB 内')
            b=json.loads(self.rfile.read(size))
            if not isinstance(b,dict):raise ValueError()
            if self.path=='/api/inline-zh':
                try:return self.reply({'translations':inline_zh.translate(b.get('texts'))})
                except ValueError:return self.reply({'error':'请缩短翻译片段'},400)
                except Exception:return self.reply({'error':'本机英译中模型未就绪'},503)
            if self.path=='/api/scholar-settings':
                return self.reply(sources.scholar_settings(b['key']))
            if self.path=='/api/projects':
                try:return self.reply(projects.execute(b,entries))
                except (ValueError,FileNotFoundError) as exc:
                    return self.reply({'error':str(exc)[:160] if isinstance(exc,ValueError) else '项目或文件不存在'},400)
                except Exception:return self.reply({'error':'项目处理失败，请检查文件或刷新重试'},500)
            if self.path=='/api/translate':
                try:
                    papers=display_record(record(b.get('id')))['papers']
                    i=b.get('paper')
                    if type(i)!=int or not 0<=i<len(papers) or papers[i].get('purged'):
                        raise ValueError('文献不可用')
                    result=translation.run(papers[i],b)
                except ValueError as exc:
                    return self.reply({'error':str(exc)[:150]},400)
                except Exception:
                    return self.reply({'error':'翻译失败，原文和研读结果未改动'},500)
                if isinstance(result,bytes):
                    return self.reply(result,mime='application/pdf',filename=f'paper-{i+1}-dual.pdf')
                return self.reply(result)
            if self.path in ('/api/settings','/api/chat','/api/index'):
                try:
                    if self.path=='/api/settings':return self.reply(models.settings(b))
                    if self.path=='/api/chat':
                        return self.reply(knowledge.chat(b,{p['key'] for p in catalog()['papers']}))
                    if not knowledge.STATE['running']:INDEX.submit(knowledge.build,entries(),True)
                    return self.reply({'ok':True})
                except ValueError as exc:return self.reply({'error':str(exc)[:150]},400)
                except Exception:return self.reply({'error':'处理失败，请检查本地索引及模型依赖'},500)
            if self.path in ('/api/reading','/api/research-gaps','/api/matrix'):
                item=record(b['id'])
                if item.get('libraryOnly') and self.path!='/api/reading':
                    return self.reply({'error':'该入口仅提供单篇精读'},400)
                if self.path=='/api/matrix':
                    return self.reply(insights.custom_matrix(item,b.get('columns')))
                c=models.current()
                if b.get('model') is not True or not c.ready:
                    return self.reply({'error':'请先启用并配置模型'},400)
                try:
                    if self.path=='/api/reading':
                        index=b.get('index')
                        if type(index) is not int or not 0<=index<len(item['papers']):
                            return self.reply({'error':'无效的论文编号'},400)
                        guide,cached=close_reading.model_reading(item['papers'][index],c,refresh=b.get('refresh') is True,origin=item['id'])
                        return self.reply(dict(guide=guide,cached=cached))
                    result=insights.generate_gaps(item,c)
                    with LIBRARY_LOCK:
                        if knowledge.run_deleted(item['id']):raise ValueError('该研读记录已彻底删除')
                        datafile(OUT/item['id']/'model-gaps.json',result)
                    return self.reply(result)
                except ValueError as exc:return self.reply({'error':str(exc)[:200]},400)
            if self.path=='/api/selection':
                return self.reply(confirm_selection(b['id'],b.get('selected')))
            if self.path=='/api/visual-analysis':
                try:
                    index=b.get('index')
                    if type(index) is not int or index<0:raise ValueError('无效论文编号')
                    paper,item=visual_item(b['id'],index,b.get('visual'))
                    return self.reply(models.analyze_visual(knowledge.visual_png(paper,item),item,paper['title']))
                except (ValueError,FileNotFoundError) as exc:
                    return self.reply({'error':str(exc)[:200]},400)
            if self.path=='/api/history':
                try:
                    if b.get('action')!='purge':raise ValueError('研读历史操作无效')
                    return self.reply(delete_history(b.get('id')))
                except ValueError as exc:
                    return self.reply({'error':str(exc)},400)
                except (OSError,sqlite3.Error):
                    return self.reply({'error':'无法删除研读记录，请检查本地数据目录权限后重试'},500)
            if self.path=='/api/library':
                try:
                    return self.reply(update_library(b.get('action'),b.get('keys')))
                except ValueError as exc:
                    return self.reply({'error':str(exc)},400)
                except (OSError,sqlite3.Error):
                    return self.reply({'error':'无法完成彻底删除，请检查本地数据目录权限后重试'},500)
            if self.path=='/api/control':
                with JOB_LOCK:
                    if b['id'] in AGENT_BODIES:
                        try:return self.reply({'status':control_agent(b['id'],b['action'])})
                        except ValueError as exc:return self.reply({'error':str(exc)},400)
                    status=CONTROLS[b['id']].set(b['action'])
                    if status=='cancelled':
                        PENDING.pop(b['id'],None)
                        JOBS[b['id']].pop('candidates',None)
                return self.reply({'status':status})
            if self.path=='/api/jobs':
                if not isinstance(b,dict):raise ValueError('无效参数')
                i=datetime.now().strftime('%Y%m%d-%H%M%S-')+uuid.uuid4().hex[:8]
                with JOB_LOCK:
                    JOBS[i]=dict(status='working',trace=[],label=str(b.get('topic') or b.get('source') or '文献研读')[:90])
                    CONTROLS[i]=research.Control(JOBS[i])
                    if is_agent_request(b):
                        body={k:b[k] for k in ('topic','source','n','year','confirm','deep','model') if k in b}
                        JOBS[i]['agent']=True
                        AGENT_BODIES[i]=body
                        persist_agent(i)
                        start_agent(i,body,models.current())
                    else:POOL.submit(job,i,b,models.current())
                return self.reply(dict(id=i))
            if self.path=='/api/notes':
                with LIBRARY_LOCK:
                    r=record(b['id'])
                    if r.get('libraryOnly'):raise ValueError('该入口仅提供单篇精读')
                    r['notes']=str(b['notes'])[:30000]
                    datafile(OUT/r['id']/'run.json',r)
                return self.reply(dict(ok=True))
        except (ValueError,KeyError,TypeError,FileNotFoundError):pass
        return self.reply(dict(error='请求无效，请检查文件大小及格式'),400)

def main():
    restore_agent_tasks()
    for ident in knowledge.deleted_runs():
        if valid_run_id(ident) and ident not in GUIDES:clean_deleted_run(ident)
    if any(not (OUT/i/'run.json').exists() for i in GUIDES):
        import agent
        agent.examples()
    server=LocalServer(('127.0.0.1',PORT),Handler)
    INDEX.submit(knowledge.build,entries())
    home=f'http://127.0.0.1:{PORT}/'
    print('Paper Agent · '+home+'  按 Ctrl+C 停止',flush=True)
    if os.environ.get('PAPER_OPEN')=='1':webbrowser.open(home)
    try:server.serve_forever()
    except KeyboardInterrupt:server.server_close()

if __name__=='__main__':main()
