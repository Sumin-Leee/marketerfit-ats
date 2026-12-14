# MarketerFit ATS

정량 퍼널 지표(PostgreSQL)와 정성 캠페인 맥락(MongoDB)을 결합한 마케터 특화 인재 매칭 웹 앱.
자동으로 채용 여부를 판단하지 않고, **후보 목록과 충족 근거**를 제시합니다. 모든 데이터는 가상입니다.

- **앱 (Streamlit)**: https://marketerfit-ats.streamlit.app/
- **API 문서 (FastAPI Swagger)**: https://marketerfit-ats-production.up.railway.app/docs
- **로그인**: 없음 (별도 id/password 없이 바로 사용)
- **DB**: 수업 서버 — PostgreSQL `t_2245029_*`, MongoDB `s2245029db`
- **발표자료**: `docs/MarketerFit_ATS_발표자료.pptx`

```
Browser ──> Streamlit GUI (8501) ──HTTP──> FastAPI (8000) ──> PostgreSQL  (t_<학번>_*)
                                                          └─> MongoDB     (s<학번>db)
```

## 폴더 구조

| 경로 | 내용 |
|---|---|
| `backend/config.py` | 환경변수 (학번, DB 접속정보) — DB 정보는 서버 환경변수에만 |
| `backend/schema.py` | PostgreSQL DDL, MongoDB 인덱스 |
| `backend/repo.py` | SQL/Mongo 쿼리 (1차 필터, 통계 JOIN·GROUP BY, 태그 `$all`/`$in`, aggregate) |
| `backend/models.py` | Pydantic 입력 검증 (실패 시 422) |
| `backend/main.py` | FastAPI 라우터, 예외 처리, 두 DB 결과 병합·실패 보정 |
| `frontend/app.py` | Streamlit 3탭 GUI |
| `scripts/seed_data.py` | 가상 데이터셋 (트랙 4 · KPI 정의 12 · 공고 5 · 후보 20 · 태그 20) |
| `scripts/init_db.py` | 스키마 생성 + 적재 + marketer_id 1:1 검증 |
| `db/schema.sql` | 학번 20240000 기준 DDL 출력본 (`--export-sql`로 재생성) |
| `tests/test_api.py` | API 통합 테스트 (프로포절 예시 재현 포함) |

## 데이터 설계

**PostgreSQL** — 수치 비교·집계·제약이 필요한 정형 데이터

| 테이블 | 설명 |
|---|---|
| `t_학번_tracks` | 퍼포먼스 / 브랜드 / B2B 그로스 / CRM |
| `t_학번_kpi_definitions` | KPI별 퍼널 단계·분자·분모·**기본 연산자**(ROAS `>=`, CAC `<=`, 이탈률 `<=`) |
| `t_학번_jobs` + `job_kpi_reqs` + `job_tool_reqs` | 공고와 KPI·툴 컷오프, 필수 태그(`TEXT[]`) |
| `t_학번_marketers` | 후보 — **marketer_id 발급(PK)** |
| `t_학번_tools` | 툴 × 퍼널 단계(인지·획득·전환·리텐션) × 숙련도(1~5) |
| `t_학번_kpis` | KPI 값 + 기간(개월) + 분모 크기 — 같은 정의끼리만 비교 |

FK(`ON DELETE CASCADE`), CHECK(숙련도 1~5, 퍼널 단계, 연산자), UNIQUE(후보×KPI) 로 무결성 검증.

**MongoDB** — 트랙마다 항목이 달라지는 문서형 데이터 (`marketer_id` 참조)

| 컬렉션 | 설명 |
|---|---|
| `creative_narratives` | 요약, `tags[]`, `campaigns[]`(문제·접근·결과·채널), `assets[]`, `track_fields`(트랙별 비대칭 필드: 퍼포먼스=예산·채널, 브랜드=톤 키워드, B2B=ICP·세일즈 사이클, CRM=세그먼트) |
| `tags` | 태그 사전 (분류, 관련 트랙) |
| `reviews` | 후보별 평가 코멘트 로그 — `$push` 추가, `$pull` 삭제 |

## 2단계 교차 매칭 (`GET /match`)

1. **PostgreSQL** — 트랙·경력·툴 숙련도·KPI 컷오프를 조건마다 `EXISTS` 서브쿼리로 AND → 후보군 `marketer_id`
2. **MongoDB** — `{"marketer_id": {"$in": 후보군}, "tags": {"$all": 태그}}` → 최종 후보
3. 결과마다 **충족 근거**(어떤 KPI가 몇으로 컷오프를 넘었는지, 일치 태그) + 1차 통과/2차 탈락 후보와 부족한 태그

프로포절 예시 재현:
```
GET /match?track=b2b_growth&tool=GA4:4&kpi=webinar_attend_rate:>=:10&tags=0-to-1 구축&tags=웨비나 운영
→ stage1 [7, 12, 15] → stage2 [7, 15]   (12는 '0-to-1 구축' 태그 없음)
GET /match?job_id=1   ← 같은 조건이 공고 1에 저장돼 있음
```
조건 문법: `kpi=코드:연산자:값` 또는 `kpi=코드:값`(KPI 기본 연산자), `tool=툴:최소숙련도[:퍼널단계]`

## API 목록 (Swagger: `http://localhost:8000/docs`)

| 메서드 | 경로 | 용도 |
|---|---|---|
| GET | `/health`, `/integrity` | DB 상태, marketer_id 1:1 동기화 검증 |
| GET | `/tracks`, `/kpi-definitions`, `/tags` · POST `/tags` | 메타 |
| GET/POST/DELETE | `/jobs`, `/jobs/{id}` | 공고 |
| GET | `/marketers` | Tab1 필터 목록 |
| GET | `/stats` | Tab1 요약 지표·툴×퍼널 매트릭스·KPI 요약·태그 분포 |
| GET | `/match` | Tab2 하이브리드 매칭 |
| GET/POST/PUT/DELETE | `/marketers`, `/marketers/{id}` | Tab3 통합 상세 · 등록 · 수정 · 삭제 |
| GET/POST/DELETE | `/reviews/{id}`, `/reviews`, `/reviews/{id}/{review_id}` | 평가 코멘트 |

예외: 없는 리소스 404 · 입력 검증/참조 위반 422 · 중복 409 · DB 연결 실패 503.
**두 DB 간 실패 보정**: 등록 시 PG 트랜잭션 커밋 전에 Mongo에 쓰고, Mongo 실패 → PG 롤백 / PG 실패 → Mongo 문서 삭제. 수정·삭제도 Mongo 백업 후 실패 시 복원.

## 로컬 실행

```bash
pip install -r requirements-dev.txt
```

```bash
cp .env.example .env     # STUDENT_ID, DATABASE_URL, MONGO_URI 수정
```

```bash
python -m scripts.init_db                      # 테이블·컬렉션 생성 + 가상 데이터 적재 + 1:1 검증
```

```bash
uvicorn backend.main:app --reload --port 8000  # API (http://localhost:8000/docs)
```

```bash
streamlit run frontend/app.py --server.port 8501   # GUI (http://localhost:8501)
```

> MongoDB 없이 빠르게 데모만 하려면 `.env`에 `MONGO_URI=mongomock://` 와 `AUTO_SEED=true` 를 넣고 API를 띄우세요.
> (메모리 DB라서 API 서버가 시작할 때 PostgreSQL·Mongo를 함께 초기화·적재합니다. 재시작하면 초기화됨.)

테스트 (기존 데이터와 섞이지 않게 별도 학번 접두사로):
```bash
STUDENT_ID=test MONGO_URI=mongomock:// pytest -q
```

## 배포 — Railway(API) + Streamlit Cloud(GUI)

1. GitHub 저장소에 push (`.env`는 커밋하지 않음 — `.gitignore` 포함).
2. **Railway**: New Project → Deploy from GitHub repo. PostgreSQL 플러그인 추가(또는 수업 서버 주소 사용).
   Variables: `STUDENT_ID`, `DATABASE_URL`, `MONGO_URI`(MongoDB Atlas 등). `railway.json`의 시작 명령과 `/health` 헬스체크가 적용됩니다.
   최초 1회 적재: 로컬에서 `.env`를 Railway DB로 맞춘 뒤 `python -m scripts.init_db`, 또는 Variables에 `AUTO_SEED=true`로 한 번 배포 후 제거.
3. **Streamlit Cloud**: New app → 같은 저장소, Main file `frontend/app.py`
   (의존성은 `frontend/requirements.txt`). Secrets에 `.streamlit/secrets.toml.example` 내용 입력:
   `API_BASE_URL = "https://<railway-주소>.up.railway.app"`.

GUI에는 DB 접속정보가 전혀 없고, API 주소만 갖습니다.
