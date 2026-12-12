# BookMate

> Build with Qwen: AutoRAG Hackathon 2026 · 자유 아이디어 트랙 · 팀 꿀배

**발표 영상:** [YouTube에서 보기](https://youtu.be/J6fAiCgEBt0)

## 한 줄 요약

**책 속 인물과 마주 앉아, 결말을 들킬 걱정 없이 고전을 끝까지 읽는 경험.** BookMate의 인물은 당신이 읽은 장까지만 기억하고, 모든 답을 원문 근거와 함께 건넵니다.

## 화면

2026-12-12에 로컬 모델 `qwen3:4b-instruct`로 실행해 찍은 화면입니다. 아래 '사용 모델과 Agent'의 해커톤 구성과 다르며, 답변 문장에는 원문에 없는 묘사가 섞여 있습니다. 그림을 누르면 원본 크기(1920x1080)로 열립니다.

| 첫 화면 | 읽은 범위 고르기 |
|---|---|
| ![첫 화면](docs/screenshots/01-first.png) | ![읽은 범위 고르기](docs/screenshots/02-range.png) |

| 인물 대화와 원문 근거 | 근거 문단의 원문 보기 |
|---|---|
| ![인물 대화와 원문 근거](docs/screenshots/03-chat.png) | ![근거 문단의 원문 보기](docs/screenshots/04-source.png) |

| AutoRAG 검색 기록 | 스포일러 차단 |
|---|---|
| ![AutoRAG 검색 기록](docs/screenshots/03b-search-log.png) | ![스포일러 차단](docs/screenshots/05-spoiler.png) |

| 인물 관계도 | 단체 대화 |
|---|---|
| ![인물 관계도](docs/screenshots/06-graph.png) | ![단체 대화](docs/screenshots/07-group.png) |

## 질문 흐름

점선 테두리는 해커톤 이후(2026-12-12) 바뀐 부분입니다.

```mermaid
flowchart LR
    U[독자] -->|고른 장·인물·질문| FE[질문 받기]
    FE --> BE[범위·인물 확인]
    BE --> Q[영어 검색어 만들기]
    Q --> M{검색 방식}
    M -->|빠른 검색| R[두 번 검색 후 순위 합치기]
    M -->|깊이 찾기| A[질문 나눠 반복 검색·원문 확인]
    A -.->|25초 안에 못 찾으면| R
    R --> C[(고른 장의 원문·관계 카드)]
    A --> C
    R -->|근거 문단| F[범위 밖 결과 한 번 더 거르기]
    A -->|근거 문단·단계 기록| F
    F --> W[인물 말투로 답하기]
    W --> L[600토큰에서 멈추기]
    L --> P[빈 답이면 다시 물어 달라고 하기]
    P --> DB[(대화 저장)]
    P -->|답변·근거·검색 기록| D[답변 보여 주기]

    classDef changed stroke-dasharray: 5 5
    class L,P changed
```

## 관계도 파악

점선 테두리는 해커톤 이후 바뀐 부분입니다.

```mermaid
flowchart LR
    U[독자] -->|읽은 장 고르기| G[그 장까지 나온 인물·관계만 남기기]
    G --> N[그 장 시점의 호칭으로 부르기]
    N --> V[관계 많은 인물을 가운데 두고 그리기]
    V -->|인물 누르기| P[관계 상대 보여 주기]
    V -->|선 누르기| R[두 사람 관계를 장별로 보여 주기]
    V -->|대화 상대 1~4명 고르기| T[대화 시작하기]
    T -->|여럿이면 단체 대화| CH[질문 흐름으로]
    K[(장별 관계 카드)] -->|원문과 같은 범위로 색인| C[(근거 찾기 색인)]
    C -->|관계 질문의 근거| CH

    classDef changed stroke-dasharray: 5 5
    class N changed
```

## 사용 모델과 Agent

| 역할 | 환경변수 | 해커톤 (2026-12-10) | 로컬 실행 (2026-12-12) | 하는 일 |
|---|---|---|---|---|
| 채팅 모델 | `CHAT_MODEL` | `qwen3.8-max` | `qwen3:4b-instruct-2507-q4_K_M` | 한국어 질문을 영어 검색어로 바꾸고, 근거를 받아 인물 말투의 한국어 답변을 만듦 |
| Agent 모델 | `AGENT_MODEL` | `qwen3.8-flash` | `qwen3:4b-instruct-2507-q4_K_M` | AutoRAG Agent가 질문 나누기, 반복 검색, 근거 판단에 씀 |
| 임베딩 모델 | `EMBEDDING_MODEL` | `text-embedding-v4` | `qwen3-embedding:0.6b` | 장별 원문과 관계 카드를 색인(뜻이 비슷한 문단 찾기) |
| 검색 Agent | - | `@autorag/librarian` 2.17.2 | 같음 | `AutoRAGAgent.retrieve`(빠른 검색), `AutoRAGAgent.searchDocumentsStream`(깊이 찾기) |

## AutoRAG Agent 사용 위치

| 사용 위치 | 사용 이유 | 한계 |
|---|---|---|
| 색인: `autorag/server.ts` 시작 시·"새 책 색인하기" | 고른 장 밖의 원문을 검색 단계에서 아예 찾지 않으려고 장 묶음마다 폴더를 만들어 색인 | `scope`가 폴더 하나만 가리켜 장 묶음마다 원문을 복사함(파일 622개). 로컬 GPU 첫 색인 약 1시간. 긴 책은 1장부터 이어진 범위만 고를 수 있음 |
| 빠른 검색: `AutoRAGAgent.retrieve` (깊이 찾기를 끄거나 시간 초과 시) | 원문이 영어라 한국어 질문과 영어 검색어로 두 번 검색해 순위를 합침(RRF). LLM 없이 약 1초 | 한 번에 찾으므로 여러 장면을 묶어야 하는 질문은 놓침. 원문 문단 대신 관계 카드가 근거로 잡히기도 함 |
| 깊이 찾기: `AutoRAGAgent.searchDocumentsStream` (기본 켜짐) | Agent가 질문을 나누고 여러 번 검색하며 원문을 읽어 확인. 여러 장면이 필요한 질문용 | 끝까지 기다리면 60\~92초라 첫 답(preliminary)에서 멈추고 25초에 끊음. 로컬 4B 모델로는 25초 안에 못 찾아 늘 빠른 검색으로 넘어감 |
| 관계 카드 색인: `corpus/*/chNN/relations.md` | 관계 질문에 원문 여러 곳을 찾지 않고 요약 카드로 바로 답하려고 원문과 같은 범위로 색인 | 카드는 원문을 줄인 요약이라 세부 묘사는 빠짐. 카드에 없는 관계는 원문 검색에 의존 |
| 결과 확인: `backend/.../service.py` `_build_evidence` | 범위 밖 결과가 섞이면 한 번 더 걸러 냄(스포일러 이중 방어). 검색 기록을 그대로 화면에 표시 | 답변 문장 자체는 모델이 만들므로 근거에 없는 묘사가 섞일 수 있음(작은 모델일수록 심함) |
