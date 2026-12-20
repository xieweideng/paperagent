"""Pass 3-5 public PDFs as arguments. No production database, settings or external services."""
import os
import sys
import tempfile
from pathlib import Path
import threading
import subprocess
from unittest.mock import patch

repo=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(PAPER_DATA_ROOT=tmp,PAPER_PORT='0')
    import server,projects,models,sources
    server.models.public=lambda:dict(model='')
    with patch.object(models,'current',side_effect=AssertionError), patch.object(sources,'fetch',side_effect=AssertionError), server.LocalServer(('127.0.0.1',0),server.Handler) as http:
        assert http.server_port!=8771 and server.ROOT==Path(tmp)
        host=f'127.0.0.1:{http.server_port}'
        server.HOSTS={host}
        worker=threading.Thread(target=http.serve_forever)
        worker.start()
        try:
            subprocess.run(['node',str(Path(__file__).with_suffix('.cjs')),host,*sys.argv[1:]],check=True,timeout=170)
        finally:
            http.shutdown()
            worker.join()
    import pymupdf,re
    ident=projects.execute({'action':'list'},None)['items'][0]['id']
    r=projects.snapshot(ident,2)
    assert len(r['rows'])==len(sys.argv)-1 and not r['values']
    norm=lambda s:re.sub(r'[^a-z0-9]','',s.lower())
    for i,row in enumerate(r['rows']):
        # Independently extract a preselected field on the cited page from the original file.
        with pymupdf.open(sys.argv[i+1]) as doc:
            field=['方法','指标','数据集','划分或协议','基线'][i]
            e=row['fields'][field]
            actual=doc[e['page']-1].get_text()
            literal=norm(e['quote'])[:60]
            print(row['title'],list(row['fields']),field,e['page'],e['quote'][:75],literal in norm(actual))
            assert literal and literal in norm(actual)
    if any('1907.11692' in f for f in sys.argv):
        hit=r['direction']['challenge']
        assert hit and 'masking' in hit['overlap'] and hit['page']
        print('challenge',hit['title'],hit['page'],hit['quote'][:105])
    print('PASS',r['verdict'],r['used'])
