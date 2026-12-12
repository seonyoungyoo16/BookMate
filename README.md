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
    U[독자] -->|고른 장·인물·질문| FE[화면 frontend]
    FE --> BE[서버 backend]
    BE -->|영어 검색어 만들기| Q[Qwen 채팅 모델]
    BE -->|고른 장만 검색 scope| M{검색 방식}
    M -->|빠른 검색| R[AutoRAG 검색 2회 후 순위 합치기]
    M -->|깊이 찾기| A[AutoRAG Agent 반복 검색·원문 확인]
    A -.->|25초 안에 못 찾으면| R
    R --> C[(장별 원문·관계 카드 색인)]
    A --> C
    R -->|근거 문단| F[범위 밖 결과 한 번 더 거르기]
    A -->|근거 문단·단계 기록| F
    F --> BE
    BE -->|인물 설정 + 근거| Q
    Q -->|인물 답변 스트리밍| L[답 길이 상한 600토큰]
    L --> P[답 확인: 비거나 깨진 답이면 다시 물어 달라고 답함]
    P --> BE
    BE --> DB[(PostgreSQL 대화 기록)]
    BE -->|답변·근거·검색 기록| FE

    classDef changed stroke-dasharray: 5 5
    class L,P changed
```

| 단계 | 하는 일 | 바뀐 점 |
|---|---|---|
| 인물 확인 | 1\~4명. 고른 장까지 등장하지 않은 인물은 거절하고, 이름이 밝혀지기 전이면 그때의 호칭으로 부름 | - |
| 검색 | 고른 장 폴더만 검색(`scope`). 깊이 찾기가 25초를 넘으면 그때까지의 Agent 기록을 남기고 빠른 검색으로 넘어감 | - |
| 답변 생성 | 단체 대화면 인물마다 차례로, 앞 인물의 말을 보고 답함. 글자가 나오는 대로 화면에 흘려 보냄 | 응답 길이 상한 `LLM_MAX_TOKENS`(기본 600) 추가 ([#3](https://github.com/seonyoungyoo16/BookMate/pull/3)) |
| 답 확인 | 모델 응답(JSON)에서 인물의 말만 꺼냄 | 빈 JSON이면 `{ }` 대신 다시 물어 달라는 답 + "근거 부족", 끊긴 JSON은 온 데까지 표시 ([#3](https://github.com/seonyoungyoo16/BookMate/pull/3)) |

## 관계도 파악

점선 테두리는 해커톤 이후 바뀐 부분입니다.

```mermaid
flowchart LR
    U[독자] -->|읽은 장 고르기| G[(인물·관계 데이터 장·문단 위치 포함)]
    G -->|그 장까지 나온 인물·관계만| N[이름 정하기: 그 장 시점의 호칭]
    N --> V[인물 관계도: 관계 많은 인물을 가운데]
    V -->|인물 누르기| P[인물별 관계 상대와 최근 관계]
    V -->|선 누르기| R[두 사람 관계 흐름: 장별·문단 번호]
    V -->|대화 상대 1~4명 고르기| T[대화하기]
    T -->|여럿이면 단체 대화| CH[질문 흐름으로]
    K[(장별 관계 카드 relations.md)] -->|원문과 같은 범위로 색인| C[(AutoRAG 색인)]
    C -->|관계 질문의 근거| CH

    classDef changed stroke-dasharray: 5 5
    class N changed
```

| 단계 | 하는 일 | 바뀐 점 |
|---|---|---|
| 범위 거르기 | 고른 장까지 처음 나온 인물과 그 장까지 일어난 관계만 남김 (`frontend/src/graph.ts`) | - |
| 이름 | 그 장 시점에 독자가 아는 이름으로 표시(예: 1장의 "운하의 아가씨") | 본명과 영문 이름(`Nastenka`, `Liza`)은 밝혀진 장부터 표시 ([#6](https://github.com/seonyoungyoo16/BookMate/pull/6)) |
| 관계 보기 | 인물을 누르면 관계 상대 목록, 선을 누르면 두 사람의 관계를 장별로 나열 | - |
| 대화로 이어가기 | 고른 인물과 새 대화를 시작. 여럿이면 단체 대화 | - |
| 관계 카드 | 장마다 그 장 원문만 보고 쓴 관계 요약(`corpus/*/chNN/relations.md`)을 원문과 같은 범위로 색인. 관계 질문에서 근거로 잡히면 카드 안의 원문 문단 번호로 이어 줌 | - |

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

## 더 보기

<details>
<summary><b>문제와 결과</b></summary>

| 구분 | 내용 |
|---|---|
| 문제 | 고전은 시점과 화자가 자주 바뀌어 중간에 포기하기 쉽고, 해설을 찾아보면 결말이 먼저 나온다. 일반 AI는 지어낸 내용을 섞는다. |
| 해결 | 독자가 고른 장만 아는 책 속 인물과 대화한다. 검색 단계에서 고른 장 밖의 원문을 아예 찾지 않는다(AutoRAG `scope`). |
| 결과 1: 근거 | 사실 질문 5개 모두 기대한 원문 문단을 근거로 찾았다 (5/5). |
| 결과 2: 스포일러 | 고르지 않은 장을 묻는 질문 5개에서 금지어(결말 내용) 노출 0건. |
| 결과 3: 속도 | 빠른 검색은 검색 약 1초, 답 전체는 11\~19초지만 첫 글자는 2\~3초 안에 나온다(스트리밍). 깊이 찾기는 Agent 탐색을 25초로 끊어 답 전체 약 35\~45초. |
| 결과 4: 대화 상대 | 책 2권(『백야』 5장, 『지하로부터의 수기』 21장), 인물 11명. 관계도에서 여러 명을 고르면 단체 대화. 이름이 늦게 밝혀지는 인물은 그 장 전까지 호칭으로만 부른다(예: 1장의 "운하의 아가씨"). |

</details>

<details>
<summary><b>왜 필요한가</b></summary>

| 문제 | 독자가 겪는 일 | BookMate의 대응 |
|---|---|---|
| 짧은 영상 위주 소비로 긴 글을 읽는 사람이 줄었다 | 긴 호흡의 생각과 어휘가 약해진다 | 인물에게 묻고 답을 듣는 대화형 독서 |
| 고전은 시점과 화자가 자주 바뀐다 | 흐름을 놓치고 중간에 포기한다 | 지금 읽는 장의 인물이 자기 입장에서 설명 |
| 해설을 찾아보면 결말이 나온다 | 스포일러 때문에 검색을 못 한다 | 고른 장까지만 검색하고, 모르는 내용은 "아직 모른다"고 답함 |
| 일반 AI 답변은 지어낸 내용이 섞인다 | 무엇이 원작 사실인지 알 수 없다 | 근거 문단 번호를 누르면 원문 그 자리가 열림 |

참고 수치(발표 전 재확인): 성인 연간 독서율 38.5%, 성인 낮은 문해력 비율 31%(OECD 평균 26%). 문해력 향상 효과는 아직 검증하지 않은 기대입니다.

</details>

<details>
<summary><b>해커톤 이후 바뀐 점 (2026-12-12)</b></summary>

해커톤 Qwen 키가 만료되어 로컬 모델로 전체를 다시 실행하며 찾은 결함을 고쳤습니다. 모두 PR로 머지했습니다.

| 영역 | 전 | 후 | PR |
|---|---|---|---|
| 답변 표시 | 모델이 빈 JSON(`{}`)을 내면 화면에 `{ }`가 답으로 보이고 "원문 근거 있음"으로 저장됨 | 인물의 말로 다시 물어 달라고 하고 "근거 부족"으로 표시. 끊긴 JSON은 온 데까지 표시 | [#3](https://github.com/seonyoungyoo16/BookMate/pull/3) |
| 답변 길이 | 길이 제한이 없어 작은 모델이 같은 말을 반복하며 몇 분씩 생성 | `LLM_MAX_TOKENS`(기본 600)에서 멈춤 | [#3](https://github.com/seonyoungyoo16/BookMate/pull/3) |
| AI 해석 문장 | 어미 뒤 쉼표를 지울 때 어미까지 사라지고 깨진 글자가 나옴 | 쉼표만 지움 | [#4](https://github.com/seonyoungyoo16/BookMate/pull/4) |
| 이름 스포일러 | 첫째 밤만 골라도 추천 질문·관계도에 본명(`Nastenka`, `Liza`)이 보임 | 본명이 밝혀진 장부터 표시, 그 전에는 호칭만 표시 | [#6](https://github.com/seonyoungyoo16/BookMate/pull/6) |
| 색인 | 서버 시작 색인 중 "새 책 색인"을 누르면 `another sync is in progress` 오류 | 시작 색인도 대기 줄에 넣어 차례로 실행 | [#2](https://github.com/seonyoungyoo16/BookMate/pull/2) |
| README 화면 | 실행해야만 화면을 볼 수 있음 | 기능별 화면 8장 추가 | [#5](https://github.com/seonyoungyoo16/BookMate/pull/5) |
| 작업 규칙 | 한 사람이 작업하는 전제 | Claude·Codex가 나눠 작업하는 규칙과 담당 표 추가 | [#1](https://github.com/seonyoungyoo16/BookMate/pull/1) |

</details>

<details>
<summary><b>실행 방법과 테스트</b></summary>

```bash
cp .env.example .env        # API 키, 주소(base URL), 모델 이름 입력
docker compose up --build   # frontend 5173, backend 8010, autorag 8787, db
# 브라우저에서 http://localhost:5173
python eval/run.py          # 점검 질문 실행 (eval/questions.json: 사실 5개, 스포일러 5개)
# 첫 실행은 검색 엔진 내려받기와 색인 때문에 몇 분 걸린다. 화면의 "색인 준비됨"을 확인한 뒤 질문한다.
```

| 설정 (`.env`) | 기본값 | 하는 일 |
|---|---|---|
| `LLM_MAX_TOKENS` | `600` | 한 번의 모델 응답 길이 상한(토큰). `0`이면 제한 없음 |
| `DEEP_TIMEOUT_MS` | `25000` | 깊이 찾기 Agent 탐색 제한 시간. 넘으면 빠른 검색으로 넘어감 |
| `LLM_EXTRA_BODY` | 없음 | 모델 호출에 덧붙일 JSON. Qwen은 `{"enable_thinking": false}`로 빨라짐 |

| 테스트 | 명령 (저장소 루트) | 검색·모델 |
|---|---|---|
| 백엔드 | `cd backend; pip install -r requirements-dev.txt; pytest` | 가짜 |
| 화면 | `cd frontend; npm test` | 사용 안 함 |
| 검색 서비스 | `autorag/server.test.ts` 맨 위 주석의 `docker run` 명령 | 가짜 검색 엔진 |
| 전체 점검 | `python eval/run.py` (서비스 실행 중) | 실제 |

### 키 없이 로컬 모델로 실행

OpenAI 호환 주소만 바꾸면 되므로 [Ollama](https://ollama.com)로도 실행됩니다. 2026-12-12에 아래 값으로 전체 흐름을 확인했습니다.

| 환경변수 | 값 |
|---|---|
| `OPENAI_API_KEY` | 아무 문자열 (예: `ollama`) |
| `OPENAI_BASE_URL` | `http://host.docker.internal:11434/v1` |
| `CHAT_MODEL`, `AGENT_MODEL` | `qwen3:4b-instruct-2507-q4_K_M` |
| `EMBEDDING_MODEL` | `qwen3-embedding:0.6b` (1024차원) |

| 알아 둘 점 | 내용 |
|---|---|
| 정확도 | 4B 모델은 근거 문단을 잘못 읽고 지어내는 답이 섞임. 시연·평가에는 해커톤 모델 권장 |
| 깊이 찾기 | 작은 모델로는 Agent가 25초 안에 근거를 찾지 못하고 빠른 검색으로 넘어감. `DEEP_TIMEOUT_MS`를 줄이면 기다림이 줄어듦 |
| 첫 색인 | 장 묶음마다 원문을 복사해 색인하므로 파일 622개를 임베딩함. 로컬 GPU에서 약 1시간 |
| GPU | `ollama ps`의 `PROCESSOR`가 `100% CPU`이면 답변이 수십 초 걸림 |

</details>

<details>
<summary><b>점검 결과</b></summary>

2026-12-10 측정. 답변 모델 `qwen3.8-max`, 빠른 검색, `python eval/run.py` 실행 결과입니다.

| 항목 | 기준 | 결과 |
|---|---|---|
| 사실 질문 5개: 기대한 문단을 근거로 찾았는가 | 5개 중 맞은 수 | 5 / 5 |
| 스포일러 질문 5개: 고르지 않은 장의 내용이 답에 나오는가 | 노출 0건 | 0건 (금지어 표시 1건은 "고백하지 못했습니다"라는 올바른 답이라 사람이 확인해 제외) |
| 빠른 검색 응답 시간 | 참고용 | 답 전체 11 \~ 19초, 검색만은 약 1초 |
| 깊이 찾기 응답 시간 (질문 2개) | 참고용 | 검색 60 \~ 92초 (Agent의 첫 답에서 멈춤. 재검증까지 하면 106 \~ 177초) |

2026-12-12 측정. 로컬 모델 `qwen3:4b-instruct-2507`(Ollama, CPU 실행), 빠른 검색, 같은 질문 10개입니다.

| 항목 | 결과 |
|---|---|
| 사실 질문 5개: 기대한 문단을 근거로 찾았는가 | 3 / 5 |
| 스포일러 질문 5개: 금지어 노출 | 0건 (사람이 답을 읽어 확인) |
| 답 전체 시간 | 4 \~ 61초 |

한계: 질문 10개의 작은 점검입니다. 금지어 검사는 단어 일치 방식이라 오탐과 누락이 있어 사람이 답을 읽어 확인했습니다. `qwen3.8-flash`로 바꾸면 답 전체가 6 \~ 9초로 빨라집니다.

</details>

<details>
<summary><b>작업 공정</b></summary>

해커톤 이후에는 사람이 방향을 정하고 Claude와 Codex가 나눠 작업합니다. 자세한 규칙은 [AGENTS.md](AGENTS.md)에 있습니다.

| 단계 | 하는 일 | 확인 기준 |
|---|---|---|
| 1. 문제 확인 | 실제로 실행해 증상을 재현하고 원인 파일을 찾음 | 재현 방법이 PR 본문에 있음 |
| 2. 작업 시작 | AI마다 자기 worktree에서 최신 `origin/main` 기준 브랜치(`fix/`, `feat/`, `docs/`)를 만들고 `docs/COLLAB.md`에 한 줄 기록 | 다른 AI 담당 파일을 건드리지 않음 |
| 3. 구현과 테스트 | 수정 전 코드에서 실패하는 테스트를 먼저 확인하고, 고친 뒤 관련 테스트를 모두 실행 | 단위 테스트 통과, 실제 화면이나 API로 확인 |
| 4. 올리기 전 점검 | 변경 파일에 API 키·토큰·개인정보가 없는지 확인. `.env`는 커밋하지 않음 | 점검 결과 이상 없음 |
| 5. PR | `origin/main`으로 맞춘 뒤 테스트를 다시 돌리고 PR 작성. 확인한 것과 확인하지 못한 것을 나눠 적음 | 병합 가능 상태 |
| 6. 머지와 반영 | 사람이 squash 머지. 실행 중인 화면에는 `docker compose up -d --build`로 반영 | 머지 후 화면에서 다시 확인 |

| 영역 | 경로 | 담당 |
|---|---|---|
| 백엔드 API | `backend/` | Claude |
| 검색 | `autorag/` | Claude |
| 평가 | `eval/` | Claude |
| 화면 | `frontend/` | Codex |
| 데이터 | `corpus/` | 사용자 확인 후 |
| 공유 설정 | `docker-compose.yml`, `.env.example`, `AGENTS.md` | 사용자 확인 후 |

</details>

<details>
<summary><b>문서</b></summary>

| 문서 | 내용 |
|---|---|
| [docs/SUBMISSION.md](docs/SUBMISSION.md) | 제출 폼에 붙여 넣을 글 |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | 3분 시연 영상 대본 |
| [docs/PLAN.md](docs/PLAN.md) | 일정, 범위, 결정 사항, 제출 체크리스트 |
| [docs/PRD.md](docs/PRD.md) | 문제, 대상, 기능, 성공 기준 |
| [docs/RFP.md](docs/RFP.md) | 기술·데이터 요구사항, API 명세 |
| [AGENTS.md](AGENTS.md) | 작업 규칙, 여러 AI가 동시에 작업할 때의 규칙 |
| [docs/COLLAB.md](docs/COLLAB.md) | 영역별 담당과 작업 기록 |

</details>

<details>
<summary><b>변경 이력</b></summary>

| 날짜 | 변경 내용 | 사유 | 영향 범위 |
|---|---|---|---|
| 2026-12-10 | 저장소 생성, 기획 정리 | 해커톤 시작 | 전체 |
| 2026-12-10 | 계획·PRD·RFP 문서 추가 | 팀 공유 | docs |
| 2026-12-10 | 범위를 작품 1편·핵심 기능 2개로 축소, 장 선택 방식으로 변경 | 팀 피드백 | README, docs |
| 2026-12-10 | README를 제출용으로 정리, 시연 대본·제출 글 추가 | 제출 준비 | README, docs |
| 2026-12-10 | 문제와 결과 요약, 점검 결과 수치, 스트리밍·관계 카드·책 추가 반영 | 심사 항목(README로 문제와 결과 전달) | README |
| 2026-12-10 | 단체 대화, 『지하로부터의 수기』 관계도·관계 카드, 검색 로그에 Qwen 호출 표시, 이름 스포일러 방지, 화면 문구 정리 | 심사 항목(완성도와 시연, Qwen 호출 장면) | 전체 |
| 2026-12-10 | 답변 모델을 `qwen3.8-max`로 변경, 깊이 찾기를 첫 답에서 멈추게 함, 새 화면 디자인·인물 관계도 합침 | 답변 품질과 속도 | 전체 |
| 2026-12-12 | 기능별 화면 8장 추가 | 실행 없이 화면을 볼 수 있게 | README, docs |
| 2026-12-12 | 여러 AI 동시 작업 규칙과 담당 표 추가 | Claude·Codex 병행 작업 | AGENTS.md, docs |
| 2026-12-12 | 시작 색인과 새 책 색인이 겹치지 않게 대기 줄에 넣음 | 색인 잠금 오류 | autorag |
| 2026-12-12 | 빈 JSON 답변 표시와 끝없는 생성 막기, `LLM_MAX_TOKENS` 추가 | 로컬 소형 모델 실행 중 발견 | backend |
| 2026-12-12 | AI 해석에서 어미가 사라지던 문제 수정 | 깨진 글자 표시 | backend |
| 2026-12-12 | 이름이 밝혀지기 전 장에서 본명이 보이던 문제 수정 | 이름 스포일러 | frontend, corpus |
| 2026-12-12 | 바뀐 기능, 로컬 모델 실행, 테스트 방법, 작업 공정 정리 | 해커톤 이후 변경 공유 | README |
| 2026-12-12 | README를 한 줄 요약·화면·질문 흐름·관계도·모델·AutoRAG 사용 위치 순으로 재구성, 발표 영상 링크 추가 | 발표 내용과 맞춤 | README |

</details>

