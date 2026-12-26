"""표준 도구로 온톨로지를 검증한다: RDFLib 파싱 → SHACL → OWL-RL 추론 → SHACL → SPARQL.

실행: python validate_standard.py (requirements-dev.txt 설치 후)
"""
from pathlib import Path

from owlrl import DeductiveClosure, OWLRL_Semantics
from pyshacl import validate
from rdflib import OWL, RDF, Graph, Namespace

from build_ontology import OWL_FILE, SHAPES_FILE
from validate_and_query import context, tests
from validate_and_query import validate as custom_validate

HERE = Path(__file__).resolve().parent
bm = Namespace("https://example.org/bookmate/perspective#")
wn = Namespace("https://example.org/bookmate/data/white-nights/ch01/")
CUTOFFS = (8, 19, 45, 48, 57)


def check_shapes(graph: Graph, shapes: Graph) -> tuple[bool, str]:
    ok, _, text = validate(graph, shacl_graph=shapes, inference="none")
    return ok, text


def run() -> dict:
    """검증을 모두 실행하고 수치를 돌려준다. 하나라도 어긋나면 AssertionError."""
    graph = Graph().parse(OWL_FILE, format="xml")
    shapes = Graph().parse(SHAPES_FILE, format="xml")
    asserted = len(graph)
    # 추론 전에도 본다. 추론하면 range 때문에 잘못 이은 대상까지 그 타입이 되어 오류가 가려질 수 있다.
    ok, text = check_shapes(graph, shapes)
    assert ok, text
    DeductiveClosure(OWLRL_Semantics).expand(graph)
    ok, text = check_shapes(graph, shapes)
    assert ok, text

    assert not list(graph.subjects(RDF.type, OWL.Nothing)), "모순된 개체가 있습니다"
    assert (wn.A03, RDF.type, bm.EvidenceBackedBelief) in graph
    assert (wn.A30, RDF.type, bm.PerspectiveRevision) in graph
    assert (wn.nastenka, bm.hasPerspective, wn.A30) in graph
    assert (wn.A36, RDF.type, bm.CharacterBelief) not in graph

    inferred = list(graph.query((HERE / "reasoner-check.rq").read_text(encoding="utf-8")))
    assert {str(row[0]).removeprefix(str(wn)) for row in inferred} == {"A02", "A03", "A06", "A11", "A25", "A31", "A30"}

    # SPARQL 결과가 파이썬 조회(context)와 모든 인물·시점에서 같아야 한다.
    query = (HERE / "perspective-as-of.rq").read_text(encoding="utf-8")
    default = "wn:nastenka 57"
    assert query.count(default) == 1
    for who in ("nastenka", "dreamer"):
        for cutoff in CUTOFFS:
            rows = graph.query(query.replace(default, f"wn:{who} {cutoff}"))
            found = {(str(row[0]).removeprefix(str(wn)), str(row[7])) for row in rows}
            expected = {(item["id"], pid) for item in context(who, [1], cutoff) for pid in item["evidence"]}
            assert found == expected, (who, cutoff, found ^ expected)
    return {"asserted_triples": asserted, "closure_triples": len(graph), "sparql_cases": 2 * len(CUTOFFS)}


if __name__ == "__main__":
    print("표준 검증 통과", run())
    print("로컬 검증 통과", custom_validate(), "범위 검사", tests())
