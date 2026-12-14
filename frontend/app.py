"""MarketerFit ATS — Streamlit GUI.

브라우저는 이 화면만 보고, API 호출은 Streamlit 서버가 FastAPI 로 보낸다 (DB 접속정보 없음).
실행: streamlit run frontend/app.py --server.port 8501
"""
import json
import os

import altair as alt
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="MarketerFit ATS", page_icon="🎯", layout="wide")


def _api_base() -> str:
    try:
        if "API_BASE_URL" in st.secrets:
            return str(st.secrets["API_BASE_URL"]).rstrip("/")
    except Exception:  # secrets.toml 없음
        pass
    return os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")


API = _api_base()
STAGES = {"awareness": "인지", "acquisition": "획득", "conversion": "전환", "retention": "리텐션"}
STAGE_ORDER = list(STAGES.values())
NAV = ["① 트랙별 현황", "② 하이브리드 매칭", "③ 상세 · 평가"]


class ApiError(Exception):
    pass


def api(method: str, path: str, **kw):
    try:
        r = requests.request(method, f"{API}{path}", timeout=15, **kw)
    except requests.RequestException:
        raise ApiError(f"API 서버({API})에 연결할 수 없습니다. FastAPI가 실행 중인지 확인하세요.")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text
        if isinstance(detail, list):  # FastAPI 422 검증 오류
            detail = "; ".join(f"{'.'.join(str(x) for x in d.get('loc', [])[1:])}: {d.get('msg')}" for d in detail)
        raise ApiError(f"[{r.status_code}] {detail}")
    return r.json()


@st.cache_data(ttl=60, show_spinner=False)
def meta():
    return {
        "tracks": api("GET", "/tracks"),
        "kpis": api("GET", "/kpi-definitions"),
        "tags": api("GET", "/tags"),
        "jobs": api("GET", "/jobs"),
    }


def refresh():
    st.cache_data.clear()


def fmt(v, unit):
    if v is None:
        return "-"
    if unit == "원":
        return f"{v:,.0f}원"
    if unit == "x":
        return f"{v:g}x"
    return f"{v:g}{unit}"


def open_detail(mid: int):
    """Tab 2 → Tab 3 이동 (콜백에서 nav 위젯 값을 바꾼다)."""
    st.session_state.selected_id = mid
    st.session_state.nav = NAV[2]


# ───────────────────────────── 레이아웃 ─────────────────────────────
st.markdown(
    """<style>
    .mf-chip{display:inline-block;padding:2px 10px;margin:2px 4px 2px 0;border-radius:12px;
             background:#e5ecec;color:#2f4b56;font-size:0.82rem}
    .mf-chip.hit{background:#2f4b56;color:#fff}
    .mf-chip.miss{background:#f6e7d8;color:#8a5a2b;text-decoration:line-through}
    div[data-testid="stMetricValue"]{font-size:1.6rem}
    </style>""",
    unsafe_allow_html=True,
)
st.title("MarketerFit ATS")
st.caption("정량 퍼널 지표(PostgreSQL) × 정성 캠페인 맥락(MongoDB) — 후보 탐색과 비교를 돕습니다. 최종 판단과 면접은 사람이 합니다. · 모든 후보는 가상 데이터입니다.")

try:
    M = meta()
except ApiError as e:
    st.error(str(e))
    st.code(f"API_BASE_URL = {API}")
    st.stop()

TRACK_NAME = {t["track_code"]: t["name_ko"] for t in M["tracks"]}
KPI_DEF = {k["kpi_code"]: k for k in M["kpis"]}
JOB = {j["job_id"]: j for j in M["jobs"]}
ALL_TAGS = [t["name"] for t in M["tags"]]

if "nav" not in st.session_state:
    st.session_state.nav = NAV[0]
if "selected_id" not in st.session_state:
    st.session_state.selected_id = None

page = st.radio("화면", NAV, horizontal=True, key="nav", label_visibility="collapsed")
st.divider()


def chips(tags, hit=(), miss=()):
    html = "".join(f'<span class="mf-chip{" hit" if t in hit else ""}">{t}</span>' for t in tags)
    html += "".join(f'<span class="mf-chip miss">{t}</span>' for t in miss)
    return html or "<span style='color:#999'>태그 없음</span>"


def kpi_condition_inputs(track, prefix, defaults=None):
    """트랙의 KPI 중 선택한 것마다 슬라이더. 연산자는 KPI 정의의 기본 연산자(ROAS ≥, CAC ≤)."""
    defaults = defaults or {}
    options = [k for k, d in KPI_DEF.items() if not track or d["track_code"] == track]
    chosen = st.multiselect("KPI 컷오프", options, default=[k for k in defaults if k in options],
                            format_func=lambda k: f"{KPI_DEF[k]['name_ko']} ({KPI_DEF[k]['default_operator']})",
                            key=f"{prefix}_kpis_{track}")
    conds = []
    for k in chosen:
        d = KPI_DEF[k]
        unit = d["unit"]
        if unit == "원":
            lo, hi, step, dv = 0.0, 100000.0, 1000.0, 30000.0
        elif unit == "x":
            lo, hi, step, dv = 0.0, 10.0, 0.1, 3.0
        elif unit == "건":
            lo, hi, step, dv = 0.0, 500.0, 10.0, 100.0
        else:
            lo, hi, step, dv = 0.0, 100.0, 0.5, 10.0
        dv = float(defaults.get(k, dv))
        v = st.slider(f"{d['name_ko']} {d['default_operator']} ({unit}) · {d['numerator']} / {d['denominator']}",
                      lo, hi, dv, step, key=f"{prefix}_kv_{k}_{track}")
        conds.append(f"{k}:{d['default_operator']}:{v}")
    return conds


def tool_condition_inputs(prefix, defaults=None):
    defaults = defaults or {}
    tool_names = sorted({"GA4", "HubSpot", "Meta Ads", "Google Ads", "Braze", "Figma", "AppsFlyer", "Amplitude",
                         "Zoom Webinar", "Salesforce", "Mixpanel", "CleverTap", "Klaviyo", "Canva", "Notion",
                         "LinkedIn Ads", "Looker Studio", "Airbridge", "Premiere Pro"} | set(defaults))
    chosen = st.multiselect("툴 숙련도 조건", tool_names, default=list(defaults), key=f"{prefix}_tools")
    conds = []
    for t in chosen:
        cols = st.columns([2, 1])
        lvl = cols[0].slider(f"{t} 숙련도 ≥", 1, 5, int(defaults.get(t, 3)), key=f"{prefix}_tl_{t}")
        stage = cols[1].selectbox("퍼널 단계", ["전체"] + list(STAGES), key=f"{prefix}_ts_{t}",
                                  format_func=lambda s: s if s == "전체" else STAGES[s])
        conds.append(f"{t}:{lvl}" + ("" if stage == "전체" else f":{stage}"))
    return conds


# ═════════════════════════════ Tab 1 · 트랙별 현황 ═════════════════════════════
def page_overview():
    st.subheader("트랙별 현황")
    st.caption("공고와 트랙을 고르고 KPI·툴 숙련도로 후보를 좁힙니다.  `GET /marketers` · `GET /stats`")
    left, right = st.columns([1, 2.6], gap="large")
    with left:
        job_id = st.selectbox("공고 (선택 시 트랙 자동 지정)", [None] + list(JOB),
                              format_func=lambda j: "— 공고 선택 안 함 —" if j is None else f"#{j} {JOB[j]['title']}",
                              key="t1_job")
        track_opts = [None] + list(TRACK_NAME)
        default_track = JOB[job_id]["track_code"] if job_id else None
        track = st.selectbox("트랙", track_opts, index=track_opts.index(default_track),
                             format_func=lambda t: "전체" if t is None else TRACK_NAME[t], key=f"t1_track_{job_id}")
        min_exp = st.slider("최소 경력(년)", 0.0, 10.0, 0.0, 0.5, key="t1_exp")
        tconds = tool_condition_inputs("t1")
        kconds = kpi_condition_inputs(track, "t1")

    params = {"track": track, "min_experience": min_exp or None, "tool": tconds, "kpi": kconds}
    params = {k: v for k, v in params.items() if v not in (None, [], "")}
    try:
        stats = api("GET", "/stats", params=params)
        rows = api("GET", "/marketers", params=params)
    except ApiError as e:
        right.error(str(e))
        return

    with right:
        c = st.columns(4)
        c[0].metric("후보 수", f"{stats['total']['total']}명")
        c[1].metric("평균 경력", f"{stats['total']['avg_experience'] or 0:g}년")
        top_kpi = stats["kpi_stats"][0] if stats["kpi_stats"] else None
        if top_kpi:
            c[2].metric(f"평균 {top_kpi['name_ko']}", fmt(top_kpi["avg_value"], top_kpi["unit"]),
                        help=f"n={top_kpi['n']}, 범위 {fmt(top_kpi['min_value'], top_kpi['unit'])} ~ {fmt(top_kpi['max_value'], top_kpi['unit'])}")
        if stats["tag_usage"]:
            c[3].metric(f"최다 태그 ({stats['tag_usage'][0]['count']}명)", stats["tag_usage"][0]["tag"])

        if not track:
            bt = pd.DataFrame(stats["by_track"]).rename(columns={"name_ko": "트랙", "marketer_count": "후보 수", "avg_experience": "평균 경력"})
            st.altair_chart(alt.Chart(bt).mark_bar(color="#2f4b56").encode(
                x=alt.X("후보 수:Q", axis=alt.Axis(tickMinStep=1)), y=alt.Y("트랙:N", sort="-x", title=None, axis=alt.Axis(labelLimit=200)),
                tooltip=["트랙", "후보 수", "평균 경력"]).properties(height=190),
                use_container_width=True)

        st.markdown("**툴 × 퍼널 단계 매트릭스** — 어느 병목에 어떤 툴을 얼마나 능숙하게 썼는가")
        mx = pd.DataFrame(stats["tool_funnel_matrix"])
        if mx.empty:
            st.info("조건에 맞는 후보가 없습니다.")
        else:
            mx["단계"] = mx["funnel_stage"].map(STAGES)
            heat = alt.Chart(mx).mark_rect().encode(
                x=alt.X("단계:N", sort=STAGE_ORDER, title=None),
                y=alt.Y("tool_name:N", title=None),
                color=alt.Color("avg_proficiency:Q", title="평균 숙련도", scale=alt.Scale(scheme="tealblues", domain=[1, 5])),
                tooltip=[alt.Tooltip("tool_name", title="툴"), "단계", alt.Tooltip("n", title="사용 후보 수"),
                         alt.Tooltip("avg_proficiency", title="평균 숙련도")])
            text = alt.Chart(mx).mark_text(fontSize=11).encode(
                x=alt.X("단계:N", sort=STAGE_ORDER), y="tool_name:N",
                text=alt.Text("n:Q"), color=alt.condition("datum.avg_proficiency > 3.5", alt.value("white"), alt.value("#2f4b56")))
            st.altair_chart((heat + text).properties(height=max(160, 24 * mx["tool_name"].nunique())), use_container_width=True)
            st.caption("칸 안 숫자 = 사용 후보 수, 색 = 평균 숙련도(1~5)")

        if stats["kpi_stats"]:
            ks = pd.DataFrame(stats["kpi_stats"])
            ks["평균"] = [fmt(v, u) for v, u in zip(ks["avg_value"], ks["unit"])]
            ks["최소~최대"] = [f"{fmt(a, u)} ~ {fmt(b, u)}" for a, b, u in zip(ks["min_value"], ks["max_value"], ks["unit"])]
            st.markdown("**KPI 요약**")
            st.dataframe(ks.rename(columns={"name_ko": "KPI", "n": "보유 후보", "default_operator": "좋은 방향"})
                         [["KPI", "보유 후보", "평균", "최소~최대", "좋은 방향"]], hide_index=True, use_container_width=True)

        st.markdown(f"**후보 목록** ({len(rows)}명)")
        if rows:
            df = pd.DataFrame([{
                "ID": r["marketer_id"], "이름": r["display_name"], "트랙": r["track_name"], "경력": r["experience_years"],
                "한 줄 소개": r["headline"],
                "주요 KPI": " · ".join(f"{k['name_ko']} {fmt(k['value'], k['unit'])}" for k in r["kpis"][:2]),
                "툴(숙련도)": ", ".join(f"{t['tool_name']}({t['proficiency']})" for t in r["tools"][:4]),
                "태그": ", ".join(r["tags"]),
            } for r in rows])
            ev = st.dataframe(df, hide_index=True, use_container_width=True, on_select="rerun",
                              selection_mode="single-row", key="t1_table")
            sel = ev.selection.rows if ev and hasattr(ev, "selection") else []
            if sel:
                mid = int(df.iloc[sel[0]]["ID"])
                st.button(f"#{mid} {df.iloc[sel[0]]['이름']} 상세 보기 →", on_click=open_detail, args=(mid,), type="primary")


# ═════════════════════════════ Tab 2 · 하이브리드 매칭 ═════════════════════════════
def page_match():
    st.subheader("하이브리드 매칭")
    st.caption("1차 PostgreSQL(수치 조건) → 2차 MongoDB(정성 태그, 1차 후보군 안에서만). 의미 유사도나 AI 판단이 아니라 저장된 수치·태그 조건의 교집합입니다.  `GET /match`")
    left, right = st.columns([1, 2.2], gap="large")
    with left:
        job_id = st.selectbox("공고 프리셋", [None] + list(JOB),
                              format_func=lambda j: "— 직접 입력 —" if j is None else f"#{j} {JOB[j]['title']}",
                              key="t2_job")
        job = JOB.get(job_id)
        track_opts = list(TRACK_NAME)
        track = st.selectbox("트랙", track_opts, index=track_opts.index(job["track_code"]) if job else 0,
                             format_func=TRACK_NAME.get, key=f"t2_track_{job_id}")
        min_exp = st.slider("최소 경력(년)", 0.0, 10.0, float(job["min_experience_years"]) if job else 0.0, 0.5,
                            key=f"t2_exp_{job_id}")
        st.markdown("**1차 · 정량 조건 (PostgreSQL)**")
        tconds = tool_condition_inputs(f"t2_{job_id}", {t["tool_name"]: t["min_proficiency"] for t in job["tool_reqs"]} if job else None)
        kconds = kpi_condition_inputs(track, f"t2_{job_id}", {k["kpi_code"]: k["threshold"] for k in job["kpi_reqs"]} if job else None)
        st.markdown("**2차 · 정성 태그 (MongoDB)**")
        tags = st.multiselect("캠페인 서사 태그", ALL_TAGS, default=job["required_tags"] if job else [],
                              key=f"t2_tags_{job_id}")
        mode = st.radio("태그 조건", ["all", "any"], horizontal=True, key="t2_mode",
                        format_func=lambda m: "모두 포함 ($all)" if m == "all" else "하나 이상 ($in)")

    params = {"track": track, "min_experience": min_exp, "tool": tconds, "kpi": kconds, "tags": tags, "tag_mode": mode}
    try:
        res = api("GET", "/match", params=params)
    except ApiError as e:
        right.error(str(e))
        return

    with right:
        s1, s2 = res["stage1"]["candidate_ids"], res["stage2"]["candidate_ids"]
        f = st.columns([1.1, 0.15, 1, 0.15, 1.1])
        with f[0].container(border=True):
            st.caption("1차 · PostgreSQL")
            st.markdown(f"{TRACK_NAME[track]} · 경력 ≥ {min_exp:g}년")
            for c in res["criteria"]["tools"]:
                st.markdown(f"- {c['tool_name']} 숙련도 ≥ {c['min_proficiency']}" + (f" ({STAGES[c['funnel_stage']]})" if c["funnel_stage"] else ""))
            for c in res["criteria"]["kpis"]:
                st.markdown(f"- {c['name_ko']} {c['operator']} {fmt(c['threshold'], c['unit'])}")
        f[1].markdown("<div style='text-align:center;padding-top:40px;font-size:1.4rem'>→</div>", unsafe_allow_html=True)
        with f[2].container(border=True):
            st.caption("후보군 marketer_id")
            st.markdown(f"### {{{', '.join(map(str, s1))}}}" if s1 else "### ∅")
            st.caption(f"수치 조건 통과 {len(s1)}명")
        f[3].markdown("<div style='text-align:center;padding-top:40px;font-size:1.4rem'>→</div>", unsafe_allow_html=True)
        with f[4].container(border=True):
            st.caption("2차 · MongoDB")
            st.markdown(f"tags {'⊇' if mode == 'all' else '∩'} {{{', '.join(tags)}}}" if tags else "태그 조건 없음")
            st.code(json.dumps(res["stage2"]["query"], ensure_ascii=False) if res["stage2"]["query"]
                    else "(1차 결과 없음 — 조회 생략)", language="json", wrap_lines=True)

        with st.container(border=True):
            st.caption("결과")
            if s2:
                st.markdown(f"#### 후보 {len(s2)}명 (id {', '.join(map(str, s2))}) — 두 조건을 모두 만족")
            else:
                st.markdown("#### 두 조건을 모두 만족하는 후보가 없습니다")

        for c in res["results"]:
            ev = c["evidence"]
            with st.container(border=True):
                h = st.columns([3, 1])
                h[0].markdown(f"**#{c['marketer_id']} {c['display_name']}** · {c['track_name']} · 경력 {c['experience_years']:g}년  \n{c['headline'] or ''}")
                h[1].button("상세 · 평가 →", key=f"open_{c['marketer_id']}", on_click=open_detail, args=(c["marketer_id"],),
                            use_container_width=True)
                lines = [f"✅ 경력 {ev['experience']['value']:g}년 ≥ {ev['experience']['min'] or 0:g}년"]
                lines += [f"✅ {k['text']} · 분모: {k['denominator']}" for k in ev["kpis"]]
                lines += [f"✅ {t['text']}" for t in ev["tools"]]
                st.markdown("  \n".join(lines))
                st.markdown(chips(ev["tags_matched"], hit=ev["tags_matched"]) + " " +
                            chips([t for t in c["tags"] if t not in ev["tags_matched"]]), unsafe_allow_html=True)

        if res["excluded_at_stage2"]:
            with st.expander(f"1차는 통과했지만 태그 조건에서 제외된 후보 {len(res['excluded_at_stage2'])}명"):
                for c in res["excluded_at_stage2"]:
                    ev = c["evidence"]
                    cols = st.columns([3, 1])
                    cols[0].markdown(f"**#{c['marketer_id']} {c['display_name']}** — 부족한 태그: "
                                     + chips(ev["tags_matched"], hit=ev["tags_matched"]) + chips([], miss=ev["tags_missing"]),
                                     unsafe_allow_html=True)
                    cols[1].button("상세", key=f"open_x_{c['marketer_id']}", on_click=open_detail, args=(c["marketer_id"],))


# ═════════════════════════════ Tab 3 · 상세 · 평가 ═════════════════════════════
def _tools_editor(key, data):
    df = pd.DataFrame(data or [], columns=["tool_name", "funnel_stage", "proficiency"])
    return st.data_editor(df, key=key, num_rows="dynamic", use_container_width=True, column_config={
        "tool_name": st.column_config.TextColumn("툴", required=True),
        "funnel_stage": st.column_config.SelectboxColumn("퍼널 단계", options=list(STAGES), required=True),
        "proficiency": st.column_config.NumberColumn("숙련도(1~5)", min_value=1, max_value=5, step=1, required=True),
    })


def _kpis_editor(key, data):
    df = pd.DataFrame(data or [], columns=["kpi_code", "value", "period_months", "sample_size"])
    return st.data_editor(df, key=key, num_rows="dynamic", use_container_width=True, column_config={
        "kpi_code": st.column_config.SelectboxColumn("KPI", options=list(KPI_DEF), required=True),
        "value": st.column_config.NumberColumn("값", required=True),
        "period_months": st.column_config.NumberColumn("기간(개월)", min_value=1, max_value=120, step=1, required=True),
        "sample_size": st.column_config.NumberColumn("분모 크기", min_value=1, step=1),
    })


def _records(df):
    out = []
    for r in df.to_dict("records"):
        r = {k: (None if pd.isna(v) else v) for k, v in r.items()}
        if any(v is not None for v in r.values()):
            out.append(r)
    return out


def _marketer_form(prefix, cur=None):
    """등록/수정 공용 폼 필드. 반환: payload dict."""
    cur = cur or {}
    n = cur.get("narrative") or {}
    c = st.columns([1.2, 1, 0.8])
    name = c[0].text_input("이름(가상 별칭)", cur.get("display_name", ""), key=f"{prefix}_name")
    tl = list(TRACK_NAME)
    track = c[1].selectbox("트랙", tl, index=tl.index(cur["track_code"]) if cur.get("track_code") else 0,
                           format_func=TRACK_NAME.get, key=f"{prefix}_track")
    exp = c[2].number_input("경력(년)", 0.0, 50.0, float(cur.get("experience_years", 0)), 0.5, key=f"{prefix}_exp")
    headline = st.text_input("한 줄 소개", cur.get("headline") or "", key=f"{prefix}_head")
    st.markdown("툴 × 퍼널 단계 (PostgreSQL)")
    tools = _tools_editor(f"{prefix}_tools", [{k: t[k] for k in ("tool_name", "funnel_stage", "proficiency")} for t in cur.get("tools", [])])
    st.markdown("KPI (PostgreSQL)")
    kpis = _kpis_editor(f"{prefix}_kpis", [{k: x.get(k) for k in ("kpi_code", "value", "period_months", "sample_size")} for x in cur.get("kpis", [])])
    st.markdown("캠페인 서사 (MongoDB)")
    summary = st.text_area("요약", n.get("summary", ""), key=f"{prefix}_sum")
    tags = st.multiselect("태그", sorted(set(ALL_TAGS) | set(n.get("tags", []))), default=n.get("tags", []), key=f"{prefix}_tags")
    camp = (n.get("campaigns") or [{}])[0]
    cc = st.columns(2)
    ctitle = cc[0].text_input("대표 캠페인", camp.get("title", ""), key=f"{prefix}_ct")
    cchan = cc[1].text_input("채널(쉼표 구분)", ", ".join(camp.get("channels", [])), key=f"{prefix}_cch")
    cprob = st.text_input("문제(병목)", camp.get("problem", ""), key=f"{prefix}_cp")
    capp = st.text_input("접근", camp.get("approach", ""), key=f"{prefix}_ca")
    cres = st.text_input("결과", camp.get("result", ""), key=f"{prefix}_cr")
    campaigns = list(n.get("campaigns") or [])
    if ctitle:
        first = {**camp, "title": ctitle, "problem": cprob, "approach": capp, "result": cres,
                 "channels": [x.strip() for x in cchan.split(",") if x.strip()]}
        campaigns = [first] + campaigns[1:]
    else:
        campaigns = campaigns[1:]
    return {
        "display_name": name, "track_code": track, "experience_years": exp, "headline": headline or None,
        "tools": [{**t, "proficiency": int(t["proficiency"])} for t in _records(tools)],
        "kpis": [{**k, "period_months": int(k["period_months"]),
                  "sample_size": int(k["sample_size"]) if k.get("sample_size") else None} for k in _records(kpis)],
        "narrative": {"summary": summary, "tags": tags, "campaigns": campaigns,
                      "assets": n.get("assets", []), "track_fields": n.get("track_fields", {})},
    }


def page_detail():
    st.subheader("상세 · 평가")
    st.caption("후보의 KPI와 캠페인 서사를 함께 읽고 코멘트를 남깁니다.  `GET /marketers/{id}` · `POST /reviews` · `POST/PUT/DELETE /marketers`")
    try:
        everyone = api("GET", "/marketers")
    except ApiError as e:
        st.error(str(e))
        return
    ids = [m["marketer_id"] for m in everyone]
    names = {m["marketer_id"]: f"#{m['marketer_id']} {m['display_name']} · {m['track_name']}" for m in everyone}
    mode = st.radio("작업", ["상세 보기", "신규 등록"], horizontal=True, key="t3_mode", label_visibility="collapsed")

    if mode == "신규 등록":
        with st.form("create_form"):
            payload = _marketer_form("new")
            if st.form_submit_button("등록 (POST /marketers)", type="primary"):
                try:
                    created = api("POST", "/marketers", json=payload)
                    refresh()
                    st.session_state.selected_id = created["marketer_id"]
                    st.success(f"#{created['marketer_id']} 등록 완료 — PostgreSQL·MongoDB 에 같은 marketer_id 로 저장했습니다.")
                except ApiError as e:
                    st.error(str(e))
        return

    if not ids:
        st.info("등록된 후보가 없습니다.")
        return
    sel = st.session_state.selected_id if st.session_state.selected_id in ids else ids[0]
    mid = st.selectbox("후보", ids, index=ids.index(sel), format_func=names.get, key=f"t3_pick_{sel}")
    st.session_state.selected_id = mid
    try:
        d = api("GET", f"/marketers/{mid}")
    except ApiError as e:
        st.error(str(e))
        return
    n = d.get("narrative") or {}

    with st.container(border=True):
        top = st.columns([3, 1, 1, 1])
        top[0].markdown(f"### #{d['marketer_id']} {d['display_name']}\n{d['headline'] or ''}")
        top[1].metric("트랙", d["track_name"])
        top[2].metric("경력", f"{d['experience_years']:g}년")
        avg = sum(r["rating"] for r in d["reviews"]) / len(d["reviews"]) if d["reviews"] else None
        top[3].metric(f"평균 평가 ({len(d['reviews'])}건)", f"{avg:.1f} / 5" if avg else "-")
        if d["data_sync"] != "ok":
            st.warning("MongoDB 에 이 후보의 서사 문서가 없습니다 (공통 키 불일치).")
        st.markdown(chips(d["tags"]), unsafe_allow_html=True)

    a, b = st.columns([1, 1.2], gap="large")
    with a:
        st.markdown("**정량 KPI** · PostgreSQL")
        if d["kpis"]:
            for k in d["kpis"]:
                with st.container(border=True):
                    kc = st.columns([1.2, 2])
                    kc[0].metric(k["name_ko"], fmt(k["value"], k["unit"]))
                    kc[1].caption(f"퍼널: {STAGES[k['funnel_stage']]} · 좋은 방향 {k['default_operator']}  \n"
                                  f"정의: {k['numerator']} / {k['denominator']}  \n"
                                  f"기간: 최근 {k['period_months']}개월" + (f" · 분모 n={k['sample_size']:,}" if k.get("sample_size") else ""))
        else:
            st.caption("KPI 없음")
        st.markdown("**툴 × 퍼널** · PostgreSQL")
        if d["tools"]:
            tdf = pd.DataFrame(d["tools"])
            tdf["단계"] = tdf["funnel_stage"].map(STAGES)
            st.dataframe(tdf.pivot_table(index="tool_name", columns="단계", values="proficiency", aggfunc="max")
                         .reindex(columns=[s for s in STAGE_ORDER if s in tdf["단계"].values]).fillna("").astype(str)
                         .replace(r"\.0$", "", regex=True),
                         use_container_width=True)
    with b:
        st.markdown("**캠페인 서사** · MongoDB")
        if n.get("summary"):
            st.info(n["summary"])
        for c in n.get("campaigns", []):
            with st.expander(f"📌 {c['title']}", expanded=True):
                st.markdown(f"**문제** {c.get('problem') or '-'}  \n**접근** {c.get('approach') or '-'}  \n**결과** {c.get('result') or '-'}")
                if c.get("channels"):
                    st.caption("채널: " + ", ".join(c["channels"]))
                if c.get("extra"):
                    st.json(c["extra"], expanded=False)
        if n.get("track_fields"):
            st.markdown(f"**{d['track_name']} 트랙 전용 필드**")
            st.json(n["track_fields"], expanded=True)
        for asset in n.get("assets", []):
            st.markdown(f"🔗 [{asset['title']}]({asset['url']}) · {asset['type']}")

    st.markdown("---")
    r1, r2 = st.columns([1.2, 1], gap="large")
    with r1:
        st.markdown(f"**평가 코멘트** ({len(d['reviews'])}) · MongoDB `$push`")
        for r in d["reviews"]:
            with st.container(border=True):
                rc = st.columns([5, 1])
                job = f" · 공고 #{r['job_id']}" if r.get("job_id") else ""
                rc[0].markdown(f"{'★' * r['rating']}{'☆' * (5 - r['rating'])} · **{r['reviewer']}** · {r['stage']}{job} · "
                               f"<span style='color:#888'>{r['created_at'][:16].replace('T', ' ')}</span>  \n{r['comment']}",
                               unsafe_allow_html=True)
                if rc[1].button("삭제", key=f"delrv_{r['review_id']}"):
                    try:
                        api("DELETE", f"/reviews/{mid}/{r['review_id']}")
                        st.rerun()
                    except ApiError as e:
                        st.error(str(e))
    with r2:
        with st.form("review_form", clear_on_submit=True):
            st.markdown("**코멘트 남기기**")
            fc = st.columns(2)
            reviewer = fc[0].text_input("작성자", "채용담당")
            stage = fc[1].selectbox("단계", ["서류", "1차 면접", "2차 면접", "기타"])
            job_id = st.selectbox("관련 공고", [None] + list(JOB), format_func=lambda j: "없음" if j is None else f"#{j} {JOB[j]['title']}")
            rating = st.slider("평가", 1, 5, 3)
            comment = st.text_area("코멘트")
            if st.form_submit_button("등록 (POST /reviews)", type="primary"):
                try:
                    api("POST", "/reviews", json={"marketer_id": mid, "reviewer": reviewer, "stage": stage,
                                                  "job_id": job_id, "rating": rating, "comment": comment})
                    st.rerun()
                except ApiError as e:
                    st.error(str(e))

    with st.expander("✏️ 후보 정보 수정 / 삭제"):
        with st.form(f"edit_form_{mid}"):
            payload = _marketer_form(f"edit{mid}", d)
            if st.form_submit_button("수정 저장 (PUT /marketers)", type="primary"):
                try:
                    api("PUT", f"/marketers/{mid}", json=payload)
                    refresh()
                    st.success("수정했습니다.")
                    st.rerun()
                except ApiError as e:
                    st.error(str(e))
        confirm = st.checkbox(f"#{mid} 후보와 서사·코멘트를 모두 삭제합니다", key=f"delchk_{mid}")
        if st.button("삭제 (DELETE /marketers)", disabled=not confirm, key=f"del_{mid}"):
            try:
                api("DELETE", f"/marketers/{mid}")
                refresh()
                st.session_state.selected_id = None
                st.rerun()
            except ApiError as e:
                st.error(str(e))


{NAV[0]: page_overview, NAV[1]: page_match, NAV[2]: page_detail}[page]()

with st.sidebar:
    st.markdown("### MarketerFit ATS")
    st.caption(f"API: `{API}`")
    if st.button("데이터 새로고침"):
        refresh()
        st.rerun()
    try:
        integ = api("GET", "/integrity")
        st.caption(("✅" if integ["synced_1_to_1"] else "⚠️") +
                   f" marketer_id 동기화 PG {integ['postgres_count']} ↔ Mongo {integ['mongo_count']}")
    except ApiError:
        pass
