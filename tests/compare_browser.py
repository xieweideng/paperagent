"""Browser smoke using the isolated demo harness, PDFs and real graph, no remote model."""
import contextlib
import io
import sys
from pathlib import Path
import subprocess
import threading
from unittest.mock import patch

import demo_smoke


def browser(server,*unused):
    assert server.ROOT!=demo_smoke.ROOT
    if '--e5' in sys.argv:
        # Read only the existing public model assets. All tables remain temporary.
        with patch.object(server.knowledge,'DIR',demo_smoke.ROOT/'data/e5'):
            server.knowledge.encoder.return_value=server.knowledge.Encoder()
    with server.LocalServer(('127.0.0.1',0),server.Handler) as http:
        assert http.server_port!=8771
        host=f'127.0.0.1:{http.server_port}'
        with patch.object(server,'HOSTS',{host}):
            worker=threading.Thread(target=http.serve_forever)
            worker.start()
            try:
                subprocess.run(['node',str(Path(__file__).with_suffix('.cjs')),host],
                               check=True,timeout=60)
            finally:
                http.shutdown()
                worker.join()


if __name__=='__main__':
    with patch.object(demo_smoke,'exercise',browser),contextlib.redirect_stdout(io.StringIO()):
        demo_smoke.main()
    print('PASS: PDF upload, chat toggle, scoped retrieval, citations, history')
