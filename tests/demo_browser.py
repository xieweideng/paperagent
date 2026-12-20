"""Use demo_smoke's isolated fixtures for a Chrome round trip."""
import subprocess
import contextlib
import io
import threading
import zipfile
from unittest.mock import patch
from pathlib import Path
import demo_smoke


def browser(server, raw, distractor):
    root = server.ROOT
    assert root != demo_smoke.ROOT
    (root/'demo.pdf').write_bytes(raw)
    with server.LocalServer(('127.0.0.1',0),server.Handler) as http:
        host=f'127.0.0.1:{http.server_port}'
        assert http.server_port!=8771
        with patch.object(server,'HOSTS',{host}):
            worker=threading.Thread(target=http.serve_forever)
            worker.start()
            try:
                subprocess.run(['node',str(Path(__file__).with_suffix('.cjs')),host,str(root)],
                               check=True,timeout=75)
            finally:
                http.shutdown()
                worker.join()
    with zipfile.ZipFile(root/'review.docx') as word:
        doc=word.read('word/document.xml').decode()
        assert 'Orchid Demo' in doc and 'orchid telemetry' in doc.lower() and '第 1 页' in doc, doc[-1400:]
    assert any(p.read_bytes()==raw for p in server.CACHE.glob('*.pdf'))


if __name__=='__main__':
    # Suppress the HTTP-only harness's two summary lines.
    with patch.object(demo_smoke,'exercise',browser), contextlib.redirect_stdout(io.StringIO()):
        demo_smoke.main()
    print('PASS: Chrome import recovery, evidence page, original bytes, DOCX, library controls')
