"""Validated API input and the small, persistent per-file metadata schema."""

import re
import unicodedata
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FILE_ID_PATTERN = r"^[a-f0-9]{32}$"


def clean_label(value: str) -> str:
    return "".join(c for c in value if not unicodedata.category(c).startswith("C")).strip()


class JoinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=8, max_length=8, pattern=r"^[A-Z0-9]{8}$")
    display_name: str = Field(default="", max_length=40)

    @field_validator("display_name")
    @classmethod
    def normalize_label(cls, value: str) -> str:
        return clean_label(value)


class HostLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=200)


class FileRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=FILE_ID_PATTERN)
    stored_name: str = Field(pattern=FILE_ID_PATTERN)
    display_name: str = Field(min_length=1, max_length=180)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    sender_label: str = Field(max_length=40)
    content_type_claim: str = Field(max_length=120)
    uploaded_at: datetime
    status: Literal["ready"] = "ready"

    @field_validator("uploaded_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Timestamp must include a timezone")
        return value

    def public(self) -> dict:
        return self.model_dump(mode="json", exclude={"stored_name", "content_type_claim", "status"})


def valid_file_id(value: str) -> bool:
    return re.fullmatch(FILE_ID_PATTERN, value) is not None
