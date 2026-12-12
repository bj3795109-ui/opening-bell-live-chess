import chess

from services import motifs as M
from services.openings import lookup


def run(fen, uci, analysis=None, **kw):
    prev = chess.Board(fen)
    mv = prev.parse_uci(uci)
    board = prev.copy()
    board.push(mv)
    return M.detect(prev, mv, board, analysis or {"eval_cp": 0}, **kw)


def kinds(ms):
    return {m.kind for m in ms}


def test_knight_fork_king_and_rook():
    ms = run("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7")
    fork = next(m for m in ms if m.kind == "fork")
    assert set(fork.squares) == {"c7", "e8", "a8"} and "check" in kinds(ms)


def test_absolute_pin_detected_with_pinner():
    ms = run("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "f1b5")
    pin = next(m for m in ms if m.kind == "pin")
    assert "c6" in pin.squares and "b5" in pin.squares


def test_discovered_check():
    assert "discovered_check" in kinds(run("4k3/8/8/8/4B3/8/8/4RK2 w - - 0 1", "e4a8"))


def test_mate_promotion_castling_capture():
    assert "mate" in kinds(run("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1", "f7g7"))
    assert "promotion" in kinds(run("8/P6k/8/8/8/8/8/K7 w - - 0 1", "a7a8q"))
    assert "castling" in kinds(run("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1g1"))
    cap = next(m for m in run("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5") if m.kind == "capture")
    assert "pawn" in cap.pieces and cap.squares == ["d5"]


def test_en_passant_victim_square():
    cap = next(m for m in run("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6") if m.kind == "capture")
    assert cap.squares == ["d5"]


def test_hanging_piece_reported_for_mover_blunder():
    ms = run("4k3/8/8/8/3q4/8/8/R3K3 w - - 0 1", "a1a4")  # rook steps onto the queen's rank, undefended
    h = next(m for m in ms if m.kind == "hanging" and m.sides == ["white"])
    assert h.squares == ["a4"]


def test_opening_lookup_and_motif():
    b = chess.Board()
    for san in "e4 e5 Nf3 Nc6 Bb5".split():
        b.push_san(san)
    assert lookup(b)[1] == "Ruy Lopez"


def test_ids_sorted_by_weight_and_unique():
    ms = run("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7")
    assert [m.id for m in ms] == [f"m{i}" for i in range(1, len(ms) + 1)]
    assert [m.weight for m in ms] == sorted((m.weight for m in ms), reverse=True)


def test_critical_gate():
    quiet = run("4k3/8/8/8/8/8/P7/4K3 w - - 0 1", "a2a3")
    assert not M.is_critical([m for m in quiet if m.kind in ("move", "evaluation")])
    assert M.is_critical(run("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7"))


def test_quality_bands():
    assert M.move_quality(0, -350, "white") == ("blunder", 350)
    assert M.move_quality(0, 100, "white")[0] == "sound"
    assert M.move_quality(None, 0, "white") == ("unclear", None)
