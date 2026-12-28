# 6. 어느 파일에 뭐가 있나

이전: [인물이 아는 일만 말하게 하기](05-who-knows.md) · 다음: [고치고 올리기](07-change.md)

## 큰 폴더

| 폴더 | 들어 있는 것 |
|---|---|
| `frontend/` | 눈에 보이는 화면 |
| `backend/` | 질문을 받아 답을 만드는 순서 |
| `autorag/` | 책에서 문장을 찾는 프로그램 |
| `corpus/` | 앱이 읽는 책 |
| `eval/` | 답이 맞는지 재는 질문과 결과 |
| `scripts/` | 책을 내려받고 인물 관계를 뽑는 도구 |
| `docs/` | 설명 문서와 이 위키 |

## 바꾸고 싶은 것으로 찾기

| 바꾸고 싶은 것 | 파일 |
|---|---|
| 추천 질문, 책 표지 색 | `frontend/src/content.ts` |
| 화면의 색과 크기 | `frontend/src/styles.css` |
| 전체 화면 배치 | `frontend/src/App.tsx` |
| 답 말풍선 | `frontend/src/components/ChatThread.tsx` |
| 오른쪽 근거 칸 | `frontend/src/components/SidePanel.tsx` |
| 관계도에 나오는 인물과 관계 | `frontend/src/data/` |
| 인물의 말투 | `corpus/책이름/book.json`의 `persona` |
| AI에게 시키는 말 | `backend/app/domains/chat/service.py`의 `SYSTEM_PROMPT` |
| 문단마다 아는 인물 | `backend/app/domains/chat/ontology/white-nights-knowledge.json` |
| 책에서 찾는 방법 | `autorag/server.ts` |
| 어떤 AI를 쓸지 | `.env` (내 컴퓨터에만 있는 파일) |

## 책은 이렇게 들어 있어요

책마다 폴더가 하나씩 있고, 그 안에 장마다 폴더가 있습니다.

```
corpus/white-nights/
  book.json          책 제목, 장 이름, 인물 이름과 말투
  ch01/text.md       첫째 밤 원문
  ch01/relations.md  첫째 밤에 나온 인물 관계
  ch02/text.md       둘째 밤 원문
```

원문은 문단마다 번호가 붙어 있습니다. `WN-02-015`는 『백야』(White Nights) 2장 15번째 문단이라는 뜻입니다. 답에 나오는 근거 번호가 바로 이 번호입니다.

**원문과 번호는 고치지 마세요.** 관계 자료와 '아는 인물' 표가 이 번호를 쓰고 있어서, 바꾸면 서로 어긋납니다.

## 새 책을 넣으려면

| 순서 | 할 일 |
|---|---|
| 1 | 마음대로 써도 되는 책인지 확인한다 **[어른과 함께]** |
| 2 | `corpus/` 안에 위와 같은 모양으로 폴더를 만든다 |
| 3 | 앱 왼쪽 아래의 **새 책 색인하기**를 누른다 |
| 4 | **색인 준비됨**이 나올 때까지 기다린다 |

이렇게 하면 대화는 할 수 있습니다. 인물 관계도까지 나오게 하려면 `scripts/extract_relations.py`로 관계를 뽑고 `frontend/src/graph.ts`에 책을 등록해야 합니다.
