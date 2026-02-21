"""Event ingestion endpoints"""
import json
import logging
from fastapi import APIRouter, HTTPException, Request, status
from starlette.responses import JSONResponse

from app.models.events import Event, IngestResponse, EventResult
from app.services.event_service import EventService

logger = logging.getLogger(__name__)
router = APIRouter()
event_service = EventService()


@router.post(
    "/events",
    response_model=IngestResponse,
    summary="Ingest events",
    description="Ingest a single event or batch of events. Returns per-event status."
)
async def ingest_events(request: Request):
    """
    Ingest feature usage events (single or batch).

    **Request Body:**
    - Single event: Event object
    - Batch: Array of Event objects (max 1000)

    **Response:**
    - Single event success: 201 Created
    - Batch (including partial success): 200 OK
    - accepted: Number of successfully ingested events
    - rejected: Number of failed events
    - results: Per-event status with error messages

    **Validation:**
    - timestamp: UTC ISO 8601, not in future, max 30 days old
    - user_id: Non-empty, max 256 chars (hashed before storage)
    - feature: Alphanumeric + underscore, max 128 chars
    - metadata: Max 50 keys, each key/value max 1024 chars

    **Batch Behavior:**
    - Invalid items are rejected individually
    - Valid items are accepted and persisted
    - Returns 200 OK with per-item results
    """
    try:
        # Parse raw JSON body
        try:
            body = await request.body()
            payload = json.loads(body)
        except json.JSONDecodeError as e:
            logger.warning(f"Malformed JSON: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Malformed JSON: {str(e)}"
            )

        # Determine if single event or batch
        is_single_event = isinstance(payload, dict)
        is_batch = isinstance(payload, list)

        if not is_single_event and not is_batch:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Payload must be a JSON object (single event) or array (batch)"
            )

        # Normalize to list
        raw_events = [payload] if is_single_event else payload

        # Validate batch size
        from app.config import settings
        if len(raw_events) > settings.MAX_BATCH_SIZE:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Batch size {len(raw_events)} exceeds maximum of {settings.MAX_BATCH_SIZE}"
            )

        # Validate each event individually
        validated_events = []
        validation_results = []

        for idx, raw_event in enumerate(raw_events):
            try:
                # Validate with Pydantic
                event = Event.model_validate(raw_event)
                validated_events.append(event)
                validation_results.append({
                    "index": idx,
                    "status": "valid",
                    "event": event
                })
            except Exception as e:
                # Extract concise error message
                error_msg = _extract_validation_error(e)
                validation_results.append({
                    "index": idx,
                    "status": "invalid",
                    "error": error_msg
                })
                logger.debug(f"Validation failed for event {idx}: {error_msg}")

        # For single event that failed validation, return 422
        if is_single_event and len(validated_events) == 0:
            error_msg = validation_results[0]["error"]
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=error_msg
            )

        # Ingest validated events
        if validated_events:
            response = await event_service.ingest_events(validated_events)
        else:
            # All events failed validation
            response = IngestResponse(
                accepted=0,
                rejected=len(raw_events),
                results=[
                    EventResult(index=r["index"], status="rejected", error=r["error"])
                    for r in validation_results if r["status"] == "invalid"
                ]
            )

        # Merge validation failures with service layer results
        if validated_events:
            # Map service results back to original indices
            final_results = []
            service_result_idx = 0

            for validation_result in validation_results:
                idx = validation_result["index"]
                if validation_result["status"] == "invalid":
                    # Validation failed
                    final_results.append(
                        EventResult(
                            index=idx,
                            status="rejected",
                            error=validation_result["error"]
                        )
                    )
                else:
                    # Use service layer result
                    if service_result_idx < len(response.results):
                        service_result = response.results[service_result_idx]
                        final_results.append(
                            EventResult(
                                index=idx,
                                status=service_result.status,
                                error=service_result.error
                            )
                        )
                        service_result_idx += 1

            response.results = final_results

            # Recalculate counts based on final merged results
            response.accepted = sum(1 for r in final_results if r.status == "accepted")
            response.rejected = sum(1 for r in final_results if r.status == "rejected")

        logger.info(
            f"Ingested events: {response.accepted} accepted, {response.rejected} rejected",
            extra={
                "accepted": response.accepted,
                "rejected": response.rejected,
                "is_batch": is_batch
            }
        )

        # Determine HTTP status code
        # 201 Created for single event success
        # 200 OK for batch requests (including partial success)
        if is_single_event and response.accepted == 1:
            return JSONResponse(
                status_code=status.HTTP_201_CREATED,
                content=response.model_dump()
            )

        # Batch or single event with failure - return 200 with results
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=response.model_dump()
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error ingesting events: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )


def _extract_validation_error(error: Exception) -> str:
    """
    Extract concise error message from Pydantic validation error.

    Returns a user-friendly error message with field name and reason.
    """
    from pydantic import ValidationError

    if isinstance(error, ValidationError):
        # Get first error
        errors = error.errors()
        if errors:
            err = errors[0]
            field = ".".join(str(loc) for loc in err["loc"]) if err.get("loc") else "value"
            msg = err.get("msg", "validation failed")
            # Clean up Pydantic's verbose messages
            if "Value error," in msg:
                msg = msg.replace("Value error,", "").strip()
            return f"{field}: {msg}"

    return str(error)
