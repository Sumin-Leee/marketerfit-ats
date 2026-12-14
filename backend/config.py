"""환경변수 기반 설정. DB 접속정보는 코드에 두지 않고 서버 환경변수로만 받는다."""
import os
import re

from dotenv import load_dotenv

load_dotenv()

STUDENT_ID = os.getenv("STUDENT_ID", "20240000").strip()
if not re.fullmatch(r"[0-9A-Za-z]+", STUDENT_ID):
    # 테이블 이름에 그대로 들어가므로 영숫자만 허용 (SQL 인젝션 방지)
    raise RuntimeError("STUDENT_ID는 영문/숫자만 사용할 수 있습니다.")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/marketerfit")
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB") or f"s{STUDENT_ID}db"

TABLE_PREFIX = f"t_{STUDENT_ID}_"


def T(name: str) -> str:
    """논리 테이블 이름 → 실제 테이블 이름 (t_학번_name)."""
    return f"{TABLE_PREFIX}{name}"
