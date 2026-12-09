import asyncio
import os
import shutil
from pathlib import Path

import chess
import chess.engine

ROOT = Path(__file__).resolve().parent.parent
_engine: chess.engine.SimpleEngine | None = None
_engine_lock: asyncio.Lock | None = None
_engine_error: str | None = None


def find_engine() -> str | None:
    configured = os.getenv("STOCKFISH_PATH")
    if configured and Path(configured).is_file():
        return configured
    local = ROOT / ".local-engine"
    if local.exists():
        found = next(local.rglob("stockfish*.exe"), None)
        if found:
            return str(found)
        found = next(local.rglob("stockfish"), None)
        if found and found.is_file():
            return str(found)
    return shutil.which("stockfish") or shutil.which("stockfish.exe")


def _open_sync(path: str) -> chess.engine.SimpleEngine:
    return chess.engine.SimpleEngine.popen_uci(path, timeout=20)


async def start_engine() -> bool:
    global _engine, _engine_lock, _engine_error
    if _engine is not None:
        return True
    path = find_engine()
    if not path:
        _engine_error = "Stockfish not found. Set STOCKFISH_PATH in .env."
        return False
    try:
        # Uvicorn uses a selector loop on Windows, which cannot spawn subprocesses.
        # Keep that server loop, but give python-chess's engine thread a Proactor-capable policy.
        if os.name == "nt":
            asyncio.set_event_loop_policy(chess.engine.EventLoopPolicy())
        _engine = await asyncio.to_thread(_open_sync, path)
        threads = int(os.getenv("ENGINE_THREADS", str(max(1, min(4, (os.cpu_count() or 2) // 2)))))
        options = {"Threads": max(1, min(4, threads)), "Hash": 128}
        await asyncio.to_thread(_engine.configure, options)
        _engine_lock = asyncio.Lock()
        _engine_error = None
        return True
    except Exception as exc:
        _engine_error = f"Stockfish could not start ({type(exc).__name__}): {exc!r}"
        if _engine is not None:
            try:
                await asyncio.to_thread(_engine.quit)
            except Exception:
                pass
        _engine = None
        return False


async def stop_engine() -> None:
    global _engine
    if _engine:
        engine, _engine = _engine, None
        try:
            await asyncio.to_thread(engine.quit)
        except Exception:
            pass


def engine_status() -> dict:
    return {"ready": _engine is not None, "path": find_engine(), "error": _engine_error}


def _pv_san(board: chess.Board, pv: list[chess.Move], limit: int = 6) -> list[str]:
    clone = board.copy()
    output = []
    for move in pv[:limit]:
        try:
            output.append(clone.san(move))
            clone.push(move)
        except (ValueError, AssertionError):
            break
    return output


async def evaluate(fen: str) -> dict:
    if _engine is None:
        raise RuntimeError(_engine_error or "Stockfish is unavailable")
    board = chess.Board(fen)
    async with _engine_lock:
        info = await asyncio.to_thread(_engine.analyse, board, chess.engine.Limit(time=float(os.getenv("ENGINE_TIME_SECONDS", "0.35"))))
    score = info["score"].pov(chess.WHITE).score(mate_score=10000)
    pv = info.get("pv", [])
    best = pv[0] if pv else None
    return {
        "eval_cp": int(score or 0),
        "best_uci": best.uci() if best else None,
        "best_san": board.san(best) if best else None,
        "pv": _pv_san(board, pv),
        "depth": info.get("depth", 0),
        "is_mate": info["score"].pov(chess.WHITE).mate() is not None,
    }
