"""ECO opening lookup backed by the lichess-org/chess-openings dataset (CC0), shipped in data/*.tsv."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import chess

DATA = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=1)
def _index() -> dict[str, tuple[str, str]]:
    index: dict[str, tuple[str, str]] = {}
    for tsv in sorted(DATA.glob("?.tsv")):
        for line in tsv.read_text(encoding="utf-8").splitlines()[1:]:
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            eco, name, pgn = parts[:3]
            board = chess.Board()
            try:
                for token in pgn.split():
                    if token.endswith("."):
                        continue
                    board.push_san(token)
            except ValueError:
                continue
            index[board.epd()] = (eco, name)
    return index


def lookup(board: chess.Board) -> tuple[str, str] | None:
    """Return (eco, name) if the position is a known opening position."""
    return _index().get(board.epd())


def book_size() -> int:
    return len(_index())
