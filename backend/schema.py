"""PostgreSQL DDL + MongoDB 인덱스 정의.

PostgreSQL (t_학번_*)            MongoDB (s학번db)
  tracks           트랙 코드           creative_narratives  캠페인 서사·태그·에셋 (트랙마다 필드가 다름)
  kpi_definitions  KPI 정의/방향        tags                 태그 사전
  jobs             공고                reviews              후보별 코멘트 로그 ($push)
  job_kpi_reqs     공고별 KPI 컷오프
  job_tool_reqs    공고별 툴 숙련도 컷오프
  marketers        후보 (marketer_id 발급)
  tools            툴 × 퍼널 단계 × 숙련도
  kpis             정량 KPI (퍼널 단계·분모·기간 포함)
"""
from .config import T

FUNNEL_STAGES = ("awareness", "acquisition", "conversion", "retention")
OPERATORS = (">=", "<=", ">", "<", "=")


def ddl() -> list[str]:
    stages = ", ".join(f"'{s}'" for s in FUNNEL_STAGES)
    ops = ", ".join(f"'{o}'" for o in OPERATORS)
    return [
        f"""
        CREATE TABLE IF NOT EXISTS {T('tracks')} (
            track_code   VARCHAR(20) PRIMARY KEY,
            name_ko      VARCHAR(40) NOT NULL,
            description  TEXT
        )""",
        f"""
        CREATE TABLE IF NOT EXISTS {T('kpi_definitions')} (
            kpi_code          VARCHAR(40) PRIMARY KEY,
            name_ko           VARCHAR(60) NOT NULL,
            track_code        VARCHAR(20) NOT NULL REFERENCES {T('tracks')}(track_code),
            unit              VARCHAR(10) NOT NULL,           -- %, x, 원 ...
            funnel_stage      VARCHAR(20) NOT NULL CHECK (funnel_stage IN ({stages})),
            numerator         VARCHAR(60) NOT NULL,           -- 분자 정의
            denominator       VARCHAR(60) NOT NULL,           -- 분모 정의
            default_operator  VARCHAR(2)  NOT NULL CHECK (default_operator IN ({ops})),
            higher_is_better  BOOLEAN     NOT NULL
        )""",
        f"""
        CREATE TABLE IF NOT EXISTS {T('jobs')} (
            job_id                SERIAL PRIMARY KEY,
            title                 VARCHAR(120) NOT NULL,
            track_code            VARCHAR(20)  NOT NULL REFERENCES {T('tracks')}(track_code),
            min_experience_years  NUMERIC(4,1) NOT NULL DEFAULT 0 CHECK (min_experience_years >= 0),
            required_tags         TEXT[]       NOT NULL DEFAULT '{{}}',
            description           TEXT,
            created_at            TIMESTAMPTZ  NOT NULL DEFAULT now()
        )""",
        f"""
        CREATE TABLE IF NOT EXISTS {T('job_kpi_reqs')} (
            job_id     INT          NOT NULL REFERENCES {T('jobs')}(job_id) ON DELETE CASCADE,
            kpi_code   VARCHAR(40)  NOT NULL REFERENCES {T('kpi_definitions')}(kpi_code),
            operator   VARCHAR(2)   NOT NULL CHECK (operator IN ({ops})),
            threshold  NUMERIC(14,4) NOT NULL,
            PRIMARY KEY (job_id, kpi_code)
        )""",
        f"""
        CREATE TABLE IF NOT EXISTS {T('job_tool_reqs')} (
            job_id           INT         NOT NULL REFERENCES {T('jobs')}(job_id) ON DELETE CASCADE,
            tool_name        VARCHAR(40) NOT NULL,
            min_proficiency  SMALLINT    NOT NULL CHECK (min_proficiency BETWEEN 1 AND 5),
            PRIMARY KEY (job_id, tool_name)
        )""",
        f"""
        CREATE TABLE IF NOT EXISTS {T('marketers')} (
            marketer_id       SERIAL PRIMARY KEY,
            display_name      VARCHAR(40)  NOT NULL,          -- 가상 후보자 별칭
            track_code        VARCHAR(20)  NOT NULL REFERENCES {T('tracks')}(track_code),
            experience_years  NUMERIC(4,1) NOT NULL CHECK (experience_years BETWEEN 0 AND 50),
            headline          VARCHAR(200),
            created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now()
        )""",
        f"""
        CREATE TABLE IF NOT EXISTS {T('tools')} (
            marketer_id   INT         NOT NULL REFERENCES {T('marketers')}(marketer_id) ON DELETE CASCADE,
            tool_name     VARCHAR(40) NOT NULL,
            funnel_stage  VARCHAR(20) NOT NULL CHECK (funnel_stage IN ({stages})),
            proficiency   SMALLINT    NOT NULL CHECK (proficiency BETWEEN 1 AND 5),
            PRIMARY KEY (marketer_id, tool_name, funnel_stage)
        )""",
        f"""
        CREATE TABLE IF NOT EXISTS {T('kpis')} (
            kpi_id         SERIAL PRIMARY KEY,
            marketer_id    INT           NOT NULL REFERENCES {T('marketers')}(marketer_id) ON DELETE CASCADE,
            kpi_code       VARCHAR(40)   NOT NULL REFERENCES {T('kpi_definitions')}(kpi_code),
            value          NUMERIC(14,4) NOT NULL,
            period_months  SMALLINT      NOT NULL CHECK (period_months BETWEEN 1 AND 120),
            sample_size    INT           CHECK (sample_size IS NULL OR sample_size > 0),  -- 분모의 크기
            note           VARCHAR(200),
            UNIQUE (marketer_id, kpi_code)
        )""",
        f"CREATE INDEX IF NOT EXISTS {T('idx_marketers_track')} ON {T('marketers')}(track_code, experience_years)",
        f"CREATE INDEX IF NOT EXISTS {T('idx_tools_name')} ON {T('tools')}(tool_name, proficiency)",
        f"CREATE INDEX IF NOT EXISTS {T('idx_kpis_code')} ON {T('kpis')}(kpi_code, value)",
    ]


def drop_ddl() -> list[str]:
    tables = ["kpis", "tools", "marketers", "job_tool_reqs", "job_kpi_reqs", "jobs", "kpi_definitions", "tracks"]
    return [f"DROP TABLE IF EXISTS {T(t)} CASCADE" for t in tables]


def ensure_mongo_indexes(mdb) -> None:
    mdb.creative_narratives.create_index("marketer_id", unique=True)
    mdb.creative_narratives.create_index("tags")
    mdb.tags.create_index("name", unique=True)
    mdb.reviews.create_index("marketer_id", unique=True)
