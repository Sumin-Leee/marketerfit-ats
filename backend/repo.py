"""PostgreSQL / MongoDB 쿼리 모음. 라우터(main.py)는 이 함수들을 조합만 한다."""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Optional

from .config import T
from .models import KpiCondition, ToolCondition
from .schema import OPERATORS


class NotFound(Exception):
    pass


class BadInput(Exception):
    pass


# ───────────────────────────── 공통 유틸 ─────────────────────────────
def clean(row: dict) -> dict:
    """Decimal → float/int, Mongo _id 제거."""
    out = {}
    for k, v in row.items():
        if k == "_id":
            continue
        if isinstance(v, Decimal):
            v = float(v)  # NUMERIC 컬럼·AVG 결과 (COUNT 는 이미 int)
        out[k] = v
    return out


def parse_kpi_conditions(raw: Iterable[str]) -> list[KpiCondition]:
    """'webinar_attend_rate:>=:10' 또는 'webinar_attend_rate:10' 형식."""
    conds = []
    for item in raw or []:
        parts = [p.strip() for p in item.split(":")]
        try:
            if len(parts) == 2:
                conds.append(KpiCondition(kpi_code=parts[0], operator=None, threshold=float(parts[1])))
            elif len(parts) == 3:
                if parts[1] not in OPERATORS:
                    raise ValueError
                conds.append(KpiCondition(kpi_code=parts[0], operator=parts[1], threshold=float(parts[2])))
            else:
                raise ValueError
        except ValueError:
            raise BadInput(f"KPI 조건 형식 오류: '{item}' (예: roas:>=:3 또는 roas:3)")
    return conds


def parse_tool_conditions(raw: Iterable[str]) -> list[ToolCondition]:
    """'GA4:4' 또는 'GA4:4:conversion' 형식."""
    conds = []
    for item in raw or []:
        parts = [p.strip() for p in item.split(":")]
        try:
            if len(parts) not in (2, 3):
                raise ValueError
            conds.append(ToolCondition(tool_name=parts[0], min_proficiency=int(parts[1]),
                                       funnel_stage=parts[2] if len(parts) == 3 else None))
        except ValueError:
            raise BadInput(f"툴 조건 형식 오류: '{item}' (예: GA4:4 또는 GA4:4:conversion)")
    return conds


# ───────────────────────────── 메타 ─────────────────────────────
def list_tracks(conn) -> list[dict]:
    return [clean(r) for r in conn.execute(f"SELECT * FROM {T('tracks')} ORDER BY track_code")]


def list_kpi_definitions(conn, track: Optional[str] = None) -> list[dict]:
    sql = f"SELECT * FROM {T('kpi_definitions')}"
    params: list = []
    if track:
        sql += " WHERE track_code = %s"
        params.append(track)
    return [clean(r) for r in conn.execute(sql + " ORDER BY track_code, kpi_code", params)]


def kpi_def_map(conn) -> dict[str, dict]:
    return {d["kpi_code"]: d for d in list_kpi_definitions(conn)}


def assert_track(conn, track_code: str) -> None:
    if not conn.execute(f"SELECT 1 FROM {T('tracks')} WHERE track_code=%s", [track_code]).fetchone():
        raise BadInput(f"존재하지 않는 트랙: {track_code}")


def resolve_kpi_conditions(conn, conds: list[KpiCondition]) -> list[dict]:
    """KPI 코드 검증 + 연산자 미지정 시 KPI 정의의 기본 연산자 적용 (ROAS ≥, CAC ≤)."""
    defs = kpi_def_map(conn)
    out = []
    for c in conds:
        d = defs.get(c.kpi_code)
        if not d:
            raise BadInput(f"존재하지 않는 KPI: {c.kpi_code}")
        out.append({"kpi_code": c.kpi_code, "operator": c.operator or d["default_operator"],
                    "threshold": c.threshold, "name_ko": d["name_ko"], "unit": d["unit"]})
    return out


# ───────────────────────────── 1차 필터 (PostgreSQL) ─────────────────────────────
def filter_marketer_ids(conn, *, track: Optional[str], min_experience: Optional[float],
                        kpi_conds: list[dict], tool_conds: list[ToolCondition]) -> list[int]:
    """수치 조건을 모두 통과한 marketer_id. 조건마다 EXISTS 서브쿼리 (AND 교집합)."""
    where, params = ["TRUE"], []
    if track:
        where.append("m.track_code = %s")
        params.append(track)
    if min_experience is not None:
        where.append("m.experience_years >= %s")
        params.append(min_experience)
    for c in tool_conds:
        sub = f"SELECT 1 FROM {T('tools')} t WHERE t.marketer_id = m.marketer_id AND lower(t.tool_name) = lower(%s) AND t.proficiency >= %s"
        params += [c.tool_name, c.min_proficiency]
        if c.funnel_stage:
            sub += " AND t.funnel_stage = %s"
            params.append(c.funnel_stage)
        where.append(f"EXISTS ({sub})")
    for c in kpi_conds:
        op = c["operator"]
        assert op in OPERATORS  # 화이트리스트 — SQL 에 직접 들어가므로
        where.append(f"EXISTS (SELECT 1 FROM {T('kpis')} k WHERE k.marketer_id = m.marketer_id "
                     f"AND k.kpi_code = %s AND k.value {op} %s)")
        params += [c["kpi_code"], c["threshold"]]
    sql = f"SELECT m.marketer_id FROM {T('marketers')} m WHERE {' AND '.join(where)} ORDER BY m.marketer_id"
    return [r["marketer_id"] for r in conn.execute(sql, params)]


def marketers_base(conn, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    rows = conn.execute(
        f"""SELECT m.*, tr.name_ko AS track_name
            FROM {T('marketers')} m JOIN {T('tracks')} tr USING (track_code)
            WHERE m.marketer_id = ANY(%s) ORDER BY m.marketer_id""", [ids])
    return [clean(r) for r in rows]


def tools_for(conn, ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {i: [] for i in ids}
    if ids:
        for r in conn.execute(f"SELECT * FROM {T('tools')} WHERE marketer_id = ANY(%s) "
                              "ORDER BY marketer_id, proficiency DESC, tool_name", [ids]):
            out[r["marketer_id"]].append(clean(r))
    return out


def kpis_for(conn, ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {i: [] for i in ids}
    if ids:
        rows = conn.execute(
            f"""SELECT k.marketer_id, k.kpi_code, k.value, k.period_months, k.sample_size, k.note,
                       d.name_ko, d.unit, d.funnel_stage, d.numerator, d.denominator,
                       d.default_operator, d.higher_is_better
                FROM {T('kpis')} k JOIN {T('kpi_definitions')} d USING (kpi_code)
                WHERE k.marketer_id = ANY(%s) ORDER BY k.marketer_id, k.kpi_code""", [ids])
        for r in rows:
            out[r["marketer_id"]].append(clean(r))
    return out


def get_marketer_row(conn, marketer_id: int) -> dict:
    rows = marketers_base(conn, [marketer_id])
    if not rows:
        raise NotFound(f"marketer_id={marketer_id} 후보가 없습니다.")
    return rows[0]


# ───────────────────────────── 쓰기 (PostgreSQL) ─────────────────────────────
def _validate_kpi_codes(conn, kpis) -> None:
    defs = kpi_def_map(conn)
    seen = set()
    for k in kpis:
        if k.kpi_code not in defs:
            raise BadInput(f"존재하지 않는 KPI: {k.kpi_code}")
        if k.kpi_code in seen:
            raise BadInput(f"KPI 중복: {k.kpi_code}")
        seen.add(k.kpi_code)


def replace_tools(conn, marketer_id: int, tools) -> None:
    keys = set()
    for t in tools:
        key = (t.tool_name.lower(), t.funnel_stage)
        if key in keys:
            raise BadInput(f"툴×퍼널 중복: {t.tool_name} / {t.funnel_stage}")
        keys.add(key)
    conn.execute(f"DELETE FROM {T('tools')} WHERE marketer_id=%s", [marketer_id])
    for t in tools:
        conn.execute(f"INSERT INTO {T('tools')} (marketer_id, tool_name, funnel_stage, proficiency) VALUES (%s,%s,%s,%s)",
                     [marketer_id, t.tool_name, t.funnel_stage, t.proficiency])


def replace_kpis(conn, marketer_id: int, kpis) -> None:
    _validate_kpi_codes(conn, kpis)
    conn.execute(f"DELETE FROM {T('kpis')} WHERE marketer_id=%s", [marketer_id])
    for k in kpis:
        conn.execute(f"""INSERT INTO {T('kpis')} (marketer_id, kpi_code, value, period_months, sample_size, note)
                         VALUES (%s,%s,%s,%s,%s,%s)""",
                     [marketer_id, k.kpi_code, k.value, k.period_months, k.sample_size, k.note])


def insert_marketer(conn, data) -> int:
    assert_track(conn, data.track_code)
    row = conn.execute(
        f"""INSERT INTO {T('marketers')} (display_name, track_code, experience_years, headline)
            VALUES (%s,%s,%s,%s) RETURNING marketer_id""",
        [data.display_name, data.track_code, data.experience_years, data.headline]).fetchone()
    mid = row["marketer_id"]
    replace_tools(conn, mid, data.tools)
    replace_kpis(conn, mid, data.kpis)
    return mid


def update_marketer(conn, marketer_id: int, data) -> None:
    get_marketer_row(conn, marketer_id)
    sets, params = [], []
    for field in ("display_name", "track_code", "experience_years", "headline"):
        val = getattr(data, field)
        if val is not None:
            if field == "track_code":
                assert_track(conn, val)
            sets.append(f"{field} = %s")
            params.append(val)
    sets.append("updated_at = now()")
    conn.execute(f"UPDATE {T('marketers')} SET {', '.join(sets)} WHERE marketer_id=%s", params + [marketer_id])
    if data.tools is not None:
        replace_tools(conn, marketer_id, data.tools)
    if data.kpis is not None:
        replace_kpis(conn, marketer_id, data.kpis)


def delete_marketer(conn, marketer_id: int) -> None:
    cur = conn.execute(f"DELETE FROM {T('marketers')} WHERE marketer_id=%s", [marketer_id])
    if cur.rowcount == 0:
        raise NotFound(f"marketer_id={marketer_id} 후보가 없습니다.")


# ───────────────────────────── 공고 ─────────────────────────────
def list_jobs(conn, job_id: Optional[int] = None) -> list[dict]:
    sql = f"""SELECT j.*, tr.name_ko AS track_name FROM {T('jobs')} j JOIN {T('tracks')} tr USING (track_code)"""
    params = []
    if job_id is not None:
        sql += " WHERE j.job_id = %s"
        params.append(job_id)
    jobs = [clean(r) for r in conn.execute(sql + " ORDER BY j.job_id", params)]
    if not jobs:
        return []
    ids = [j["job_id"] for j in jobs]
    kreq = conn.execute(f"""SELECT r.*, d.name_ko, d.unit FROM {T('job_kpi_reqs')} r
                             JOIN {T('kpi_definitions')} d USING (kpi_code) WHERE r.job_id = ANY(%s)""", [ids]).fetchall()
    treq = conn.execute(f"SELECT * FROM {T('job_tool_reqs')} WHERE job_id = ANY(%s)", [ids]).fetchall()
    for j in jobs:
        j["kpi_reqs"] = [clean(r) for r in kreq if r["job_id"] == j["job_id"]]
        j["tool_reqs"] = [clean(r) for r in treq if r["job_id"] == j["job_id"]]
    return jobs


def get_job(conn, job_id: int) -> dict:
    jobs = list_jobs(conn, job_id)
    if not jobs:
        raise NotFound(f"job_id={job_id} 공고가 없습니다.")
    return jobs[0]


def insert_job(conn, data) -> int:
    assert_track(conn, data.track_code)
    kconds = resolve_kpi_conditions(conn, data.kpi_reqs)
    jid = conn.execute(
        f"""INSERT INTO {T('jobs')} (title, track_code, min_experience_years, required_tags, description)
            VALUES (%s,%s,%s,%s,%s) RETURNING job_id""",
        [data.title, data.track_code, data.min_experience_years, data.required_tags, data.description]).fetchone()["job_id"]
    for c in kconds:
        conn.execute(f"INSERT INTO {T('job_kpi_reqs')} VALUES (%s,%s,%s,%s)", [jid, c["kpi_code"], c["operator"], c["threshold"]])
    for t in data.tool_reqs:
        conn.execute(f"INSERT INTO {T('job_tool_reqs')} VALUES (%s,%s,%s)", [jid, t.tool_name, t.min_proficiency])
    return jid


def delete_job(conn, job_id: int) -> None:
    if conn.execute(f"DELETE FROM {T('jobs')} WHERE job_id=%s", [job_id]).rowcount == 0:
        raise NotFound(f"job_id={job_id} 공고가 없습니다.")


# ───────────────────────────── 통계 (JOIN + GROUP BY) ─────────────────────────────
def stats(conn, track: Optional[str], ids: Optional[list[int]] = None) -> dict:
    """ids 가 주어지면 해당 후보군만 집계 (Tab1 필터 결과와 연동)."""
    cond, params = "TRUE", []
    if track:
        cond += " AND m.track_code = %s"
        params.append(track)
    if ids is not None:
        cond += " AND m.marketer_id = ANY(%s)"
        params.append(ids)

    by_track = conn.execute(
        f"""SELECT tr.track_code, tr.name_ko, COUNT(m.marketer_id) AS marketer_count,
                   ROUND(AVG(m.experience_years), 1) AS avg_experience
            FROM {T('tracks')} tr LEFT JOIN {T('marketers')} m ON m.track_code = tr.track_code AND {cond}
            GROUP BY tr.track_code, tr.name_ko ORDER BY tr.track_code""", params).fetchall()

    kpi_stats = conn.execute(
        f"""SELECT d.kpi_code, d.name_ko, d.unit, d.default_operator, COUNT(*) AS n,
                   ROUND(AVG(k.value), 2) AS avg_value, MIN(k.value) AS min_value, MAX(k.value) AS max_value
            FROM {T('kpis')} k
            JOIN {T('marketers')} m ON m.marketer_id = k.marketer_id
            JOIN {T('kpi_definitions')} d ON d.kpi_code = k.kpi_code
            WHERE {cond}
            GROUP BY d.kpi_code, d.name_ko, d.unit, d.default_operator
            ORDER BY n DESC, d.kpi_code""", params).fetchall()

    matrix = conn.execute(
        f"""SELECT t.tool_name, t.funnel_stage, COUNT(*) AS n, ROUND(AVG(t.proficiency), 2) AS avg_proficiency
            FROM {T('tools')} t JOIN {T('marketers')} m ON m.marketer_id = t.marketer_id
            WHERE {cond}
            GROUP BY t.tool_name, t.funnel_stage ORDER BY t.tool_name, t.funnel_stage""", params).fetchall()

    total = conn.execute(
        f"""SELECT COUNT(*) AS total, ROUND(AVG(m.experience_years), 1) AS avg_experience
            FROM {T('marketers')} m WHERE {cond}""", params).fetchone()

    return {
        "total": clean(total),
        "by_track": [clean(r) for r in by_track],
        "kpi_stats": [clean(r) for r in kpi_stats],
        "tool_funnel_matrix": [clean(r) for r in matrix],
    }


def all_marketer_ids(conn) -> list[int]:
    return [r["marketer_id"] for r in conn.execute(f"SELECT marketer_id FROM {T('marketers')} ORDER BY 1")]


def job_exists(conn, job_id: int) -> bool:
    return conn.execute(f"SELECT 1 FROM {T('jobs')} WHERE job_id=%s", [job_id]).fetchone() is not None


# ───────────────────────────── MongoDB ─────────────────────────────
def narratives_for(mdb, ids: list[int]) -> dict[int, dict]:
    return {d["marketer_id"]: clean(d) for d in mdb.creative_narratives.find({"marketer_id": {"$in": ids}})}


def tag_filter(mdb, ids: list[int], tags: list[str], mode: str = "all") -> tuple[list[int], dict]:
    """2차: 1차 후보군($in) 안에서만 태그 교차 조회($all / $in)."""
    query = {"marketer_id": {"$in": ids}}
    if tags:
        query["tags"] = {"$all": tags} if mode == "all" else {"$in": tags}
    found = sorted(d["marketer_id"] for d in mdb.creative_narratives.find(query, {"marketer_id": 1}))
    return found, query


def tag_usage(mdb, ids: Optional[list[int]] = None) -> list[dict]:
    pipeline = []
    if ids is not None:
        pipeline.append({"$match": {"marketer_id": {"$in": ids}}})
    pipeline += [{"$unwind": "$tags"}, {"$group": {"_id": "$tags", "count": {"$sum": 1}}},
                 {"$sort": {"count": -1, "_id": 1}}]
    return [{"tag": r["_id"], "count": r["count"]} for r in mdb.creative_narratives.aggregate(pipeline)]
