"""요청/응답 Pydantic 모델 (입력 검증 → 실패 시 FastAPI가 422 반환)."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

FunnelStage = Literal["awareness", "acquisition", "conversion", "retention"]
Operator = Literal[">=", "<=", ">", "<", "="]


class ToolIn(BaseModel):
    tool_name: str = Field(min_length=1, max_length=40)
    funnel_stage: FunnelStage
    proficiency: int = Field(ge=1, le=5)


class KpiIn(BaseModel):
    kpi_code: str = Field(min_length=1, max_length=40)
    value: float
    period_months: int = Field(ge=1, le=120)
    sample_size: Optional[int] = Field(default=None, gt=0)
    note: Optional[str] = Field(default=None, max_length=200)


class Campaign(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    problem: str = ""          # 어떤 병목/문제였는가
    approach: str = ""         # 무엇을 했는가
    result: str = ""           # 결과 (서술)
    channels: list[str] = []
    # 트랙마다 다른 필드는 자유롭게 (예: 브랜드 → tone_keywords, CRM → segments)
    extra: dict = {}


class Asset(BaseModel):
    type: str = Field(default="link", max_length=20)   # link / deck / video / image
    title: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=500)


class NarrativeIn(BaseModel):
    summary: str = ""
    tags: list[str] = []
    campaigns: list[Campaign] = []
    assets: list[Asset] = []
    track_fields: dict = {}    # 트랙별 비대칭 필드

    @field_validator("tags")
    @classmethod
    def _dedupe_tags(cls, v: list[str]) -> list[str]:
        out = []
        for t in v:
            t = t.strip()
            if t and t not in out:
                out.append(t)
        return out


class MarketerCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=40)
    track_code: str = Field(min_length=1, max_length=20)
    experience_years: float = Field(ge=0, le=50)
    headline: Optional[str] = Field(default=None, max_length=200)
    tools: list[ToolIn] = []
    kpis: list[KpiIn] = []
    narrative: NarrativeIn = NarrativeIn()


class MarketerUpdate(BaseModel):
    """None 인 필드는 변경하지 않는다. tools/kpis/narrative 는 주면 통째로 교체."""
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=40)
    track_code: Optional[str] = Field(default=None, min_length=1, max_length=20)
    experience_years: Optional[float] = Field(default=None, ge=0, le=50)
    headline: Optional[str] = Field(default=None, max_length=200)
    tools: Optional[list[ToolIn]] = None
    kpis: Optional[list[KpiIn]] = None
    narrative: Optional[NarrativeIn] = None


class KpiCondition(BaseModel):
    kpi_code: str
    operator: Optional[Operator] = None   # None 이면 KPI 정의의 기본 연산자
    threshold: float


class ToolCondition(BaseModel):
    tool_name: str
    min_proficiency: int = Field(ge=1, le=5)
    funnel_stage: Optional[FunnelStage] = None


class JobCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    track_code: str
    min_experience_years: float = Field(default=0, ge=0, le=50)
    required_tags: list[str] = []
    description: Optional[str] = None
    kpi_reqs: list[KpiCondition] = []
    tool_reqs: list[ToolCondition] = []


class ReviewIn(BaseModel):
    marketer_id: int = Field(gt=0)
    reviewer: str = Field(min_length=1, max_length=40)
    job_id: Optional[int] = Field(default=None, gt=0)
    rating: int = Field(ge=1, le=5)
    stage: Literal["서류", "1차 면접", "2차 면접", "기타"] = "서류"
    comment: str = Field(min_length=1, max_length=2000)


class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    category: str = Field(default="기타", max_length=20)
    tracks: list[str] = []
