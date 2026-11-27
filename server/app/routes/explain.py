"""LLM explanations of a run (RQ4): create, list, rate."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import llm
from ..db import get_db, new_id, now, out

router = APIRouter()


class ExplainIn(BaseModel):
    question_id: str = "explain"


@router.get("/questions")
async def list_questions():
    """Suggested questions shown as chips on the run page."""
    return [{"id": k, "text": v} for k, v in llm.PRESET_QUESTIONS.items()]


@router.post("/runs/{run_id}/explanations")
async def create_explanation(run_id: str, body: ExplainIn | None = None):
    question_id = (body or ExplainIn()).question_id
    if question_id not in llm.PRESET_QUESTIONS:
        raise HTTPException(400, f"unknown question_id; use one of {sorted(llm.PRESET_QUESTIONS)}")
    db = get_db()
    run = await db.runs.find_one({"_id": run_id})
    if run is None:
        raise HTTPException(404, "run not found")
    if not run.get("analysis_id"):
        raise HTTPException(409, "run has no analysis yet")
    analysis = await db.analyses.find_one({"_id": run["analysis_id"]})
    try:
        result = await llm.explain(analysis["analysis"], question_id)
    except llm.LlmNotConfigured as e:
        raise HTTPException(503, str(e)) from e
    except llm.NoLlmInput as e:
        raise HTTPException(409, str(e)) from e
    except Exception as e:
        await db.explanations.insert_one({"_id": new_id("exp"), "run_id": run_id, "analysis_id": run["analysis_id"],
                                          "created_at": now(), "question_id": question_id, "error": str(e)[:1000]})
        raise HTTPException(502, f"LLM call failed: {e}") from e
    doc = {"_id": new_id("exp"), "run_id": run_id, "analysis_id": run["analysis_id"], "created_at": now(),
           "rating": None, **result}
    await db.explanations.insert_one(doc)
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
