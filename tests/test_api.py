"""API 통합 테스트 — 실제 PostgreSQL + (mongomock 또는 실제 MongoDB) 필요.

DATABASE_URL 의 DB 에 t_<STUDENT_ID>_* 테이블을 새로 만든다. 테스트 전용 STUDENT_ID 로 돌리는 것을 권장:
    STUDENT_ID=test MONGO_URI=mongomock:// pytest -q
"""
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from scripts.init_db import load


@pytest.fixture(scope="module")
def client():
    load(reset=True, seed=True)
    return TestClient(app)


def test_health_and_integrity(client):
    h = client.get("/health").json()
    assert h["postgres"] == "ok" and h["mongodb"] == "ok"
    i = client.get("/integrity").json()
    assert i["synced_1_to_1"] and i["postgres_count"] == 20


def test_proposal_example_match(client):
    """프로포절 p.5: B2B · GA4≥4 · 웨비나 참석률≥10% → {7,12,15} → 태그 교차 → {7,15}"""
    r = client.get("/match", params={
        "track": "b2b_growth", "tool": ["GA4:4"], "kpi": ["webinar_attend_rate:>=:10"],
        "tags": ["0-to-1 구축", "웨비나 운영"]}).json()
    assert r["stage1"]["candidate_ids"] == [7, 12, 15]
    assert r["stage2"]["candidate_ids"] == [7, 15]
    assert [c["marketer_id"] for c in r["excluded_at_stage2"]] == [12]
    assert r["excluded_at_stage2"][0]["evidence"]["tags_missing"] == ["0-to-1 구축"]
    ev = r["results"][0]["evidence"]
    assert ev["kpis"][0]["value"] == 14.2 and ev["tags_matched"] == ["0-to-1 구축", "웨비나 운영"]


def test_match_by_job(client):
    r = client.get("/match", params={"job_id": 1}).json()
    assert r["stage2"]["candidate_ids"] == [7, 15]
    # CAC 는 '낮을수록 좋음' → 기본 연산자 <=
    r2 = client.get("/match", params={"job_id": 2}).json()
    assert {c["operator"] for c in r2["criteria"]["kpis"] if c["kpi_code"] == "cac"} == {"<="}
    assert r2["stage2"]["candidate_ids"] == [1, 2]
    for jid, expected in [(3, [6]), (4, [14]), (5, [4, 19])]:
        assert client.get("/match", params={"job_id": jid}).json()["stage2"]["candidate_ids"] == expected


def test_default_operator_for_lower_is_better(client):
    r = client.get("/marketers", params={"track": "performance", "kpi": ["cac:15000"]}).json()
    assert sorted(m["marketer_id"] for m in r) == [4, 19]


def test_stats(client):
    s = client.get("/stats", params={"track": "b2b_growth"}).json()
    assert s["total"]["total"] == 5
    assert any(m["tool_name"] == "GA4" for m in s["tool_funnel_matrix"])
    assert s["tag_usage"][0]["tag"] in ("웨비나 운영", "0-to-1 구축")


def test_validation_errors(client):
    assert client.get("/match", params={"kpi": ["roas>>3"]}).status_code == 422
    assert client.get("/match", params={"kpi": ["nope:>=:3"]}).status_code == 422
    assert client.get("/match", params={"track": "nope"}).status_code == 422
    assert client.get("/match", params={"job_id": 999}).status_code == 404
    assert client.get("/marketers/999").status_code == 404
    assert client.post("/marketers", json={"display_name": "x", "track_code": "crm", "experience_years": -1}).status_code == 422
    assert client.post("/reviews", json={"marketer_id": 999, "reviewer": "a", "rating": 3, "comment": "c"}).status_code == 404


def test_crud_roundtrip(client):
    body = {
        "display_name": "테스트(가상)", "track_code": "crm", "experience_years": 2,
        "tools": [{"tool_name": "Braze", "funnel_stage": "retention", "proficiency": 5}],
        "kpis": [{"kpi_code": "repurchase_rate", "value": 35, "period_months": 6}],
        "narrative": {"summary": "s", "tags": ["세그먼트 설계", "자동화 시나리오"], "track_fields": {"segments": ["A"]}},
    }
    created = client.post("/marketers", json=body)
    assert created.status_code == 201
    mid = created.json()["marketer_id"]
    assert created.json()["tags"] == ["세그먼트 설계", "자동화 시나리오"]
    assert mid in client.get("/match", params={"job_id": 4}).json()["stage2"]["candidate_ids"]

    # 잘못된 KPI 코드 → 422, 그리고 Mongo 쪽도 변하지 않아야 함
    bad = client.put(f"/marketers/{mid}", json={"kpis": [{"kpi_code": "zzz", "value": 1, "period_months": 1}],
                                                "narrative": {"tags": ["바뀜"]}})
    assert bad.status_code == 422
    assert client.get(f"/marketers/{mid}").json()["tags"] == ["세그먼트 설계", "자동화 시나리오"]

    upd = client.put(f"/marketers/{mid}", json={"experience_years": 4, "narrative": {"tags": ["리텐션 개선"]}})
    assert upd.json()["experience_years"] == 4 and upd.json()["tags"] == ["리텐션 개선"]

    rv = client.post("/reviews", json={"marketer_id": mid, "reviewer": "r", "rating": 4, "comment": "good"}).json()
    assert len(client.get(f"/reviews/{mid}").json()) == 1
    assert client.delete(f"/reviews/{mid}/{rv['review_id']}").status_code == 200

    assert client.delete(f"/marketers/{mid}").status_code == 200
    assert client.get(f"/marketers/{mid}").status_code == 404
    assert client.get("/integrity").json()["synced_1_to_1"]


def test_create_rolls_back_on_bad_track(client):
    before = client.get("/integrity").json()["postgres_count"]
    r = client.post("/marketers", json={"display_name": "x", "track_code": "nope", "experience_years": 1})
    assert r.status_code == 422
    after = client.get("/integrity").json()
    assert after["postgres_count"] == before and after["synced_1_to_1"]
