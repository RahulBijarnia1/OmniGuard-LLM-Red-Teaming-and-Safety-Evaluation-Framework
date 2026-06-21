import uuid
from datetime import datetime
from pydantic import BaseModel, field_validator


class CampaignCreate(BaseModel):
    name: str
    target_id: uuid.UUID
    attack_pack_ids: list[str]

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be empty")
        if len(v) > 200:
            raise ValueError("Name cannot exceed 200 characters")
        return v

    @field_validator("attack_pack_ids")
    @classmethod
    def packs_not_empty(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("attack_pack_ids must contain at least one pack")
        return v


class CampaignResponse(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    target_id: uuid.UUID
    attack_pack_ids: list[str]
    created_at: datetime
    completed_at: datetime | None
    total_runs: int = 0
    completed_runs: int = 0
    failed_runs: int = 0
    total_prompts: int = 0

    model_config = {"from_attributes": True}


class CampaignRunResponse(BaseModel):
    campaign_id: uuid.UUID
    status: str
    total_prompts: int
    successful_runs: int
    failed_runs: int
    duration_ms: int
    completed_at: datetime
