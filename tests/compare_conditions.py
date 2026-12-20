"""Run in a fresh process. Fixed synthetic SQLite segments, no user library or model."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
KEYS=['a','b']
QUESTION='T1 R1'
BASE='dataset=Orchid split=test protocol=fixed metric=acc unit=%'
A=f'[T1 R1 {BASE} baseline=ref_v1 value=87]'
B=A.replace('87','91')
PART=B.replace(' baseline=ref_v1','')
NOISE='T1 R1 definition explanation method experiments results discussion'
FIX='[T1 R1 baseline=ref_v1]'
# name, B segments on the same page (first is the initial hit), gold status
CASES=[
 ('complete',[B],'matched'),
 ('recover',[PART,NOISE,FIX],'matched'),
 ('absent',[PART,NOISE],'missing'),
 ('metric',[B.replace('acc','f1')],'conflict'),
 ('split',[B.replace('test','dev')],'conflict'),
 ('cross-table',[B.replace(' value=91',''),B.replace('T1','T2')],'missing'),
 ('no-id',[B],'missing'),
 ('no-page',[B],'missing'),
 ('unit',[B.replace('%','ratio')],'conflict'),
 ('baseline',[B.replace('ref_v1','other')],'conflict'),
 ('protocol',[B.replace('fixed','cv')],'conflict'),
 ('dataset',[B.replace('Orchid','Iris')],'conflict'),
 ('conflict-before-gap',[PART.replace('test','dev'),FIX],'conflict'),
 ('same-row-ambiguity',[B+' '+B.replace('91','92')],'conflict'),
]


class Encoder:
    def encode(self,texts,query=False):
        return np.tile(np.array([1.,0.],dtype=np.float32),(len(texts),1))


def run():
    import knowledge as k
    import comparison_route as cr
    import agent_flow
    import models
    assert k.DATABASE.parent.parent==Path(os.environ['PAPER_DATA_ROOT'])
    original=k.retrieve
    totals={name:[0,0,0] for name in ['generic','gate','target']}
    print('case | generic | gate | target  (status / calls)')
    for name,segments,gold in CASES:
        with k.connect() as db:
            for table in ['messages','docs','segments']:
                db.execute('DELETE FROM '+table)
            for key,rows in [('a',[A]),('b',segments)]:
                db.execute('INSERT INTO docs VALUES (?,?,?,?,?,?,?,?)',(key,'f',key,'demo',0,1,'',len(rows)))
                for text in rows:
                    page=None if name=='no-page' and key=='b' else 1
                    db.execute('INSERT INTO segments VALUES (?,?,?,?,?)',
                               (key,page,'Results',text,Encoder().encode([''])[0].tobytes()))
        calls=[]
        def retrieve(query,keys,*args,**kwargs):
            calls.append((query,tuple(keys)))
            hits=original(query,keys,*args,**kwargs)
            if name=='no-id':
                for h in hits:
                    if h['key']=='b':h.pop('id',None)
            return hits
        results=[]
        for strategy in totals:
            calls.clear()
            state=dict(keys=KEYS,question=QUESTION)
            with patch.object(k,'retrieve',side_effect=retrieve),patch.object(k,'encoder',return_value=Encoder()), \
                 patch.object(models,'current',return_value=models.Config('','','')) as config:
                if strategy=='gate':
                    state.update(cr.initial(state))
                    state.update(cr.inspect(state))
                    result=cr.report(state)
                    answer=result['accepted']
                else:
                    k.chat(dict(action='clear',keys=KEYS),set(KEYS))
                    result=k.chat(dict(action='ask',keys=KEYS,question=QUESTION,
                                       compareConditions=strategy=='target',model=strategy=='target'),set(KEYS))
                    assert result['agentGraph']=='LangGraph'
                    if strategy=='generic':
                        assert 'comparison' not in result and not result['answer']
                        state.update(refs=result['refs'],searches=[])
                        state.update(cr.inspect(state))
                        # Same deterministic readout for all retrieval policies.
                        answer=cr.report(state)['accepted']
                    else:
                        config.assert_not_called()
                        state=result
                        answer=result['answer']
                        assert result['rounds']==len(calls)
                        assert result['comparison']['status']==gold,(name,result)
                        if gold=='conflict':assert len(calls)==1
                        if name=='recover':
                            assert calls[-1]==('T1 R1 baseline',('b',))
                            assert result['comparison']['sides']['b']['baseline']['id']=='E3'
                        for side in result['comparison']['sides'].values():
                            for field,fact in side.items():
                                hit=next(h for h in result['refs'] if h['id']==fact['id'])
                                assert fact['page']==hit['page'] and fact['quote'] in hit['content']
                                assert field+'='+fact['value'] in fact['quote']
            assert 1<=len(calls)<=cr.LIMIT
            status=state['comparison']['status']
            assert bool(answer)==(status=='matched')
            assert not answer or gold=='matched',(name,strategy)
            if answer:
                assert len(answer)==2 and '87' in answer[0]['text'] and '91' in answer[1]['text']
            ranked=any(any(word in claim['text'] for word in ['优于','更好','胜出','排名','超过']) for claim in answer)
            totals[strategy][0]+=int(ranked)
            totals[strategy][1]+=int(bool(answer))
            totals[strategy][2]+=len(calls)
            results.append(status+'/'+str(len(calls)))
        print(name,*results,sep=' | ')
    print('rankings / covered / searches',totals)
    assert totals['target'][:2]==[0,2]


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as root:
        os.environ['PAPER_DATA_ROOT']=root
        run()
