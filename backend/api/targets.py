import uuid
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from backend.db.session import get_db
from backend.models.user import User
from backend.schemas.target import (
    TargetCreate,
    TargetUpdate,
    TargetResponse,
    ConnectionTestResponse,
)
from backend.services import target_service
from backend.core.dependencies import get_current_user
from backend.core.exceptions import ResourceNotFound, OwnershipError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["targets"])


def _to_response(target) -> dict:
    return {
        "id": target.id,
        "name": target.name,
        "provider": target.provider,
        "model_name": target.model_name,
        "has_api_key": target.api_key_encrypted is not None,
        "config": target.config_json,
        "created_at": target.created_at,
    }


@router.get("", response_model=list[TargetResponse], summary="List your targets")
def list_targets(
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    targets = target_service.list_targets(db, current_user.id, skip, limit)
    return [_to_response(t) for t in targets]


@router.post(
    "",
    response_model=TargetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new LLM target",
)
def create_target(
    data: TargetCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    target = target_service.create_target(db, current_user.id, data)
    return _to_response(target)


@router.get("/{target_id}", response_model=TargetResponse, summary="Get a single target")
def get_target(
    target_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        target = target_service.get_target(db, current_user.id, target_id)
        return _to_response(target)
    except ResourceNotFound as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": exc.message})
    except OwnershipError as exc:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": exc.message})


@router.put("/{target_id}", response_model=TargetResponse, summary="Update a target")
def update_target(
    target_id: uuid.UUID,
    data: TargetUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        target = target_service.update_target(db, current_user.id, target_id, data)
        return _to_response(target)
    except ResourceNotFound as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": exc.message})
    except OwnershipError as exc:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": exc.message})


@router.delete("/{target_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a target")
def delete_target(
    target_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        target_service.delete_target(db, current_user.id, target_id)
    except ResourceNotFound as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": exc.message})
    except OwnershipError as exc:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": exc.message})


@router.post(
    "/{target_id}/test",
    response_model=ConnectionTestResponse,
    summary="Test connectivity to a registered target",
)
def test_target(
    target_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        result = target_service.test_target_connection(db, current_user.id, target_id)
        return ConnectionTestResponse(
            ok=result.ok,
            latency_ms=result.latency_ms,
            message=result.message,
            model=result.model,
        )
    except ResourceNotFound as exc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": exc.message})
    except OwnershipError as exc:
        raise HTTPException(status_code=403, detail={"code": "FORBIDDEN", "message": exc.message})
