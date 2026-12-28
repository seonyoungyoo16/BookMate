# 7. 고치고 올리기

이전: [어느 파일에 뭐가 있나](06-files.md) · 다음: [안 될 때](08-trouble.md)

## 연습: 추천 질문 바꾸기

가장 쉽고, 잘못돼도 되돌리기 쉬운 일로 연습합니다.

**1) 내 작업 공간을 만듭니다.** 원래 코드는 `main`이라는 곳에 있습니다. `main`은 직접 고치지 않고, 복사한 작업 공간(브랜치)에서 고칩니다.

```powershell
git switch -c feat/my-first-question
```

**2) `frontend/src/content.ts`를 메모장으로 엽니다.**

```powershell
notepad frontend/src/content.ts
```

**3) 이 줄을 찾습니다.**

```
{ question: "당신은 어떤 사람인가요?", hint: "인물의 성격을 물어볼 때" },
```

같은 줄이 두 개 있습니다. **첫 번째**가 『백야』의 질문입니다. 큰따옴표 안의 글자만 바꾸고 저장합니다.

```
{ question: "요즘 무슨 생각을 하며 지내나요?", hint: "인물의 성격을 물어볼 때" },
```

**4) 화면만 다시 켭니다.**

```powershell
docker compose up -d --build frontend
```

**5) 확인합니다.** `http://localhost:5173`에서 『백야』와 첫째 밤을 고르면 바뀐 질문이 나옵니다.

**되돌리고 싶으면** 아래 명령을 넣고 4번을 다시 합니다. 이 파일에서 고친 내용이 모두 사라집니다.

```powershell
git restore frontend/src/content.ts
```

## 올리기 전에 검사하기

검사 프로그램은 고친 것 때문에 다른 곳이 망가지지 않았는지 봐 줍니다. 화면을 고쳤다면 위의 4번으로 다시 켠 뒤에 검사하세요. `fail 0`이나 `passed`만 나오면 통과입니다.

| 고친 곳 | 넣을 명령 |
|---|---|
| `frontend/` | 첫 번째 명령 |
| `backend/` | 두 번째 명령 |
| `corpus/` | 두 명령 모두 |

```powershell
docker compose run --rm --no-deps -v "${PWD}/corpus:/corpus:ro" frontend npm test
```

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo/backend -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q -p no:cacheprovider"
```

## 올리기 [어른과 함께]

| 순서 | 할 일 | 까닭 |
|---|---|---|
| 1 | 비밀번호나 키가 섞이지 않았는지 본다 | GitHub에 올린 코드는 누구나 볼 수 있다 |
| 2 | `docs/COLLAB.md`에 한 일을 한 줄 적는다 | 다른 사람이 알 수 있다 |
| 3 | 바뀐 내용을 기록하고(커밋) GitHub에 올린다(푸시) | 무엇을 바꿨는지 남는다 |
| 4 | PR을 만든다 | "이렇게 고쳤으니 봐 주세요"라는 요청이다 |
| 5 | 허락을 받은 뒤 `main`에 합친다 | 합치기 전에 한 번 더 확인한다 |

3번에서 쓰는 명령입니다.

```powershell
git add frontend/src/content.ts docs/COLLAB.md
```

```powershell
git commit -m "feat: 백야 추천 질문 바꾸기"
```

```powershell
git push -u origin feat/my-first-question
```

## 꼭 지킬 규칙

| 규칙 | 까닭 |
|---|---|
| `main`을 직접 고치지 않는다 | 잘못 고치면 모두에게 영향이 간다 |
| `.env`를 올리지 않는다 | 비밀 키가 들어 있을 수 있다 |
| `git push --force`를 쓰지 않는다 | 다른 사람이 한 일이 지워질 수 있다 |
| `corpus/`와 `docker-compose.yml`은 먼저 물어보고 고친다 | 앱 전체가 함께 쓰는 파일이다 |

전체 규칙은 [AGENTS.md](../../AGENTS.md)에 있습니다.
