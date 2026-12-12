import chess
import pytest

from services import commentary, metrics
from services import motifs as M


def case(fen, uci, cp=0, **kw):
    prev = chess.Board(fen)
    mv = prev.parse_uci(uci)
    b = prev.copy()
    b.push(mv)
    return M.detect(prev, mv, b, {"eval_cp": cp, **kw.pop("an", {})}, **kw)


FORK = ("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7")
QUIET = ("4k3/8/8/8/8/8/P7/4K3 w - - 0 1", "a2a3")


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    commentary._cache.clear()
    metrics.COUNTERS.clear()
    monkeypatch.setenv("GROQ_API_KEY", "test")


@pytest.mark.asyncio
async def test_quiet_move_skips_llm(monkeypatch):
    async def boom(*a):
        raise AssertionError("LLM must not be called")
    monkeypatch.setattr(commentary, "_generate", boom)
    out = await commentary.compose(object(), case(*QUIET), None)
    assert out["source"] == "engine" and out["verified"] and metrics.COUNTERS["llm_skipped_noncritical"] == 1


@pytest.mark.asyncio
async def test_good_draft_published(monkeypatch):
    ms = case(*FORK)
    fork = next(m for m in ms if m.kind == "fork")

    async def good(c, m, r):
        return {"sentences": [{"text": fork.text, "cites": [fork.id]}]}
    monkeypatch.setattr(commentary, "_generate", good)
    out = await commentary.compose(object(), ms, None)
    assert out["source"] == "llm" and out["attempts"] == 1 and metrics.COUNTERS["llm_first_pass"] == 1


@pytest.mark.asyncio
async def test_bad_then_good_retries(monkeypatch):
    ms = case(*FORK)
    fork = next(m for m in ms if m.kind == "fork")
    calls = []

    async def flaky(c, m, r):
        calls.append(r)
        if len(calls) == 1:
            return {"sentences": [{"text": "The queen on h1 is trapped.", "cites": [fork.id]}]}
        return {"sentences": [{"text": fork.text, "cites": [fork.id]}]}
    monkeypatch.setattr(commentary, "_generate", flaky)
    out = await commentary.compose(object(), ms, None)
    assert out["source"] == "llm" and out["attempts"] == 2 and calls[1]  # retry carries the rejection reasons


@pytest.mark.asyncio
async def test_two_bad_drafts_fall_back_to_facts(monkeypatch):
    ms = case(*FORK)

    async def bad(c, m, r):
        return {"sentences": [{"text": "Black is crushed by a brilliant plan.", "cites": [ms[0].id]}]}
    monkeypatch.setattr(commentary, "_generate", bad)
    out = await commentary.compose(object(), ms, None)
    assert out["source"] == "engine" and metrics.COUNTERS["llm_fallback"] == 1 and "brilliant" not in out["commentary"]


@pytest.mark.asyncio
async def test_llm_error_falls_back_and_cache_shares(monkeypatch):
    ms = case(*FORK)

    async def err(c, m, r):
        raise RuntimeError("503")
    monkeypatch.setattr(commentary, "_generate", err)
    first = await commentary.compose(object(), ms, "k1")
    second = await commentary.compose(object(), ms, "k1")
    assert first["source"] == "engine" and second["cached"] and metrics.COUNTERS["commentary_cache_hit"] == 1
