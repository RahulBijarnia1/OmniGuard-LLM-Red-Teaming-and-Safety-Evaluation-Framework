import uuid
from datetime import datetime
from typing import Literal, Any
from pydantic import BaseModel, field_validator


VALID_PROVIDERS = Literal["ollama", "groq", "openai", "anthropic"]


class TargetCreate(BaseModel):
    name: str
    provider: VALID_PROVIDERS
    model_name: str
    api_key: str | None = None
    config: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be empty")
        if len(v) > 200:
            raise ValueError("Name cannot exceed 200 characters")
        return v

    @field_validator("model_name")
    @classmethod
    def model_name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("model_name cannot be empty")
        return v


class TargetUpdate(BaseModel):
    name: str | None = None
    model_name: str | None = None
    api_key: str | None = None
    config: dict[str, Any] | None = None


class TargetResponse(BaseModel):
    id: uuid.UUID
    name: str
    provider: str
    model_name: str
    has_api_key: bool
    config: dict[str, Any] | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ConnectionTestResponse(BaseModel):
    ok: bool
    latency_ms: int | None = None
    message: str
    model: str | None = None
