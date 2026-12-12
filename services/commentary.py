"""Commentary composition: motifs in, verified commentary out.

Pipeline per move:
  1. gate     - only critical moments (tactics, mistakes, new opening, mate...) may use the LLM;
  2. cache    - identical (position, move, verdict) is composed once and shared across games and viewers;
  3. generate - the LLM sees ONLY verified motif facts and must cite them by id;
  4. verify   - services/verification.py grounds every sentence in the cited motifs (retry once);
  5. fallback - otherwise a deterministic rendering of the motifs. Nothing unverified is ever published.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from collections import OrderedDict

import httpx

from . import metrics
from .motifs import Motif, is_critical
from .verification import MAX_SENTENCES, render_draft, verify_draft

GROQ_URL = os.getenv("LLM_URL", "https://api.groq.com/openai/v1/chat/completions")
CACHE_SIZE = int(os.getenv("COMMENTARY_CACHE_SIZE", "4096"))
_cache: "OrderedDict[str, dict]" = OrderedDict()
_SEM = asyncio.Semaphore(int(os.getenv("LLM_CONCURRENCY", "2")))  # cap bursts across games (provider TPM limits)

SYSTEM = (
    "You are a sharp, concise live chess commentator. You receive VERIFIED FACTS as JSON objects {id, text}. "
    "Write EXACTLY 1 or 2 short sentences (under 45 words in total): pick the 1-2 most dramatic facts, do not restate them all. RULES: every sentence must cite the ids of the facts it relies on; use only "
    "squares, moves, pieces, sides, numbers and tactical words that appear in the facts you cite; you may reorder, combine "
    "and vary wording but must not add anything new: no plans, intentions, strategy, evaluations, tactics or opening names "
    "that are not in a cited fact; no markup. Use ONLY words that appear in the cited facts plus neutral glue words "
    "(a, the, and, is, was, at once, now, also). No adjectives or adverbs of your own. Lead with the most dramatic true fact. "
    'Return JSON only: {"sentences":[{"text":"...","cites":["m1"]}]}.'
)
SCHEMA = {"name": "commentary", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["sentences"],
    "properties": {"sentences": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["text", "cites"],
        "properties": {"text": {"type": "string"}, "cites": {"type": "array", "items": {"type": "string"}}}}}}}}


def deterministic(motifs: list[Motif], limit: int = 3) -> dict:
    """Engine-fact rendering: the move first, then the highest-weight verified facts."""
    move = [m for m in motifs if m.kind == "move"]
    rest = [m for m in motifs if m.kind != "move"][: limit - len(move)]
    chosen = move + rest
    return {"sentences": [{"text": m.text, "cites": [m.id]} for m in chosen]}


def _result(draft: dict, motifs: list[Motif], source: str, note: str, checked: int, **extra) -> dict:
    by_id = {m.id: m for m in motifs}
    cited = list(dict.fromkeys(c for s in draft["sentences"] for c in s["cites"]))
    return {
        "commentary": render_draft(draft), "verified": True, "source": source, "verified_claims": checked,
        "verification_note": note, "claims": [{"id": c, "kind": by_id[c].kind} for c in cited],
        "motifs": [{"id": m.id, "kind": m.kind, "text": m.text} for m in motifs[:6]], **extra,
    }


async def _generate(client: httpx.AsyncClient, motifs: list[Motif], retry_reason: str) -> dict:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("no LLM key configured")
    facts = [{"id": m.id, "text": m.text} for m in motifs[:6]]
    user = "VERIFIED FACTS: " + json.dumps(facts, ensure_ascii=False)
    if retry_reason:
        user += "\nYour previous draft was rejected: " + retry_reason + "\nRewrite it strictly within the cited facts."
    payload = {
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), "temperature": 0.4, "reasoning_effort": "low",
        "max_completion_tokens": int(os.getenv("LLM_MAX_TOKENS", "800")),  # reasoning counts against this (400 was too low); high values also eat the TPM quota "response_format": {"type": "json_schema", "json_schema": SCHEMA},
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
    }
    max_wait = float(os.getenv("LLM_MAX_WAIT_SECONDS", "4"))  # live rooms: fall back to facts rather than commentate late
    async with _SEM:
        for _ in range(3):  # honour short rate limits (HTTP 429)
            resp = await client.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"}, json=payload, timeout=25)
            if resp.status_code != 429:
                break
            try:
                wait = float(resp.headers.get("retry-after", "3"))
            except ValueError:
                wait = 3.0
            if wait > max_wait:
                raise RuntimeError(f"LLM rate limited (retry after {wait:.0f}s)")
            await asyncio.sleep(max(wait, 1.0))
    if resp.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {resp.status_code}: {resp.text[:200]}")
    return json.loads(resp.json()["choices"][0]["message"]["content"])


async def compose(client: httpx.AsyncClient | None, motifs: list[Motif], cache_key: str | None = None) -> dict:
    metrics.inc("moves_total")
    started = time.perf_counter()
    critical = is_critical(motifs)

    if cache_key and cache_key in _cache:
        _cache.move_to_end(cache_key)
        metrics.inc("commentary_cache_hit")
        return {**_cache[cache_key], "cached": True}

    if not critical or client is None or not os.getenv("GROQ_API_KEY"):
        metrics.inc("llm_skipped_noncritical" if not critical else "llm_skipped_unconfigured")
        res = _result(deterministic(motifs), motifs, "engine", "Deterministic rendering of board and Stockfish facts.",
                      0, critical=critical, cached=False)
    else:
        metrics.inc("llm_calls")
        retry, res = "", None
        for attempt in range(2):
            metrics.inc("llm_attempts")
            t0 = time.perf_counter()
            try:
                draft = await _generate(client, motifs, retry)
                if isinstance(draft, dict) and isinstance(draft.get("sentences"), list):
                    draft["sentences"] = draft["sentences"][:MAX_SENTENCES]  # extra sentences are dropped, never published unverified
                metrics.observe("llm_ms", (time.perf_counter() - t0) * 1000)
                check = verify_draft(draft, motifs)
                if check.passed:
                    if attempt == 0:
                        metrics.inc("llm_first_pass")
                    metrics.inc("llm_published")
                    res = _result(draft, motifs, "llm", f"{check.checked_claims} fact citations grounded in board/Stockfish facts.",
                                  check.checked_claims, critical=True, cached=False, attempts=attempt + 1)
                    break
                metrics.inc("llm_rejected_drafts")
                metrics.REJECTS.append({"draft": render_draft(draft)[:300], "failures": check.failures[:4]})
                retry = "; ".join(check.failures)[:400]
            except Exception as exc:  # noqa: BLE001
                metrics.inc("llm_errors")
                metrics.RECENT_ERRORS.append(f"{type(exc).__name__}: {exc}"[:240])
                retry = str(exc)[:160]
        if res is None:
            metrics.inc("llm_fallback")
            res = _result(deterministic(motifs), motifs, "engine", "LLM draft failed verification; published verified facts instead.",
                          0, critical=True, cached=False, attempts=2)

    metrics.observe("commentary_ms", (time.perf_counter() - started) * 1000)
    if cache_key:
        _cache[cache_key] = res
        if len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return res