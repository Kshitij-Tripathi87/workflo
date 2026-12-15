"""Input contracts for the single-operator development preview."""

from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator
from workflo_schema.dev_check import validate_revision


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Project(Input):
    name: str = Field(min_length=1, max_length=80)
    repository: str = Field(pattern=r"^[a-f0-9]{64}$")
    archived: bool = False


class Policy(Input):
    project: UUID
    paths: list[str] = Field(min_length=1, max_length=8)
    limit_kib: Literal[64, 256, 1024] = 256
    profile: Literal["manifest-v1"] = "manifest-v1"

    @field_validator("paths")
    @classmethod
    def files(cls, paths):
        import re

        if len(set(paths)) != len(paths) or any(
            not re.fullmatch(r"(?:[\w-]+/){0,8}[\w.-]+\.(json|toml)", p, re.ASCII)
            or len(p) > 180
            for p in paths
        ):
            raise ValueError("Use unique relative JSON or TOML paths")
        return paths


class Admission(Input):
    project: UUID
    commit: str
    policy: str = Field(pattern=r"^[a-f0-9]{64}$")
    key: UUID
    consent: bool = False
    _full_sha = field_validator("commit")(validate_revision)


class Plan(Input):
    first: Literal["json", "toml"]
