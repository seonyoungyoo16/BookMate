# 인물 관점 온톨로지 (백야 첫째 밤, v0.1)

같은 사건을 누가 말했고, 누가 겪었고, 누가 모르는지를 RDF/OWL로 적어 인물 대화의 보조 근거로 쓴다. 기본은 꺼져 있고 화면 구성은 바뀌지 않는다.

```mermaid
flowchart LR
    S[AutoRAG가 찾은 발췌] --> V[원문과 글자까지 같은 문단만 남기기]
    O[(OWL 파일)] -->|시작할 때 한 번| C[SHACL 검증·OWL-RL 추론]
    C --> F[인물·장·근거로 관점 거르기]
    V --> F
    F -->|내 말·들은 말·함께 겪은 일| P[인물 프롬프트]
    S --> P
    P --> A[답변과 기존 인용 대조]
```

| 파일 | 하는 일 |
|---|---|
| `white_nights_ch01/annotations.py` | 사람이 원문을 읽고 적은 데이터. 고칠 때는 여기부터 |
| `white_nights_ch01/build_ontology.py` | OWL·SHACL 파일을 `backend/app/domains/chat/ontology/`에 만든다 |
| `white_nights_ch01/validate_standard.py` | RDFLib 파싱, SHACL(추론 전후), OWL-RL, SPARQL 검증 |
| `white_nights_ch01/validate_and_query.py` | 표준 라이브러리 검사와 기준 조회 `context()`. 어댑터 테스트의 비교 기준 |
| `white_nights_ch01/audit.md` | 원문과 기존 관계도의 차이, 고친 기록 |
| `app/domains/chat/adapters/ontology.py` | 서비스가 쓰는 읽기 전용 조회 |

```bash
cd backend && pip install -r requirements-dev.txt
cd ontology/white_nights_ch01 && python build_ontology.py && python validate_standard.py
cd ../.. && python -m pytest          # 기존 회귀 + 온톨로지 테스트
```

| 서비스 규칙 | 내용 |
|---|---|
| 켜기 | 환경변수 `ONTOLOGY_ENABLED=true` (기본 `false`) |
| 쓰는 조건 | 백야, 고른 장에 1장 포함, 검색 켬, 근거 문단이 모두 이번 발췌에 원문 그대로 있음 |
| 보내지 않는 것 | 상대의 속마음, 분석자 해석, 내부 ID·URI, 아직 밝혀지지 않은 이름, 나중 문단에서 바뀐 생각의 옛 버전 |
| 그 인물이 없던 자리의 문단(예: 아가씨에게 057) | 그 인물의 프롬프트에서만 본문을 뺀다. 화면의 근거 목록은 그대로다 |
| 같은 자리였지만 상대의 속마음이 섞인 문단(예: 아가씨에게 010) | 본문은 두고, 그 생각을 자기 기억처럼 말하지 말라고 문단 번호로 알려 준다 |
| 실패할 때 | 파일 손상·검증 실패·원문 변경이면 로그에 이유만 남기고 기존 검색만으로 답한다 |

온톨로지 URI(`example.org`)는 임시다. 관점 38개는 첫째 밤의 초안이며 문학 전문가의 검수를 받지 않았다. 대화 비교 결과는 `eval/README.md`에 있다.
