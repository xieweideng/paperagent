"""Isolated tests for project provenance, failed searches, budgets and strict gating."""
import base64
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def check(tmp):
    import projects as p, project_graph as g, sources
    assert p.ROOT.is_relative_to(tmp)
    def execute(action,**kw):
        return p.execute(dict(action=action,**kw),lambda keys:iter([('demo',0,dict(key='meta',title='Library sample',source='Local',abstract='hello'))]))
    obj=execute('create',question='private question')
    def change(action,**kw):
        nonlocal obj
        obj=execute(action,id=obj['id'],revision=obj['revision'],**kw)
    def reject(fn):
        try:fn()
        except ValueError:return
        raise AssertionError('expected rejection')
    reject(lambda:execute('get',id='../'))
    reject(lambda:change('search',query='x',provider='both'))
    reject(lambda:change('add',files=[dict(name='x',data='YWJj')]))
    reject(lambda:execute('review',id=obj['id'],revision=0))
    change('add',keys=['meta'])
    calls=[]
    def public(q,n):
        calls.append(q)
        return [dict(title='Prior masking paper',abstract='Prior study of masking.',source='Crossref',doi='a')]*2
    def unavailable(q,n):
        calls.append(q)
        raise TimeoutError()
    with patch.dict(sources.SOURCES,{'arXiv':unavailable,'Crossref':public}):
        change('search',provider='both',query='masking',consent=True)
        assert len(obj['candidates'])==1 and any('失败' in m for m in obj['log'])
        change('add',indexes=[0],searchId=obj['searchId'],consent=True)
        reject(lambda:change('review',idea='secret idea',reverse='masking'))
        change('review',idea='secret masking',reverse='masking',consent=True)
        v=execute('version',id=obj['id'],version=1)
        assert not v['values'] and all(not x['fields'] for x in v['rows'])
        assert v['direction']['closest'][0]['page'] is None and calls==['masking']*4
        assert '待验证' in v['direction']['status']
        change('add',files=[dict(name='=test.pdf',data=base64.b64encode(b'%PDF-broken').decode())])
        change('review')
        failed=execute('version',id=obj['id'],version=2)
        assert '无法解析' in failed['rows'][-1]['status']
        assert "'=test" in p.export(obj['id'],2,'csv').decode()
        assert execute('version',id=obj['id'],version=1)==v
        assert calls==['masking']*4
    with patch.dict(sources.SOURCES,{'arXiv':unavailable,'Crossref':unavailable}):
        change('search',query='x',provider='both',consent=True)
        assert not obj['candidates'] and sum('失败' in line for line in obj['log'][-3:])==2

    papers=[]
    for i in range(4):
        raw=f'test {i}'.encode()
        path=Path(tmp)/str(i)
        path.write_bytes(raw)
        papers.append(dict(id=str(i),file=sources.digest(raw),title='paper '+str(i)))
    modes=['equal','conflict','missing','budget','table']
    for mode in modes:
        def layout(path,*_):
            data='[T1 R1 dataset=D split=test protocol=fixed metric=acc unit=% baseline=base value=87]'
            sec='Results'
            if mode=='conflict' and path.name=='1':data=data.replace('test','dev')
            if mode=='missing':data=data.replace(' unit=%','')
            if mode=='budget':data='Some orange material appears in this very simple writing sample.'
            if mode=='table':
                sec='表格原文 · Table 2'
                data='Table 2 | method: X | dataset: D | split: test | protocol: fixed | metric: acc | unit: % | baseline: base | value: 87'
            return dict(pages=1,segments=[(1,sec,data)])
        with patch.object(g.knowledge,'_reading_blocks',layout):
            out=g.run(papers,'orange',lambda paper:Path(tmp)/paper['id'])
        assert bool(out['values'])==(mode in ('equal','table')),(mode,out['verdict'])
        if mode=='conflict':assert '冲突' in out['verdict']
        if mode=='budget':assert out['used']==g.BUDGET and len(out['gaps'])==13
    print('PASS: search, consent, dedup, offline degradation, metadata, failed PDF, snapshots, CSV, conditions, budget')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['PAPER_DATA_ROOT']=tmp
        check(tmp)
