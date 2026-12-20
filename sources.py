"""Federated discovery. No user-provided URL is accepted as a download target."""
import hashlib, json, os, re, time, threading, urllib.parse as url, urllib.request as http
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from xml.etree import ElementTree as ET
from html import unescape
from urllib.error import HTTPError

ASSETS=Path(__file__).resolve().parent
ROOT=Path(os.environ.get('PAPER_DATA_ROOT',ASSETS))
DATA=ROOT/'data'
CACHE=DATA/'pdf'
CACHE.mkdir(exist_ok=True,parents=True)
MAX_SIZE=32*1024*1024
ARX=r'\d{4}\.\d{4,5}(?:v\d+)?'
PUBLIC={'arxiv.org','www.arxiv.org','aclanthology.org','openreview.net','proceedings.mlr.press','papers.nips.cc','proceedings.neurips.cc','www.jmlr.org','jmlr.org','openaccess.thecvf.com','www.nature.com','www.frontiersin.org','journals.plos.org'}
def allowed(u):
    p=url.urlsplit(u)
    return p.scheme=='https' and p.netloc.lower() in PUBLIC
class Redirect(http.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl): raise ValueError('未受支持的下载地址')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def fetch(u,timeout=12,headers=None):
    req=http.Request(u,headers={'User-Agent':'PaperAgent/1.0 (local academic reader)'})
    for name,value in (headers or {}).items():
        req.add_unredirected_header(name,value)
    with http.build_opener(Redirect).open(req,timeout=timeout) as resp:
        b=resp.read(MAX_SIZE+1)
        if len(b)>MAX_SIZE: raise ValueError('文件超过 32 MB')
        return b
def error(e):
    if isinstance(e,HTTPError): return '请求过多，稍后再试' if e.code==429 else 'HTTP '+str(e.code)
    if isinstance(e,ValueError): return str(e)[:120]
    return '网络超时或连接失败'
def clean(s):return ' '.join(unescape(re.sub('<[^>]*>',' ',s or '')).split())
def digest(x):return hashlib.sha256(x).hexdigest()
def datafile(path,obj):
    t=path.with_suffix('.tmp'+str(threading.get_ident()))
    t.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    t.replace(path)
def getjson(endpoint,**kwargs):
    return json.loads(fetch(endpoint+'?'+url.urlencode(kwargs)))
def oa_params():
    k=os.getenv('OPENALEX_API_KEY')
    return {'api_key':k} if k else {}
OA='https://api.openalex.org/works'
def oa_item(x):
    abstract=x.get('abstract_inverted_index') or {}
    words=sorted((pos,word) for word,positions in abstract.items() for pos in positions)
    doi=(x.get('doi') or '').split('doi.org/')[-1]
    locs=[x.get('best_oa_location') or {}]+(x.get('locations') or [])
    pdf=next((l['pdf_url'] for l in locs if l.get('pdf_url') and allowed(l['pdf_url'])),None)
    a=re.search(r'(?:arxiv\.org/(?:abs|pdf)/|arxiv\.)('+ARX+')',str(locs)+doi,re.I)
    return dict(title=clean(x.get('title')),authors=[v['author']['display_name'] for v in x['authorships'] if v['author'].get('display_name')],year=x.get('publication_year'),url=x.get('doi') or x['id'],oa=x['id'].split('/')[-1],doi=doi,pdf=pdf,arxiv=a[1] if a else None,abstract=' '.join(w for _,w in words),source='OpenAlex',cited=x.get('cited_by_count'))
def openalex(q,n):
    return [oa_item(x) for x in getjson(OA,search=q,per_page=n,**oa_params())['results']]
def expand(p,direction):
    ident=p.get('oa') or ('https://doi.org/'+(p.get('doi') or '10.48550/arXiv.'+p['arxiv']))
    try:x=getjson(OA+'/'+url.quote(ident,safe=':/'),**oa_params())
    except HTTPError as exc:
        if exc.code!=404:raise
        hits=openalex(p['title'],5)
        hit=next((a for a in hits if norm(a['title'])==norm(p['title'])),None)
        if not hit:return []
        x=getjson(OA+'/'+hit['oa'],**oa_params())
    if direction=='references':
        ids='|'.join(i.split('/')[-1] for i in x.get('referenced_works',[])[:15])
        if not ids: return []
        query='openalex:'+ids
    else:query='cites:'+x['id'].split('/')[-1]
    return [oa_item(it) for it in getjson(OA,filter=query,per_page=15,**oa_params())['results']]
def crossref(q,n):
    result=[]
    for x in getjson('https://api.crossref.org/works',**{'query.title':q,'rows':n} )['message']['items']:
        if not x.get('title'):continue
        result.append(dict(title=clean(x['title'][0]),authors=[clean(a.get('given','')+' '+a.get('family',a.get('name',''))) for a in x.get('author',[])],doi=x['DOI'],year=x.get('published',{}).get('date-parts',[[None]])[0][0],url=x['URL'],abstract=clean(x.get('abstract')),source='Crossref'))
    return result
class ScholarError(ValueError):
    """Only safe, fixed messages may reach the task log."""


_s2_lock=threading.Lock()
_s2_next=0.
_s2_cooldown=0.
_s2_session=''


def scholar_settings(key):
    global _s2_session,_s2_cooldown
    if not isinstance(key,str) or len(key)>512 or (key and not re.fullmatch(r'[!-~]+',key)):
        raise ValueError('密钥格式无效')
    with _s2_lock:
        if key!=_s2_session:
            _s2_session=key
            _s2_cooldown=0.
    return scholar_status()


def scholar_status():
    return dict(configured=bool(_s2_session or os.getenv('S2_API_KEY','').strip()),
                session=bool(_s2_session),cooldown=max(0,int(_s2_cooldown-time.monotonic()+.99)))


def _retry_delay(headers):
    value=(headers or {}).get('Retry-After','')
    try:
        return max(2,int(value))
    except (TypeError,ValueError):
        from email.utils import parsedate_to_datetime
        try:return max(2,int(parsedate_to_datetime(value).timestamp()-time.time())+1)
        except (TypeError,ValueError,OverflowError,AttributeError):return 2


def _scholar_request(endpoint):
    global _s2_next,_s2_cooldown
    with _s2_lock:
        key=_s2_session or os.getenv('S2_API_KEY','').strip()
        if key and not re.fullmatch(r'[!-~]+',key):
            raise ScholarError('S2_API_KEY 格式无效，请检查检索设置')
        delay=scholar_status()['cooldown']
        if delay:raise ScholarError(f'HTTP 429 限流冷却中，{delay} 秒后再试')
        for attempt in range(2):
            time.sleep(max(0,_s2_next-time.monotonic()))
            _s2_next=time.monotonic()+1.1
            try:
                return fetch(endpoint,timeout=8,headers={'x-api-key':key} if key else {})
            except HTTPError as exc:
                status=exc.code
                delay=_retry_delay(exc.headers)
                exc.close()
                if status in (401,403):
                    raise ScholarError(f'HTTP {status}，请检查 Semantic Scholar 密钥及权限') from None
                if status not in (429,500,502,503,504):
                    raise ScholarError(f'检索请求失败 · HTTP {status}') from None
                if attempt or delay>5:
                    if status==429:
                        delay=max(delay,45)
                        _s2_cooldown=time.monotonic()+delay
                        raise ScholarError(f'HTTP 429 限流，{delay} 秒后再试或检查检索密钥') from None
                    raise ScholarError(f'服务暂时不可用 · HTTP {status}') from None
                _s2_next=time.monotonic()+delay
            except OSError:
                if attempt:raise ScholarError('连接失败或超时，已重试一次') from None
                _s2_next=time.monotonic()+2


def scholar(q,n):
    endpoint='https://api.semanticscholar.org/graph/v1/paper/search?'+url.urlencode(dict(
        query=q,fields='title,authors,year,abstract,externalIds,openAccessPdf,url,citationCount',limit=n))
    try:
        payload=json.loads(_scholar_request(endpoint))
    except (json.JSONDecodeError,UnicodeDecodeError):
        raise ScholarError('服务返回无法解析的数据') from None
    if not isinstance(payload,dict) or not isinstance(payload.get('data'),list):
        if isinstance(payload,dict) and payload.get('total')==0:return []
        raise ScholarError('服务返回缺少论文列表')
    papers=[]
    for x in payload['data']:
        if not isinstance(x,dict) or not isinstance(x.get('title'),str) or not x['title'].strip():continue
        ids=x.get('externalIds') or {}
        link=x.get('openAccessPdf') or {}
        papers.append(dict(title=x['title'],authors=[a['name'] for a in x.get('authors') or [] if isinstance(a,dict) and a.get('name')],
             year=x.get('year'),abstract=x.get('abstract') or '',doi=ids.get('DOI'),arxiv=ids.get('ArXiv'),
             pdf=link.get('url'),url=x.get('url') or '',source='Semantic Scholar',cited=x.get('citationCount')))
    return papers

arxiv_lock=threading.Lock()
last_arxiv=0
def arxiv(q,n):
    global last_arxiv
    params={'max_results':n,'start':0}
    if re.fullmatch(ARX,q):params['id_list']=q
    else:params['search_query']=' AND '.join('all:'+t for t in re.findall(r'[\w-]+',q)[:8])
    with arxiv_lock:
        time.sleep(max(0,3.1-(time.monotonic()-last_arxiv)))
        last_arxiv=time.monotonic()
        raw=fetch('https://export.arxiv.org/api/query?'+url.urlencode(params),timeout=10)
    papers=[]
    for e in ET.fromstring(raw).findall('{*}entry'):
        i=e.findtext('{*}id').split('/')[-1]
        if not re.fullmatch(ARX,i):continue
        papers.append(dict(title=clean(e.findtext('{*}title')),year=int(e.findtext('{*}published')[:4]),authors=[a.text for a in e.findall('{*}author/{*}name')],arxiv=i,url='https://arxiv.org/abs/'+i,abstract=clean(e.findtext('{*}summary')),doi=e.findtext('{*}doi'),source='arXiv'))
    return papers
def library():
    return [json.loads(f.read_text()) for f in sorted((DATA/'meta').glob('*.json'))]
def norm(title):return re.sub('[^a-z0-9\u4e00-\u9fff]','',title.lower())
def score(q,p):
    words=set(re.findall(r'[\w]+',q.lower()))-{'and','for','the','of','in','with','a','to'}
    t=norm(p['title'])
    if not words:return 0
    if norm(q)==t or q==p.get('arxiv') or q==p.get('doi'):return 1.8
    body=set(re.findall(r'\w+',p.get('abstract','').lower()))
    title=set(re.findall(r'\w+',p['title'].lower()))
    return (len(words & title)+0.32*len(words & body))/len(words)+(0.55 if len(norm(q))>=3 and norm(q) in t else 0)
def merge(items,q,n,year=0):
    unique={}
    bykey={}
    for it in items:
        if not it.get('title') or (it.get('year') or 0)<year:continue
        keys=[norm(it['title'])]
        if it.get('doi'):keys.append('doi:'+it['doi'].lower())
        if it.get('arxiv'):keys.append('a:'+it['arxiv'].split('v')[0])
        k=next((bykey[s] for s in keys if s in bykey),keys[0])
        p=unique.setdefault(k,dict(it))
        for s in keys:bykey[s]=k
        for f,v in it.items():
            if v and not p.get(f):p[f]=v
        p['sources']=sorted(set(p.get('sources',[])+[it['source']]))
    def rank(p):
        return score(q,p)+0.65*bool(p.get('abstract'))+0.55*bool(p.get('arxiv') or p.get('pdf'))+0.05*len(p['sources'])
    return sorted(unique.values(),key=rank,reverse=True)[:n]
SOURCES={'OpenAlex':openalex,'arXiv':arxiv,'Semantic Scholar':scholar,'Crossref':crossref}
TERMS={'检索增强生成':'retrieval augmented generation','大语言模型':'large language models','大模型':'large language models','多智能体':'multi agent','智能体':'LLM agents','推理':'reasoning','机器学习':'machine learning','深度学习':'deep learning','计算机视觉':'computer vision','图神经网络':'graph neural networks','强化学习':'reinforcement learning','多模态':'multimodal','扩散模型':'diffusion models','知识图谱':'knowledge graph','自然语言处理':'natural language processing','注意力机制':'attention mechanism'}
def translate(q):
    t=q
    for k,v in TERMS.items():t=t.replace(k,' '+v+' ')
    return ' '.join(t.split())
def search(q,source,n,year,log):
    q=translate(q)
    if source=='本地文献':return merge([p for p in library() if score(q,p)>0],q,n,year)
    targets=SOURCES if source=='综合检索' else {source:SOURCES[source]}
    groups={}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures={pool.submit(func,q,max(n*2,10)):name for name,func in targets.items()}
        for future in as_completed(futures):
            key=futures[future]
            try:
                groups[key]=future.result()
                log('检索',key+' · '+str(len(groups[key]))+' 条')
            except Exception as exc:
                if isinstance(exc,ScholarError) and source=='Semantic Scholar':raise
                log('检索',key+' · '+error(exc),True)
    items=[p for k in targets for p in groups.get(k,[])]
    if source=='综合检索':
        cached=[p for p in library() if score(q,p)>=0.8]
        if cached:log('本地索引',f'匹配 {len(cached)} 条缓存')
        items.extend(cached)
    if not items and not groups:raise ValueError('检索服务暂时不可用，请重试或使用本地文献')
    return merge(items,q,n,year)

def pdf_for(p):
    a=p.get('arxiv') or ''
    if re.fullmatch(ARX,a):
        key=a
        u='https://arxiv.org/pdf/'+a
    elif p.get('pdf') and allowed(p['pdf']):
        u=p['pdf']
        key=digest(u.encode())
    else:return None
    path=CACHE/(key+'.pdf')
    if not path.is_file():
        b=fetch(u,timeout=18)
        if not b.startswith(b'%PDF-'):raise ValueError('未获取到公开 PDF')
        tmp=path.with_suffix('.tmp'+str(threading.get_ident()))
        tmp.write_bytes(b)
        tmp.replace(path)
    return path
