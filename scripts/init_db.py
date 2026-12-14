"""스키마 생성 + 가상 데이터 적재 + 공통 키 1:1 검증.

python -m scripts.init_db            # 테이블/컬렉션을 지우고 새로 만든 뒤 적재
python -m scripts.init_db --schema   # 스키마만 생성 (데이터 적재 X)
python -m scripts.init_db --export-sql db/schema.sql   # 현재 학번으로 DDL 파일 출력
"""
import argparse
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config, repo  # noqa: E402
from backend.config import T  # noqa: E402
from backend.db import mongo_db, pg_conn  # noqa: E402
from backend.models import JobCreate, KpiCondition, MarketerCreate, ToolCondition  # noqa: E402
from backend.schema import ddl, drop_ddl, ensure_mongo_indexes  # noqa: E402
from scripts import seed_data as S  # noqa: E402


def export_sql(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    body = ";\n".join(s.strip() for s in ddl()) + ";\n"
    Path(path).write_text(f"-- MarketerFit ATS schema (prefix {config.TABLE_PREFIX})\n" + body, encoding="utf-8")
    print(f"DDL → {path}")


def load(reset: bool = True, seed: bool = True) -> None:
    mdb = mongo_db()
    with pg_conn() as conn:
        if reset:
            for s in drop_ddl():
                conn.execute(s)
        for s in ddl():
            conn.execute(s)
        print(f"[PostgreSQL] 테이블 준비 완료 ({config.TABLE_PREFIX}*)")
        if not seed:
            ensure_mongo_indexes(mdb)
            return

        conn.cursor().executemany(f"INSERT INTO {T('tracks')} VALUES (%s,%s,%s)", S.TRACKS)
        conn.cursor().executemany(f"INSERT INTO {T('kpi_definitions')} VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", S.KPI_DEFS)
        for title, track, exp, tags, desc, kreqs, treqs in S.JOBS:
            repo.insert_job(conn, JobCreate(
                title=title, track_code=track, min_experience_years=exp, required_tags=tags, description=desc,
                kpi_reqs=[KpiCondition(kpi_code=k, operator=o, threshold=t) for k, o, t in kreqs],
                tool_reqs=[ToolCondition(tool_name=n, min_proficiency=p) for n, p in treqs]))

        if reset:
            for c in ("creative_narratives", "tags", "reviews"):
                mdb.drop_collection(c)
        ensure_mongo_indexes(mdb)
        mdb.tags.insert_many([{"name": n, "category": c, "tracks": t} for n, c, t in S.TAGS])

        for i, m in enumerate(S.MARKETERS, start=1):
            data = MarketerCreate(**m)
            mid = repo.insert_marketer(conn, data)
            assert mid == i, f"marketer_id 불일치: expected {i}, got {mid}"
            doc = data.narrative.model_dump()
            doc.update({"marketer_id": mid, "track_code": data.track_code,
                        "updated_at": datetime.now(timezone.utc).isoformat()})
            mdb.creative_narratives.insert_one(doc)

        base = datetime.now(timezone.utc) - timedelta(days=3)
        for n, (mid, reviewer, job_id, rating, stage, comment) in enumerate(S.REVIEWS):
            entry = {"review_id": uuid.uuid4().hex[:12], "reviewer": reviewer, "job_id": job_id, "rating": rating,
                     "stage": stage, "comment": comment, "created_at": (base + timedelta(hours=n)).isoformat()}
            mdb.reviews.update_one({"marketer_id": mid},
                                   {"$push": {"entries": entry}, "$inc": {"count": 1},
                                    "$setOnInsert": {"marketer_id": mid}}, upsert=True)
        print(f"[PostgreSQL] 트랙 {len(S.TRACKS)} · KPI 정의 {len(S.KPI_DEFS)} · 공고 {len(S.JOBS)} · 후보 {len(S.MARKETERS)}")
        print(f"[MongoDB:{config.MONGO_DB}] narratives {mdb.creative_narratives.count_documents({})} · "
              f"tags {mdb.tags.count_documents({})} · reviews {mdb.reviews.count_documents({})}")

        # 공통 키 1:1 검증
        pg_ids = set(repo.all_marketer_ids(conn))
    mg_ids = [d["marketer_id"] for d in mdb.creative_narratives.find({}, {"marketer_id": 1})]
    ok = pg_ids == set(mg_ids) and len(mg_ids) == len(pg_ids)
    print(f"[검증] marketer_id 1:1 동기화: {'OK' if ok else 'FAIL'} ({len(pg_ids)} ↔ {len(mg_ids)})")
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", action="store_true", help="스키마만 생성")
    ap.add_argument("--export-sql", metavar="PATH")
    args = ap.parse_args()
    if args.export_sql:
        export_sql(args.export_sql)
    else:
        load(reset=True, seed=not args.schema)
