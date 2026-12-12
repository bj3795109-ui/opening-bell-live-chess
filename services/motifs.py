"""Deterministic, board-derived facts ("motifs") about a move.

Every motif is something we can PROVE from the board (python-chess) or from Stockfish output.
The LLM never invents facts: it may only rephrase motifs and must cite them by id; the verifier
(services/verification.py) rejects any sentence containing content that no cited motif supports.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import chess

from . import openings

VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
SIDE = {chess.WHITE: "white", chess.BLACK: "black"}
CRITICAL_KINDS = {"mate", "fork", "pin", "hanging", "discovered_check", "promotion", "opening"}


@dataclass
class Motif:
    kind: str
    text: str
    weight: int
    squares: list[str] = field(default_factory=list)
    pieces: list[str] = field(default_factory=list)
    sides: list[str] = field(default_factory=list)
    san: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    id: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Motif":
        return Motif(**{k: d[k] for k in Motif.__dataclass_fields__ if k in d})


def _name(piece: chess.Piece) -> str:
    return chess.piece_name(piece.piece_type)


def _article(word: str) -> str:
    return "an" if word[0] in "aeiou" else "a"


def _sq(sq: int) -> str:
    return chess.square_name(sq)


def evaluation_band(cp: int) -> str:
    if cp >= 350:
        return "white_winning"
    if cp >= 150:
        return "white_advantage"
    if cp <= -350:
        return "black_winning"
    if cp <= -150:
        return "black_advantage"
    return "equal"


def move_quality(before_cp: int | None, after_cp: int, mover: str) -> tuple[str, int | None]:
    if before_cp is None:
        return "unclear", None
    loss = (1 if mover == "white" else -1) * (before_cp - after_cp)
    if loss >= 300:
        return "blunder", loss
    if loss >= 150:
        return "mistake", loss
    if loss >= 80:
        return "inaccuracy", loss
    return "sound", loss


def material(board: chess.Board) -> int:
    """White minus Black material in pawn units."""
    total = 0
    for piece in board.piece_map().values():
        total += VALUES[piece.piece_type] * (1 if piece.color == chess.WHITE else -1)
    return total


def _hanging(board: chess.Board, color: chess.Color) -> dict[int, str]:
    """Pieces (N/B/R/Q) of `color` that are attacked and either undefended or attacked by a cheaper piece."""
    found: dict[int, str] = {}
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type in (chess.PAWN, chess.KING):
            continue
        attackers = board.attackers(not color, sq)
        if not attackers:
            continue
        defenders = board.attackers(color, sq)
        cheapest = min(VALUES[board.piece_type_at(a)] if board.piece_type_at(a) != chess.KING else 99 for a in attackers)
        if not defenders:
            found[sq] = "undefended"
        elif cheapest < VALUES[piece.piece_type]:
            found[sq] = "outvalued"
    return found


def _pins(board: chess.Board, color: chess.Color) -> dict[int, int]:
    """Absolute pins against `color`: pinned square -> pinner square."""
    out: dict[int, int] = {}
    for sq, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue
        if board.is_pinned(color, sq):
            ray = board.pin(color, sq)
            enemy = board.occupied_co[not color] & int(ray)
            pinner = next(iter(chess.SquareSet(enemy)), None)
            if pinner is not None:
                out[sq] = pinner
    return out


def detect(prev: chess.Board | None, move: chess.Move | None, board: chess.Board,
           analysis: dict | None = None, quality: str = "unclear", loss: int | None = None,
           mover: str | None = None) -> list[Motif]:
    """Return motifs sorted by weight (desc) with stable ids m1..mN."""
    motifs: list[Motif] = []
    analysis = analysis or {}

    if prev is not None and move is not None:
        mover_color = prev.turn
        mover = mover or SIDE[mover_color]
        opp = not mover_color
        san = prev.san(move)
        plain_san = san.rstrip("+#")
        moved = board.piece_at(move.to_square)
        origin = prev.piece_at(move.from_square)
        label = mover.capitalize()

        motifs.append(Motif("move", f"{label} played {san}.", 10, [_sq(move.from_square), _sq(move.to_square)],
                            [_name(origin)] if origin else [], [mover], [san],
                            [str(board.fullmove_number if mover_color == chess.WHITE else prev.fullmove_number)], ["move"]))

        # capture
        if prev.is_capture(move):
            if prev.is_en_passant(move):
                victim, vsq = chess.Piece(chess.PAWN, opp), chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
            else:
                victim, vsq = prev.piece_at(move.to_square), move.to_square
            vname = _name(victim)
            motifs.append(Motif("capture", f"The move captures {_article(vname)} {vname} on {_sq(vsq)}.",
                                30 + 10 * VALUES[victim.piece_type], [_sq(vsq)], [vname] + ([_name(origin)] if origin else []),
                                [mover], [san], [], ["capture"]))

        # castling
        if prev.is_castling(move):
            side = "kingside" if chess.square_file(move.to_square) > chess.square_file(move.from_square) else "queenside"
            motifs.append(Motif("castling", f"{label} castles {side}.", 20, [_sq(move.from_square), _sq(move.to_square)],
                                ["king", "rook"], [mover], [san], [], ["castling"]))

        # promotion
        if move.promotion:
            pname = chess.piece_name(move.promotion)
            motifs.append(Motif("promotion", f"{label} promotes the pawn to {_article(pname)} {pname} on {_sq(move.to_square)}.",
                                60, [_sq(move.to_square)], ["pawn", pname], [mover], [san], [], ["promotion"]))

        # check / mate / discovered check
        if board.is_checkmate():
            motifs.append(Motif("mate", "The move is checkmate.", 100, [], ["king"], [mover], [san], [], ["mate", "check"]))
        elif board.is_check():
            checkers = list(board.checkers())
            if move.to_square not in checkers:
                squares = [_sq(s) for s in checkers]
                cname = _name(board.piece_at(checkers[0]))
                motifs.append(Motif("discovered_check", f"The move uncovers a discovered check from the {cname} on {squares[0]}.",
                                    75, squares, [cname, "king"], [mover], [san], [], ["check", "discovered"]))
            else:
                motifs.append(Motif("check", f"{plain_san} gives check.", 35, [_sq(move.to_square)], [], [mover], [san], [], ["check"]))

        # fork: the moved piece attacks two or more valuable enemy targets
        if moved is not None and not board.is_checkmate():
            targets = []
            for t in board.attacks(move.to_square):
                tp = board.piece_at(t)
                if tp is None or tp.color != opp:
                    continue
                if tp.piece_type == chess.KING:
                    targets.append(t)
                elif VALUES[tp.piece_type] >= 3 and (not board.attackers(opp, t) or VALUES[tp.piece_type] > VALUES[moved.piece_type]):
                    targets.append(t)
            if len(targets) >= 2:
                targets.sort(key=lambda s: -(VALUES[board.piece_type_at(s)] or 100))
                a, b = targets[0], targets[1]
                mname, an, bn = _name(moved), _name(board.piece_at(a)), _name(board.piece_at(b))
                motifs.append(Motif("fork", f"The {mname} on {_sq(move.to_square)} attacks the {an} on {_sq(a)} and the {bn} on {_sq(b)} at once.",
                                    70, [_sq(move.to_square), _sq(a), _sq(b)], [mname, an, bn], [mover, SIDE[opp]], [san], [], ["fork", "attack"]))

        # new absolute pins against the opponent
        before_pins = _pins(prev, opp)
        for sq, pinner in _pins(board, opp).items():
            if sq in before_pins:
                continue
            pn, kn = _name(board.piece_at(sq)), _name(board.piece_at(pinner))
            motifs.append(Motif("pin", f"The {SIDE[opp]} {pn} on {_sq(sq)} is pinned to its king by the {kn} on {_sq(pinner)}.",
                                60, [_sq(sq), _sq(pinner)], [pn, kn, "king"], [SIDE[opp], mover], [san], [], ["pin"]))

        # newly hanging pieces (both sides)
        for color in (mover_color, opp):
            before = _hanging(prev, color)
            for sq, why in sorted(_hanging(board, color).items(), key=lambda kv: -VALUES[board.piece_type_at(kv[0])])[:2]:
                if before.get(sq) == why and prev.piece_at(sq) == board.piece_at(sq):
                    continue
                pn = _name(board.piece_at(sq))
                detail = "is undefended and attacked" if why == "undefended" else "is attacked by a less valuable piece"
                motifs.append(Motif("hanging", f"The {SIDE[color]} {pn} on {_sq(sq)} {detail}.",
                                    45 + 5 * VALUES[board.piece_type_at(sq)], [_sq(sq)], [pn], [SIDE[color]], [san], [],
                                    ["hanging", "attack"]))

        # material swing
        diff = material(board)
        if diff != material(prev):
            if diff == 0:
                text = "Material is level."
            else:
                lead = "White" if diff > 0 else "Black"
                text = f"{lead} is up {abs(diff)} {'point' if abs(diff) == 1 else 'points'} of material."
            motifs.append(Motif("material", text, 28, [], [], ["white", "black"], [], [str(abs(diff))], ["material"]))

        # opening
        found = openings.lookup(board)
        if found and (openings.lookup(prev) != found):
            eco, name = found
            motifs.append(Motif("opening", f"This is the {name} ({eco}).", 55, [], [], [], [], [], ["opening"]))

        # engine verdict on the move
        best_san, best_uci = analysis.get("best_san"), analysis.get("best_uci")
        if quality in ("inaccuracy", "mistake", "blunder"):
            shown = f"{(loss or 0) / 100:.1f}"
            weight = 70 if quality == "blunder" else 55 if quality == "mistake" else 45
            if (loss or 0) >= 1000:  # mate-score swings are not meaningful as "pawns"
                motifs.append(Motif("quality", f"This was {_article(quality)} {quality}.", weight, [], [], [mover], [], [], ["quality", f"quality:{quality}"]))
            else:
                motifs.append(Motif("quality", f"This was {_article(quality)} {quality}, costing about {shown} pawns.", weight,
                                    [], [], [mover], [], [shown], ["quality", f"quality:{quality}"]))
        elif quality == "sound":
            motifs.append(Motif("quality", "This was a sound move.", 8, [], [], [mover], [], [], ["quality", "quality:sound"]))
        if best_san and best_uci:
            if best_uci == move.uci():
                motifs.append(Motif("best_move", "The move matches Stockfish's top choice.", 18, [], [], [], [], [], ["best_move"]))
            else:
                motifs.append(Motif("best_move", f"Stockfish preferred {best_san}.",
                                    38 if quality in ("mistake", "blunder") else 16, [], [], [], [best_san], [], ["best_move"]))

    # evaluation (always)
    cp = analysis.get("eval_cp")
    if cp is not None:
        band = evaluation_band(int(cp))
        mate_in = analysis.get("mate_in")
        if analysis.get("is_mate") and mate_in:
            winner = "White" if mate_in > 0 else "Black"
            motifs.append(Motif("evaluation", f"Stockfish sees a forced mate for {winner} in {abs(mate_in)}.", 65, [], [],
                                [winner.lower()], [], [str(abs(mate_in))], ["evaluation", "mate"]))
        else:
            phrase = {"white_winning": "Stockfish says White is winning.", "white_advantage": "Stockfish says White has an advantage.",
                      "equal": "Stockfish says the position is equal.", "black_advantage": "Stockfish says Black has an advantage.",
                      "black_winning": "Stockfish says Black is winning."}[band]
            motifs.append(Motif("evaluation", phrase, 25, [], [], [] if band == "equal" else [band.split("_")[0]], [],
                                [f"{cp / 100:+.2f}", f"{abs(cp) / 100:.2f}"], ["evaluation", f"band:{band}"]))

    motifs.sort(key=lambda m: -m.weight)
    for i, m in enumerate(motifs, 1):
        m.id = f"m{i}"
    return motifs


def is_critical(motifs: list[Motif]) -> bool:
    """Only critical moments are worth an LLM call; everything else gets the deterministic line."""
    for m in motifs:
        if m.kind in CRITICAL_KINDS:
            return True
        if m.kind == "quality" and "quality:sound" not in m.tags:
            return True
        if m.kind == "capture" and m.weight >= 60:  # minor piece or better
            return True
        if m.kind == "evaluation" and "mate" in m.tags:
            return True
    return False
