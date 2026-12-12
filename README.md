# Opening Bell — verified live chess commentary

Live Lichess TV games with a shared Stockfish eval bar and commentary where **every claim is a board or engine fact that a verifier can check**. If a sentence cannot be grounded, it never reaches the room.

The hard problem is not "generate commentary" (an f-string does that). It is **making an LLM say interesting things about a chess position without lying**. This repo is built around that.

## How it works

```mermaid
flowchart LR
  L[Lichess NDJSON stream] --> I[Ingest + room fan-out<br/>FastAPI / WebSocket]
  I -->|gRPC or in-process| A[Analysis service<br/>Stockfish pool + motif detector]
  A -->|eval, PV, motifs| C[Commentary composer]
  C -->|critical moments only| G[LLM: sees verified facts only]
  G --> V[Verifier: grounds every sentence in cited facts]
  V -->|pass| P[Publish]
  V -->|fail x2| D[Deterministic fact rendering]
  C -->|quiet moves| D
  D --> P
  P --> W[WebSocket: replay by seq on rejoin]
```

1. **Motifs** (`services/motifs.py`): deterministic facts from python-chess + Stockfish: fork, absolute pin (with pinner), discovered check, newly hanging pieces, capture/promotion/castling/mate, material swing, ECO opening (3,870 lines from lichess-org/chess-openings, CC0), move quality, best-move, eval band.
2. **Gate**: only critical moments (tactics, mistakes, new opening, mate, big captures) may call the LLM. Everything else gets a deterministic line.
3. **Generate**: the LLM sees only `{id, text}` facts and must return sentences that **cite fact ids**.
4. **Verify** (`services/verification.py`), fail-closed: squares, SAN moves, pieces, sides, numbers, ECO codes and names must appear in the *cited* facts; tactical/evaluative words need a cited fact with the matching tag; evaluation wording must agree with Stockfish's band; negations next to claims are rejected; every remaining word must come from the cited facts or a small neutral glue list (blocks vague colour like "upper hand").
5. **Retry once with the rejection reasons, then fall back** to a deterministic rendering of the facts. Nothing unverified is published.
6. **Cache** by (position, move, verdict): composed once, shared across viewers and games.

## Architecture decisions

| Decision | Why | Alternatives rejected | Breaks at / migration |
|---|---|---|---|
| Claims-first generation + verification | Verifying free prose with regex is unsound (v1 below). Verifying citations against structured facts is checkable. | Regex over prose (v1); LLM-as-judge (non-deterministic, costs a second call, same failure modes) | Verifier is lexical: see Limits |
| Engine pool + LRU keyed by FEN | v1 had one global lock (1 game max). N engines = N-way parallelism; repeated positions are free. | One engine + lock; `go infinite` + UCI streaming | CPU-bound: scale the engine tier horizontally |
| gRPC only at the engine boundary | Engine work is CPU-bound, stateless and independently scalable. That is a real service boundary; `ANALYSIS_GRPC_ADDR` unset = in-process, so the free single-container deploy still works | gRPC between everything (cargo cult); Celery/Redis queue (needs infra) | Add LB + autoscale on queue depth |
| WebSocket fan-out with `seq` replay | Rejoin gets missed events + commentary log | SSE (no chat), polling | Single process holds room state: next step is Redis streams/pub-sub so the web tier can scale out |
| Gate LLM to critical moments | 60% fewer LLM calls on the eval corpus; each line is about something that matters | Comment on every move | n/a |
| Play rooms on by default | Timed 2-player rooms (5+10, 10+10, 15+10, 30+10) share one invite link for the opponent and spectators. `ENABLE_PLAY_ROOMS=0` turns them off | Delete the play routes | n/a |

## Results (`python evals/run_eval.py`, reproducible, seeded)

Corpus: 410 moves from 7 games (two real Kasparov–Deep Blue 1997 games, a short 1979 game, and seeded skill-limited Stockfish self-play with mistakes), Stockfish 0.05s/move.

Gating: 164/410 moves (40%) are LLM-eligible; 60% of calls avoided.

| Verifier | catches hallucinated drafts | falsely rejects truthful drafts |
|---|---|---|
| v1: regex over prose (kept in `evals/legacy_verifier.py`) | 43.6% | 32.4% |
| v2 claims-first, without lexical grounding (ablation) | 94.0% | 0.0% |
| **v2 full** | **100.0%** | **0.0%** |

| hallucination type | n | v1 | v2 (no lexical) | v2 full |
|---|---|---|---|---|
| fabricated_opening | 385 | 1% | 100% | 100% |
| fake_cite | 410 | 1% | 100% | 100% |
| invented_consequence | 410 | 1% | 92% | 100% |
| invented_plan | 410 | 100% | 100% | 100% |
| invented_tactic | 410 | 100% | 100% | 100% |
| uncited | 410 | 1% | 100% | 100% |
| vague_judgement | 410 | 1% | 39% | 100% |
| wrong_eval | 391 | 100% | 100% | 100% |
| wrong_number | 35 | 0% | 100% | 100% |
| wrong_piece | 125 | 100% | 100% | 100% |
| wrong_quality | 410 | 100% | 100% | 100% |
| wrong_san | 317 | 1% | 100% | 100% |
| wrong_side | 410 | 43% | 100% | 100% |
| wrong_square | 208 | 60% | 100% | 100% |

Simulated LLM (hallucination probability 0.3), running the real gate/verify/retry/fallback code on 164 critical moves: **56 hallucinations would be published without the verifier, 0 with it**; first-draft pass rate 0.659, fallback rate 0.085.

### Read these numbers honestly
- The hallucinated drafts are **authored by me** to match the verifier's check categories, then made false by construction. 100% here means "the checks do what they say", **not** "100% of real LLM hallucinations are caught". The two *vague* categories were added precisely because they are outside the keyword lists; they only get caught thanks to lexical grounding (39% → 100%).
- The simulation uses a fake LLM. It validates the pipeline logic, not any model. Run `python evals/run_eval.py --live` with a real key to measure first-draft pass rate, retry rate, fallback rate and latency on the real model, then **read the rejected drafts**: that is where the verifier's real misses and over-rejections show up.
- Self-play positions are not human games. Gating rates will differ on real Lichess TV traffic.

## Limits (known, by design)
- The verifier checks **grounding**, not full semantics. A grounded sentence can still be misleading by emphasis or ordering. Strict lexical grounding trades prose richness for safety, so expect the LLM to be rejected often and the deterministic fallback to be common until the prompt and allowlist are tuned on live rejected drafts.
- Motif detectors are heuristics (no static exchange evaluation; "hanging" = attacked and undefended or attacked by a cheaper piece; forks ignore pins).
- Lichess TV has a stream delay; this is a spectator product, not a low-latency one.
- Room state is in process memory: one web instance. Restart loses commentary history.
- gRPC channel is plaintext: keep it on a private network or add mTLS.

## Run it
```bash
pip install -r requirements-dev.txt          # needs Stockfish on PATH or STOCKFISH_PATH
cp .env.example .env                          # add GROQ_API_KEY (optional)
uvicorn main:app --reload                     # http://localhost:8000
python -m pytest -q                           # 30 tests
python evals/run_eval.py                      # regenerates evals/results.json
```
Scaled topology: `docker compose up --build` (web + gRPC analysis worker). Operational counters at `/api/metrics` (LLM call rate, first-draft pass rate, fallback rate, cache hit rate, p50/p95 latency).

## Next steps that would matter
1. Live-model run + error analysis of rejected drafts; tune allowlist/prompt; publish the numbers.
2. Static exchange evaluation, skewers, trapped pieces, back-rank motifs.
3. Redis pub/sub for multi-instance fan-out; persist commentary log.
4. Human study: do viewers prefer verified AI lines over plain engine lines? That decides whether this is a product.
