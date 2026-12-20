"""Offline tests of opt-in model-facing evidence packing."""
import unittest
from unittest.mock import patch

import agent_flow
import evidence_packet as ep


def fixture():
    quote = 'The same dataset had 200 examples and 87 percent held-out accuracy. ' * 18
    row = dict(id='E1',paper=1,title='Fixture',kind='实验',page=3,section='Results',
               url='https://example.invalid/example#page=3',quote=quote,
               verified=True,layout_debug=[24,320],context=[dict(side='after',text='Follow-up result.')])
    rows = [dict(text=f'Claim {i}: held-out accuracy was 87 percent.',refs=['E1']) for i in range(6)]
    return row,rows


class EvidencePacket(unittest.TestCase):
    def test_fixed_fixture_savings_and_invariants(self):
        row,claims = fixture()
        legacy = [dict(index=i,text=c['text'],evidence=[row]) for i,c in enumerate(claims)]
        packet = ep.audit_packet(claims,[row]).payload
        self.assertEqual(list(packet['evidence']),['E1'])
        self.assertEqual([p['refs'] for p in packet['claims']], [['E1']]*6)
        self.assertEqual(packet['evidence']['E1']['quote'],row['quote'])
        self.assertEqual(packet['evidence']['E1']['context'],row['context'])
        self.assertEqual(packet['evidence']['E1']['page'],3)
        self.assertNotIn('layout_debug',packet['evidence']['E1'])
        before,after = ep.size(legacy),ep.size(packet)
        self.assertLess(after,before/2)
        print(f'Fixed synthetic audit payload UTF-8 JSON bytes: {before} -> {after} (not tokens or quality)')

    def test_draft_deterministic_and_preserves_previous(self):
        row,claims = fixture()
        small = dict(row,id='E2',paper=2,quote='Second useful source, page four.',page=4)
        giant = dict(row,id='E3',paper=3,quote='大'*50000)
        base = dict(topic='fixture',previous=[claims[0]])
        one = ep.draft_packet(base,[row,small,giant],[giant,small],budget=4000)
        two = ep.draft_packet(base,[row,small,giant],[giant,small],budget=4000)
        self.assertEqual(one,two)
        self.assertEqual(one.omitted,1)
        self.assertEqual(one.payload['previous'],[claims[0]])
        self.assertEqual([r['id'] for r in one.payload['evidence']],['E1','E2'])
        self.assertEqual(one.payload['evidence'][0]['quote'],row['quote'])
        with self.assertRaises(ValueError):
            ep.draft_packet(base,[row],[],budget=100)

    def test_strict_ids_and_no_partial_audit(self):
        row,claims = fixture()
        with self.assertRaises(ValueError):
            ep.audit_packet(claims,[row,row])
        with self.assertRaises(ValueError):
            ep.audit_packet([dict(text='No source',refs=['E9'])],[row])
        with self.assertRaises(ValueError):
            ep.audit_packet(claims,[row],budget=200)

    def test_agent_integration_rejects_unknown_audit_index(self):
        row,claims = fixture()
        seen = []
        class Ctx:
            def log(self,*args):
                seen.append(args)
            def typed(self,schema,prompt,payload,max_tokens):
                self.payload = payload
                return agent_flow.Audit(passed=[0,99])
        ctx = Ctx()
        with patch.dict('os.environ',{'PAPER_PACK_EVIDENCE':'1'}):
            with self.assertRaisesRegex(ValueError,'未知'):
                agent_flow._audit_claims(ctx,claims,[row])
        self.assertEqual(len(ctx.payload['evidence']),1)
        self.assertIn('非 token',seen[0][1])


if __name__ == '__main__':
    unittest.main()
