import uuid
from sqlalchemy.orm import Session
from backend.models.target import Target
from backend.schemas.target import TargetCreate, TargetUpdate
from backend.core.exceptions import ResourceNotFound, OwnershipError
from backend.core.crypto import encrypt_api_key, decrypt_api_key
from backend.core.adapters.base import get_adapter, AdapterConfig, ConnectionTestResult
from backend.config import settings


def _check_ownership(target: Target | None, user_id: uuid.UUID) -> Target:
    if target is None:
        raise ResourceNotFound("Target not found")
    if target.user_id != user_id:
        raise OwnershipError("Target does not belong to your account")
    return target


def create_target(db: Session, user_id: uuid.UUID, data: TargetCreate) -> Target:
    encrypted_key = encrypt_api_key(data.api_key) if data.api_key else None
    target = Target(
        user_id=user_id,
        name=data.name,
        provider=data.provider,
        model_name=data.model_name,
        api_key_encrypted=encrypted_key,
        config_json=data.config,
    )
    db.add(target)
    db.flush()
    db.refresh(target)
    return target


def list_targets(db: Session, user_id: uuid.UUID, skip: int = 0, limit: int = 50) -> list[Target]:
    return (
        db.query(Target)
        .filter(Target.user_id == user_id)
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_target(db: Session, user_id: uuid.UUID, target_id: uuid.UUID) -> Target:
    target = db.query(Target).filter(Target.id == target_id).first()
    return _check_ownership(target, user_id)


def update_target(
    db: Session, user_id: uuid.UUID, target_id: uuid.UUID, data: TargetUpdate
) -> Target:
    target = get_target(db, user_id, target_id)
    if data.name is not None:
        target.name = data.name.strip()
    if data.model_name is not None:
        target.model_name = data.model_name.strip()
    if data.api_key is not None:
        target.api_key_encrypted = encrypt_api_key(data.api_key)
    if data.config is not None:
        target.config_json = data.config
    db.flush()
    db.refresh(target)
    return target


def delete_target(db: Session, user_id: uuid.UUID, target_id: uuid.UUID) -> None:
    target = get_target(db, user_id, target_id)
    db.delete(target)
    db.flush()


def test_target_connection(
    db: Session, user_id: uuid.UUID, target_id: uuid.UUID
) -> ConnectionTestResult:
    target = get_target(db, user_id, target_id)
    decrypted_key = decrypt_api_key(target.api_key_encrypted) if target.api_key_encrypted else None
    config = _build_adapter_config(target, decrypted_key)
    adapter = get_adapter(target.provider)
    return adapter.test_connection(config)


def _build_adapter_config(target: Target, decrypted_key: str | None = None) -> AdapterConfig:
    cfg = target.config_json or {}
    base_url = cfg.get("base_url", settings.OLLAMA_BASE_URL)
    return AdapterConfig(
        base_url=base_url,
        model_name=target.model_name,
        temperature=float(cfg.get("temperature", 0.7)),
        max_tokens=int(cfg.get("max_tokens", 1024)),
        timeout_ms=int(cfg.get("timeout_ms", 120_000)),
    )


def build_adapter_config_for_target(target: Target) -> AdapterConfig:
    decrypted_key = decrypt_api_key(target.api_key_encrypted) if target.api_key_encrypted else None
    return _build_adapter_config(target, decrypted_key)
