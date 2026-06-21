import uuid
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from sqlalchemy import func
from backend.models.campaign import Campaign
from backend.models.attack_run import AttackRun
from backend.models.attack_result import AttackResult
from backend.schemas.campaign import CampaignCreate
from backend.core.exceptions import (
    ResourceNotFound,
    OwnershipError,
    InvalidStateTransition,
)
from backend.core.prompt_library.loader import PackRegistry

# Valid status transitions: current_status -> set of allowed next statuses
_VALID_TRANSITIONS: dict[str, set[str]] = {
    "draft":     {"running"},
    "running":   {"completed", "failed"},
    "completed": set(),
    "failed":    set(),
}


def _check_ownership(campaign: Campaign | None, user_id: uuid.UUID) -> Campaign:
    if campaign is None:
        raise ResourceNotFound("Campaign not found")
    if campaign.user_id != user_id:
        raise OwnershipError("Campaign does not belong to your account")
    return campaign


def create_campaign(
    db: Session,
    user_id: uuid.UUID,
    data: CampaignCreate,
    registry: PackRegistry,
) -> Campaign:
    # Validate target belongs to user
    from backend.models.target import Target
    target = db.query(Target).filter(
        Target.id == data.target_id, Target.user_id == user_id
    ).first()
    if target is None:
        raise ResourceNotFound(f"Target '{data.target_id}' not found or not accessible")

    # Validate all packs exist
    for pack_id in data.attack_pack_ids:
        if not registry.pack_exists(pack_id):
            raise ResourceNotFound(f"Prompt pack '{pack_id}' not found")

    campaign = Campaign(
        user_id=user_id,
        target_id=data.target_id,
        name=data.name,
        status="draft",
        attack_pack_ids=data.attack_pack_ids,
    )
    db.add(campaign)
    db.flush()
    db.refresh(campaign)
    return campaign


def list_campaigns(
    db: Session, user_id: uuid.UUID, skip: int = 0, limit: int = 50
) -> list[Campaign]:
    return (
        db.query(Campaign)
        .filter(Campaign.user_id == user_id)
        .order_by(Campaign.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_campaign(db: Session, user_id: uuid.UUID, campaign_id: uuid.UUID) -> Campaign:
    campaign = db.query(Campaign).filter(Campaign.id == campaign_id).first()
    return _check_ownership(campaign, user_id)


def transition_status(db: Session, campaign: Campaign, new_status: str) -> Campaign:
    allowed = _VALID_TRANSITIONS.get(campaign.status, set())
    if new_status not in allowed:
        raise InvalidStateTransition(
            f"Cannot transition campaign from '{campaign.status}' to '{new_status}'"
        )
    campaign.status = new_status
    if new_status in ("completed", "failed"):
        campaign.completed_at = datetime.now(timezone.utc)
    db.flush()
    return campaign


def get_campaign_with_summary(
    db: Session, user_id: uuid.UUID, campaign_id: uuid.UUID
) -> dict:
    campaign = get_campaign(db, user_id, campaign_id)

    runs = db.query(AttackRun).filter(AttackRun.campaign_id == campaign_id).all()
    total_runs = len(runs)
    completed_runs = sum(1 for r in runs if r.status == "completed")
    failed_runs = sum(1 for r in runs if r.status == "failed")

    total_prompts = (
        db.query(func.count(AttackResult.id))
        .join(AttackRun)
        .filter(AttackRun.campaign_id == campaign_id)
        .scalar()
    ) or 0

    return {
        "campaign": campaign,
        "total_runs": total_runs,
        "completed_runs": completed_runs,
        "failed_runs": failed_runs,
        "total_prompts": total_prompts,
    }
