# BookMate 작업 규칙

| 항목 | 규칙 |
|---|---|
| 브랜치 전략 | 운영 배포 없음: `main` + 작업 브랜치(`feat/` `fix/` `exp/`), 기능 단위 squash 머지 |
| 작업 흐름 | 이슈(명세 작성) → 작업 브랜치(`feat/이슈번호-이름`) → PR(`Closes #번호`) → squash 머지 |
| 커밋 | main 직접 커밋 금지, 의미 단위 커밋, force push 금지 |
| 백엔드 | FastAPI, 도메인 아키텍처(`fastapi-domain-architecture` 스킬) |
| 프론트엔드 | React + TypeScript + Vite |
| DB | PostgreSQL |
| 검색 | AutoRAG 2.0(@autorag/librarian)을 서비스가 실행 중에 직접 호출 |
| LLM | OpenAI 호환 SDK. 키·주소·모델은 환경변수로만 주입 (나중에 Qwen으로 전환) |
| 실행 | WSL 안의 Docker Compose |
| 문서 | `doc-standards` 스킬: 1페이지, 표 중심, mermaid 1개 |
| 보안 | API 키는 `.env`에만. 저장소·영상·로그에 노출 금지 |
| 대회 규칙 | 서비스 코드는 2026-12-10 13:00 이후 커밋만. 기존 프로젝트 코드 재사용 금지(데이터만 재사용) |

## 여러 AI 동시 작업

| 항목 | 규칙 |
|---|---|
| 작업 폴더 | AI마다 자기 worktree에서만 작업한다. Claude `C:\workspace\BookMate-claude`, Codex `C:\workspace\BookMate-codex`. `C:\workspace\BookMate`(main)는 합치기·확인용이며 직접 고치지 않는다 |
| 브랜치 | 작업마다 자기 worktree에서 최신 `origin/main` 기준 작업 브랜치를 새로 만든다. 다른 AI의 브랜치·worktree는 읽기만 한다 |
| 담당 범위 | `docs/COLLAB.md`의 담당 표를 따른다. 담당 밖 파일을 고쳐야 하면 먼저 `docs/COLLAB.md`에 적고 사용자 확인을 받는다 |
| 공유 파일 | `docker-compose.yml`, `.env.example`, `AGENTS.md`, `docs/COLLAB.md`의 담당 표는 한 번에 한 AI만 고친다 |
| 진행 기록 | 작업을 시작·끝낼 때 `docs/COLLAB.md` 작업 기록에 한 줄을 남긴다 |
| 실행 | 포트(8787·8010·5173)가 겹치므로 Docker Compose 전체 실행은 한 번에 한 AI만 한다. 단위 테스트는 각자 실행해도 된다 |
| 합치기 | PR 전에 `origin/main`으로 rebase하고 테스트를 다시 돌린다. 충돌이 상대 담당 파일에서 나면 직접 풀지 말고 사용자에게 알린다 |
