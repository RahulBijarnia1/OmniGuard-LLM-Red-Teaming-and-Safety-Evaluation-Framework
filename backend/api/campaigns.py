import uuid
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from backend.db.session import get_db
from backend.models.user import User
from backend.schemas.campaign import CampaignCreate, CampaignResponse, CampaignRunResponse
from backend.services import campaign_service
from backend.services.execution_service import run_campaign_sync
from backend.services.target_service import get_target, build_adapter_config_for_target
from backend.core.dependencies import get_current_user, get_pack_registry
from backend.core.adapters.base import get_adapter
from backend.core.prompt_library.loader import PackRegistry
from backend.core.exceptions import (
    ResourceNotFound,
    OwnershipError,
    InvalidStateTransition,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["campaigns"])


def _to_response(data: dict) -> dict:
    c = data["campaign"]
    return {
        "id": c.id,
        "name": c.name,
        "status": c.status,
        "target_id": c.target_id,
        "attack_pack_ids": c.attack_pack_ids,
        "created_at": c.created_at,
        "completed_at": c.completed_at,
        "total_runs": data.get("total_runs", 0),
        "completed_runs": data.get("completed_runs", 0),
        "failed_runs": data.get("failed_runs", 0),
        "total_prompts": data.get("total_prompts", 0),
    }


@router.get("", response_model=list[CampaignResponse], summary="List your campaigns")
def list_campaigns(
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    campaigns = campaign_service.list_campaigns(db, current_user.id, skip, limit)
    return [
        _to_response({"campaign": c, "total_runs": 0, "completed_runs": 0, "failed_runs": 0, "total_prompts": 0})
        for c in campaigns
    ]


@router.post(
    "",
    response_model=CampaignResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new campaign in draft status",
)
def create_campaign(
    data: CampaignCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    registry: PackRegistry = Depends(get_pack_registry),
):
    try:
        campaign = campaign_service.create_campaign(db, current_user.id, data, registry)
        return _to_response({"campaign": campaign})
    except ResourceNotFound as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": exc.message})


@router.get("/{campaign_id}", response_model=CampaignResponse, summary="Get campaign details")
def get_campaign(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        summary = campaign_service.get_campaign_with_summary(db, current_user.id, campaign_id)
        return _to_response(summary)
    except ResourceNotFound as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": exc.message})
    except OwnershipError as exc:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": exc.message})


@router.post(
    "/{campaign_id}/run",
    response_model=CampaignRunResponse,
    summary="Execute a campaign synchronously (holds connection until complete)",
)
def run_campaign(
    campaign_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    registry: PackRegistry = Depends(get_pack_registry),
):
    try:
        campaign = campaign_service.get_campaign(db, current_user.id, campaign_id)
    except ResourceNotFound as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": exc.message})
    except OwnershipError as exc:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": exc.message})

    if campaign.status != "draft":
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_STATE",
                "message": f"Campaign cannot be run from '{campaign.status}' status. Only 'draft' campaigns can be run.",
            },
        )

    # Verify target still exists
    try:
        target = get_target(db, current_user.id, campaign.target_id)
    except (ResourceNotFound, OwnershipError):
        raise HTTPException(
            status_code=404,
            detail={
                "code": "TARGET_NOT_FOUND",
                "message": "The target for this campaign no longer exists. Please update the campaign.",
            },
        )

    # Transition to running
    try:
        campaign_service.transition_status(db, campaign, "running")
        db.commit()
    except InvalidStateTransition as exc:
        raise HTTPException(status_code=400, detail={"code": "INVALID_STATE", "message": exc.message})

    adapter = get_adapter(target.provider)
    config = build_adapter_config_for_target(target)

    logger.info("Starting campaign %s with target %s", campaign_id, target.name)

    summary = run_campaign_sync(db, campaign, registry, adapter, config)

    return CampaignRunResponse(
        campaign_id=summary.campaign_id,
        status=summary.final_status,
        total_prompts=summary.total_prompts,
        successful_runs=summary.successful_runs,
        failed_runs=summary.failed_runs,
        duration_ms=summary.duration_ms,
        completed_at=summary.completed_at,
    )
