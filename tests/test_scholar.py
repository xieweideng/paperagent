import json
from unittest import TestCase
from urllib.error import HTTPError
from unittest.mock import patch

import agent_flow
import sources as s


def error(status,delay='2'):
    return HTTPError('https://api.semanticscholar.org',status,'failed',{'Retry-After':delay},None)


class ScholarTest(TestCase):
    def setUp(self):
        for p in (patch.object(s,'_s2_session',''),patch.object(s,'_s2_cooldown',0.),
                  patch.object(s,'_s2_next',0.),patch.dict(s.os.environ,{'S2_API_KEY':''}),
                  patch.object(s.time,'sleep')):
            p.start()
            self.addCleanup(p.stop)

    def test_retry_nulls(self):
        body=json.dumps({'data':[{'title':'BERT','authors':None,'externalIds':None},None]}).encode()
        with patch.object(s,'fetch',side_effect=[error(429),body]) as fetch:
            rows=s.search('BERT','Semantic Scholar',10,0,lambda *a:None)
            self.assertEqual([x['title'] for x in rows],['BERT'])
            self.assertEqual(fetch.call_count,2)
            self.assertGreater(s.time.sleep.call_args.args[0],1.5)

    def test_cooldown_auth_and_redaction(self):
        with patch.object(s,'fetch',side_effect=error(429,'80')) as fetch:
            for _ in range(2):
                with self.assertRaisesRegex(s.ScholarError,'429'):s.scholar('q',10)
            self.assertEqual(fetch.call_count,1)
        s.scholar_settings('mock-credential')
        with patch.object(s,'fetch',side_effect=error(403)) as fetch:
            with self.assertRaisesRegex(s.ScholarError,'403') as caught:s.scholar('q',10)
            self.assertEqual(fetch.call_count,1)
            self.assertNotIn('mock-credential',str(caught.exception)+str(s.scholar_status())+fetch.call_args.args[0])
            self.assertTrue(fetch.call_args.kwargs['headers'].get('x-api-key'))

    def test_fallback_only_for_federated_with_budget(self):
        def reject(*a):raise s.ScholarError('HTTP 429')
        def cross(q,n):return [dict(title='BERT',source='Crossref')]
        with patch.dict(s.SOURCES,{'Semantic Scholar':reject,'Crossref':cross}):
            for provider,prior,expected in [('综合检索',0,2),('综合检索',6,1),('Semantic Scholar',0,1)]:
                ctx=agent_flow.Context(None)
                result=agent_flow._search(dict(queries=[dict(query='BERT',provider='Semantic Scholar')],
                    source=provider,searched=[dict(provider='arXiv',query=str(i)) for i in range(prior)],
                    year=0,topic='BERT',n=5),ctx)
                self.assertEqual(result['searchCalls'],prior+expected)
                self.assertIn('429',ctx.trace[0]['detail'])
                if expected==2:self.assertEqual(result['found'][0]['discovery'],'Crossref · BERT')
                else:self.assertFalse(result['found'])

    def test_no_hits_and_malformed_response(self):
        with patch.object(s,'fetch',return_value=b'{"total":0}'):
            self.assertEqual(s.scholar('BERT',5),[])
        with patch.object(s,'fetch',return_value=b'bad'):
            with self.assertRaises(s.ScholarError):s.scholar('BERT',5)
