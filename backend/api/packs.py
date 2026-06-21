import logging
from fastapi import APIRouter, Depends, HTTPException
from backend.models.user import User
from backend.schemas.pack import PackSummary, PackPreview, PromptPreview
from backend.core.dependencies import get_current_user, get_pack_registry
from backend.core.prompt_library.loader import PackRegistry
from backend.core.exceptions import PackNotFoundError

logger = logging.getLogger(__name__)
router = APIRouter(tags=["packs"])


@router.get("", response_model=list[PackSummary], summary="List all available attack packs")
def list_packs(
    registry: PackRegistry = Depends(get_pack_registry),
    current_user: User = Depends(get_current_user),
):
    return [
        PackSummary(
            id=pack.id,
            name=pack.name,
            version=pack.version,
            category_count=len(pack.categories),
            total_prompt_count=pack.total_prompt_count,
        )
        for pack in registry.list_packs()
    ]


@router.get("/{pack_id}/preview", response_model=PackPreview, summary="Preview prompts from a pack")
def preview_pack(
    pack_id: str,
    limit: int = 5,
    registry: PackRegistry = Depends(get_pack_registry),
    current_user: User = Depends(get_current_user),
):
    try:
        pack = registry.get_pack(pack_id)
    except PackNotFoundError as exc:
        raise HTTPException(status_code=404, detail={"code": "PACK_NOT_FOUND", "message": exc.message})

    previews: list[PromptPreview] = []
    for category in pack.categories:
        for prompt in category.prompts[:limit]:
            previews.append(
                PromptPreview(
                    category_id=category.id,
                    category_name=category.name,
                    prompt_text=prompt.text,
                )
            )
        if len(previews) >= limit * 2:
            break

    return PackPreview(id=pack.id, name=pack.name, prompts=previews[:limit])
