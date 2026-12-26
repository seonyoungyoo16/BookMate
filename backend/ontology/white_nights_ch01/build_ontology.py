"""Build RDF/XML OWL and SHACL files with only the Python standard library."""
import hashlib, re, xml.etree.ElementTree as ET
from pathlib import Path
from annotations import A, EVENTS, CHARACTERS, AUDIT
HERE=Path(__file__).resolve().parent
CORPUS=HERE.parents[2]/'corpus'/'white-nights'/'ch01'
# 생성물은 백엔드 이미지에 담기는 앱 폴더에 둔다. 이 폴더(주석·검증 도구)는 이미지에 들어가지 않는다.
OUT=HERE.parents[1]/'app'/'domains'/'chat'/'ontology'
OWL_FILE=OUT/'white-nights-ch01.owl'
SHAPES_FILE=OUT/'white-nights-ch01-shapes.rdf'
# annotations.py 를 작성할 때 읽은 원문의 git blob SHA. 원문이 바뀌면 다시 주석을 달고 이 값을 고친다.
ANNOTATED_BLOB='4b32295d435164b8e28c63b6ad7ae615d5618725'
def load_source():
    """저장소 원문과 관계 카드를 읽는다(사본을 따로 두지 않는다). 주석을 단 원문과 다르면 멈춘다."""
    body=(CORPUS/'text.md').read_text(encoding='utf-8')
    data=body.encode('utf-8')
    blob=hashlib.sha1(b'blob %d\0'%len(data)+data).hexdigest()
    if blob!=ANNOTATED_BLOB:raise SystemExit(f'원문이 주석을 단 판본과 다릅니다({blob}). annotations.py 를 다시 확인하세요.')
    return {'sourceSha':blob,'body':body,'relations':(CORPUS/'relations.md').read_text(encoding='utf-8')}
SOURCE=load_source()
BASE="https://example.org/bookmate/perspective#"
DATA="https://example.org/bookmate/data/white-nights/ch01/"
RDF="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS="http://www.w3.org/2000/01/rdf-schema#"
OWL="http://www.w3.org/2002/07/owl#"
XSD="http://www.w3.org/2001/XMLSchema#"
SH="http://www.w3.org/ns/shacl#"
XML="http://www.w3.org/XML/1998/namespace"
for p,n in [('rdf',RDF),('rdfs',RDFS),('owl',OWL),('xsd',XSD),('bm',BASE),('sh',SH)]:
    ET.register_namespace(p,n)
def q(ns,name):return "{"+ns+"}"+name
def node(parent,ns,tag,about=None):
    return ET.SubElement(parent,q(ns,tag),{} if about is None else {q(RDF,'about'):about})
def ref(parent,ns,prop,uri):return ET.SubElement(parent,q(ns,prop),{q(RDF,'resource'):uri})
def lit(parent,ns,prop,val,lang=None):
    e=ET.SubElement(parent,q(ns,prop))
    if isinstance(val,bool):e.set(q(RDF,'datatype'),XSD+'boolean');e.text=str(val).lower()
    elif isinstance(val,int):e.set(q(RDF,'datatype'),XSD+'integer');e.text=str(val)
    else:
        if lang:e.set(q(XML,'lang'),lang)
        e.text=str(val)
    return e
def write(root,name):
    ET.indent(root,space='  ')
    OUT.mkdir(parents=True,exist_ok=True)
    with open(OUT/name,'wb') as f:ET.ElementTree(root).write(f,encoding='utf-8',xml_declaration=True)
def B(name):return BASE+name
def D(name):return DATA+name
def label(n,s):lit(n,RDFS,'label',s,'ko')
def klass(root,name,ko,parent=None,comment=None):
    n=node(root,OWL,'Class',B(name));label(n,ko)
    if parent:ref(n,RDFS,'subClassOf',B(parent))
    if comment:lit(n,RDFS,'comment',comment,'ko')
    return n
def prop(root,name,ko,domain=None,range_=None,data=False,inverse=None):
    n=node(root,OWL,'DatatypeProperty' if data else 'ObjectProperty',B(name));label(n,ko)
    if domain:ref(n,RDFS,'domain',B(domain))
    if range_:ref(n,RDFS,'range',XSD+range_ if data else B(range_))
    if inverse:ref(n,OWL,'inverseOf',B(inverse))
    return n
def defined_class(root,name,ko,base,relation,target):
    n=klass(root,name,ko)
    eq=node(n,OWL,'equivalentClass')
    c=node(eq,OWL,'Class')
    cx=ET.SubElement(c,q(OWL,'intersectionOf'),{q(RDF,'parseType'):'Collection'})
    node(cx,OWL,'Class',B(base))
    r=node(cx,OWL,'Restriction');ref(r,OWL,'onProperty',B(relation));ref(r,OWL,'someValuesFrom',B(target))
def inst(root,uri,typ,ko=None,common=False,at=None):
    n=node(root,OWL,'NamedIndividual',uri);ref(n,RDF,'type',B(typ))
    if ko:label(n,ko)
    if common:
        ref(n,BASE,'inBook',D('book'));lit(n,BASE,'availableFromChapter',1)
        if at is not None:lit(n,BASE,'availableFromParagraph',at)
    return n
def main():
    root=ET.Element(q(RDF,'RDF'))
    o=node(root,OWL,'Ontology','https://example.org/bookmate/white-nights/ch01')
    lit(o,OWL,'versionInfo','0.1.0')
    lit(o,RDFS,'comment','BookMate 첫째 밤. 교육용 기존 스키마의 관점/명제/근거 구조를 확장. 가상의 example.org URI이며 독립 실행형 설계 초안. 발화/관찰/해석은 진실성 보증이 아님.','ko')
    classes=[
    ('Book','작품',None),('Chapter','장',None),('Agent','관점 주체',None),
    ('Character','등장인물','Agent'),('Narrator','서술자','Agent'),('Analyst','분석자','Agent'),
    ('Event','서술 사건',None),('Claim','명제',None),('Evidence','문단 근거',None),
    ('Stance','입장',None),('EvidenceMode','근거 유형',None),
    ('PerspectiveAssertion','관점 진술',None),('CharacterBelief','인물의 믿음','PerspectiveAssertion'),
    ('CharacterStatement','인물의 발화','PerspectiveAssertion'),('NarratorReport','서술자 보고','PerspectiveAssertion'),
    ('EmotionReport','감정 자기보고','PerspectiveAssertion'),('DesireReport','욕망 자기보고','PerspectiveAssertion'),
    ('Interpretation','분석자 해석','PerspectiveAssertion')]
    for name,ko,parent in classes:klass(root,name,ko,parent)
    defined_class(root,'EvidenceBackedBelief','근거가 연결된 믿음','CharacterBelief','supportedBy','Evidence')
    defined_class(root,'PerspectiveRevision','관점의 변화 기록','PerspectiveAssertion','revisesPerspective','PerspectiveAssertion')
    for name,ko,domain,rng,inv in [
    ('inBook','작품 범위',None,'Book',None),('inChapter','장 범위',None,'Chapter',None),
    ('assertedBy','진술 주체','PerspectiveAssertion','Agent','hasPerspective'),
    ('hasPerspective','관점 역관계','Agent','PerspectiveAssertion',None),
    ('subjectCharacter','진술 대상','PerspectiveAssertion','Character',None),
    ('aboutClaim','관련 명제','PerspectiveAssertion','Claim',None),
    ('hasStance','입장','PerspectiveAssertion','Stance',None),
    ('evidenceMode','근거 유형','PerspectiveAssertion','EvidenceMode',None),
    ('supportedBy','원문 근거','PerspectiveAssertion','Evidence',None),
    ('eventEvidence','사건의 원문 위치','Event','Evidence',None),
    ('aboutEvent','관련 사건','PerspectiveAssertion','Event',None),
    ('participant','사건에 서술되는 인물','Event','Character',None),
    ('revisesPerspective','이전 관점 기록','PerspectiveAssertion','PerspectiveAssertion',None),
    ('contextAllowedFor','캐릭터 프롬프트 제공 허용 대상','PerspectiveAssertion','Character',None),
    ('nextNarratedEvent','다음 서술 단위','Event','Event',None)]:prop(root,name,ko,domain,rng,inverse=inv)
    for name,ko,domain,rng in [
    ('bookId','기존 도서 ID','Book','string'),('chapterNumber','장 번호',None,'integer'),
    ('paragraphId','기존 원문 ID','Evidence','string'),('paragraphNumber','문단 번호','Evidence','integer'),
    ('availableFromChapter','독자 공개 장',None,'integer'),('availableFromParagraph','독자 공개 문단',None,'integer'),
    ('firstParagraph','서술 단위 첫 문단','Event','integer'),('lastParagraph','서술 단위 끝 문단','Event','integer'),
    ('claimText','명제 내용','Claim','string'),('eventDescription','서술 단위 요약','Event','string'),
    ('repoCharacterId','기존 캐릭터 내부 ID','Character','string'),('graphId','기존 관계도 내부 ID','Character','string'),
    ('selectable','기존 대화 선택 가능','Character','boolean'),('sourcePath','레포 상대 경로',None,'string'),
    ('sourceBlob','원문 blob SHA',None,'string'),('sourceRelationId','기존 관계 카드 ID','Event','string')]:prop(root,name,ko,domain,rng,data=True)
    for name,ko in [('Supports','긍정 또는 보고'),('Rejects','부정'),('Uncertain','불확실')]:inst(root,B(name),'Stance',ko)
    for name,ko in [('DirectSpeech','인물의 대사(한국어 요약)'),('NarratedSelf','서술자의 자기보고'),('NarratedObservation','서술자의 관찰'),('Inference','분석자 해석')]:inst(root,B(name),'EvidenceMode',ko)
    book=inst(root,D('book'),'Book','백야');lit(book,BASE,'bookId','white-nights')
    lit(book,BASE,'sourcePath','corpus/white-nights/book.json')
    ch=inst(root,D('chapter'),'Chapter','첫째 밤',True,1);lit(ch,BASE,'chapterNumber',1)
    lit(ch,BASE,'sourcePath','corpus/white-nights/ch01/text.md');lit(ch,BASE,'sourceBlob',SOURCE['sourceSha'])
    for cid,name,gid,at,select in CHARACTERS:
        n=inst(root,D(cid),'Character',name,True,at);lit(n,BASE,'repoCharacterId',cid);lit(n,BASE,'graphId',gid);lit(n,BASE,'selectable',select)
        if cid=='dreamer':ref(n,RDF,'type',B('Narrator'))
    inst(root,D('analyst'),'Analyst','분석자',True,1)
    ids=re.findall(r'^\[(WN-01-\d{3})\]',SOURCE['body'],re.M)
    assert ids==[f'WN-01-{i:03}' for i in range(1,58)]
    for i,pid in enumerate(ids,1):
        n=inst(root,D(pid),'Evidence',pid,True,i);ref(n,BASE,'inChapter',D('chapter'))
        lit(n,BASE,'chapterNumber',1);lit(n,BASE,'paragraphId',pid);lit(n,BASE,'paragraphNumber',i)
        lit(n,BASE,'sourcePath','corpus/white-nights/ch01/text.md');lit(n,BASE,'sourceBlob',SOURCE['sourceSha'])
    # No prose stored in evidence nodes; the original corpus stays the canonical source.
    for idx,(eid,start,end,desc,persons,rels) in enumerate(EVENTS):
        n=inst(root,D(eid),'Event',eid,True,end);ref(n,BASE,'inChapter',D('chapter'))
        lit(n,BASE,'firstParagraph',start);lit(n,BASE,'lastParagraph',end);lit(n,BASE,'eventDescription',desc)
        for i in range(start,end+1):ref(n,BASE,'eventEvidence',D(f'WN-01-{i:03}'))
        for cid in persons:ref(n,BASE,'participant',D(cid))
        for rel in rels:lit(n,BASE,'sourceRelationId',f'WN-REL-01-{rel:03}')
        if idx+1<len(EVENTS):ref(n,BASE,'nextNarratedEvent',D(EVENTS[idx+1][0]))
    claims={}
    for aid,typ,agent,subject,eid,cid,stance,mode,claim,ev,recipients,prev in A:
        first=max(ev)
        if cid in claims:assert claims[cid][0]==claim
        else:claims[cid]=(claim,first)
        n=inst(root,D(aid),typ,aid,True,first)
        for p,v in [('inChapter',D('chapter')),('assertedBy',D(agent)),('subjectCharacter',D(subject)),('aboutEvent',D(eid)),('aboutClaim',D(cid)),('hasStance',B(stance)),('evidenceMode',B(mode))]:ref(n,BASE,p,v)
        for i in ev:ref(n,BASE,'supportedBy',D(f'WN-01-{i:03}'))
        for who in recipients:ref(n,BASE,'contextAllowedFor',D(who))
        if prev:ref(n,BASE,'revisesPerspective',D(prev))
    for cid,(claim,first) in claims.items():
        n=inst(root,D(cid),'Claim',cid,True,first);lit(n,BASE,'claimText',claim)
    write(root,'white-nights-ch01.owl')
    # SHACL shapes. Validate after RDFS/OWL-RL closure; semantic quality still human-review.
    shapes=ET.Element(q(RDF,'RDF'))
    def shape(name,cls,fields):
        n=node(shapes,SH,'NodeShape',B(name));ref(n,SH,'targetClass',B(cls))
        for p,minimum,maximum,kind,rng in fields:
            x=node(n,SH,'property');s=node(x,SH,'PropertyShape')
            ref(s,SH,'path',B(p));lit(s,SH,'minCount',minimum)
            if maximum is not None:lit(s,SH,'maxCount',maximum)
            if kind:ref(s,SH,kind,(B(rng) if kind=='class' else XSD+rng))
            if p in ('availableFromChapter','availableFromParagraph','paragraphNumber','firstParagraph','lastParagraph'):lit(s,SH,'minInclusive',1)
            if p in ('availableFromParagraph','paragraphNumber','firstParagraph','lastParagraph'):lit(s,SH,'maxInclusive',57)
    scope=[('inBook',1,1,'class','Book'),('availableFromChapter',1,1,'datatype','integer'),('availableFromParagraph',1,1,'datatype','integer')]
    shape('AssertionShape','PerspectiveAssertion',scope+[
    ('assertedBy',1,1,'class','Agent'),('subjectCharacter',1,1,'class','Character'),('aboutClaim',1,1,'class','Claim'),('aboutEvent',1,1,'class','Event'),('hasStance',1,1,'class','Stance'),('evidenceMode',1,1,'class','EvidenceMode'),('supportedBy',1,None,'class','Evidence'),('contextAllowedFor',0,None,'class','Character'),('revisesPerspective',0,1,'class','PerspectiveAssertion')])
    shape('EvidenceShape','Evidence',scope+[('paragraphId',1,1,'datatype','string'),('paragraphNumber',1,1,'datatype','integer'),('sourcePath',1,1,'datatype','string'),('sourceBlob',1,1,'datatype','string')])
    shape('EventShape','Event',scope+[('firstParagraph',1,1,'datatype','integer'),('lastParagraph',1,1,'datatype','integer'),('eventEvidence',1,None,'class','Evidence'),('participant',1,None,'class','Character'),('eventDescription',1,1,'datatype','string')])
    shape('ClaimShape','Claim',scope+[('claimText',1,1,'datatype','string')])
    shape('CharacterShape','Character',scope+[('repoCharacterId',1,1,'datatype','string'),('graphId',1,1,'datatype','string'),('selectable',1,1,'datatype','boolean')])
    # An interpretation must never be a direct persona context; enforce absence of recipient.
    shape('InterpretationShape','Interpretation',[('contextAllowedFor',0,0,'class','Character')])
    write(shapes,'white-nights-ch01-shapes.rdf')
    print(f'Generated {len(ids)} evidence nodes, {len(EVENTS)} events, {len(A)} assertions, {len(claims)} propositions and {len(CHARACTERS)} characters.')

if __name__=="__main__":
    main()
