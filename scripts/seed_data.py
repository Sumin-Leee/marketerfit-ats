"""가상 데이터셋 — 실제 회사·고객·지원자 정보 없음.

공고 5건 · 후보 20명 · 트랙 4개. marketer_id 1~20 이 PostgreSQL ↔ MongoDB 에 1:1 로 적재된다.
프로포절 예시: 공고 1(B2B 그로스) → 1차 PostgreSQL {7, 12, 15} → 2차 MongoDB {7, 15}
"""

TRACKS = [
    ("performance", "퍼포먼스", "광고비 대비 매출, 고객 획득 비용 (ROAS · CAC)"),
    ("brand", "브랜드", "채널을 넘는 메시지와 세계관의 일관성 (톤앤매너 · 서사)"),
    ("b2b_growth", "B2B 그로스", "리드가 미팅으로 넘어가는 비율 (MQL · 웨비나 전환)"),
    ("crm", "CRM", "구매 이후의 재방문과 재구매 (리텐션 · 재구매)"),
]

# (code, name, track, unit, funnel_stage, numerator, denominator, default_op, higher_is_better)
KPI_DEFS = [
    ("roas", "ROAS", "performance", "x", "conversion", "광고 기여 매출", "광고비", ">=", True),
    ("cac", "CAC", "performance", "원", "acquisition", "총 획득 비용", "신규 고객 수", "<=", False),
    ("purchase_cvr", "구매 전환율", "performance", "%", "conversion", "구매 수", "랜딩 세션 수", ">=", True),
    ("brand_search_lift", "브랜드 검색량 증가율", "brand", "%", "awareness", "캠페인 후 브랜드 검색량 증가분", "캠페인 전 브랜드 검색량", ">=", True),
    ("aided_awareness_lift", "보조 인지도 상승", "brand", "%p", "awareness", "캠페인 후 보조 인지율", "캠페인 전 보조 인지율", ">=", True),
    ("engagement_rate", "콘텐츠 참여율", "brand", "%", "awareness", "반응 수(좋아요·댓글·저장·공유)", "도달 수", ">=", True),
    ("mql_monthly", "월 MQL", "b2b_growth", "건", "acquisition", "월 MQL 수", "월(기간)", ">=", True),
    ("webinar_attend_rate", "웨비나 신청→참석 전환율", "b2b_growth", "%", "conversion", "참석자 수", "신청자 수", ">=", True),
    ("lead_to_meeting_rate", "리드→미팅 전환율", "b2b_growth", "%", "conversion", "영업 미팅 수", "MQL 수", ">=", True),
    ("repurchase_rate", "재구매율", "crm", "%", "retention", "2회 이상 구매 고객", "첫 구매 고객", ">=", True),
    ("retention_m3", "3개월 리텐션", "crm", "%", "retention", "3개월 후 활성 고객", "코호트 고객", ">=", True),
    ("churn_rate", "월 이탈률", "crm", "%", "retention", "이탈 고객", "월초 활성 고객", "<=", False),
]

TAGS = [
    ("0-to-1 구축", "경험", ["b2b_growth", "performance", "crm", "brand"]),
    ("웨비나 운영", "채널", ["b2b_growth"]),
    ("리드 너처링", "전략", ["b2b_growth", "crm"]),
    ("ABM", "전략", ["b2b_growth"]),
    ("크리에이티브 A/B 테스트", "실행", ["performance", "brand"]),
    ("대규모 예산 운용", "경험", ["performance"]),
    ("저예산 효율화", "경험", ["performance", "b2b_growth"]),
    ("앱 마케팅", "채널", ["performance", "crm"]),
    ("퍼널 개선", "전략", ["performance", "b2b_growth", "crm"]),
    ("리브랜딩", "경험", ["brand"]),
    ("런칭 캠페인", "경험", ["brand", "performance"]),
    ("콘텐츠 마케팅", "채널", ["brand", "b2b_growth"]),
    ("인플루언서 협업", "채널", ["brand", "performance"]),
    ("오프라인 이벤트", "채널", ["brand", "b2b_growth"]),
    ("글로벌 진출", "경험", ["brand", "performance", "b2b_growth"]),
    ("세그먼트 설계", "전략", ["crm"]),
    ("자동화 시나리오", "실행", ["crm", "b2b_growth"]),
    ("리텐션 개선", "전략", ["crm"]),
    ("커뮤니티 운영", "채널", ["crm", "brand"]),
    ("데이터 대시보드 구축", "실행", ["performance", "b2b_growth", "crm"]),
]

# 공고: title, track, min_exp, required_tags, description, kpi_reqs[(code, op, threshold)], tool_reqs[(tool, min)]
JOBS = [
    ("B2B SaaS 그로스 마케터", "b2b_growth", 3, ["0-to-1 구축", "웨비나 운영"],
     "웨비나 중심 인바운드 파이프라인을 처음부터 설계할 그로스 마케터",
     [("webinar_attend_rate", ">=", 10)], [("GA4", 4)]),
    ("커머스 퍼포먼스 마케터", "performance", 2, ["크리에이티브 A/B 테스트"],
     "메타 광고 중심 D2C 커머스 퍼포먼스 운영",
     [("roas", ">=", 4), ("cac", "<=", 30000)], [("Meta Ads", 4)]),
    ("브랜드 마케터 (리브랜딩)", "brand", 4, ["리브랜딩"],
     "BI 리뉴얼과 런칭 캠페인을 이끌 브랜드 마케터",
     [("brand_search_lift", ">=", 20)], [("Figma", 3)]),
    ("CRM 마케터", "crm", 2, ["세그먼트 설계", "자동화 시나리오"],
     "고객 세그먼트 기반 메시지 자동화로 재구매를 끌어올릴 CRM 담당",
     [("repurchase_rate", ">=", 30)], [("Braze", 4)]),
    ("앱 그로스 마케터", "performance", 1, ["앱 마케팅"],
     "앱 설치~첫 구매까지 획득 효율을 책임질 마케터",
     [("cac", "<=", 15000)], [("AppsFlyer", 3)]),
]

A, Q, C, R = "awareness", "acquisition", "conversion", "retention"


def M(name, track, exp, headline, tools, kpis, tags, summary, campaigns, track_fields, assets=None):
    return {
        "display_name": name, "track_code": track, "experience_years": exp, "headline": headline,
        "tools": [{"tool_name": t, "funnel_stage": s, "proficiency": p} for t, s, p in tools],
        "kpis": [{"kpi_code": k, "value": v[0], "period_months": v[1], "sample_size": v[2] if len(v) > 2 else None}
                 for k, v in kpis.items()],
        "narrative": {
            "summary": summary, "tags": tags,
            "campaigns": [{"title": c[0], "problem": c[1], "approach": c[2], "result": c[3], "channels": c[4],
                           "extra": c[5] if len(c) > 5 else {}} for c in campaigns],
            "assets": assets or [{"type": "deck", "title": f"{name} 포트폴리오 (가상)", "url": "https://example.com/portfolio"}],
            "track_fields": track_fields,
        },
    }


MARKETERS = [
    # 1
    M("서준(가상)", "performance", 4, "월 3억 메타 예산을 ROAS 5 이상으로 운영",
      [("Meta Ads", Q, 5), ("Google Ads", Q, 4), ("GA4", C, 4), ("Airbridge", C, 3)],
      {"roas": (5.2, 12, 4800), "cac": (21000, 12, 3100), "purchase_cvr": (3.1, 12, 152000)},
      ["크리에이티브 A/B 테스트", "대규모 예산 운용", "퍼널 개선"],
      "소재 회전율을 KPI로 관리하며 대규모 예산에서도 효율을 유지한 퍼포먼스 마케터.",
      [("소재 주간 회전 체계", "소재 피로도로 CPM이 3주마다 급등", "주 20개 소재 A/B 테스트 + 승자 확장 룰 수립",
        "ROAS 3.8 → 5.2", ["Meta", "Instagram"])],
      {"monthly_budget_krw": 300_000_000, "main_channels": ["Meta", "Google"], "attribution": "Airbridge 7일 클릭"}),
    # 2
    M("하은(가상)", "performance", 2.5, "저예산 D2C에서 CAC를 절반으로",
      [("Meta Ads", Q, 4), ("GA4", C, 3), ("Google Ads", Q, 3)],
      {"roas": (4.1, 6, 900), "cac": (28000, 6, 640), "purchase_cvr": (2.4, 6, 38000)},
      ["저예산 효율화", "크리에이티브 A/B 테스트", "0-to-1 구축"],
      "월 2천만 원 이하 예산으로 광고 계정을 처음 세팅하고 CAC를 낮춘 경험.",
      [("광고 계정 0→1 세팅", "픽셀·이벤트 미설정으로 최적화 불가", "전환 이벤트 재설계 후 UGC 소재 테스트",
        "CAC 56,000원 → 28,000원", ["Meta"])],
      {"monthly_budget_krw": 18_000_000, "main_channels": ["Meta"]}),
    # 3
    M("민준(가상)", "performance", 6, "검색 광고 중심 대형 커머스 퍼포먼스",
      [("Meta Ads", Q, 4), ("Google Ads", Q, 5), ("GA4", C, 5), ("Looker Studio", C, 4)],
      {"roas": (3.4, 12, 12000), "cac": (33000, 12, 9000), "purchase_cvr": (2.2, 12, 540000)},
      ["대규모 예산 운용", "데이터 대시보드 구축"],
      "대형 커머스에서 검색·쇼핑 광고를 총괄, 리포팅 자동화를 구축.",
      [("성과 대시보드 통합", "채널별 리포트가 흩어져 의사결정 지연", "Looker Studio로 일 단위 통합 대시보드",
        "리포팅 시간 주 6시간 → 30분", ["Google", "Naver"])],
      {"monthly_budget_krw": 800_000_000, "main_channels": ["Google", "Naver SA"]}),
    # 4
    M("지우(가상)", "performance", 1.5, "앱 설치 캠페인 CAC 12,000원",
      [("AppsFlyer", C, 4), ("Meta Ads", Q, 3), ("Google Ads", Q, 3)],
      {"roas": (2.8, 6, 700), "cac": (12000, 6, 2100)},
      ["앱 마케팅", "저예산 효율화"],
      "앱 설치~첫 구매 이벤트를 기준으로 캠페인을 최적화한 주니어 마케터.",
      [("첫 구매 최적화 캠페인", "설치 최적화로 저품질 유저 유입", "AppsFlyer 첫 구매 이벤트 기준 입찰 전환",
        "CAC 19,000원 → 12,000원", ["Meta", "Google UAC"])],
      {"monthly_budget_krw": 30_000_000, "main_channels": ["Google UAC", "Meta"], "platform": "iOS/Android"}),
    # 5
    M("도윤(가상)", "performance", 3, "구글 쇼핑 ROAS 6.0",
      [("Google Ads", Q, 5), ("Meta Ads", Q, 3), ("GA4", C, 4)],
      {"roas": (6.0, 12, 3000), "cac": (35000, 12, 2400), "purchase_cvr": (3.6, 12, 82000)},
      ["대규모 예산 운용", "퍼널 개선"],
      "구글 쇼핑 피드 최적화로 고ROAS를 유지.",
      [("쇼핑 피드 리뉴얼", "상품명·속성 누락으로 노출 제한", "피드 규칙 자동화", "ROAS 4.2 → 6.0", ["Google Shopping"])],
      {"monthly_budget_krw": 120_000_000, "main_channels": ["Google Shopping"]}),
    # 6
    M("서연(가상)", "brand", 7, "리브랜딩 런칭으로 브랜드 검색량 +35%",
      [("Figma", A, 4), ("Notion", A, 4), ("Meta Ads", A, 3), ("GA4", A, 3)],
      {"brand_search_lift": (35, 6), "aided_awareness_lift": (12, 6, 1000), "engagement_rate": (4.8, 6)},
      ["리브랜딩", "런칭 캠페인", "콘텐츠 마케팅"],
      "BI 리뉴얼부터 런칭 캠페인까지 브랜드 세계관을 일관되게 설계.",
      [("BI 리뉴얼 런칭", "브랜드 인식이 '저가'에 머묾", "톤앤매너 가이드 + 런칭 필름 + 팝업",
        "브랜드 검색량 +35%", ["YouTube", "Instagram", "오프라인"], {"tone_keywords": ["따뜻한", "정직한"]})],
      {"tone_keywords": ["따뜻한", "정직한", "실용적"], "brand_guideline_owned": True}),
    # 7  ← 프로포절 예시 최종 후보
    M("예준(가상)", "b2b_growth", 5, "웨비나 파이프라인 0→1 구축, 참석률 14%",
      [("GA4", C, 5), ("HubSpot", C, 5), ("Zoom Webinar", C, 4), ("Salesforce", C, 3)],
      {"mql_monthly": (180, 12), "webinar_attend_rate": (14.2, 12, 5200), "lead_to_meeting_rate": (18.5, 12, 2160)},
      ["0-to-1 구축", "웨비나 운영", "리드 너처링", "데이터 대시보드 구축"],
      "SaaS 스타트업에서 웨비나 기반 인바운드 파이프라인을 처음부터 구축.",
      [("월간 웨비나 시리즈 런칭", "인바운드 리드가 월 20건 미만", "업종별 웨비나 + 리마인드 시퀀스 + 후속 너처링",
        "월 MQL 20 → 180", ["Zoom", "LinkedIn", "이메일"], {"icp": "200인 이상 제조사"})],
      {"icp": "중견 제조·물류", "sales_cycle_days": 60, "crm_stack": ["HubSpot", "Salesforce"]}),
    # 8
    M("수아(가상)", "b2b_growth", 4, "ABM으로 엔터프라이즈 미팅 창출",
      [("GA4", Q, 3), ("HubSpot", C, 4), ("LinkedIn Ads", Q, 5), ("Salesforce", C, 4)],
      {"mql_monthly": (95, 12), "webinar_attend_rate": (16.0, 6, 800), "lead_to_meeting_rate": (24.0, 12, 1140)},
      ["ABM", "웨비나 운영", "0-to-1 구축"],
      "타깃 계정 리스트 기반 ABM으로 엔터프라이즈 미팅을 만든 경험.",
      [("Tier-1 ABM 프로그램", "엔터프라이즈 리드가 SMB 리드에 묻힘", "200개 계정 맞춤 광고 + 임원 라운드테이블",
        "미팅 전환율 24%", ["LinkedIn", "오프라인"])],
      {"icp": "금융권 엔터프라이즈", "sales_cycle_days": 120}),
    # 9
    M("시우(가상)", "brand", 4, "인플루언서 협업으로 MZ 인지도 확보",
      [("Figma", A, 3), ("Canva", A, 5), ("Meta Ads", A, 3)],
      {"brand_search_lift": (22, 6), "engagement_rate": (6.2, 6)},
      ["인플루언서 협업", "콘텐츠 마케팅"],
      "인플루언서 시딩과 숏폼 콘텐츠로 브랜드 인지도를 확보.",
      [("숏폼 시딩 캠페인", "20대 인지도 부족", "마이크로 인플루언서 40명 시딩", "참여율 6.2%", ["Instagram", "TikTok"])],
      {"tone_keywords": ["위트", "트렌디"], "creator_network_size": 40}),
    # 10
    M("지호(가상)", "brand", 2, "SNS 콘텐츠 운영 주니어",
      [("Canva", A, 4), ("Figma", A, 2), ("Premiere Pro", A, 3)],
      {"engagement_rate": (3.9, 6), "brand_search_lift": (8, 6)},
      ["콘텐츠 마케팅", "커뮤니티 운영"],
      "브랜드 SNS 채널 운영과 커뮤니티 관리.",
      [("브랜드 계정 운영", "채널 톤 불일치", "콘텐츠 캘린더·톤 가이드 정리", "팔로워 +40%", ["Instagram"])],
      {"tone_keywords": ["친근한"]}),
    # 11
    M("유진(가상)", "b2b_growth", 6, "콘텐츠 기반 인바운드, MQL 월 250건",
      [("GA4", C, 4), ("HubSpot", C, 5), ("Zoom Webinar", C, 3)],
      {"mql_monthly": (250, 12), "webinar_attend_rate": (8.5, 12, 4000), "lead_to_meeting_rate": (12.0, 12, 3000)},
      ["콘텐츠 마케팅", "웨비나 운영", "0-to-1 구축"],
      "백서·블로그 중심 콘텐츠로 대량 MQL을 확보.",
      [("백서 리드 매그넷", "블로그 트래픽이 리드로 이어지지 않음", "업종별 백서 12종 + 게이티드 랜딩",
        "월 MQL 250건", ["블로그", "이메일"])],
      {"icp": "HR SaaS 도입 검토 기업", "sales_cycle_days": 45}),
    # 12  ← 1차 통과, 2차(0-to-1 구축 없음)에서 제외
    M("하준(가상)", "b2b_growth", 3.5, "기존 웨비나 프로그램 효율 개선",
      [("GA4", C, 4), ("HubSpot", C, 4), ("Zoom Webinar", C, 4)],
      {"mql_monthly": (120, 12), "webinar_attend_rate": (11.0, 12, 3600), "lead_to_meeting_rate": (15.0, 12, 1440)},
      ["웨비나 운영", "ABM", "리드 너처링"],
      "이미 운영 중이던 웨비나 프로그램의 참석률과 후속 전환을 개선.",
      [("웨비나 리마인드 개선", "신청 대비 참석률 6%", "D-1/H-1 리마인드 + 캘린더 초대", "참석률 6% → 11%", ["이메일", "카카오"])],
      {"icp": "중소 IT 기업", "sales_cycle_days": 30}),
    # 13
    M("소윤(가상)", "brand", 5, "오프라인 팝업과 리브랜딩",
      [("Figma", A, 2), ("Notion", A, 4), ("Canva", A, 4)],
      {"brand_search_lift": (28, 6), "aided_awareness_lift": (9, 6, 800)},
      ["리브랜딩", "오프라인 이벤트"],
      "팝업스토어를 중심으로 리브랜딩 메시지를 경험으로 전달.",
      [("성수 팝업", "새 BI가 고객 경험으로 연결되지 않음", "2주 팝업 + 굿즈 + SNS 연동", "검색량 +28%", ["오프라인", "Instagram"])],
      {"tone_keywords": ["감각적인"], "event_count": 6}),
    # 14  ← CRM 공고 최종 후보
    M("은우(가상)", "crm", 3, "세그먼트 자동화로 재구매율 38%",
      [("Braze", R, 5), ("Amplitude", R, 4), ("GA4", C, 3)],
      {"repurchase_rate": (38, 12, 21000), "retention_m3": (42, 12, 21000), "churn_rate": (6.5, 12)},
      ["세그먼트 설계", "자동화 시나리오", "리텐션 개선"],
      "RFM 세그먼트별 메시지 자동화로 재구매를 끌어올림.",
      [("RFM 자동화 시나리오", "일괄 발송으로 수신거부 증가", "RFM 8개 세그먼트 × 여정 자동화",
        "재구매율 26% → 38%", ["앱푸시", "카카오 알림톡", "이메일"], {"segments": 8})],
      {"segments": ["VIP", "이탈위험", "신규"], "messaging_channels": ["앱푸시", "알림톡", "이메일"]}),
    # 15  ← 프로포절 예시 최종 후보
    M("지아(가상)", "b2b_growth", 3, "1인 마케터로 웨비나·리드 체계 신설",
      [("GA4", Q, 4), ("HubSpot", C, 4), ("Zoom Webinar", C, 5), ("Notion", A, 4)],
      {"mql_monthly": (70, 6), "webinar_attend_rate": (17.8, 6, 1400), "lead_to_meeting_rate": (21.0, 6, 420)},
      ["0-to-1 구축", "웨비나 운영", "리드 너처링", "저예산 효율화"],
      "1인 마케터로 웨비나·뉴스레터·리드 관리 체계를 처음 만든 경험.",
      [("첫 웨비나 런칭", "마케팅 채널이 전무", "격주 웨비나 + 뉴스레터 + HubSpot 리드 스코어링",
        "참석률 17.8%, 6개월 MQL 420건", ["Zoom", "뉴스레터", "LinkedIn"])],
      {"icp": "B2B 서비스업", "sales_cycle_days": 40, "team_size": 1}),
    # 16
    M("도현(가상)", "crm", 5, "커뮤니티 기반 리텐션",
      [("Braze", R, 4), ("Mixpanel", R, 4), ("GA4", C, 3)],
      {"repurchase_rate": (33, 12, 15000), "retention_m3": (47, 12, 15000), "churn_rate": (5.2, 12)},
      ["세그먼트 설계", "커뮤니티 운영", "리텐션 개선"],
      "멤버십 커뮤니티로 충성 고객을 묶어 리텐션을 높임.",
      [("멤버십 커뮤니티", "충성 고객 이탈", "등급제 멤버십 + 전용 커뮤니티", "3개월 리텐션 47%", ["커뮤니티", "앱푸시"])],
      {"segments": ["멤버십 등급별"], "messaging_channels": ["앱푸시", "커뮤니티"]}),
    # 17
    M("서아(가상)", "crm", 1.5, "이메일 자동화 주니어",
      [("Klaviyo", R, 4), ("Braze", R, 2)],
      {"repurchase_rate": (29, 6, 4000), "churn_rate": (8.0, 6)},
      ["자동화 시나리오", "세그먼트 설계"],
      "Klaviyo 이메일 플로우로 장바구니 이탈 회수.",
      [("장바구니 이탈 플로우", "장바구니 이탈 70%", "3단계 리마인드 이메일", "회수율 9%", ["이메일"])],
      {"messaging_channels": ["이메일"]}),
    # 18
    M("준서(가상)", "crm", 4, "앱 CRM 0→1, 재구매율 41%",
      [("CleverTap", R, 5), ("Braze", R, 3), ("Amplitude", R, 4)],
      {"repurchase_rate": (41, 12, 30000), "retention_m3": (39, 12, 30000)},
      ["세그먼트 설계", "자동화 시나리오", "앱 마케팅", "0-to-1 구축"],
      "앱 CRM을 처음 도입해 재구매 시나리오를 구축.",
      [("앱 CRM 도입", "CRM 툴 부재", "CleverTap 도입 + 행동 기반 트리거", "재구매율 41%", ["앱푸시", "인앱 메시지"])],
      {"segments": ["행동 기반"], "messaging_channels": ["앱푸시", "인앱"]}),
    # 19
    M("다은(가상)", "performance", 2, "앱 + 인플루언서 퍼포먼스",
      [("Meta Ads", Q, 5), ("AppsFlyer", C, 3), ("GA4", C, 3)],
      {"roas": (4.5, 6, 1200), "cac": (14500, 6, 1800)},
      ["앱 마케팅", "인플루언서 협업"],
      "인플루언서 소재를 퍼포먼스 광고로 확장해 앱 설치 효율을 개선.",
      [("크리에이터 화이트리스팅", "브랜드 소재 CTR 저조", "크리에이터 계정으로 광고 집행", "CAC 14,500원", ["Meta", "TikTok"])],
      {"monthly_budget_krw": 45_000_000, "main_channels": ["Meta", "TikTok"]}),
    # 20
    M("민서(가상)", "brand", 8, "글로벌 브랜드 리런칭",
      [("Figma", A, 5), ("Notion", A, 5), ("GA4", A, 3)],
      {"brand_search_lift": (18, 12), "aided_awareness_lift": (15, 12, 2000)},
      ["리브랜딩", "글로벌 진출", "런칭 캠페인"],
      "해외 시장 진출에 맞춰 브랜드를 리런칭.",
      [("글로벌 리런칭", "국가별 메시지 불일치", "글로벌 브랜드 가이드 + 현지화 프로세스", "보조 인지도 +15%p", ["YouTube", "현지 PR"])],
      {"tone_keywords": ["프리미엄", "미니멀"], "markets": ["JP", "US"]}),
]

REVIEWS = [
    (7, "채용담당 A", 1, 5, "1차 면접", "웨비나 퍼널을 단계별 수치로 설명함. 0→1 경험 구체적."),
    (15, "채용담당 A", 1, 4, "서류", "1인 마케터 경험. 리드 스코어링 설계 근거를 면접에서 확인 필요."),
    (14, "채용담당 B", 4, 4, "서류", "세그먼트별 메시지 설계가 명확."),
]
