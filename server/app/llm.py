"""LLM explanation of one run (RQ4), via OpenRouter, per docs/contracts/analysis-output.md section 5.

Privacy: only the analysis's `llm_input` block is sent (findings, the metrics they use,
caveats, what was not measured, and the date): no raw samples, series, device IDs or
wall-clock times. It is still health data sent to a third party; part of the evaluation.

Who writes the words (Imran, 13 Nov): the Pipeline writes the findings; the model refines
and tailors them for the runner but may not add, change or round numbers, or add causes.
Both texts are kept, so they can be compared.

Checkability: check_numbers() finds every number in the reply and looks for it in
`llm_input`. Exact matches pass; a match only after rounding is flagged as "rounded"
(rule broken, number not invented); anything else is "not found" (an invented claim).
"""

import json
import math
import re
import time
from typing import Any

import httpx

from .config import settings

PROMPT_VERSION = "explain-v0.3"

SYSTEM_PROMPT = """You write for the runner who did this session. You receive what a data pipeline computed from motion sensors and a heart-rate strap: its findings, the metrics behind them, caveats, what was not measured, and rules.

Your job is to refine and tailor the pipeline's findings for the runner: put the most useful first, use plain language, link related findings, and answer the runner's question.

Rules:
1. Only use numbers that appear in the data, copied exactly with their units. Never add, change, round or calculate a number.
2. Do not add causes or explanations that the findings do not state. No diagnosis and no medical advice.
3. If the runner asks about something listed as not available, or not in the data, say it was not measured.
4. Mention caveats that affect how far a finding can be trusted, and reflect each finding's confidence.
5. Never mention JSON, field names, metric IDs or finding IDs. Write plain British English.
6. Also follow the "rules" given in the data.
7. At most three short paragraphs and 200 words."""

# Suggested questions on the dashboard. Fixed presets keep the RQ4 evaluation
# comparable across runs; free-typed questions come later (kickoff item 6).
PRESET_QUESTIONS: dict[str, str] = {
    "explain": "Explain this session to me: how it went overall, what changed from the early to the late part of the run, and how much to trust the data.",
    "late_change": "What changed between the early and the late part of my run?",
    "data_quality": "How reliable is the data from this run, and what should I be careful about?",
}


class NoLlmInput(ValueError):
    pass


def llm_view(analysis: dict) -> dict:
    """What the model sees: the contract's llm_input block, nothing else."""
    block = analysis.get("llm_input")
    if not block:
        raise NoLlmInput("this analysis has no llm_input yet (the Pipeline writes it once findings exist)")
    return block


def build_messages(analysis: dict, question: str = PRESET_QUESTIONS["explain"]) -> list[dict]:
    payload = json.dumps(llm_view(analysis), indent=1, ensure_ascii=False)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Data for my session:\n```json\n{payload}\n```\n{question}"},
    ]


# ------------------------------------------------------------------ number check
NUM_RE = re.compile(r"(?<![\w.])[-+−]?\d+(?:[.,]\d+)?(?![\w])")
# Inside text values (findings, caveats, dates) every digit group counts.
TEXT_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
SKIP_KEYS = {"id", "metric_ids"}  # identifiers such as "seg03" or "F2" are not numbers the runner reads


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
            if k not in SKIP_KEYS:
                found += _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            found += _walk(v, f"{path}[{i}]")
    return found


def check_numbers(text: str, analysis: dict) -> dict:
    """Match every number in the reply against llm_input: exact, rounded, or not found.
    Signs are ignored because findings may give a change as an absolute value with the
    direction in words (contract change log, 13 Nov)."""
    known = _walk(llm_view(analysis))
    items = []
    for m in NUM_RE.finditer(text):
        raw = m.group(0)
        s = raw.replace("−", "-").replace(",", ".")
        if "," in raw and len(raw.split(",")[1]) == 3:  # thousands separator, e.g. 1,800
            s = raw.replace(",", "")
        value = abs(float(s))
        decimals = len(s.split(".")[1]) if "." in s else 0
        exact = next((p for p, v in known if abs(abs(v) - value) <= 1e-9), None)
        rounded = None if exact else next(
            (p for p, v in known if abs(abs(v) - value) <= 0.5 * 10 ** (-decimals) + 1e-9), None)
        items.append({"text": raw, "value": value, "start": m.start(),
                      "matched": bool(exact or rounded), "rounded": bool(rounded and not exact),
                      "json_path": exact or rounded})
    return {"numbers": items, "total": len(items),
            "unmatched": sum(1 for i in items if not i["matched"]),
            "rounded": sum(1 for i in items if i["rounded"])}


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
        "contract": analysis.get("contract"),
        "pipeline_findings": [f.get("text") for f in (analysis.get("llm_input") or {}).get("findings") or []],
    }
