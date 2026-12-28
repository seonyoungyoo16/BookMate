# 3. 켜고 끄기

이전: [써 보기](02-use.md) · 다음: [질문이 답이 되기까지](04-how-it-works.md)

윈도우 컴퓨터에서 확인한 방법입니다. 명령은 **PowerShell**에 한 줄씩 넣습니다. PowerShell은 글자로 컴퓨터에 일을 시키는 창이고, 시작 메뉴에서 이름을 찾아 열 수 있습니다.

## 처음 한 번만 할 일 [어른과 함께]

**1) 프로그램 세 개를 설치합니다.**

| 프로그램 | 하는 일 |
|---|---|
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | BookMate를 이루는 프로그램 네 개를 한꺼번에 켜 준다 |
| [Ollama](https://ollama.com/download) | 내 컴퓨터 안에서 AI를 돌린다 |
| [Git](https://git-scm.com/downloads) | 코드(컴퓨터에게 시킬 일을 적은 글)를 내려받는다 |

설치한 뒤 Docker Desktop과 Ollama를 켜 둡니다.

**2) AI 두 개를 내려받습니다.** 합쳐서 약 3GB입니다.

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

```powershell
ollama pull qwen3-embedding:0.6b
```

**3) BookMate를 내려받고 그 폴더로 들어갑니다.**

```powershell
git clone https://github.com/seonyoungyoo16/BookMate.git
```

```powershell
cd BookMate
```

**4) 설정 파일을 만듭니다.** `.env`는 어떤 AI를 쓸지 적어 두는 파일입니다.

```powershell
Copy-Item .env.example .env
```

```powershell
notepad .env
```

메모장이 열리면 아래 줄들을 찾아 `=` 뒤를 이렇게 바꿉니다. 마지막 줄은 없으니 맨 아래에 새로 적습니다. 저장하고 닫습니다.

```
OPENAI_API_KEY=ollama
OPENAI_BASE_URL=http://host.docker.internal:11434/v1
CHAT_MODEL=qwen3:4b-instruct-2507-q4_K_M
AGENT_MODEL=qwen3:4b-instruct-2507-q4_K_M
EMBEDDING_MODEL=qwen3-embedding:0.6b
ONTOLOGY_ENABLED=true
```

`ollama`는 진짜 비밀번호가 아니라 빈칸을 채우는 글자입니다. 돈을 내고 쓰는 AI로 바꾸면 여기에 진짜 키가 들어갑니다. 그 키는 **절대 남에게 보여 주거나 인터넷에 올리면 안 됩니다.**

**5) 켭니다.**

```powershell
docker compose up -d --build
```

**6) 책을 읽어 두는 동안 기다립니다.** 앱이 처음 켜지면 책 문장을 찾기 쉽게 정리합니다. 이 일을 **색인**이라고 합니다. 확인한 컴퓨터에서는 켜는 데 약 3분, 색인에 약 5분 걸렸습니다. 컴퓨터가 느리면 더 걸립니다. `http://localhost:5173`을 열어 왼쪽 아래가 **색인 준비됨**으로 바뀌면 질문할 수 있습니다.

## 평소에 쓰는 명령

BookMate 폴더 안에서 넣습니다.

| 하고 싶은 일 | 명령 |
|---|---|
| 켜기 | `docker compose up -d` |
| 끄기 | `docker compose stop` |
| 켜져 있는지 보기 | `docker compose ps` |
| 코드를 고친 뒤 다시 켜기 | `docker compose up -d --build` |

`docker compose down -v`는 쓰지 마세요. 저장된 대화와 색인이 모두 지워집니다.

## 켜지는 프로그램 네 개

| 이름 | 하는 일 | 주소 |
|---|---|---|
| frontend | 눈에 보이는 화면 | `http://localhost:5173` |
| backend | 질문을 받아 답을 만드는 순서를 맡는다 | `http://localhost:8010` |
| autorag | 책에서 문장을 찾는다 | `http://localhost:8787` |
| db | 나눈 대화를 저장한다 | 밖에서 열 수 없음 |
