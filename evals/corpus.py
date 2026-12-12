"""Build evaluation cases from PGN files: one case per move with real Stockfish analysis + motifs."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import chess
import chess.pgn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from services import analysis_core, engine  # noqa: E402
from services.motifs import Motif  # noqa: E402


async def build_cases(max_cases: int = 400, seconds: float = 0.05, pgn_dir: Path | None = None) -> list[dict]:
    if not await engine.start_engine():
        raise SystemExit(engine.engine_status()["error"])
    cases: list[dict] = []
    files = sorted((pgn_dir or ROOT / "data" / "pgn").glob("*.pgn"))
    per_file = -(-max_cases // len(files))
    for pgn in files:
        file_start, game_no = len(cases), 0
        with pgn.open() as fh:
            while len(cases) - file_start < per_file:
                game = chess.pgn.read_game(fh)
                if game is None:
                    break
                game_no += 1
                board = game.board()
                before_cp = (await engine.evaluate(board.fen(), seconds))["eval_cp"]
                for mv in game.mainline_moves():
                    prev = board.copy()
                    board.push(mv)
                    res = await analysis_core.analyze(board.fen(), prev.fen(), mv.uci(), before_cp, seconds)
                    cases.append({"game": f"{pgn.stem}#{game_no}", "prev": prev, "move": mv, "board": board.copy(), "analysis": res,
                                  "motifs": [Motif.from_dict(m) for m in res["motifs"]]})
                    before_cp = res["eval_cp"]
                    if len(cases) - file_start >= per_file:
                        break
    await engine.stop_engine()
    return cases


def load(max_cases: int = 400, seconds: float = 0.05) -> list[dict]:
    return asyncio.run(build_cases(max_cases, seconds))
