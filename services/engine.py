"""Stockfish engine pool.

Each engine is a separate UCI process owned by exactly one in-flight analysis at a time (asyncio.Queue
hand-out), so N engines give N-way parallelism instead of the single global lock of v1. Results are
memoised in an LRU keyed by (fen, time budget): rejoining viewers, repeated positions and shared
openings never re-hit the CPU.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import time
from collections import OrderedDict
from pathlib import Path

import chess
import chess.engine

ROOT = Path(__file__).resolve().parent.parent
_pool: asyncio.Queue | None = None
_engines: list[chess.engine.SimpleEngine] = []
_engine_error: str | None = None
_cache: "OrderedDict[tuple[str, int], dict]" = OrderedDict()
CACHE_SIZE = int(os.getenv("ENGINE_CACHE_SIZE", "4096"))
_stats = {"hits": 0, "misses": 0}


def find_engine() -> str | None:
    configured = os.getenv("STOCKFISH_PATH")
    if configured and Path(configured).is_file():
        return configured
    local = ROOT / ".local-engine"
    if local.exists():
        found = next(local.rglob("stockfish*.exe"), None) or next((p for p in local.rglob("stockfish") if p.is_file()), None)
        if found:
            return str(found)
    return shutil.which("stockfish") or shutil.which("stockfish.exe") or ("/usr/games/stockfish" if Path("/usr/games/stockfish").is_file() else None)


def pool_size() -> int:
    return max(1, min(8, int(os.getenv("ENGINE_POOL_SIZE", "1"))))


def _open_sync(path: str) -> chess.engine.SimpleEngine:
    return chess.engine.SimpleEngine.popen_uci(path, timeout=20)


async def start_engine() -> bool:
    global _pool, _engine_error
    if _pool is not None:
        return True
    path = find_engine()
    if not path:
        _engine_error = "Stockfish not found. Set STOCKFISH_PATH."
        return False
    try:
        if os.name == "nt":  # selector loop cannot spawn subprocesses on Windows
            asyncio.set_event_loop_policy(chess.engine.EventLoopPolicy())
        threads = max(1, min(4, int(os.getenv("ENGINE_THREADS", "1"))))
        hash_mb = int(os.getenv("ENGINE_HASH_MB", "64"))
        queue: asyncio.Queue = asyncio.Queue()
        for _ in range(pool_size()):
            eng = await asyncio.to_thread(_open_sync, path)
            await asyncio.to_thread(eng.configure, {"Threads": threads, "Hash": hash_mb})
            _engines.append(eng)
            queue.put_nowait(eng)
        _pool, _engine_error = queue, None
        return True
    except Exception as exc:  # noqa: BLE001
        _engine_error = f"Stockfish could not start ({type(exc).__name__}): {exc!r}"
        await stop_engine()
        return False


async def stop_engine() -> None:
    global _pool
    engines, _engines[:] = list(_engines), []
    _pool = None
    for eng in engines:
        try:
            await asyncio.to_thread(eng.quit)
        except Exception:  # noqa: BLE001
            pass


def engine_status() -> dict:
    return {"ready": _pool is not None, "path": find_engine(), "error": _engine_error, "pool_size": len(_engines),
            "cache_entries": len(_cache), "cache_hits": _stats["hits"], "cache_misses": _stats["misses"]}


def _pv_san(board: chess.Board, pv: list[chess.Move], limit: int = 6) -> list[str]:
    clone, out = board.copy(), []
    for move in pv[:limit]:
        try:
            out.append(clone.san(move))
            clone.push(move)
        except (ValueError, AssertionError):
            break
    return out


async def evaluate(fen: str, seconds: float | None = None) -> dict:
    """Analyse `fen`; returns eval (White POV), best move, PV, depth, mate distance, cache flag and engine time."""
    if _pool is None:
        raise RuntimeError(_engine_error or "Stockfish is unavailable")
    seconds = float(seconds if seconds is not None else os.getenv("ENGINE_TIME_SECONDS", "0.35"))
    key = (" ".join(fen.split()[:4]), int(seconds * 1000))
    if key in _cache:
        _cache.move_to_end(key)
        _stats["hits"] += 1
        return {**_cache[key], "cache_hit": True, "engine_ms": 0}
    _stats["misses"] += 1
    board = chess.Board(fen)
    engine = await _pool.get()
    started = time.perf_counter()
    try:
        info = await asyncio.to_thread(engine.analyse, board, chess.engine.Limit(time=seconds))
    finally:
        _pool.put_nowait(engine)
    elapsed = int((time.perf_counter() - started) * 1000)
    pov = info["score"].pov(chess.WHITE)
    pv = info.get("pv", [])
    best = pv[0] if pv else None
    result = {
        "eval_cp": int(pov.score(mate_score=10000) or 0),
        "best_uci": best.uci() if best else None,
        "best_san": board.san(best) if best else None,
        "pv": _pv_san(board, pv),
        "depth": int(info.get("depth", 0)),
        "is_mate": pov.is_mate(),
        "mate_in": pov.mate(),
    }
    _cache[key] = result
    if len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return {**result, "cache_hit": False, "engine_ms": elapsed}
