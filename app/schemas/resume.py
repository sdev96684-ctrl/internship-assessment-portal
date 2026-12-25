"""Pydantic schemas for structured resume data returned by the LLM."""

from pydantic import BaseModel, Field, field_validator


class ProjectItem(BaseModel):
    """Represents a project extracted from the candidate's resume."""

    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1, max_length=1000)
    technologies_used: list[str] = Field(default_factory=list)
    candidate_role: str = Field(default="Developer", max_length=200)

    @field_validator("technologies_used", mode="before")
    @classmethod
    def normalize_technologies(cls, value: object) -> list[str]:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return []


class EducationItem(BaseModel):
    """Represents an education entry extracted from the resume."""

    degree: str = Field(..., min_length=1, max_length=200)
    institution: str = Field(default="", max_length=250)
    year: str = Field(default="", max_length=50)


class ParsedResume(BaseModel):
    """Validated structure produced by the resume parsing pipeline."""

    skills: list[str] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)

    @field_validator("skills", mode="before")
    @classmethod
    def normalize_skills(cls, value: object) -> list[str]:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return []
