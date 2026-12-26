"""Checks the generated RDF/XML graph and runs the small OWL entailment subset
used by this prototype; not a full OWL DL reasoner or SHACL processor."""
import argparse, json, xml.etree.ElementTree as ET, hashlib, re
from pathlib import Path
from collections import defaultdict
from annotations import A, EVENTS, CHARACTERS
from build_ontology import BASE, DATA, RDF, RDFS, OWL, OWL_FILE, SHAPES_FILE, SOURCE, q
HERE=Path(__file__).resolve().parent
root=ET.parse(OWL_FILE).getroot()
ET.parse(SHAPES_FILE)
nodes={n.get(q(RDF,'about')):n for n in root if n.get(q(RDF,'about'))}
assert len(nodes)==len([n for n in root if n.get(q(RDF,'about'))])
def refs(uri,p,ns=BASE):
    return [n.get(q(RDF,'resource')) for n in nodes[uri].findall(q(ns,p)) if n.get(q(RDF,'resource'))]
def vals(uri,p,ns=BASE):return [n.text for n in nodes[uri].findall(q(ns,p))]
def one(uri,p,ns=BASE): 
    vs=vals(uri,p,ns);assert len(vs)==1,(uri,p,vs)
    return vs[0]
def only(uri,p):
    vs=refs(uri,p);assert len(vs)==1,(uri,p,vs)
    return vs[0]
def number(uri,p):return int(one(uri,p))
def short(uri):return uri.removeprefix(DATA).removeprefix(BASE)
def D(s):return DATA+s
def B(s):return BASE+s
# Read explicit RDF triples directly from generated RDF/XML nodes.
types={u:set(refs(u,'type',RDF)) for u in nodes}
subclasses={u:set(refs(u,'subClassOf',RDFS)) for u in nodes}
# Forward entailment for named subclass relations plus the two class expressions
# built by build_ontology.py. Read expressions from RDF/XML, not annotation scores.
expressions={}
for u,n in nodes.items():
    ix=n.find(q(OWL,'equivalentClass')+'/'+q(OWL,'Class')+'/'+q(OWL,'intersectionOf'))
    if ix is not None:
        base=ix.find(q(OWL,'Class')).get(q(RDF,'about'))
        restr=ix.find(q(OWL,'Restriction'))
        pred=restr.find(q(OWL,'onProperty')).get(q(RDF,'resource'))
        target=restr.find(q(OWL,'someValuesFrom')).get(q(RDF,'resource'))
        expressions[u]=(base,pred,target)
while True:
    changed=False
    for u,ts in types.items():
        new=set().union(*(subclasses.get(t,set()) for t in ts)) if ts else set()
        for cls,(base,pred,target) in expressions.items():
            if base in ts and any(target in types.get(v,set()) for v in refs(u,pred.removeprefix(BASE))):new.add(cls)
        if not new<=ts:ts.update(new);changed=True
    if not changed:break
# InverseOf entailments, read from the schema, for the assertedBy/hasPerspective pair.
inverse_edges=defaultdict(set)
for u in nodes:
    for x in refs(u,'inverseOf',OWL):
        for subject in nodes:
            for obj in refs(subject,u.removeprefix(BASE)):
                inverse_edges[(obj,x)].add(subject)
def of(cls):return {u for u,ts in types.items() if B(cls) in ts}
def scope(u,p):
    return refs(u,'inBook')==[D('book')] and number(u,'availableFromChapter')==1 and 1<=number(u,'availableFromParagraph')<=p
def evidence_ids(u):return [one(v,'paragraphId') for v in refs(u,'supportedBy')]
def visible(u,p):
    dependencies=refs(u,'supportedBy')+refs(u,'aboutClaim')+refs(u,'assertedBy')+refs(u,'subjectCharacter')
    return scope(u,p) and all(scope(d,p) for d in dependencies)
def validate():
    # Corpus exact ID coverage, evidence location & book binding
    body=SOURCE['body']
    ids=re.findall(r'^\[(WN-01-\d{3})\]',body,re.M)
    assert len(ids)==len(set(ids))==57
    expected={D(i) for i in ids}
    assert of('Evidence')==expected
    for p in of('Evidence'):
        i=int(short(p).rsplit('-',1)[1])
        assert number(p,'paragraphNumber')==number(p,'availableFromParagraph')==i
        assert one(p,'sourcePath')=='corpus/white-nights/ch01/text.md'
        assert one(p,'sourceBlob')==SOURCE['sourceSha'] and scope(p,57)
    # Every paragraph belongs to one narrative scene. Event boundaries are narrative order.
    assigned=[]
    for e in sorted(of('Event')):
        lo,hi=number(e,'firstParagraph'),number(e,'lastParagraph')
        assert lo<=hi==number(e,'availableFromParagraph')
        expected_e=[D(f'WN-01-{i:03}') for i in range(lo,hi+1)]
        assert refs(e,'eventEvidence')==expected_e
        assert all(c in of('Character') and scope(c,hi) for c in refs(e,'participant'))
        assigned+=expected_e
    assert assigned==[D(i) for i in ids]
    # All 11 legacy relation cards linked once.
    old=set(re.findall(r'^\[(WN-REL-01-\d{3})\]',SOURCE['relations'],re.M))
    refs_old=[x for e in of('Event') for x in vals(e,'sourceRelationId')]
    assert len(refs_old)==len(set(refs_old))==11 and set(refs_old)==old
    # Cardinality, type, temporal/epistemic constraints, no unsupported assertions
    for a in of('PerspectiveAssertion'):
        p=number(a,'availableFromParagraph')
        assert scope(a,57)
        for r,c in [('assertedBy','Agent'),('subjectCharacter','Character'),('aboutClaim','Claim'),('aboutEvent','Event'),('hasStance','Stance'),('evidenceMode','EvidenceMode')]:
            assert only(a,r) in of(c),(a,r)
        ev=refs(a,'supportedBy');assert ev and len(ev)==len(set(ev))
        assert set(ev)<=of('Evidence') and p==max(number(e,'paragraphNumber') for e in ev)
        e=only(a,'aboutEvent')
        # Some assertions intentionally refer back to earlier narrative units.
        assert p<=number(e,'lastParagraph') and p>=number(e,'firstParagraph')
        assert visible(a,p)
        recipients=refs(a,'contextAllowedFor')
        assert all(c in of('Character') and scope(c,p) for c in recipients)
        if a in of('Interpretation'):
            assert not recipients and only(a,'assertedBy')==D('analyst') and only(a,'evidenceMode')==B('Inference')
        else: assert only(a,'assertedBy') in recipients
        prev=refs(a,'revisesPerspective')
        assert len(prev)<=1
        if prev:
            z=prev[0]
            assert z in of('PerspectiveAssertion') and number(z,'availableFromParagraph')<p
            assert only(z,'assertedBy')==only(a,'assertedBy') and only(z,'aboutClaim')==only(a,'aboutClaim')
        assert a in inverse_edges[(only(a,'assertedBy'),B('hasPerspective'))]
    assert D('A03') in of('EvidenceBackedBelief')
    assert D('A30') in of('PerspectiveRevision')
    assert D('A36') not in of('CharacterBelief')
    assert one(D('nastenka'),'label',RDFS)=='운하의 아가씨'
    # Git blob comparison is informational: file-fetch may normalize terminal newline.
    b=body.encode('utf-8')
    blob=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
    return {'corpus_evidence':len(expected),'events':len(of('Event')),'assertions':len(of('PerspectiveAssertion')),
            'claims':len(of('Claim')),'characters':len(of('Character')),'legacy_cards':len(refs_old),
            'entailed_evidence_backed_beliefs':sorted(map(short,of('EvidenceBackedBelief'))),
            'entailed_perspective_revision':sorted(map(short,of('PerspectiveRevision'))),
            'inverse_edges':sum(map(len,inverse_edges.values())),
            'source_snapshot_blob_matches':blob==SOURCE['sourceSha']}
def context(character, chapters, cutoff=57, retrieved=None):
    """Server-side only. No full graph or internal IDs/names sent to model."""
    if character not in {'dreamer','nastenka'} or 1 not in chapters or not 1<=cutoff<=57:return []
    who=D(character)
    if not scope(who,cutoff):return []
    # Pick visible revisions *prior* to retrieval filter—avoid resurrecting an old claim.
    eligible=[a for a in of('PerspectiveAssertion') if visible(a,cutoff) and who in refs(a,'contextAllowedFor') and a not in of('Interpretation')]
    superseded={z for a in eligible for z in refs(a,'revisesPerspective')}
    rows=[]
    for a in sorted(eligible,key=lambda x:(number(x,'availableFromParagraph'),x)):
        if a in superseded:continue
        evid=evidence_ids(a)
        # Citations must be among the actual RAG evidence that existing _check_citations accepts.
        if retrieved is not None and not set(evid)<=retrieved:continue
        speaker=only(a,'assertedBy'); subject=only(a,'subjectCharacter')
        rows.append({'id':short(a),'at':number(a,'availableFromParagraph'),
            'speaker':one(speaker,'label',RDFS),'subject':one(subject,'label',RDFS),
            'own_report':speaker==who,
            'mode':short(only(a,'evidenceMode')),'stance':short(only(a,'hasStance')),
            'claim':one(only(a,'aboutClaim'),'claimText'),'evidence':evid})
    return rows
def tests():
    assert all(r['at']<=19 for r in context('nastenka',[1],19))
    assert next(r for r in context('nastenka',[1],19) if r['id']=='A12')['stance']=='Uncertain'
    assert all(r['id']!='A30' for r in context('nastenka',[1],45))
    end=context('nastenka',[1],57)
    assert next(r for r in end if r['id']=='A30')['stance']=='Supports'
    assert all(r['id'] not in {'A01','A02','A03','A11','A35','A36','A37','A38','A12'} for r in end)
    assert all(r['id']!='A35' for r in context('dreamer',[1],56))
    assert not context('dreamer',[2],57) and not context('old-man-fontanka',[1],57)
    assert not context('nastenka',[1],8)
    both=context('nastenka',[1],57,{'WN-01-043','WN-01-045'})
    assert {r['id'] for r in both}=={'A26','A27'}
    assert all('나스텐카' not in json.dumps(r,ensure_ascii=False) for r in end)
    return 10
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--character',choices=['dreamer','nastenka']);ap.add_argument('--cutoff',type=int,default=57);ap.add_argument('--evidence',nargs='*');a=ap.parse_args()
    if a.character:print(json.dumps(context(a.character,[1],a.cutoff,set(a.evidence) if a.evidence is not None else None),indent=2,ensure_ascii=False))
    else:print(json.dumps({**validate(),'scope_tests':tests()},indent=2,ensure_ascii=False))
