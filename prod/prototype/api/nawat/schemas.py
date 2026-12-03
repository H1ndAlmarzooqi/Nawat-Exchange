"""Request bodies of the API. Pydantic rejects anything outside these limits with HTTP 422."""

from typing import Literal

from pydantic import BaseModel, Field


class Login(BaseModel):
    email: str
    password: str


class NewInitiative(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    company: str | None = Field(default=None, max_length=100)  # the company planning it; None = group level


class Requirement(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    mandatory: bool = True


class NewVersion(BaseModel):
    sector: str = Field(default="", max_length=200)
    description: str = Field(min_length=10, max_length=4000)
    requirements: list[Requirement] = Field(min_length=1, max_length=30)
    example_id: str | None = None


class Brief(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    sector: str = Field(default="", max_length=200)
    description: str = Field(min_length=10, max_length=4000)


class NewAssessment(BaseModel):
    initiative_version_id: int
    profile_ids: list[str] = Field(min_length=1, max_length=8)


class LabelChange(BaseModel):
    label: Literal["reusable", "adaptable", "conflict", "unknown", "no_bearing"]
    reason: str = Field(min_length=3, max_length=500)


class VerdictChange(BaseModel):
    verdict: Literal["reuse", "adapt", "conflict", "unclear", "gap"]
    reason: str = Field(min_length=3, max_length=500)


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]
    content_hash: str
    reason: str | None = Field(default=None, max_length=1000)
