"""Analysis core: engine evaluation + board-derived motifs for one position/move.

Stateless on purpose: the caller passes `before_cp`, so this can run in-process (free single-container
deploy) or behind gRPC (services/rpc, worker.py) with identical behaviour.
"""
from __future__ import annotations

import chess

from . import engine, motifs as mt


def phase_for(board: chess.Board) -> str:
    if board.fullmove_number <= 12:
        return "opening"
    if len(board.piece_map()) <= 12:
        return "endgame"
    return "middlegame"


async def analyze(fen: str, prev_fen: str | None = None, move_uci: str | None = None,
                  before_cp: int | None = None, seconds: float | None = None) -> dict:
    board = chess.Board(fen)
    prev = chess.Board(prev_fen) if prev_fen else None
    move = None
    if prev is not None and move_uci:
        move = prev.parse_uci(move_uci)  # raises on illegal -> caller reports
    result = await engine.evaluate(fen, seconds)
    mover = ("white" if prev.turn == chess.WHITE else "black") if prev is not None and move is not None else None
    quality, loss = mt.move_quality(before_cp, result["eval_cp"], mover) if mover else ("unclear", None)
    found = mt.detect(prev, move, board, result, quality, loss, mover)
    return {
        **result,
        "eval_band": mt.evaluation_band(result["eval_cp"]),
        "eval_before_cp": before_cp,
        "quality": quality,
        "quality_loss": loss,
        "phase": phase_for(board),
        "san": prev.san(move) if move is not None else None,
        "mover": mover,
        "capture": bool(prev and move and prev.is_capture(move)),
        "check": board.is_check(),
        "mate": board.is_checkmate(),
        "castling": bool(prev and move and prev.is_castling(move)),
        "motifs": [m.to_dict() for m in found],
    }
