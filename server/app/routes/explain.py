"""LLM explanations of a run (RQ4): create, list, rate."""

import time
from collections import deque

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import llm
from ..config import settings
from ..db import get_db, now, out
from ..services import explain_run

router = APIRouter()


class ExplainIn(BaseModel):
    question_id: str = "overview"


_public_calls: deque[float] = deque()


def _public_question_allowed() -> bool:
    """At most PUBLIC_QUESTIONS_PER_HOUR model calls an hour from visitors without the key, across
    the whole server, so an open page cannot use up the OpenRouter allowance."""
    t = time.monotonic()
    while _public_calls and t - _public_calls[0] > 3600:
        _public_calls.popleft()
    if len(_public_calls) >= settings.public_questions_per_hour:
        return False
    _public_calls.append(t)
    return True


@router.get("/questions")
async def list_questions():
    """Suggested questions shown as chips on the run page."""
    return [{"id": k, "text": v} for k, v in llm.PRESET_QUESTIONS.items()]


@router.post("/runs/{run_id}/explanations")
async def create_explanation(run_id: str, request: Request, body: ExplainIn | None = None):
    from ..main import has_api_key

    question_id = (body or ExplainIn()).question_id
    if question_id not in llm.PRESET_QUESTIONS:
        raise HTTPException(400, f"unknown question_id; use one of {sorted(llm.PRESET_QUESTIONS)}")
    if settings.api_key and not has_api_key(request):
        # Visitors may ask follow-ups; (re)writing the stored overview stays with the key holder.
        if question_id == "overview":
            raise HTTPException(401, "API key required to regenerate the overview")
        if not _public_question_allowed():
            raise HTTPException(429, "Too many questions in the last hour; please try again later")
    if await get_db().runs.find_one({"_id": run_id}, {"_id": 1}) is None:
        raise HTTPException(404, "run not found")
    try:
        doc = await explain_run(run_id, question_id)
    except llm.LlmNotConfigured as e:
        raise HTTPException(503, str(e)) from e
    except llm.NoLlmInput as e:
        raise HTTPException(409, str(e)) from e
    except Exception as e:
        raise HTTPException(502, f"LLM call failed: {e}") from e
    return out(doc)

class RatingIn(BaseModel):
    usefulness: int = Field(ge=1, le=5, description="Runner's rating, 1 not useful to 5 very useful")
    accurate: bool | None = None
    comment: str | None = Field(default=None, max_length=1000)


@router.patch("/explanations/{exp_id}")
async def rate_explanation(exp_id: str, body: RatingIn):
    rating = {**body.model_dump(), "rated_at": now()}
    r = await get_db().explanations.update_one({"_id": exp_id}, {"$set": {"rating": rating}})
    if r.matched_count == 0:
        raise HTTPException(404, "explanation not found")
    return rating
