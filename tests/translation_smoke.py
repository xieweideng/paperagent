"""Run separately from repo root with Playwright Core + Chrome. No real provider."""
import os
from pathlib import Path
import sys
import tempfile
import subprocess
import threading
from unittest.mock import patch
import pymupdf

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo))
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    os.environ['PAPER_DATA_ROOT'] = tmp
    for name in ('reader.py','pdf_layout.py'):
        (root/name).symlink_to(repo/name)
    import server, agent, translation as tr
    server.models.public = lambda: {'model':''}
    pdf = agent.CACHE/'sample.pdf'
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox((60,60,500,600),"""A Small Study of Reading
Introduction
We propose a simple method for reading scientific documents with a local model. Our approach uses a small encoder to rank sentences according to their relevance.
Experiments
Our experiments show that this method improves accuracy by 12 percent compared to the baseline model.""")
    doc.save(pdf)
    original = pdf.read_bytes()
    doc.new_page()
    doc.save(root/'fixture.pdf')
    item = dict(local=pdf.name,source='本地 PDF',authors=[],year=2025,title='Reading',key='sample')
    report = agent.run('sample','reading',items=[item],config=server.models.Config('','',''))
    paper = report['papers'][0]
    assert paper['claims']
    saved = (agent.OUT/'sample/run.json').read_bytes()
    fake = root/'babeldoc'
    fake.write_text(f"""#!{sys.executable}
import sys, pathlib, shutil
args=sys.argv
assert '--no-mono' in args and '--openai' in args
assert args[args.index('--openai-base-url')+1]=='http://127.0.0.1:11434/v1'
assert args[args.index('--lang-out')+1]=='zh'
pathlib.Path(args[args.index('--files')+1]).write_bytes(b'changed copy')
shutil.copyfile({str(root/'fixture.pdf')!r}, pathlib.Path(args[args.index('--output')+1])/'paper.zh.dual.pdf')
""")
    fake.chmod(0o700)
    def local(route,deadline,payload=None):
        if route=='/api/tags':
            return {'models':[{'name':'test:1'}]}
        assert payload['messages'][1]['content']
        return {'choices':[{'message':{'content':'测试译文 <script>'}}]}
    body=dict(consent=True,mode='text',model='test:1')
    with patch.object(tr,'request_local',local), patch.object(tr.shutil,'which',return_value=str(fake)):
        for bad,params in [(paper,{'consent':False}),({'local':'../sample.pdf'},{}),
                           (paper,{'model':'bad;cmd'}),({}, {'mode':'pdf'})]:
            try:tr.run(bad,{**body,**params})
            except ValueError:pass
            else:raise AssertionError(params)
        assert list(tr.excerpts({'abstract':'Summary'},None))==[('题录摘要',None,'Summary')]
        assert not tr.excerpts({'local':pdf.name,'claims':[dict(kind='方法',quote='nonexistent',page=1)]},pdf)[0][1]
        with patch.object(tr,'PDF_TIMEOUT',0):
            try:tr.run(paper,{**body,'mode':'pdf'})
            except ValueError as exc:assert '超时' in str(exc)
            else:raise AssertionError('timeout')
        with server.LocalServer(('127.0.0.1',0),server.Handler) as http:
            host='127.0.0.1:'+str(http.server_port)
            server.HOSTS={host}
            thread=threading.Thread(target=http.serve_forever)
            thread.start()
            try:
                subprocess.run(['node',str(repo/'tests/translation.cjs'),host,str(root)],check=True,timeout=50)
            finally:
                http.shutdown()
                thread.join()
        assert pdf.read_bytes()==original and (agent.OUT/'sample/run.json').read_bytes()==saved
        assert (root/'download.pdf').read_bytes()==(root/'fixture.pdf').read_bytes()
        print('PASS: original PDF, report, consent, paths, timeout, source pages, browser, download')
