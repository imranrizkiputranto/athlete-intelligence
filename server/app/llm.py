"""LLM explanation of one run's analysis JSON (RQ4), via OpenRouter.

Privacy: only the analysis JSON is sent (computed metrics, no raw IMU or
heart-rate samples), and the time-series arrays are removed first. It is still
health data sent to a third party; this is part of the RQ4/RQ5 evaluation.

Checkability: the prompt tells the model to quote numbers exactly as they appear
in the JSON. check_numbers() then finds every number in the reply and looks for
it in the JSON (allowing rounding to the decimals the reply used). Unmatched
numbers are candidate errors for the RQ4 error rate; a human still reviews.
"""

import json
import math
import re
import time
from typing import Any

import httpx

from .config import settings

PROMPT_VERSION = "explain-v0.2"

SYSTEM_PROMPT = """You explain one running session to the runner who ran it, using only the JSON you are given.
The JSON holds metrics computed from foot-mounted motion sensors and a heart-rate strap.

Rules:
1. Every number you write must appear in the JSON. Copy it exactly as written there, with its unit.
2. Do not calculate new numbers (no new differences, ratios or percentages). If the JSON gives a change, you may quote it.
3. If something the runner might expect is not in the JSON, say it was not measured. Never guess.
4. Mention any data-quality notes in the JSON that affect how much to trust a metric.
5. No medical advice and no diagnosis. Plain British English, friendly and concise.
6. Answer the runner's question directly, in at most three short paragraphs and 200 words."""

# Suggested questions on the dashboard. Fixed presets keep the RQ4 evaluation
# comparable across runs; free-typed questions come later (kickoff item 6).
PRESET_QUESTIONS: dict[str, str] = {
    "explain": "Explain this session to me: how it went overall, what changed from the early to the late part of the run, and how much to trust the data.",
    "late_change": "What changed between the early and the late part of my run?",
    "data_quality": "How reliable is the data from this run, and what should I be careful about?",
}


def llm_view(analysis: dict) -> dict:
    """What the model sees: the analysis without the large time-series arrays."""
    return {k: v for k, v in analysis.items() if k not in ("series",)}


def build_messages(analysis: dict, question: str = PRESET_QUESTIONS["explain"]) -> list[dict]:
    payload = json.dumps(llm_view(analysis), indent=1, ensure_ascii=False)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Analysis JSON for my run:\n```json\n{payload}\n```\n{question}"},
    ]


# ------------------------------------------------------------------ number check
NUM_RE = re.compile(r"(?<![\w.])[-+−]?\d+(?:[.,]\d+)?(?![\w])")
# Inside JSON text values (dates, times, notes) every digit group counts, e.g.
# "2026-11-14T08:31:02Z" gives 2026, 11, 14, 08, 31, 02.
TEXT_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _walk(obj: Any, path: str = "") -> list[tuple[str, float]]:
    found: list[tuple[str, float]] = []
    if isinstance(obj, bool) or obj is None:
        return found
    if isinstance(obj, str):
        found += [(f"{path} (text)", float(m.group(0))) for m in TEXT_NUM_RE.finditer(obj)]
    elif isinstance(obj, (int, float)):
        if math.isfinite(obj):
            found.append((path, float(obj)))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            found += _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found += _walk(v, f"{path}[{i}]")
    return found


def check_numbers(text: str, analysis: dict) -> dict:
    """Match every number in the explanation against numbers in the JSON the model saw."""
    known = _walk(llm_view(analysis))
    items = []
    for m in NUM_RE.finditer(text):
        raw = m.group(0)
        s = raw.replace("−", "-").replace(",", ".")
        if "," in raw and len(raw.split(",")[1]) == 3:  # thousands separator, e.g. 1,800
            s = raw.replace(",", "")
        value = float(s)
        decimals = len(s.split(".")[1]) if "." in s else 0
        tol = 0.5 * 10 ** (-decimals) + 1e-9
        match = next((p for p, v in known if abs(v - value) <= tol or abs(abs(v) - abs(value)) <= tol), None)
        items.append({"text": raw, "value": value, "start": m.start(), "matched": match is not None,
                      "json_path": match})
    unmatched = sum(1 for i in items if not i["matched"])
    return {"numbers": items, "total": len(items), "unmatched": unmatched}


# ------------------------------------------------------------------ OpenRouter call
class LlmNotConfigured(RuntimeError):
    pass


async def explain(analysis: dict, question_id: str = "explain") -> dict:
    if not settings.openrouter_api_key or not settings.openrouter_model:
        raise LlmNotConfigured("Set OPENROUTER_API_KEY and OPENROUTER_MODEL in server/.env")
    question = PRESET_QUESTIONS[question_id]
    messages = build_messages(analysis, question)
    body = {"model": settings.openrouter_model, "messages": messages, "temperature": 0.2,
            "usage": {"include": True}}
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=settings.llm_timeout_s) as client:
        r = await client.post(settings.openrouter_url, json=body, headers={
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "X-Title": "Running Pod (MSc project)",
        })
    latency_ms = round((time.perf_counter() - t0) * 1000)
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"raw": r.text}
    if r.status_code != 200 or "choices" not in data:
        raise RuntimeError(f"OpenRouter {r.status_code}: {json.dumps(data)[:500]}")
    text = data["choices"][0]["message"].get("content") or ""
    usage = data.get("usage") or {}
    return {
        "provider": "openrouter",
        "model_requested": settings.openrouter_model,
        "model": data.get("model"),
        "response_id": data.get("id"),
        "prompt_version": PROMPT_VERSION,
        "question_id": question_id,
        "question": question,
        "request": {"messages": messages, "temperature": body["temperature"]},
        "text": text,
        "usage": usage,
        "cost_usd": usage.get("cost", 0.0),
        "latency_ms": latency_ms,
        "number_check": check_numbers(text, analysis),
    }
