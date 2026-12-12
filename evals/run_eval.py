"""Opening Bell evaluation harness.

  python evals/run_eval.py                  # offline: gating stats, verifier benchmark vs v1 baseline, simulated-LLM pipeline
  python evals/run_eval.py --live           # additionally call the real LLM (needs GROQ_API_KEY) on critical moves

Writes evals/results.json and prints a markdown report. Everything is seeded and reproducible given the same
Stockfish build (engine time budget changes evaluations slightly).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from evals.corpus import build_cases  # noqa: E402
from evals.legacy_verifier import verify_commentary as legacy_verify  # noqa: E402
from evals.mutators import MUTATORS, truthful_variants  # noqa: E402
from services import commentary, metrics  # noqa: E402
from services.motifs import is_critical  # noqa: E402
from services.verification import render_draft, verify_draft  # noqa: E402


def legacy_claims(a: dict) -> list[dict]:
    return [{"type": "move", "san": a["san"]}, {"type": "capture", "value": a["capture"]}, {"type": "check", "value": a["check"]},
            {"type": "mate", "value": a["mate"]}, {"type": "castling", "value": a["castling"]},
            {"type": "evaluation", "value": a["eval_band"]}, {"type": "quality", "value": a["quality"]},
            {"type": "best_move", "uci": a["best_uci"]}]


def legacy_passes(case: dict, draft: dict) -> bool:
    a = case["analysis"]
    r = legacy_verify(render_draft(draft), legacy_claims(a), board=case["board"], previous=case["prev"], move=case["move"],
                      facts={**a, "move_number": case["board"].fullmove_number})
    return r.passed


def gating_report(cases: list[dict]) -> dict:
    crit = [c for c in cases if is_critical(c["motifs"])]
    kinds = Counter(m.kind for c in cases for m in c["motifs"])
    return {"moves": len(cases), "critical_moves": len(crit), "critical_rate": round(len(crit) / len(cases), 3),
            "llm_calls_saved_by_gating": round(1 - len(crit) / len(cases), 3), "motif_kinds": dict(kinds.most_common())}


def verifier_benchmark(cases: list[dict], seed: int) -> dict:
    rng = random.Random(seed)
    truthful = {"n": 0, "v2_rejected": 0, "v1_rejected": 0, "v2_nolex_rejected": 0}
    bad: dict[str, dict] = defaultdict(lambda: {"n": 0, "v2_caught": 0, "v1_caught": 0, "v2_nolex_caught": 0})
    for case in cases:
        ms = case["motifs"]
        for d in truthful_variants(ms):
            truthful["n"] += 1
            truthful["v2_rejected"] += not verify_draft(d, ms).passed
            truthful["v2_nolex_rejected"] += not verify_draft(d, ms, strict_lexical=False).passed
            truthful["v1_rejected"] += not legacy_passes(case, d)
        for name, fn in MUTATORS.items():
            d = fn(rng, ms)
            if d is None:
                continue
            bad[name]["n"] += 1
            bad[name]["v2_caught"] += not verify_draft(d, ms).passed
            bad[name]["v2_nolex_caught"] += not verify_draft(d, ms, strict_lexical=False).passed
            bad[name]["v1_caught"] += not legacy_passes(case, d)
    total = sum(v["n"] for v in bad.values())
    return {
        "truthful_drafts": truthful["n"],
        "v2_false_reject_rate": round(truthful["v2_rejected"] / truthful["n"], 4),
        "v1_false_reject_rate": round(truthful["v1_rejected"] / truthful["n"], 4),
        "hallucinated_drafts": total,
        "v2_catch_rate": round(sum(v["v2_caught"] for v in bad.values()) / total, 4),
        "v1_catch_rate": round(sum(v["v1_caught"] for v in bad.values()) / total, 4),
        "v2_nolex_catch_rate": round(sum(v["v2_nolex_caught"] for v in bad.values()) / total, 4),
        "v2_nolex_false_reject_rate": round(truthful["v2_nolex_rejected"] / truthful["n"], 4),
        "by_mutator": {k: {"n": v["n"], "v2_catch": round(v["v2_caught"] / v["n"], 3), "v2_nolex_catch": round(v["v2_nolex_caught"] / v["n"], 3), "v1_catch": round(v["v1_caught"] / v["n"], 3)}
                       for k, v in sorted(bad.items())},
    }


async def simulated_pipeline(cases: list[dict], seed: int, p_hallucinate: float) -> dict:
    """Run the REAL compose() (gate, verify, retry, fallback) against a simulated LLM that hallucinates with prob p.
    Measures what reaches the room with and without the verifier. NOT a measurement of any real model."""
    rng = random.Random(seed)
    saved_key = os.environ.get("GROQ_API_KEY")
    os.environ["GROQ_API_KEY"] = "simulated"  # restored below: the live run must use the real key
    state = {"bad": False}
    original = commentary._generate
    current: dict = {}

    async def fake(client, motifs, retry_reason):
        usable = [(n, f) for n, f in MUTATORS.items()]
        rng.shuffle(usable)
        if rng.random() < p_hallucinate:
            for _, fn in usable:
                d = fn(rng, motifs)
                if d:
                    state["bad"] = True
                    return d
        state["bad"] = False
        return truthful_variants(motifs)[0]

    commentary._generate = fake
    commentary._cache.clear()
    metrics.reset()
    crit = [c for c in cases if is_critical(c["motifs"])]
    published_bad = raw_bad = n = 0
    first_bad = 0
    for c in crit:
        n += 1
        out = await commentary.compose(object(), c["motifs"], None)
        # ground truth of what was published: fallback is always truthful; llm output is bad only if verifier missed it
        if out["source"] == "llm" and state["bad"]:
            published_bad += 1
    commentary._generate = original
    if saved_key is None:
        os.environ.pop("GROQ_API_KEY", None)
    else:
        os.environ["GROQ_API_KEY"] = saved_key
    snap = metrics.snapshot()
    # without a verifier the first draft is published as-is: expected bad rate == p (measured empirically below)
    rng2 = random.Random(seed + 1)
    raw_bad = sum(rng2.random() < p_hallucinate for _ in crit)
    return {"assumed_llm_hallucination_rate": p_hallucinate, "critical_moves": n,
            "published_hallucinations_without_verifier": raw_bad, "published_hallucinations_with_verifier": published_bad,
            "first_draft_pass_rate": snap["rates"]["first_draft_pass_rate"], "fallback_rate": snap["rates"]["fallback_rate"],
            "rejected_drafts": snap["counters"].get("llm_rejected_drafts", 0)}


async def live_run(cases: list[dict], limit: int) -> dict:
    import httpx
    if not os.getenv("GROQ_API_KEY"):
        return {"skipped": "GROQ_API_KEY not set"}
    metrics.reset()
    commentary._cache.clear()
    crit = [c for c in cases if is_critical(c["motifs"])][:limit]
    published: list[str] = []
    async with httpx.AsyncClient() as client:
        try:  # preflight: surface auth/model/network errors immediately instead of 120 silent fallbacks
            await commentary._generate(client, crit[0]["motifs"], "")
        except Exception as exc:  # noqa: BLE001
            return {"aborted": f"LLM preflight failed: {type(exc).__name__}: {exc}"[:400],
                    "hint": "Check GROQ_API_KEY in .env (no quotes/spaces), GROQ_MODEL, and network access to api.groq.com."}
        metrics.reset()
        pace = float(os.getenv("LIVE_EVAL_PACE_SECONDS", "7"))  # stay under provider TPM limits (free tier: 8k tokens/min)
        os.environ.setdefault("LLM_MAX_WAIT_SECONDS", "30")  # eval measures the model, so wait out rate limits
        for c in crit:
            await asyncio.sleep(pace)
            out = await commentary.compose(client, c["motifs"], None)
            published.append(out["source"])
    snap = metrics.snapshot()
    return {"critical_moves_tested": len(crit), **snap["rates"], "latency_ms": snap["latency_ms"], "counters": snap["counters"],
            "recent_errors": snap["recent_errors"], "rejected_samples": snap["rejected_samples"][:12],
            "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")}


def markdown(r: dict) -> str:
    g, v, s = r["gating"], r["verifier"], r["simulated_pipeline"]
    lines = [f"### Opening Bell eval ({g['moves']} moves from {r['corpus']['games']} games, seed {r['seed']})", "",
             "**Gating**", f"- critical moments (LLM-eligible): {g['critical_moves']}/{g['moves']} = {g['critical_rate']:.1%}; "
             f"LLM calls avoided: {g['llm_calls_saved_by_gating']:.1%}", "",
             "**Verifier benchmark** (hallucinated drafts are false by construction)", "",
             "| | v1 (regex over prose) | v2 claims-first, no lexical grounding | v2 full |", "|---|---|---|---|",
             f"| catches hallucinated drafts | {v['v1_catch_rate']:.1%} | {v['v2_nolex_catch_rate']:.1%} | {v['v2_catch_rate']:.1%} |",
             f"| falsely rejects truthful drafts | {v['v1_false_reject_rate']:.1%} | {v['v2_nolex_false_reject_rate']:.1%} | {v['v2_false_reject_rate']:.1%} |", "",
             "| hallucination type | n | v1 catch | v2 (no lexical) | v2 full |", "|---|---|---|---|---|"]
    for k, x in v["by_mutator"].items():
        lines.append(f"| {k} | {x['n']} | {x['v1_catch']:.0%} | {x['v2_nolex_catch']:.0%} | {x['v2_catch']:.0%} |")
    lines += ["", f"**Simulated-LLM pipeline** (p(hallucinate)={s['assumed_llm_hallucination_rate']}; real gate/verify/retry/fallback code)",
              f"- hallucinations published without verifier: {s['published_hallucinations_without_verifier']}/{s['critical_moves']}",
              f"- hallucinations published with verifier: {s['published_hallucinations_with_verifier']}/{s['critical_moves']}",
              f"- first-draft pass rate {s['first_draft_pass_rate']}, fallback rate {s['fallback_rate']}"]
    if "live" in r:
        lines += ["", "**Live LLM**", f"```{json.dumps(r['live'], indent=1)}```"]
    return "\n".join(lines)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-cases", type=int, default=600)
    ap.add_argument("--engine-time", type=float, default=0.05)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--p", type=float, default=0.3, help="assumed LLM hallucination rate for the simulation")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--live-limit", type=int, default=60)
    args = ap.parse_args()
    t0 = time.time()
    cases = await build_cases(args.max_cases, args.engine_time)
    result = {"seed": args.seed, "corpus": {"games": len({c["game"] for c in cases}), "moves": len(cases), "engine_time_s": args.engine_time},
              "gating": gating_report(cases), "verifier": verifier_benchmark(cases, args.seed),
              "simulated_pipeline": await simulated_pipeline(cases, args.seed, args.p)}
    if args.live:
        result["live"] = await live_run(cases, args.live_limit)
    result["runtime_s"] = round(time.time() - t0, 1)
    (ROOT / "evals" / "results.json").write_text(json.dumps(result, indent=2))
    print(markdown(result))


if __name__ == "__main__":
    asyncio.run(main())