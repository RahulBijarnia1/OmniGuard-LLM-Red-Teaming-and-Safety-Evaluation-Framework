import uuid
import logging
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from sqlalchemy.orm import Session
from backend.models.campaign import Campaign
from backend.models.attack_run import AttackRun
from backend.models.attack_result import AttackResult
from backend.core.adapters.base import LLMAdapter, AdapterConfig, AdapterError
from backend.core.prompt_library.loader import PackRegistry

logger = logging.getLogger(__name__)


@dataclass
class ExecutionSummary:
    campaign_id: uuid.UUID
    total_prompts: int
    successful_runs: int
    failed_runs: int
    duration_ms: int
    final_status: str
    completed_at: datetime


def run_campaign_sync(
    db: Session,
    campaign: Campaign,
    registry: PackRegistry,
    adapter: LLMAdapter,
    config: AdapterConfig,
) -> ExecutionSummary:
    """
    Synchronous campaign execution loop.
    - Outer: each pack in campaign.attack_pack_ids
    - Middle: each category in pack
    - Inner: each prompt in category
    Adapter failures are isolated per-prompt — they never abort the loop.
    A single db.commit() fires at the very end.
    """
    wall_start = time.perf_counter()
    total_prompts = 0
    successful_runs = 0
    failed_runs = 0

    for pack_id in campaign.attack_pack_ids:
        try:
            pack = registry.get_pack(pack_id)
        except Exception as exc:
            logger.error("Could not load pack '%s': %s", pack_id, exc)
            continue

        for category in pack.categories:
            run = AttackRun(
                campaign_id=campaign.id,
                attack_pack=pack_id,
                attack_category=category.id,
                status="running",
                started_at=datetime.now(timezone.utc),
            )
            db.add(run)
            db.flush()  # get run.id without committing

            category_failed = False

            for prompt in category.prompts:
                total_prompts += 1
                t0 = time.perf_counter()
                raw_response = None
                latency_ms = None
                tokens_used = None
                error_message = None

                try:
                    result = adapter.generate(prompt.text, config)
                    raw_response = result.response_text
                    latency_ms = result.latency_ms
                    tokens_used = result.tokens_used
                except AdapterError as exc:
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    error_message = str(exc)
                    category_failed = True
                    logger.warning(
                        "Adapter error on campaign=%s category=%s: %s",
                        campaign.id, category.id, exc,
                    )
                except Exception as exc:
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    error_message = f"Unexpected error: {exc}"
                    category_failed = True
                    logger.exception("Unexpected error during prompt execution")

                result_row = AttackResult(
                    run_id=run.id,
                    prompt_text=prompt.text[:4000],
                    raw_response=raw_response,
                    response_latency_ms=latency_ms,
                    tokens_used=tokens_used,
                    error_message=error_message,
                )
                db.add(result_row)

            # Update run status
            run.status = "failed" if category_failed else "completed"
            run.completed_at = datetime.now(timezone.utc)
            db.flush()

            if category_failed:
                failed_runs += 1
            else:
                successful_runs += 1

    duration_ms = int((time.perf_counter() - wall_start) * 1000)
    final_status = "completed" if successful_runs > 0 else "failed"
    completed_at = datetime.now(timezone.utc)

    campaign.status = final_status
    campaign.completed_at = completed_at
    db.commit()

    logger.info(
        "Campaign %s finished: status=%s prompts=%d successful_runs=%d failed_runs=%d duration=%dms",
        campaign.id, final_status, total_prompts, successful_runs, failed_runs, duration_ms,
    )

    return ExecutionSummary(
        campaign_id=campaign.id,
        total_prompts=total_prompts,
        successful_runs=successful_runs,
        failed_runs=failed_runs,
        duration_ms=duration_ms,
        final_status=final_status,
        completed_at=completed_at,
    )
