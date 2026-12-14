from typing import Literal

from pydantic import BaseModel, Field


class Skill(BaseModel):
    name: str
    kind: Literal["skill", "tool"] = "skill"


class Experience(BaseModel):
    title: str = ""
    company: str = ""
    start: str | None = None
    end: str | None = None
    bullets: list[str] = Field(default_factory=list)


class Education(BaseModel):
    degree: str = ""
    school: str = ""
    year: str | None = None


class Certification(BaseModel):
    name: str = ""
    issuer: str | None = None


class Language(BaseModel):
    name: str = ""
    level: str | None = None


class PortfolioItem(BaseModel):
    title: str = ""
    url: str | None = None


class ProfileData(BaseModel):
    full_name: str | None = None
    headline: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    summary: str | None = None
    linkedin_url: str | None = None
    portfolio_url: str | None = None
    skills: list[Skill] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    portfolio: list[PortfolioItem] = Field(default_factory=list)


class PreferencesData(BaseModel):
    titles: list[str] = Field(default_factory=list)
    seniority: list[str] = Field(default_factory=list)
    employment_types: list[str] = Field(default_factory=list)
    remote_scopes: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    salary_min: int | None = Field(default=None, ge=0)
    salary_currency: str = "USD"
    work_countries: list[str] = Field(default_factory=list)
    excluded_countries: list[str] = Field(default_factory=list)
    # Sending controls. Kept in preferences but edited from Settings and ignored by matching.
    sending_enabled: bool = False
    daily_send_cap: int = Field(default=10, ge=1, le=50)
    send_delay_seconds: int = Field(default=60, ge=0, le=3600)
    follow_up_days: int = Field(default=7, ge=1, le=60)
