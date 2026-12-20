"""Deterministic model context packing. Limits count UTF-8 JSON bytes, not tokens."""
from dataclasses import dataclass
import json
from typing import Any

DRAFT_BYTES = 52_000
AUDIT_BYTES = 110_000
FIELDS = ('id','paper','title','kind','page','section','url','origin','idx','key','quote','content','context','verified')


def size(payload):
    return len(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def by_identifier(evidence):
    rows = {}
    for row in evidence:
        ident = row['id']
        if not isinstance(ident,str) or not ident or ident in rows:
            raise ValueError('证据编号为空或重复')
        rows[ident] = row
    return rows


def compact(row):
    return {field:row[field] for field in FIELDS if field in row}


@dataclass(frozen=True)
class Packet:
    payload: dict[str, Any]
    omitted: int


def draft_packet(base, evidence, candidates, *, budget=DRAFT_BYTES):
    index = by_identifier(evidence)
    required = tuple(dict.fromkeys(ref for row in base.get('previous',[]) for ref in row.get('refs',[])))
    if any(ref not in index or not index[ref].get('verified',True) for ref in required):
        raise ValueError('已通过核查的结论缺少对应证据')
    # Whole previously accepted claims and their evidence must survive. Oversize
    # skips this model request via caller fallback; never silently truncate.
    rows = [compact(index[ref]) for ref in required]
    packet = dict(base,evidence=rows)
    if size(packet)>budget:
        raise ValueError('已核查证据超出上下文预算；保留既有结论')
    chosen = set(required)
    omitted = 0
    # Candidates are already paper-round-robin, retaining the legacy priorities.
    for row in candidates:
        if row['id'] in chosen:
            continue
        # Use full source quote or skip; never pass a half sentence as evidence.
        rows.append(compact(index[row['id']]))
        if size(packet)>budget:
            rows.pop()
            omitted += 1
        else:
            chosen.add(row['id'])
    return Packet(packet,omitted)


def audit_packet(claims,evidence,*,budget=AUDIT_BYTES):
    index = by_identifier(evidence)
    shared = {}
    rows = []
    for i,claim in enumerate(claims):
        refs = claim['refs']
        if not refs or any(ref not in index or not index[ref].get('verified',True) for ref in refs):
            raise ValueError('待核查结论包含未知或未验证证据编号')
        rows.append(dict(index=i,text=claim['text'],refs=list(refs)))
        for ref in refs:
            shared.setdefault(ref,compact(index[ref]))
    packet = dict(claims=rows,evidence=shared)
    if size(packet)>budget:
        raise ValueError('复核证据超出上下文预算；不发送残缺证据')
    return Packet(packet,0)
