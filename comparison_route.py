"""Strict two-paper comparison. Only literal bracketed records in indexed pages count."""
from collections import Counter
import re

import knowledge

LIMIT = 2  # Includes the initial shared retrieval.
LABELS = dict(dataset='数据集', split='划分', protocol='协议', metric='指标',
              unit='单位', baseline='基线口径', value='数值')
ROW = re.compile(r'\[(T[1-9]\d{0,3} R[1-9]\d{0,3}) ((?:[a-z]+=[A-Za-z0-9%_.+-]{1,48} ){0,6}[a-z]+=[A-Za-z0-9%_.+-]{1,48})\]')
ID = re.compile(r'E[1-9]\d*')


def records(hit, target):
    for match in ROW.finditer(hit['content']):
        if match[1] != target:
            continue
        pairs = [part.split('=') for part in match[2].split()]
        fields = dict(pairs)
        if len(fields)!=len(pairs) or not fields.keys() <= LABELS.keys():
            continue
        if any(v.lower() in ('na','none','unknown','null','missing','nan','-','?')
               or not re.search('[a-zA-Z0-9%]',v) for v in fields.values()):
            continue
        if 'value' in fields and (not {'metric','unit'} <= fields.keys()
                or not re.fullmatch(r'-?\d+(?:\.\d+)?',fields['value'])):
            continue
        yield fields, match[0]


def valid_hits(hits, keys):
    ids = Counter(h.get('id') for h in hits)
    return [h for h in hits if h.get('key') in keys and type(h.get('page')) is int
            and h['page']>0 and ID.fullmatch(h.get('id') or '') and ids[h['id']]==1]


def initial(state):
    keys = state['keys']
    if len(keys)!=2 or len(set(keys))!=2:
        raise ValueError('条件核对需要恰好两篇论文')
    if not re.fullmatch(r'T[1-9]\d{0,3} R[1-9]\d{0,3}',state['question']):
        raise ValueError('请指定相同的表号和行号，例如 T1 R1')
    hits = knowledge.retrieve(state['question'],keys,limit=6,per_page=1,neighbors=True)
    return dict(refs=valid_hits(hits,keys),rounds=1,searches=[])


def inspect(state):
    sides = {key:{} for key in state['keys']}
    conflicts = set()
    for hit in valid_hits(state['refs'],state['keys']):
        side = sides[hit['key']]
        for fields,quote in records(hit,state['question']):
            for name,value in fields.items():
                fact = side.setdefault(name,dict(value=value,id=hit['id'],page=hit['page'],quote=quote))
                if fact['value']!=value:
                    conflicts.add(name)
    a,b = sides.values()
    conflicts.update(k for k in a.keys() & b.keys() if k!='value' and a[k]['value']!=b[k]['value'])
    missing = [(key,k) for key,side in sides.items() for k in LABELS if k not in side]
    status = 'conflict' if conflicts else 'missing' if missing else 'matched'
    return dict(comparison=dict(status=status,sides=sides,missing=missing,conflicts=sorted(conflicts),
                                searches=state['searches']))


def route(state):
    return 'target' if state['comparison']['status']=='missing' and state['rounds']<LIMIT else 'report'


def target(state):
    key,field = state['comparison']['missing'][0]
    query = state['question']+' '+field
    hits = knowledge.retrieve(query,[key],limit=14,per_page=2)
    refs = list(state['refs'])
    seen = {(h['key'],h['page'],h['content']) for h in refs}
    counter = max((int(h['id'][1:]) for h in refs), default=0)
    for h in valid_hits(hits,[key]):
        loc = (key,h['page'],h['content'])
        if loc in seen or not any(field in fields for fields,_ in records(h,state['question'])):
            continue
        seen.add(loc)
        counter+=1
        refs.append(dict(h,id=f'E{counter}'))
    search = dict(key=key,field=field,query=query,added=len(refs)-len(state['refs']),
                  missingBefore=state['comparison']['missing'],
                  initialIds=[h['id'] for h in state['refs']])
    return dict(refs=refs,rounds=state['rounds']+1,searches=state['searches']+[search])


def report(state):
    check = state['comparison']
    sides = check['sides']
    names = {key:next((r['title'] for r in state['refs'] if r['key']==key),key) for key in sides}
    if check['status']=='conflict':
        return dict(accepted=[],warning='条件冲突（'+'、'.join(LABELS[k] for k in check['conflicts'])+'），停止补查，不排名。')
    if check['status']=='missing':
        gaps = '；'.join(names[key]+' 缺少'+LABELS[field] for key,field in check['missing'])
        return dict(accepted=[],warning='检索预算已用尽，证据缺失。'+gaps+'。不排名。')
    answers = []
    for key,side in sides.items():
        values = {k:fact['value'] for k,fact in side.items()}
        text = names[key]+' 报告 '+values['metric']+' '+values['value']+' '+values['unit']
        answers.append(dict(text=text,refs=list(dict.fromkeys(f['id'] for f in side.values()))))
    return dict(accepted=answers,warning='仅列出各自报告值。条件字面一致，无法据此认定同场对照、因果关系或普遍优势。')
