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
| 2026-12-12 | Claude | - (main 확인용) | 진행 중 | Docker Compose 전체 실행 점검: 해커톤 키 만료(401)로 로컬 Ollama 연결로 재시도 (포트 8787·8010·5173 사용 중, 코드 변경 없음) |
| 2026-12-12 | Claude | `fix/startup-index-queue` | 완료(PR) | `autorag/server.ts`: 시작 색인을 대기 줄에 넣어 "새 책 색인"과 겹치지 않게 함. `autorag/server.test.ts`(가짜 검색 엔진) 통과, 실제 엔진으로는 미확인. 작업 폴더 `C:\workspace\BookMate-claude-index`(`BookMate-claude`에 커밋 전 변경이 있어 따로 만듦) |
| 2026-12-12 | Claude | `fix/interpretation-control-char` | 완료(PR) | AI 해석에서 `하고,` 같은 말의 어미가 제어 문자로 바뀌던 버그 수정(`service.py`), 테스트 5개 추가. `backend/` 테스트 9개 통과. 실행 중인 컨테이너에는 미반영 |
| 2026-12-12 | Claude | `feat/readme-screenshots` | 완료(PR) | `README.md`에 기능별 화면 8장 추가(`docs/screenshots/`), 사용자 요청. 문서만 변경. 작업 폴더 `C:\workspace\BookMate-claude-interp` |
| 2026-12-12 | Claude | `fix/hidden-name-on-screen` | 완료(PR) | 이름이 밝혀지기 전 장의 `Nastenka`·`Liza` 노출 수정(추천 질문, 관계도 영문 이름, `ch16/relations.md`), README 화면 2장 재캡처. 사용자 승인으로 담당 밖 `frontend/`·`corpus/` 수정. `npm test`(새로 추가) 3개·`backend/` 9개 통과. 실행 중인 컨테이너에는 미반영(반영하려면 색인 갱신 필요) |
| 2026-12-12 | Claude | `fix/readme-spoiler-screenshot` | 완료(PR) | `05-spoiler.png`의 질문에 남아 있던 본명을 없애려고 호칭("그 아가씨")으로 물어 다시 캡처. 그림만 변경 |
