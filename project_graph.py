"""Bounded, local-first evidence review. Candidate passages never imply a matched experiment."""
from typing import TypedDict
import re

from langgraph.graph import StateGraph, START, END
import insights as ix
import knowledge
import pdf_layout
import sources
from comparison_route import records

FIELDS = ('方法','数据集','划分或协议','指标','单位','基线','结果')
RULES = {
    '方法': re.compile(r'\b(?:we (?:propose|introduce|present|develop|design)|our (?:method|approach|model|architecture))\b|本文提出|我们提出',re.I),
    '数据集':ix.DATASETS,
    '划分或协议':re.compile(r'\b(?:test|dev|validation|training|held[- ]out) (?:set|split|data)|\bcross[- ]validation|\b(?:zero|few)[- ]shot|averaged over|测试集|验证集|交叉验证',re.I),
    '指标':ix.METRICS,
    '单位':re.compile(r'\d\s*(?:%|ms\b|seconds?\b|milliseconds?\b|tokens/s|GB\b|秒)|percentage points?',re.I),
    '基线':re.compile(r'\bbaselines?\b|基线',re.I),
    '结果':ix.RESULT,
}
MORE = {
    '方法':ix.METHOD, '数据集':re.compile(r'\bdatasets?\b|\bbenchmarks?\b|数据集',re.I),
    '划分或协议':re.compile(r'\b(?:splits?|evaluation protocol|random seeds?|fine-tuning settings|test folds?)\b|划分|实验设置',re.I),
    '指标':re.compile(r'\b(?:evaluation metric|error rate|correlation|macro-average|score function)\b|评估指标',re.I),
    '单位':re.compile(r'\b(?:percent|milliseconds|seconds per|frames per second)\b|百分比',re.I),
    '基线':re.compile(r'compared (?:with|to)|compare (?:with|against)|comparison (?:with|against)|对比方法',re.I),
    '结果':ix.METRICS,
}
BUDGET = 15
COLS = ('dataset','split','protocol','metric','unit','baseline','value')


def search(query, providers):
    found, log = [], []
    for provider in providers:
        if provider not in ('arXiv','Crossref'):
            raise ValueError('不支持该来源')
        try:
            papers=sources.SOURCES[provider](query,10)
            found.extend(papers)
            status=f'{len(papers)} 条'
        except Exception as exc:
            status='失败 · '+sources.error(exc)
        log.append(f'{provider} · {query} · {status}')
    merged=sources.merge(found,query,len(found))
    log.append(f'合并前 {len(found)} 条，标题 / DOI / arXiv 去重后 {len(merged)} 条')
    return merged,log


def strict_rows(segments, target):
    # Never join separate ordinary rows or infer units from a metric name.
    for pg,sec,text in segments:
        if not pg or ix.EXCLUDE.search(sec) or '跨列 / 未对齐' in text:
            continue
        for row,quote in records({'content':text},target):
            if all(k in row for k in COLS):
                yield row,pg,quote,'标注记录'
        if not sec.startswith('表格原文') or ' | ' not in text:
            continue
        cells=text.split(' | ')[1:]
        pairs=[cell.split(': ',1) for cell in cells if ': ' in cell]
        fields={k.lower():v for k,v in pairs}
        if len(fields)!=len(pairs) or len(pairs)!=len(cells) or not all(k in fields for k in COLS):
            continue
        if set(fields)!=set(COLS)|{'method'} or not fields.get('method') or not re.fullmatch(r'-?\d+(?:\.\d+)?',fields['value']):
            continue
        if all(re.fullmatch(r'[\w%+.-]+',fields[k]) and fields[k].lower() not in ('-','na','unknown','none','missing','null') for k in COLS):
            yield fields,pg,text,'表格整行'


def passage_pool(segments):
    for pg,section,s in ix.sentences(segments):
        if not pg or len(s)>900 or ix.EXCLUDE.search(section):
            continue
        table=section.startswith('表格原文')
        if table and (re.search(r': (?:[0-9.]+[A-Z]? ){2,}[0-9.]',s) or ' | ' not in s or '跨列 / 未对齐' in s or
                      any(len(cell.split(': ',1)[0])>60 for cell in s.split(' | ')[1:])):
            continue
        if pdf_layout.is_structure(section) and not table:
            continue
        if re.search(r'\[T\d+ R\d+ ',s):
            continue
        yield dict(page=pg,section=section[:200],quote=s,kind='表格行（重建）' if table else '正文')


def lookup(pool, field, query, extra=False):
    rule=(MORE if extra else RULES)[field]
    best=None
    for item in pool:
        s=item['quote']
        table=item['kind'].startswith('表格')
        match=rule.search(s)
        if field=='结果':
            if not ix.NUMBER.search(s):continue
            if table:
                if not (ix.METRICS.search(s) or ix.DATASETS.search(s)):continue
            elif not match or not (ix.RESULT.search(s) or ix.METRICS.search(s)):continue
        elif not match:continue
        if field=='方法' and table:continue
        if field=='单位' and not ix.METRICS.search(s):continue
        weight=len(query & knowledge.terms(s))+2*bool(ix.EXP.search(s))
        if field=='方法':weight+=5*bool(ix.NOVEL.search(s))+2*(item['page']==1)
        if table and field=='结果':weight+=2
        if field=='结果':weight+=4*bool(ix.METRICS.search(s))+2*bool(ix.RESULT.search(s))
        if field=='单位':weight+=6*bool(ix.METRICS.search(s))
        if field=='基线':weight+=2*bool(re.search('compare|baseline[s]? (?:is|are|include)',s,re.I))
        if field=='数据集':weight+=2*bool(ix.METRICS.search(s))
        weight-=len(s)/500
        if not best or weight>best[0]:best=(weight,item)
    return best[1] if best else None


class Review(TypedDict, total=False):
    rows:list
    log:list
    gaps:list
    used:int
    verdict:str
    values:list
    direction:dict


def run(papers,question,path_for,idea='',reverse='',target='T1 R1'):
    pools={}
    query=knowledge.terms(sources.translate(question))
    def extract(state):
        rows,log=[],[]
        for i,p in enumerate(papers,1):
            row=dict(title=p['title'],id=p['id'],fields={},strict=[],status='无全文 · 不参与数值核对')
            rows.append(row)
            if not p.get('file'):continue
            try:
                path=path_for(p)
                if sources.digest(path.read_bytes())!=p['file']:raise ValueError('PDF 内容已变化')
                stamp=path.stat()
                layout=knowledge._reading_blocks(path,stamp.st_mtime_ns,stamp.st_size)
                seg=layout['segments']
                pool=pools[p['id']]=list(passage_pool(seg))
                row['status']=f"PDF · {layout['pages']} 页"
                if layout.get('unreadablePages'):row['status']+=' · 部分页不可读'
                if layout.get('ocrPages'):row['status']+=' · 含 OCR，需核对'
                if not pool:row['status']+=' · 无可用普通段落'
                for field in FIELDS:
                    item=lookup(pool,field,query)
                    if item:row['fields'][field]=dict(item,id=f'P{i}-E{FIELDS.index(field)+1}')
                table=lookup([e for e in pool if e['kind'].startswith('表格')],'结果',query)
                if table:row['table']=dict(table,id=f'P{i}-T1')
                for values,pg,quote,kind in strict_rows(seg,target):
                    if pg in layout.get('ocrPages',[]):continue
                    row['strict'].append(dict(values=values,page=pg,quote=quote,kind=kind,id=f'P{i}-S{len(row["strict"])+1}'))
                    if len(row['strict'])>=2:break
                log.append(f'P{i} · {len(pool)} 条候选 · 首轮 {len(row["fields"])}/{len(FIELDS)} 项')
            except Exception as exc:
                pools.pop(p['id'],None)
                row.update(status='无法解析 PDF · '+type(exc).__name__,fields={},strict=[])
                log.append(f'P{i} · '+row['status'])
        gaps=[(i,k) for k in FIELDS for i,r in enumerate(rows) if pools.get(r['id']) and k not in r['fields']]
        return dict(rows=rows,log=log,gaps=gaps,used=0)

    def refill(s):
        i,field=s['gaps'][0]
        rows=list(s['rows'])
        row=rows[i]=dict(rows[i],fields=dict(rows[i]['fields']))
        item=lookup(pools[row['id']],field,query,True)
        if item:row['fields'][field]=dict(item,id=f'P{i+1}-E{FIELDS.index(field)+1}')
        msg=f'补查 P{i+1} · {field} · '+('命中 '+row['fields'][field]['id'] if item else '缺失')
        return dict(rows=rows,used=s['used']+1,gaps=s['gaps'][1:],log=s['log']+[msg])

    def decide(s):
        rows=s['rows']
        vals=[]
        verdict='条件不明或同表多行，保留原文候选，不排名'
        if len(rows)>=2 and all(len(r['strict'])==1 for r in rows):
            facts=[r['strict'][0] for r in rows]
            mismatch=[k for k in COLS[:-1] if len({f['values'][k] for f in facts})!=1]
            if mismatch:verdict='条件冲突 · '+', '.join(mismatch)+'，不排名'
            elif len({f['kind'] for f in facts})==1:
                verdict='仅列各自报告值，条件字面一致不代表同场实验'
                vals=facts
        return dict(verdict=verdict,values=vals,log=s['log']+[f'本地补查 {s["used"]}/{BUDGET} 次，未查 {len(s["gaps"])} 项',verdict])

    def navigate(s):
        # No automatic egress: only a separately confirmed public query can leave the machine.
        external,log=search(reverse,['arXiv','Crossref']) if reverse else ([],['仅在本项目反查；未联网'])
        log.append(f'公开反查 {2 if reverse else 0}/2 次；不递归扩展引用')
        terms=knowledge.terms(sources.translate(idea or question))
        candidates=[]
        challenges=[]
        terms=terms-{'for','and','with','the','are','how','does','can','use','from'}
        for p in papers+external:
            items=pools.get(p.get('id'),[])
            if p.get('abstract') and not p.get('file'):
                items=[dict(quote=p['abstract'][:800],kind='摘要',page=None)]
            for it in items+[dict(quote=p['title'],page=None,kind='题录')]:
                overlap=terms & knowledge.terms(it['quote'])
                if not overlap:continue
                if (it['page'] and len(overlap)>=2 and
                    re.search(r'\b(?:compar(?:e|ed|ing|ison)|versus|vs|ablation|similar|no improvement|outperform[a-z]*)\b|对比|消融|未改善',it['quote'],re.I)):
                    challenges.append((len(overlap),dict(it,title=p['title'],paper=p['id'],overlap=sorted(overlap))))
                score=len(overlap)+0.25*bool(it['page'])+0.15*bool(ix.METHOD.search(it['quote']))
                candidates.append((score,dict(it,title=p['title'],url=p.get('url'),paper=p.get('id'),
                                             overlap=sorted(overlap),unconfirmed=sorted(terms-overlap))))
        closest=[]
        for _,hit in sorted(candidates,key=lambda x:-x[0]):
            if any(sources.norm(h['title'])==sources.norm(hit['title']) for h in closest):continue
            closest.append(hit)
            if len(closest)==3:break
        challenge=max(challenges,key=lambda h:h[0])[1] if challenges else None
        if challenge:
            log.append('反证线索 · '+challenge['title']+' · 第 '+str(challenge['page'])+' 页 · '+' / '.join(challenge['overlap']))
        limitation=next((dict(it,paper=p['id'],title=p['title']) for p in papers for it in pools.get(p['id'],[])
                         if ix.LIMIT.search(it['quote']) or ix.FUTURE.search(it['quote'])),None)
        # Juxtapose cited descriptions without assuming terms missing in one excerpt
        # were absent from the paper. These are leads rather than novelty judgments.
        methods=[dict(r['fields']['方法'],title=r['title'],paper=r['id']) for r in s['rows'] if '方法' in r['fields']]
        contrast=methods[:2]
        hypothesis=idea or ('在相同划分下，能否通过单变量改动缓解《'+limitation['title']+'》提到的限制？' if limitation
                           else '固定评测条件，检验两种方法的差异能否复现' if len(contrast)==2 else '证据不足，请先填写候选改动并补全文')
        base=closest[0]['title'] if closest else '待选择的可复现论文'
        # A scoped suggestion, not a machine-generated statement of novelty.
        if idea:
            hypothesis='待检验的改动：'+idea
        experiment=f'先核对《{base}》的实现和评测口径。固定同一测试划分、指标、基线和种子，抽 30 条样本，原方法与候选改动各跑一次。记录逐例差异；无改善先停止，不据此推断泛化。'
        if idea and closest:
            experiment=experiment.replace('候选改动','「'+idea+'」')
        if not closest:experiment='先补入相关全文或换用论文中的术语反查。找到可复现的基线前，不安排效果对比。'
        return dict(direction=dict(idea=hypothesis,closest=closest,challenge=challenge,contrast=contrast,limitation=limitation,experiment=experiment,
                                   query=reverse,status='待验证 · 未检出不代表新颖'),log=s['log']+['反查项目内 '+str(len(papers))+' 篇']+log)
    graph=StateGraph(Review)
    for fn in (extract,refill,decide,navigate):graph.add_node(fn.__name__,fn)
    graph.add_edge(START,'extract')
    for node in ['extract','refill']:
        graph.add_conditional_edges(node,lambda s:'refill' if s['gaps'] and s['used']<BUDGET else 'decide',
                                    {'refill':'refill','decide':'decide'})
    graph.add_edge('decide','navigate')
    graph.add_edge('navigate',END)
    return graph.compile().invoke({'log':[]},{'recursion_limit':32})
