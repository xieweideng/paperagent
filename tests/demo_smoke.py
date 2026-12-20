"""Offline HTTP demo smoke test; no user library, keys, or live models."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from urllib.request import ProxyHandler, Request, build_opener
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOKEN = 'orchid telemetry'
OTHER = 'quartz vibration'


def make_pdf(term, score):
    import pymupdf
    with pymupdf.open() as doc:
        doc.set_metadata({'title': term.title(), 'author': 'Demo Fixture'})
        p = doc.new_page()
        for y, line in [
            (64, 'Abstract'),
            (84, f'We propose a new method for {term} with reproducible measurements.'),
            (112, 'Method'),
            (132, f'Our {term} pipeline measures sensor signals in a controlled setup.'),
            (160, 'Results'),
            (180, f'Our experiment obtained {score}% accuracy on the {term} dataset.'),
            (208, 'Limitations'),
            (228, f'The {term} study only uses one artificial dataset.'),
        ]:
            p.insert_text((65, y), line, fontsize=11)
        return doc.tobytes()


def eventually(fetch, ready, label):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        value = fetch()
        if ready(value):
            return value
        if value.get('status') in ('error', 'cancelled') or value.get('error'):
            raise AssertionError(f'{label}: {value.get("error") or value["status"]}')
        time.sleep(.1)
    raise AssertionError(f'{label}: did not finish')


def exercise(server, raw, distractor):
    with server.LocalServer(('127.0.0.1', 0), server.Handler) as httpd:
        port = httpd.server_address[1]
        if port == 8771:
            raise AssertionError('Refusing to use the regular Paper Agent port')
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        opener = build_opener(ProxyHandler({}))
        with patch.object(server, 'HOSTS', {f'127.0.0.1:{port}'}):
            worker.start()
            try:
                def request(path, data=None):
                    req = Request(f'http://127.0.0.1:{port}/{path}',
                                  data=json.dumps(data).encode() if data is not None else None,
                                  headers={'Content-Type':'application/json'})
                    with opener.open(req, timeout=10) as resp:
                        return resp.read(), resp.headers
                def api(path, data=None):
                    return json.loads(request('api/'+path, data)[0])
                assert api('version')['app'] == 'Paper Agent'
                assert api('catalog')['papers'] == []

                def upload(pdf, name):
                    job = api('jobs', {'source':'本地文献', 'topic':name, 'model':False,
                                       'files':[{'name':name+'.pdf',
                                                 'data':base64.b64encode(pdf).decode()}]})
                    ident = job['id']
                    eventually(lambda:api('jobs/'+ident), lambda r:r['status']=='done', name)
                    return ident

                ident = upload(raw, TOKEN)
                upload(distractor, OTHER)
                report = api(f'runs/{ident}?analysis=1&paper=0')
                paper, = report['papers']
                evidence = [c for c in paper['claims'] if c.get('page')==1]
                assert any(TOKEN in c['quote'].lower() for c in evidence), paper['claims']
                assert report.get('analysis'), report.keys()
                returned, headers = request(f'pdf/{ident}/0')
                assert headers.get_content_type() == 'application/pdf'
                assert hashlib.sha256(returned).digest() == hashlib.sha256(raw).digest()
                catalog = api('catalog')
                assert len(catalog['papers']) == 2, catalog['papers']
                key = paper['key']
                eventually(lambda:api('index'), lambda s: key in s['keys'] and len(s['keys'])==2,
                           'index')
                answer = api('chat', {'action':'ask', 'keys':[key], 'model':False,
                                      'question':'What accuracy did the orchid telemetry experiment obtain?'})
                refs = answer['refs']
                assert refs and all(r['key']==key and r['page']==1 for r in refs), refs
                assert any('87%' in r['content'] for r in refs), refs
                history = api('chat', {'action':'history', 'keys':[key]})
                assert len(history['messages']) == 1
                assert api('chat', {'action':'history', 'keys':[
                    p['key'] for p in catalog['papers'] if p['key'] != key]})['messages'] == []
                doc, headers = request(f'download/{ident}/review.docx')
                assert headers['Content-Disposition'].endswith('"review.docx"')
                with zipfile.ZipFile(io.BytesIO(doc)) as archive:
                    word = archive.read('word/document.xml').decode()
                assert TOKEN in word.lower() and '第 1 页' in word
            finally:
                httpd.shutdown()
                worker.join(timeout=10)


def main():
    import numpy as np
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix='paper-agent-demo-') as temp:
        # Set before any app import; never back up or inspect an existing database.
        with patch.dict(os.environ, {'PAPER_DATA_ROOT':temp, 'PAPER_PORT':'0'}):
            import agent, knowledge, models, server, sources, zotero_local

            class FixtureEncoder:
                def encode(self, texts, query=False):
                    # Keep chunking, DB writes, lexical ranking and scoped retrieval
                    # real; replace only embedding inference with fixed local vectors.
                    return np.repeat(np.array([[1.,0.]], dtype=np.float32), len(texts), axis=0)

            forbidden = AssertionError('Demo must not use Zotero, network, or model calls')
            with patch.object(knowledge,'encoder',return_value=FixtureEncoder()), \
                 patch.object(models,'current',return_value=models.Config('','','')), \
                 patch.object(models,'vision_config',return_value=models.Config('','','')), \
                 patch.object(models,'request',side_effect=forbidden), \
                 patch.object(sources,'fetch',side_effect=forbidden), \
                 patch.object(zotero_local,'listing',side_effect=forbidden):
                try:
                    assert knowledge.DATABASE.is_relative_to(Path(temp))
                    assert agent.ROOT == Path(temp) and not (agent.ROOT/'reader.py').exists()
                    exercise(server, make_pdf(TOKEN, 87), make_pdf(OTHER, 41))
                finally:
                    server.POOL.shutdown(wait=True)
                    server.INDEX.shutdown(wait=True)
    print('PASS: local PDF upload and unchanged original; page-bound evidence; scoped local Q&A and history; DOCX export.')
    print('Limits: no browser rendering, real model, E5 inference, Zotero or PDF translation engine.')


if __name__ == '__main__':
    main()
