"""Isolated workspace tests. No production credentials, tasks or library."""
from pathlib import Path
import contextlib,io,threading,subprocess,os
from unittest.mock import patch
import demo_smoke


def exercise(server,raw,other):
    assert server.ROOT!=demo_smoke.ROOT
    server.JOBS['demo']=dict(status='selecting',label='BERT 模型训练优化',agent=True,selectionLimit=1,
        candidates=[dict(id=i,title=f'Optimizing BERT training for inference {i}',abstract='We present a new method to reduce training time.') for i in range(2)],
        trace=[dict(step='工具检索',detail='Semantic Scholar · HTTP 429',seconds=2,warning=True)])
    (server.ROOT/'sample.pdf').write_bytes(raw)
    with server.LocalServer(('127.0.0.1',0),server.Handler) as http:
        assert http.server_port!=8771
        host=f'127.0.0.1:{http.server_port}'
        with patch.object(server,'HOSTS',{host}):
            worker=threading.Thread(target=http.serve_forever)
            worker.start()
            try:
                subprocess.run(['node',str(Path(__file__).with_suffix('.cjs')),host,str(server.ROOT)],check=True,timeout=65)
            finally:
                http.shutdown()
                worker.join()
    assert server.JOBS['demo']['status']=='selecting'


if __name__=='__main__':
    with patch.dict(os.environ,{'S2_API_KEY':''}),patch.object(demo_smoke,'exercise',exercise),contextlib.redirect_stdout(io.StringIO()):
        demo_smoke.main()
    print('PASS: sidebar, task trace, provider settings, shelf, translation, mobile')
