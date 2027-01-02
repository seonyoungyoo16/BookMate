# AI 협업 현황

## 구조

```mermaid
flowchart LR
  main["BookMate (main)<br/>합치기·확인"]
  claude["BookMate-claude<br/>Claude 작업 브랜치"]
  codex["BookMate-codex<br/>Codex 작업 브랜치"]
  claude -- PR --> main
  codex -- PR --> main
  main -- rebase --> claude
  main -- rebase --> codex
```

## 담당

| 영역 | 경로 | 담당 |
|---|---|---|
| 백엔드 API | `backend/` | Claude |
| 검색 | `autorag/` | Claude |
| 평가 | `eval/` | Claude |
| 프런트엔드 | `frontend/` | Codex |
| 데이터 | `corpus/`, `corpus-extra/` | 사용자 확인 후 |
| 공유 설정 | `docker-compose.yml`, `.env.example`, `AGENTS.md` | 사용자 확인 후 |
| 문서 | `docs/`, `README.md` | 각자 담당 영역 부분만 |

## 맞물리는 지점

| 항목 | 기준 | 바꿀 때 |
|---|---|---|
| 백엔드 API 응답 형태 | `backend/app`의 스키마 | Claude가 먼저 바꾸고 기록에 남긴 뒤 Codex가 맞춘다 |
| 프런트 API 주소 | `VITE_API_URL` | 공유 설정 규칙을 따른다 |

## 작업 기록

| 날짜 | AI | 브랜치 | 상태 | 내용 |
|---|---|---|---|---|
| 2026-12-12 | Claude | - | 완료 | 협업 규칙(`AGENTS.md`)과 이 문서 추가, worktree 2개 생성 |
| 2026-12-12 | Claude | - (main 확인용) | 완료 | Docker Compose 전체 실행 점검: 해커톤 키 만료(401)로 로컬 Ollama 연결로 실행. 색인·검색·답변·화면 흐름 확인, eval 근거 3/5·스포일러 노출 0. 발견한 결함 2건은 `fix/empty-json-reply`에서 수정 |
| 2026-12-12 | Claude | `fix/empty-json-reply` | PR | ① 모델이 빈 JSON(`{}`)이나 reply 없는 JSON을 내면 원문 대신 다시 물어 달라는 답 + `insufficient_evidence`로 바꿈, 끊긴 JSON은 온 데까지 사용 ② 응답 길이 상한 `LLM_MAX_TOKENS`(기본 600) 추가로 소형 모델의 끝없는 생성 방지. `backend/` 테스트 18개 통과. `.env.example`에 변수 추가는 공유 파일이라 사용자 확인 필요 |
| 2026-12-12 | Claude | `fix/startup-index-queue` | 완료(PR) | `autorag/server.ts`: 시작 색인을 대기 줄에 넣어 "새 책 색인"과 겹치지 않게 함. `autorag/server.test.ts`(가짜 검색 엔진) 통과, 실제 엔진으로는 미확인. 작업 폴더 `C:\workspace\BookMate-claude-index`(`BookMate-claude`에 커밋 전 변경이 있어 따로 만듦) |
| 2026-12-12 | Claude | `fix/interpretation-control-char` | 완료(PR) | AI 해석에서 `하고,` 같은 말의 어미가 제어 문자로 바뀌던 버그 수정(`service.py`), 테스트 5개 추가. `backend/` 테스트 9개 통과. 실행 중인 컨테이너에는 미반영 |
| 2026-12-12 | Claude | `feat/readme-screenshots` | 완료(PR) | `README.md`에 기능별 화면 8장 추가(`docs/screenshots/`), 사용자 요청. 문서만 변경. 작업 폴더 `C:\workspace\BookMate-claude-interp` |
| 2026-12-12 | Claude | `fix/hidden-name-on-screen` | 완료(PR) | 이름이 밝혀지기 전 장의 `Nastenka`·`Liza` 노출 수정(추천 질문, 관계도 영문 이름, `ch16/relations.md`), README 화면 2장 재캡처. 사용자 승인으로 담당 밖 `frontend/`·`corpus/` 수정. `npm test`(새로 추가) 3개·`backend/` 9개 통과. 실행 중인 컨테이너에는 미반영(반영하려면 색인 갱신 필요) |
| 2026-12-12 | Claude | `fix/readme-spoiler-screenshot` | 완료(PR) | `05-spoiler.png`의 질문에 남아 있던 본명을 없애려고 호칭("그 아가씨")으로 물어 다시 캡처. 그림만 변경 |
| 2026-12-12 | Claude | `docs/readme-update` | PR | README에 해커톤 이후 바뀐 기능(#1~#6), 로컬 모델 실행, 설정·테스트 방법, 작업 공정 추가 |
| 2026-12-12 | Claude | `docs/presentation-link` | PR | README 맨 위에 발표 영상 링크 추가. 사용자 요청으로 README를 한 줄 요약·화면·질문 흐름(바뀐 점 표시)·관계도 플로우차트·모델과 Agent·AutoRAG 사용 위치/이유/한계 순으로 재구성, 나머지는 접기로 이동 |
| 2026-12-12 | Claude | `docs/summary-tagline` | PR | README 한 줄 요약을 포부가 드러나는 문장으로 변경, 플로우차트 노드를 하는 일로 바꾸고 흐름도 아래 표와 '더 보기' 제거(사용자 요청) |
| 2026-12-12 | Claude | `feat/evidence-check-eval` | PR | ① 모델이 낸 `evidenceIds`를 찾은 근거와 대조(없는 번호 제외, 확인된 인용 없으면 '근거 부족'), 응답에 `citedIds`·검색 기록에 `cite` 단계 추가 ② 평가 질문 10→27개 ③ Qwen 단독 기준선 비교(`eval/run.py`). `backend/` 테스트 35개 통과, 로컬 4B로 27문항 실행(사람 판정 정답 8/17 대 1/17). 질문 흐름도에 인용 대조 한 칸 추가 |
| 2026-12-27 | Claude | `feat/ontology-perspective` | PR | 백야 첫째 밤 인물 관점 온톨로지(RDF/OWL)를 OWL-RL·SHACL로 검증하고 대화에 연결(`ONTOLOGY_ENABLED`, 기본 꺼짐). `backend/` 테스트 71개 통과, 로컬 4B 비교 66회(통과 9/33 → 24/33). 공유 파일·corpus 변경 없음. 사용자 승인으로 담당 밖 `frontend/src/components/ChatThread.tsx`의 표시 문구 한 줄 변경("아직 읽지 않은 부분" → "아직 모르는 일"). `.env.example`에 새 환경변수 추가는 사용자 확인 필요 |
| 2026-12-27 | Claude | `feat/collapse-side-panel` | PR | 오른쪽 패널(근거·검색 로그, 관계 자세히) 접기·펼치기와 너비 조절. 사용자 요청과 목업 확인으로 담당 밖 `frontend/` 수정(`App.tsx`, `SidePanel.tsx`, `RelationPanel.tsx`, `styles.css`, 새 `PanelFoldButton.tsx`·`PanelResizer.tsx`·`panelFold.ts`·`panelWidth.ts`) |
| 2026-12-27 | Claude | `fix/repeated-answer` | PR | 이어서 물으면 모델이 앞 답을 그대로 되풀이하거나 빈 답을 내던 문제 수정. 지난 대화를 assistant 메시지 대신 질문 앞의 글로 넘긴다(`service.py`). 단체 대화의 빈 답도 수정: 단체 규칙을 출력 형식 앞으로 옮기고, 비면 `reply`를 강제해 한 번 더 부른다(`llm.py`·`ports.py`에 `schema` 추가). API 응답 형태 변경 없음 |
| 2026-12-27 | Claude | `feat/knowledge-ch02` | PR | 백야 둘째 밤까지 문단마다 아는 인물을 적은 표(`white-nights-knowledge.json`)를 추가해, 인물이 모르는 문단을 빼고 답하게 함(`ONTOLOGY_ENABLED`가 켜졌을 때만). 문단 번호 없이 잘린 발췌가 거르기를 빠져나가던 문제도 수정. `backend/` 테스트 103개 통과, 로컬 4B 비교 60회(통과 16/42 → 35/42). 공유 파일·corpus·`frontend/` 변경 없음 |
| 2026-12-28 | Claude | `fix/mobile-first-screen` | PR | 860px 이하에서 답변을 받기 전 첫 화면이 두 열로 눌리던 문제 수정(`frontend/src/styles.css`만 변경). 첫 화면의 두 열 배치를 1280px 이상으로 한정하고, 좁은 폭에서 펼친 책·목차·추천 질문이 겹치거나 잘리지 않게 조정. 사용자 확인으로 담당 밖 `frontend/` 수정. `npm test` 8개·빌드 통과, 390·768·1280·1440·1920px에서 첫 화면·범위 선택·답변 화면 확인. 실행 중인 컨테이너에는 미반영 |
| 2026-12-28 | Claude | `docs/architecture-tabs` | PR | 구조 설명 문서 `docs/architecture.html` 추가(사용자 요청). 클래스 다이어그램, 도서 데이터 인덱싱, 질문 처리 공정, AutoRAG·온톨로지 배치를 탭 네 개로 나눈 HTML·JS 한 파일이며 외부 요청 없이 열린다. 서비스 코드 변경 없음 |
| 2026-12-28 | Claude | `docs/architecture-ch02` | PR | `docs/architecture.html`에 둘째 밤 내용 반영(사용자 요청). 문단별 아는 인물 표와 `KnowledgeMap`·`CombinedPerspectives`, 인물별 문단 보기(둘째 밤 5명), 비교 결과 추가. 서비스 코드 변경 없음 |
| 2026-12-29 | Claude | `docs/wiki` | PR | 처음 보는 사람도 이어받을 수 있게 쉬운 말로 쓴 위키 `docs/wiki/` 추가(사용자 요청). 문서 11개와 번호를 붙인 화면 그림 6장. 새로 받은 폴더에서 적힌 순서대로 켜기·추천 질문 바꾸기·검사 명령을 확인했다. 서비스 코드 변경 없음 |
| 2027-01-02 | Claude | `feat/knowledge-all` | PR | 문단별 아는 인물 표를 두 책의 모든 장(870문단)으로 확장(사용자 요청). 새 파일 `notes-from-underground-knowledge.json`, 모르는 문단이 하나라도 섞인 관계 카드는 빼도록 변경. `backend/` 테스트 133개 통과, 로컬 4B 비교 84회(통과 25/57 → 41/57). 실행 중인 백엔드에 반영. 공유 파일·corpus·`frontend/` 변경 없음 |
| 2027-01-02 | Claude | `fix/search-miss` | PR | 답이 적힌 문단을 검색이 놓치던 문제 수정. ① `autorag/server.ts`: 복사된 장이 후보 100개를 채우던 것을 전체 색인에서 뽑게 하고 순위 합치기 상수를 낮춤 ② 새 파일 `queries.py`: 서술자는 `I`, "당신"은 말하는 인물로 바꾼 영어 질문으로 검색 ③ `service.py`: 서술자가 아닌 인물에게 원문의 `I`가 누구인지 안내. 검색만 재는 평가(`eval/search_eval.py`) 추가: 정답 원문 30/43 → 38/43, 기존 질문 근거 적중 13/17 → 16/17, 범위 밖 문단 0. 인물의 답은 아는 일 6/15 → 6/15(N10은 나아지고 N5는 나빠짐), 모르는 일 18/21 → 19/21. N4·N11은 아직 틀림. `backend/` 테스트 153개·`autorag/` 테스트 5개 통과. 작업 폴더 `C:\workspace\BookMate-claude-search`. 실행 중인 컨테이너에는 미반영. 공유 파일·corpus·`frontend/` 변경 없음 |
