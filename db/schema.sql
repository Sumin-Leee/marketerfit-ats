-- MarketerFit ATS schema (prefix t_20240000_)
CREATE TABLE IF NOT EXISTS t_20240000_tracks (
            track_code   VARCHAR(20) PRIMARY KEY,
            name_ko      VARCHAR(40) NOT NULL,
            description  TEXT
        );
CREATE TABLE IF NOT EXISTS t_20240000_kpi_definitions (
            kpi_code          VARCHAR(40) PRIMARY KEY,
            name_ko           VARCHAR(60) NOT NULL,
            track_code        VARCHAR(20) NOT NULL REFERENCES t_20240000_tracks(track_code),
            unit              VARCHAR(10) NOT NULL,           -- %, x, 원 ...
            funnel_stage      VARCHAR(20) NOT NULL CHECK (funnel_stage IN ('awareness', 'acquisition', 'conversion', 'retention')),
            numerator         VARCHAR(60) NOT NULL,           -- 분자 정의
            denominator       VARCHAR(60) NOT NULL,           -- 분모 정의
            default_operator  VARCHAR(2)  NOT NULL CHECK (default_operator IN ('>=', '<=', '>', '<', '=')),
            higher_is_better  BOOLEAN     NOT NULL
        );
CREATE TABLE IF NOT EXISTS t_20240000_jobs (
            job_id                SERIAL PRIMARY KEY,
            title                 VARCHAR(120) NOT NULL,
            track_code            VARCHAR(20)  NOT NULL REFERENCES t_20240000_tracks(track_code),
            min_experience_years  NUMERIC(4,1) NOT NULL DEFAULT 0 CHECK (min_experience_years >= 0),
            required_tags         TEXT[]       NOT NULL DEFAULT '{}',
            description           TEXT,
            created_at            TIMESTAMPTZ  NOT NULL DEFAULT now()
        );
CREATE TABLE IF NOT EXISTS t_20240000_job_kpi_reqs (
            job_id     INT          NOT NULL REFERENCES t_20240000_jobs(job_id) ON DELETE CASCADE,
            kpi_code   VARCHAR(40)  NOT NULL REFERENCES t_20240000_kpi_definitions(kpi_code),
            operator   VARCHAR(2)   NOT NULL CHECK (operator IN ('>=', '<=', '>', '<', '=')),
            threshold  NUMERIC(14,4) NOT NULL,
            PRIMARY KEY (job_id, kpi_code)
        );
CREATE TABLE IF NOT EXISTS t_20240000_job_tool_reqs (
            job_id           INT         NOT NULL REFERENCES t_20240000_jobs(job_id) ON DELETE CASCADE,
            tool_name        VARCHAR(40) NOT NULL,
            min_proficiency  SMALLINT    NOT NULL CHECK (min_proficiency BETWEEN 1 AND 5),
            PRIMARY KEY (job_id, tool_name)
        );
CREATE TABLE IF NOT EXISTS t_20240000_marketers (
            marketer_id       SERIAL PRIMARY KEY,
            display_name      VARCHAR(40)  NOT NULL,          -- 가상 후보자 별칭
            track_code        VARCHAR(20)  NOT NULL REFERENCES t_20240000_tracks(track_code),
            experience_years  NUMERIC(4,1) NOT NULL CHECK (experience_years BETWEEN 0 AND 50),
            headline          VARCHAR(200),
            created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now()
        );
CREATE TABLE IF NOT EXISTS t_20240000_tools (
            marketer_id   INT         NOT NULL REFERENCES t_20240000_marketers(marketer_id) ON DELETE CASCADE,
            tool_name     VARCHAR(40) NOT NULL,
            funnel_stage  VARCHAR(20) NOT NULL CHECK (funnel_stage IN ('awareness', 'acquisition', 'conversion', 'retention')),
            proficiency   SMALLINT    NOT NULL CHECK (proficiency BETWEEN 1 AND 5),
            PRIMARY KEY (marketer_id, tool_name, funnel_stage)
        );
CREATE TABLE IF NOT EXISTS t_20240000_kpis (
            kpi_id         SERIAL PRIMARY KEY,
            marketer_id    INT           NOT NULL REFERENCES t_20240000_marketers(marketer_id) ON DELETE CASCADE,
            kpi_code       VARCHAR(40)   NOT NULL REFERENCES t_20240000_kpi_definitions(kpi_code),
            value          NUMERIC(14,4) NOT NULL,
            period_months  SMALLINT      NOT NULL CHECK (period_months BETWEEN 1 AND 120),
            sample_size    INT           CHECK (sample_size IS NULL OR sample_size > 0),  -- 분모의 크기
            note           VARCHAR(200),
            UNIQUE (marketer_id, kpi_code)
        );
CREATE INDEX IF NOT EXISTS t_20240000_idx_marketers_track ON t_20240000_marketers(track_code, experience_years);
CREATE INDEX IF NOT EXISTS t_20240000_idx_tools_name ON t_20240000_tools(tool_name, proficiency);
CREATE INDEX IF NOT EXISTS t_20240000_idx_kpis_code ON t_20240000_kpis(kpi_code, value);
