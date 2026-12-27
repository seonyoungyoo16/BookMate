"""환경변수 설정. 앱 전체(main, db, chat 라우터)가 settings 를 가져다 쓴다."""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    openai_api_key: str = ""
    openai_base_url: str = ""
    chat_model: str = "gpt-4o-mini"
    # 모델 호출에 덧붙일 JSON. Qwen 은 {"enable_thinking": false} 로 응답을 빠르게 한다.
    llm_extra_body: str = ""
    # 한 번의 모델 응답 길이 상한(토큰). 작은 모델이 같은 말을 되풀이하며 멈추지 않는 것을 막는다. 0 이면 제한 없음.
    llm_max_tokens: int = 600
    database_url: str = "postgresql+psycopg://bookmate:bookmate@db:5432/bookmate"
    autorag_url: str = "http://autorag:8787"
    corpus_dir: str = "/corpus"
    # 인물 관점 온톨로지(백야 첫째 밤)와 문단별 아는 인물 표(백야 둘째 밤까지)를 답변에 함께 쓴다. 실험 기능이라 기본은 끔.
    ontology_enabled: bool = False


settings = Settings()
