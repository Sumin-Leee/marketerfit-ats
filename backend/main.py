"""MarketerFit ATS — FastAPI 서버.

GUI(Streamlit) → HTTP → 이 서버 → PostgreSQL + MongoDB.
입력 검증(422), 없는 리소스(404), 두 DB 결과 병합, DB 간 실패 보정을 담당한다.
실행: uvicorn backend.main:app --reload --port 8000   (Swagger: http://localhost:8000/docs)
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

import psycopg
from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from . import config, repo
from .db import mongo_db, pg_conn
from .models import (JobCreate, MarketerCreate, MarketerUpdate, ReviewIn, TagIn,
                     ToolCondition)
from .repo import BadInput, NotFound

log = logging.getLogger("marketerfit")

@asynccontextmanager
async def lifespan(_app):
    """AUTO_SEED=true 이면 서버 시작 시 스키마 생성 + 가상 데이터 적재.
    (mongomock:// 은 메모리 DB 라서 서버 프로세스 안에서 적재해야 한다.)"""
    if os.getenv("AUTO_SEED", "").lower() in ("1", "true", "yes"):
        from scripts.init_db import load

        load(reset=True, seed=True)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="MarketerFit ATS API",
    description="정량 퍼널 지표(PostgreSQL)와 정성 캠페인 맥락(MongoDB)을 결합한 마케터 매칭 API",
    version="1.0.0",
)


# ───────────────────────────── 예외 처리 ─────────────────────────────
@app.exception_handler(NotFound)
async def _not_found(_: Request, exc: NotFound):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(BadInput)
async def _bad_input(_: Request, exc: BadInput):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(psycopg.errors.ForeignKeyViolation)
async def _fk(_: Request, exc):
    return JSONResponse(status_code=422, content={"detail": f"참조 무결성 위반: {exc.diag.message_detail}"})


@app.exception_handler(psycopg.errors.UniqueViolation)
async def _uniq(_: Request, exc):
    return JSONResponse(status_code=409, content={"detail": f"중복 데이터: {exc.diag.message_detail}"})


@app.exception_handler(psycopg.errors.CheckViolation)
async def _check(_: Request, exc):
    return JSONResponse(status_code=422, content={"detail": f"제약조건 위반: {exc.diag.constraint_name}"})


@app.exception_handler(psycopg.OperationalError)
async def _pg_down(_: Request, exc):
    log.exception("PostgreSQL 연결 실패")
    return JSONResponse(status_code=503, content={"detail": "PostgreSQL에 연결할 수 없습니다."})


@app.exception_handler(PyMongoError)
async def _mongo_down(_: Request, exc):
    log.exception("MongoDB 오류")
    return JSONResponse(status_code=503, content={"detail": f"MongoDB 오류: {type(exc).__name__}"})


# ───────────────────────────── 상태 / 메타 ─────────────────────────────
@app.get("/", tags=["meta"])
def root():
    return {"service": "MarketerFit ATS API", "docs": "/docs"}


@app.get("/health", tags=["meta"])
def health():
    status = {"postgres": "ok", "mongodb": "ok", "table_prefix": config.TABLE_PREFIX, "mongo_db": config.MONGO_DB}
    try:
        with pg_conn() as conn:
            conn.execute("SELECT 1")
    except Exception as e:  # noqa: BLE001
        status["postgres"] = f"error: {type(e).__name__}"
    try:
        mongo_db().command("ping")
    except Exception as e:  # noqa: BLE001
        status["mongodb"] = f"error: {type(e).__name__}"
    return status


@app.get("/integrity", tags=["meta"])
def integrity():
    """공통 키 marketer_id 1:1 동기화 검증."""
    with pg_conn() as conn:
        pg_ids = set(repo.all_marketer_ids(conn))
    mdb = mongo_db()
    mg_ids = [d["marketer_id"] for d in mdb.creative_narratives.find({}, {"marketer_id": 1})]
    mg_set = set(mg_ids)
    dup = sorted({i for i in mg_ids if mg_ids.count(i) > 1})
    orphan_reviews = sorted(set(d["marketer_id"] for d in mdb.reviews.find({}, {"marketer_id": 1})) - pg_ids)
    return {
        "postgres_count": len(pg_ids),
        "mongo_count": len(mg_ids),
        "only_in_postgres": sorted(pg_ids - mg_set),
        "only_in_mongo": sorted(mg_set - pg_ids),
        "duplicated_in_mongo": dup,
        "orphan_reviews": orphan_reviews,
        "synced_1_to_1": pg_ids == mg_set and not dup and len(mg_ids) == len(pg_ids),
    }


@app.get("/tracks", tags=["meta"])
def get_tracks():
    with pg_conn() as conn:
        return repo.list_tracks(conn)


@app.get("/kpi-definitions", tags=["meta"])
def get_kpi_definitions(track: Optional[str] = None):
    with pg_conn() as conn:
        return repo.list_kpi_definitions(conn, track)


@app.get("/tags", tags=["meta"])
def get_tags(track: Optional[str] = None):
    """태그 사전 + 실제 사용 횟수 (MongoDB aggregate)."""
    mdb = mongo_db()
    q = {"tracks": track} if track else {}
    usage = {u["tag"]: u["count"] for u in repo.tag_usage(mdb)}
    tags = [repo.clean(t) for t in mdb.tags.find(q).sort("name", 1)]
    for t in tags:
        t["usage"] = usage.get(t["name"], 0)
    return tags


@app.post("/tags", tags=["meta"], status_code=201)
def create_tag(tag: TagIn):
    mdb = mongo_db()
    if mdb.tags.find_one({"name": tag.name}):
        return JSONResponse(status_code=409, content={"detail": f"이미 있는 태그: {tag.name}"})
    mdb.tags.insert_one(tag.model_dump())
    return tag.model_dump()


# ───────────────────────────── 공고 ─────────────────────────────
@app.get("/jobs", tags=["jobs"])
def get_jobs():
    with pg_conn() as conn:
        return repo.list_jobs(conn)


@app.get("/jobs/{job_id}", tags=["jobs"])
def get_job(job_id: int):
    with pg_conn() as conn:
        return repo.get_job(conn, job_id)


@app.post("/jobs", tags=["jobs"], status_code=201)
def create_job(job: JobCreate):
    with pg_conn() as conn:
        jid = repo.insert_job(conn, job)
        return repo.get_job(conn, jid)


@app.delete("/jobs/{job_id}", tags=["jobs"])
def remove_job(job_id: int):
    with pg_conn() as conn:
        repo.delete_job(conn, job_id)
    return {"deleted": job_id}


# ───────────────────────────── 후보 조회 ─────────────────────────────
def _merge_detail(base: dict, tools: list, kpis: list, narrative: Optional[dict]) -> dict:
    out = dict(base)
    out["tools"] = tools
    out["kpis"] = kpis
    out["narrative"] = narrative
    out["tags"] = (narrative or {}).get("tags", [])
    return out


@app.get("/marketers", tags=["marketers"])
def get_marketers(
    track: Optional[str] = Query(None, description="트랙 코드 (performance / brand / b2b_growth / crm)"),
    min_experience: Optional[float] = Query(None, ge=0),
    kpi: list[str] = Query([], description="KPI 조건, 예: roas:>=:3  또는  cac:30000 (연산자 생략 시 KPI 기본 연산자)"),
    tool: list[str] = Query([], description="툴 조건, 예: GA4:4  또는  GA4:4:conversion"),
):
    """Tab 1 — 트랙/KPI/툴 숙련도로 후보를 좁힌 목록 (PostgreSQL) + 태그(MongoDB)."""
    with pg_conn() as conn:
        if track:
            repo.assert_track(conn, track)
        kconds = repo.resolve_kpi_conditions(conn, repo.parse_kpi_conditions(kpi))
        tconds = repo.parse_tool_conditions(tool)
        ids = repo.filter_marketer_ids(conn, track=track, min_experience=min_experience,
                                       kpi_conds=kconds, tool_conds=tconds)
        base = repo.marketers_base(conn, ids)
        tools = repo.tools_for(conn, ids)
        kpis = repo.kpis_for(conn, ids)
    narr = repo.narratives_for(mongo_db(), ids)
    return [_merge_detail(b, tools[b["marketer_id"]], kpis[b["marketer_id"]], narr.get(b["marketer_id"]))
            for b in base]


@app.get("/marketers/{marketer_id}", tags=["marketers"])
def get_marketer(marketer_id: int):
    """Tab 3 — 통합 상세 카드: PostgreSQL(기본·툴·KPI) + MongoDB(서사·에셋·리뷰)."""
    with pg_conn() as conn:
        base = repo.get_marketer_row(conn, marketer_id)
        tools = repo.tools_for(conn, [marketer_id])[marketer_id]
        kpis = repo.kpis_for(conn, [marketer_id])[marketer_id]
    mdb = mongo_db()
    narrative = repo.narratives_for(mdb, [marketer_id]).get(marketer_id)
    detail = _merge_detail(base, tools, kpis, narrative)
    rv = mdb.reviews.find_one({"marketer_id": marketer_id}) or {}
    detail["reviews"] = sorted(rv.get("entries", []), key=lambda r: r["created_at"], reverse=True)
    detail["data_sync"] = "ok" if narrative else "mongo_missing"
    return detail


@app.get("/stats", tags=["marketers"])
def get_stats(
    track: Optional[str] = None,
    min_experience: Optional[float] = Query(None, ge=0),
    kpi: list[str] = Query([]),
    tool: list[str] = Query([]),
):
    """Tab 1 — 요약 지표 + 툴×퍼널 매트릭스 (JOIN · GROUP BY) + 태그 분포 (aggregate)."""
    with pg_conn() as conn:
        if track:
            repo.assert_track(conn, track)
        filtered = bool(kpi or tool or min_experience is not None)
        ids = None
        if filtered:
            kconds = repo.resolve_kpi_conditions(conn, repo.parse_kpi_conditions(kpi))
            ids = repo.filter_marketer_ids(conn, track=track, min_experience=min_experience,
                                           kpi_conds=kconds, tool_conds=repo.parse_tool_conditions(tool))
        result = repo.stats(conn, track, ids)
        scope_ids = ids if ids is not None else repo.filter_marketer_ids(
            conn, track=track, min_experience=None, kpi_conds=[], tool_conds=[])
    result["tag_usage"] = repo.tag_usage(mongo_db(), scope_ids)
    return result


# ───────────────────────────── 하이브리드 매칭 ─────────────────────────────
def _fmt_value(v: float, unit: str) -> str:
    if unit == "원":
        return f"{v:,.0f}원"
    if unit == "x":
        return f"{v:g}x"
    return f"{v:g}{unit}"


@app.get("/match", tags=["match"])
def match(
    job_id: Optional[int] = Query(None, description="공고 ID — 공고에 저장된 컷오프·필수 태그를 기본값으로 사용"),
    track: Optional[str] = None,
    min_experience: Optional[float] = Query(None, ge=0),
    kpi: list[str] = Query([], description="예: webinar_attend_rate:>=:10"),
    tool: list[str] = Query([], description="예: GA4:4"),
    tags: list[str] = Query([], description="정성 태그 (MongoDB)"),
    tag_mode: Literal["all", "any"] = "all",
):
    """2단계 교차 매칭.

    1차 PostgreSQL: 트랙·경력·툴 숙련도·KPI 컷오프 → 후보군 marketer_id
    2차 MongoDB : 후보군 안에서만($in) 태그 교차 조회($all) → 최종 후보 + 충족 근거
    """
    with pg_conn() as conn:
        kconds_in = repo.parse_kpi_conditions(kpi)
        tconds: list[ToolCondition] = repo.parse_tool_conditions(tool)
        tag_list = [t.strip() for t in tags if t.strip()]
        job = None
        if job_id is not None:
            job = repo.get_job(conn, job_id)
            track = track or job["track_code"]
            if min_experience is None:
                min_experience = job["min_experience_years"]
            # 사용자가 직접 준 조건이 공고 조건보다 우선
            given_k = {c.kpi_code for c in kconds_in}
            kconds_in += [repo.KpiCondition(kpi_code=r["kpi_code"], operator=r["operator"], threshold=r["threshold"])
                          for r in job["kpi_reqs"] if r["kpi_code"] not in given_k]
            given_t = {c.tool_name.lower() for c in tconds}
            tconds += [ToolCondition(tool_name=r["tool_name"], min_proficiency=r["min_proficiency"])
                       for r in job["tool_reqs"] if r["tool_name"].lower() not in given_t]
            if not tag_list:
                tag_list = list(job["required_tags"])
        if track:
            repo.assert_track(conn, track)
        kconds = repo.resolve_kpi_conditions(conn, kconds_in)

        # ── 1차: PostgreSQL ──
        stage1_ids = repo.filter_marketer_ids(conn, track=track, min_experience=min_experience,
                                              kpi_conds=kconds, tool_conds=tconds)
        mdb = mongo_db()
        # ── 2차: MongoDB (1차 후보군 안에서만) ──
        if stage1_ids:
            final_ids, mongo_query = repo.tag_filter(mdb, stage1_ids, tag_list, tag_mode)
        else:
            final_ids, mongo_query = [], None

        base = {b["marketer_id"]: b for b in repo.marketers_base(conn, stage1_ids)}
        kpis = repo.kpis_for(conn, stage1_ids)
        tools = repo.tools_for(conn, stage1_ids)
    narr = repo.narratives_for(mdb, stage1_ids)

    def evidence(mid: int) -> dict:
        b = base[mid]
        kmap = {k["kpi_code"]: k for k in kpis[mid]}
        ev_k = []
        for c in kconds:
            k = kmap[c["kpi_code"]]
            ev_k.append({"kpi_code": c["kpi_code"], "name_ko": c["name_ko"], "operator": c["operator"],
                         "threshold": c["threshold"], "value": k["value"], "unit": c["unit"],
                         "period_months": k["period_months"], "denominator": k["denominator"],
                         "text": f"{c['name_ko']} {_fmt_value(k['value'], c['unit'])} "
                                 f"({c['operator']} {_fmt_value(c['threshold'], c['unit'])}, 최근 {k['period_months']}개월)"})
        ev_t = []
        for c in tconds:
            rows = [t for t in tools[mid] if t["tool_name"].lower() == c.tool_name.lower()
                    and t["proficiency"] >= c.min_proficiency
                    and (c.funnel_stage is None or t["funnel_stage"] == c.funnel_stage)]
            ev_t.append({"tool_name": c.tool_name, "min_proficiency": c.min_proficiency,
                         "matched": rows,
                         "text": f"{c.tool_name} 숙련도 " + ", ".join(f"{r['proficiency']}({r['funnel_stage']})" for r in rows)
                                 + f" ≥ {c.min_proficiency}"})
        cand_tags = (narr.get(mid) or {}).get("tags", [])
        return {
            "experience": {"value": b["experience_years"], "min": min_experience},
            "kpis": ev_k,
            "tools": ev_t,
            "tags_matched": [t for t in tag_list if t in cand_tags],
            "tags_missing": [t for t in tag_list if t not in cand_tags],
        }

    def card(mid: int) -> dict:
        b = base[mid]
        n = narr.get(mid) or {}
        return {"marketer_id": mid, "display_name": b["display_name"], "track_code": b["track_code"],
                "track_name": b["track_name"], "experience_years": b["experience_years"],
                "headline": b["headline"], "tags": n.get("tags", []), "evidence": evidence(mid)}

    return {
        "criteria": {
            "job": {"job_id": job["job_id"], "title": job["title"]} if job else None,
            "track": track, "min_experience": min_experience,
            "kpis": [{k: c[k] for k in ("kpi_code", "name_ko", "operator", "threshold", "unit")} for c in kconds],
            "tools": [c.model_dump() for c in tconds],
            "tags": tag_list, "tag_mode": tag_mode,
        },
        "stage1": {"engine": "PostgreSQL", "candidate_ids": stage1_ids},
        "stage2": {"engine": "MongoDB", "query": mongo_query, "candidate_ids": final_ids},
        "results": [card(i) for i in final_ids],
        "excluded_at_stage2": [card(i) for i in stage1_ids if i not in final_ids],
    }


# ───────────────────────────── 후보 CRUD (두 DB 동기화 + 실패 보정) ─────────────────────────────
def _narrative_doc(mid: int, track: str, narrative) -> dict:
    d = narrative.model_dump()
    d.update({"marketer_id": mid, "track_code": track, "updated_at": datetime.now(timezone.utc).isoformat()})
    return d


@app.post("/marketers", tags=["marketers"], status_code=201)
def create_marketer(data: MarketerCreate):
    """PostgreSQL 에서 marketer_id 발급 → MongoDB 에 같은 키로 서사 저장.
    Mongo 실패 시 PG 트랜잭션은 커밋 전이므로 롤백, PG 커밋 실패 시 Mongo 문서를 삭제해 보정."""
    mdb = mongo_db()
    mid = None
    inserted_mongo = False
    try:
        with pg_conn() as conn:
            mid = repo.insert_marketer(conn, data)
            # 혹시 남아있는 고아 문서가 있다면 교체 (중복 방지)
            mdb.creative_narratives.replace_one({"marketer_id": mid}, _narrative_doc(mid, data.track_code, data.narrative),
                                                upsert=True)
            inserted_mongo = True
        # with 블록 종료 시 커밋
    except Exception:
        if inserted_mongo and mid is not None:
            mdb.creative_narratives.delete_one({"marketer_id": mid})
        raise
    return get_marketer(mid)


@app.put("/marketers/{marketer_id}", tags=["marketers"])
def update_marketer(marketer_id: int, data: MarketerUpdate):
    mdb = mongo_db()
    backup = mdb.creative_narratives.find_one({"marketer_id": marketer_id})
    touched_mongo = False
    try:
        with pg_conn() as conn:
            repo.update_marketer(conn, marketer_id, data)
            track = repo.get_marketer_row(conn, marketer_id)["track_code"]
            if data.narrative is not None:
                mdb.creative_narratives.replace_one({"marketer_id": marketer_id},
                                                    _narrative_doc(marketer_id, track, data.narrative), upsert=True)
                touched_mongo = True
            elif data.track_code is not None:
                mdb.creative_narratives.update_one({"marketer_id": marketer_id}, {"$set": {"track_code": track}})
                touched_mongo = True
    except Exception:
        if touched_mongo:  # PG 롤백됐으니 Mongo 도 원상복구
            if backup:
                mdb.creative_narratives.replace_one({"marketer_id": marketer_id}, backup, upsert=True)
            else:
                mdb.creative_narratives.delete_one({"marketer_id": marketer_id})
        raise
    return get_marketer(marketer_id)


@app.delete("/marketers/{marketer_id}", tags=["marketers"])
def delete_marketer(marketer_id: int):
    mdb = mongo_db()
    with pg_conn() as conn:
        repo.get_marketer_row(conn, marketer_id)  # 404
        n_backup = mdb.creative_narratives.find_one({"marketer_id": marketer_id})
        r_backup = mdb.reviews.find_one({"marketer_id": marketer_id})
        mdb.creative_narratives.delete_one({"marketer_id": marketer_id})
        mdb.reviews.delete_one({"marketer_id": marketer_id})
        try:
            repo.delete_marketer(conn, marketer_id)
            conn.commit()
        except Exception:
            if n_backup:
                mdb.creative_narratives.insert_one(n_backup)
            if r_backup:
                mdb.reviews.insert_one(r_backup)
            raise
    return {"deleted": marketer_id}


# ───────────────────────────── 리뷰 (MongoDB $push 로그) ─────────────────────────────
@app.get("/reviews/{marketer_id}", tags=["reviews"])
def get_reviews(marketer_id: int):
    with pg_conn() as conn:
        repo.get_marketer_row(conn, marketer_id)
    doc = mongo_db().reviews.find_one({"marketer_id": marketer_id}) or {}
    return sorted(doc.get("entries", []), key=lambda r: r["created_at"], reverse=True)


@app.post("/reviews", tags=["reviews"], status_code=201)
def create_review(review: ReviewIn):
    with pg_conn() as conn:
        repo.get_marketer_row(conn, review.marketer_id)  # 존재 확인 (404)
        if review.job_id is not None and not repo.job_exists(conn, review.job_id):
            raise NotFound(f"job_id={review.job_id} 공고가 없습니다.")
    entry = review.model_dump(exclude={"marketer_id"})
    entry.update({"review_id": uuid.uuid4().hex[:12], "created_at": datetime.now(timezone.utc).isoformat()})
    mongo_db().reviews.update_one(
        {"marketer_id": review.marketer_id},
        {"$push": {"entries": entry}, "$inc": {"count": 1},
         "$setOnInsert": {"marketer_id": review.marketer_id}},
        upsert=True)
    return entry


@app.delete("/reviews/{marketer_id}/{review_id}", tags=["reviews"])
def delete_review(marketer_id: int, review_id: str):
    res = mongo_db().reviews.update_one(
        {"marketer_id": marketer_id, "entries.review_id": review_id},
        {"$pull": {"entries": {"review_id": review_id}}, "$inc": {"count": -1}})
    if res.matched_count == 0:
        raise NotFound(f"review_id={review_id} 코멘트가 없습니다.")
    return {"deleted": review_id}
