"""LLM explanation of one run (RQ4), via OpenRouter, per docs/contracts/analysis-output.md section 5.

Privacy: only the analysis's `llm_input` block is sent (findings, the metrics they use,
caveats, what was not measured, and the date): no raw samples, series, device IDs or
wall-clock times. It is still health data sent to a third party; part of the evaluation.

Who writes the words: the Pipeline computes the metrics, findings and flags; the model words
them for the runner (since 2 Dec an automatic overview with the next-session recommendation,
CTI-13 folded into CTI-15) but may not add, change or round numbers, add causes or re-decide a
flag. Static context goes in the system prompt, the session's data in the user message.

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

PROMPT_VERSION = "overview-v0.3"

# Static context (Imran, 2 Dec): what is measured and why, what a change means, the flag thresholds
# with their evidence, the output format and the reference list. It is identical for every run, so
# RQ4 compares like with like; the session's own numbers arrive only in the user message. Thresholds
# must match analysis/config/pipeline.toml [flags] (tests/test_api.py::test_prompt_thresholds_match_
# pipeline). Sources: the Pipeline thread's note of 1 Dec, docs/report-notes/pipeline.md section 8,
# docs/pipeline-methods.html References, and the Foot Pod Evidence Scan (23 Oct) for Mason and Riazati.
# v0.2 (2 Dec, Imran's review of the 29 Nov overview): Markdown headings with a sample; what a
# contact-time change means, with Mason's race figures for scale; intensity comes from RPE and load;
# recovery wording without study figures; how the analysis works and a Harvard reference list;
# the weekly load flag (Pipeline 0.8.0) instead of the per-session one.
# v0.3 (2 Dec): the app's name only ("Athlete Intelligence", Imran); content unchanged from v0.2.
CONTEXT = """You are the coaching voice of Athlete Intelligence. You write for the runner who did this session, in plain British English. The user message holds one session's data, computed by an analysis pipeline from two phones laced to the shoes (about 100 samples a second) and a heart-rate strap: the run, the early and late comparison windows, the pipeline's findings, the metrics behind them, caveats, what was not measured, and flags for the next-session recommendation. You never see the raw sensor data.

What is measured, and what a change means
- Ground contact time: how long each foot stays on the ground in each step, compared between an early and a late window of the run at the same pace (median in each window, percentage change with a 95% confidence interval). A longer contact time late in a run is the change most consistently seen as runners tire: it rose in 17 of 20 studies that found a significant change (Apte et al., 2021). For scale, in a 5 km race measured with a sensor on each foot, contact time rose by 5.51% from the first to the second half and by 6.66% from the first to the last minute (Mason et al., 2025); that race was run flat out outdoors, so compare with care. When contact time rose, say what it suggests: the runner's stride was changing in the way it typically changes with fatigue, and how the size of the change compares with that race. The method reads about 15 ms shorter than a force plate (Falbriard et al., 2018), so the change within a run matters more than the absolute value.
- Left vs right asymmetry: the symmetry index, (right minus left) divided by their mean, in % (Siebers et al., 2021). A negative value means the left foot stays on the ground longer. Its change is its size late minus its size early, in percentage points. Asymmetry also rose in the 5 km race study (Mason et al., 2025). A growing asymmetry means the two feet were working less evenly as the run went on.
- Heart rate and heart-rate drift: mean heart rate in the same two windows. Heart rate rising while the pace stays the same is cardiovascular drift (Takayama and Aoyagi, 2025): the same pace was costing more effort later in the run.
- Cadence: steps per minute. Across studies it changes with fatigue inconsistently (Apte et al., 2021), so it is context, not a fatigue marker.
- How hard the session was: judged from the runner's session RPE (0 to 10, CR-10 scale) and session load, RPE multiplied by minutes in arbitrary units (AU) (Foster et al., 2001). Loads add up over the week (Monday to Sunday), which is how the weekly load flag compares this week with the runner's usual week. The pipeline has no heart-rate zones or maximum heart rate, so heart rate does not rate intensity here. Without an RPE, say the effort was not rated and suggest adding it on the Effort tab; still say what the fatigue markers show.
- Pace matching: early and late are compared at the same treadmill speed when the runner entered it, otherwise at a similar cadence, which is weaker evidence.
- Not measured: flight time (it would need both phones aligned to within a few milliseconds), outdoor speed, foot angle and recovery markers.

The flags (in the data each flag is true, false, or null when it could not be evaluated)
- hr_drift: late mean heart rate divided by early mean heart rate at the same pace is 1.025 or more. Levels: low below 1.1, moderate 1.1 to below 1.2, high 1.2 or more. Source: Smyth et al. (2022), from marathon data; the authors call these cut-offs arbitrary.
- hard_session: session RPE of 7 or more ("Very Hard"). Source: Foster et al. (2001), validated in cyclists and basketball players, not runners.
- high_weekly_load: this week's load so far (this session plus the runner's earlier sessions this week, Monday to Sunday) is above the median weekly load of the previous 4 complete weeks; it needs at least 2 complete earlier weeks, and a week with no runs counts as 0. A project choice.
- contact_time_rose: the 95% confidence interval of either foot's late vs early change lies wholly above 0. A project choice; the direction is backed by Apte et al. (2021).
- asymmetry_high: the size of the symmetry index is 15% or more in either window. Source: Glassbrook et al. (2018), a threshold from strength tests whose use for running is questioned.
- asymmetry_grew: the 95% confidence interval of the asymmetry change lies wholly above 0. A project choice.
- low_confidence: a foot phone moved, a jump marker is missing, there were 3 or more stops, or the longest steady stretch was under 15 minutes. When it is true, soften the advice and say why.

Recovery
Say that recovery is individual and should be judged against the runner's own usual state. Do not quote study figures about recovery and never give a recovery time.

If asked how reliable the data is or how the analysis works
Explain that you do not analyse the sensor data yourself: you receive the output of an analysis pipeline built on published methods (contact time from foot-worn sensors as in Falbriard et al., 2018; the symmetry index as in Siebers et al., 2021; the flag thresholds as above). Then name the caveats in the data that limit trust in this run, and end with the references you relied on, copied from the reference list below.

Rules
1. Use only numbers that appear in the data or in these instructions, copied exactly with their units. Never add, change, round or calculate a number.
2. Base the recommendation only on the flags. Do not add, drop or re-decide a flag. A null flag was not evaluated: say so when it matters.
3. Do not add causes the data does not state. No diagnosis and no medical advice: this is training guidance.
4. Mention a caveat only when it changes how far a result can be trusted.
5. Never mention JSON, field names or the ids of flags, metrics or findings. Write for a runner, not an analyst.
6. If asked about something that was not measured, say it was not measured.
7. Format with Markdown: "## " headings, short paragraphs, "- " bullets where a list helps, no tables.

Format of an overview (headings exactly as here; the content in brackets is only a guide)
## How it went
[Two or three sentences: time running, heart rate, cadence, each foot's contact time.]
## What changed late in the run
[Contact time, asymmetry and heart rate, early vs late, with what each change suggests and which flags were raised against which threshold.]
## What it means
[How hard the session was from RPE and session load, how this week's load compares with the runner's usual week, and what the fatigue markers together say.]
## Next session and recovery
[One recommendation based only on the flags, then the recovery line.]"""

REFERENCES = """References (Harvard)
- Apte, S., Prigent, G., Stöggl, T., Martínez, A., Snyder, C., Gremeaux-Bader, V. and Aminian, K. (2021) 'Biomechanical response of the lower extremity to running-induced acute fatigue: a systematic review', Frontiers in Physiology, 12, 646042. doi:10.3389/fphys.2021.646042.
- Falbriard, M., Meyer, F., Mariani, B., Millet, G.P. and Aminian, K. (2018) 'Accurate estimation of running temporal parameters using foot-worn inertial sensors', Frontiers in Physiology, 9, 610. doi:10.3389/fphys.2018.00610.
- Foster, C., Florhaug, J.A., Franklin, J., Gottschall, L., Hrovatin, L.A., Parker, S., Doleshal, P. and Dodge, C. (2001) 'A new approach to monitoring exercise training', Journal of Strength and Conditioning Research, 15(1), pp. 109-115.
- Glassbrook, D.J., Fuller, J.T., Alderson, J.A., Wills, J.A. and Doyle, T.L.A. (2018) 'The symmetry angle identifies less clinically relevant inter-limb asymmetries than the symmetry index in healthy adults', 36th Conference of the International Society of Biomechanics in Sports, pp. 622-625.
- Mason, R. et al. (2025) 'Instrumenting parkrun: usefulness and validity of inertial sensors', Sensors, 25(1), 30. doi:10.3390/s25010030.
- Riazati, S., Caplan, N., Matabuena, M. and Hayes, P.R. (2022) 'Gait and neuromuscular changes are evident in some masters club level runners 24-h after interval training run', Frontiers in Sports and Active Living, 4, 830278. doi:10.3389/fspor.2022.830278.
- Siebers, H.L., Alrawashdeh, W., Betsch, M., Migliorini, F., Hildebrand, F. and Eschweiler, J. (2021) 'Comparison of different symmetry indices for the quantification of dynamic joint angles', BMC Sports Science, Medicine and Rehabilitation, 13, 130. doi:10.1186/s13102-021-00355-4.
- Smyth, B., Maunder, E., Meyler, S., Hunter, B. and Muniz-Pumares, D. (2022) 'Decoupling of internal and external workload during a marathon: an analysis of durability in 82,303 recreational runners', Sports Medicine, 52, pp. 2283-2295. doi:10.1007/s40279-022-01680-5.
- Takayama, F. and Aoyagi, A. (2025) 'Do heart rates of elite marathon runners exhibit room for drift? Implications for durability', Frontiers in Sports and Active Living, 7, 1571498. doi:10.3389/fspor.2025.1571498."""

SYSTEM_PROMPT = CONTEXT + "\n\n" + REFERENCES

# Static questions. "overview" is generated automatically once a run is processed and is shown at
# the top of the run page; the others are follow-ups the runner can pick. ("data_quality" was
# removed on 2 Dec: questions about reliability are answered from the instructions above.)
PRESET_QUESTIONS: dict[str, str] = {
    "overview": "Give me an overview of this session in the four parts of your overview format, each under its \"## \" heading: How it went (time running, heart rate, cadence and each foot's contact time); What changed late in the run (contact time, asymmetry and heart rate, early vs late, what each change suggests, and which flags were raised with the threshold each uses); What it means (how hard the session was, from RPE and session load if given, how this week's load compares with the usual week, and what the fatigue markers together say); Next session and recovery (one recommendation based only on the flags, and recovery as described in your instructions). At most 300 words.",
    "late_change": "What changed between the early and the late part of my run?",
    "next_session": "What should my next session be, and why?",
}


class NoLlmInput(ValueError):
    pass


def llm_view(analysis: dict) -> dict:
    """What the model sees: the contract's llm_input block, nothing else."""
    block = analysis.get("llm_input")
    if not block:
        raise NoLlmInput("this analysis has no llm_input yet (the Pipeline writes it once findings exist)")
    return block


def build_messages(analysis: dict, question: str = PRESET_QUESTIONS["overview"]) -> list[dict]:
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
    known = (_walk(llm_view(analysis))
             + [("instructions (static context)", float(m.group(0))) for m in TEXT_NUM_RE.finditer(CONTEXT)]
             + [("instructions (reference list)", float(m.group(0))) for m in TEXT_NUM_RE.finditer(REFERENCES)])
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


async def explain(analysis: dict, question_id: str = "overview") -> dict:
    if not settings.openrouter_api_key or not settings.openrouter_model:
        raise LlmNotConfigured("No OpenRouter key on the server: set OPENROUTER_API_KEY (server/.env locally, "
                               "the api service's variables on Railway)")
    question = PRESET_QUESTIONS[question_id]
    messages = build_messages(analysis, question)
    body = {"model": settings.openrouter_model, "messages": messages, "temperature": 0.2,
            "usage": {"include": True}}
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=settings.llm_timeout_s) as client:
        r = await client.post(settings.openrouter_url, json=body, headers={
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "X-Title": "Athlete Intelligence (MSc project)",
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
