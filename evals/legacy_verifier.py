import re
from dataclasses import dataclass

import chess

@dataclass
class Verification:
    passed: bool
    failures: list[str]
    checked_claims: int


def evaluation_band(score: int) -> str:
    if score >= 350:
        return "white_winning"
    if score >= 150:
        return "white_advantage"
    if score <= -350:
        return "black_winning"
    if score <= -150:
        return "black_advantage"
    return "equal"


def move_quality(before_cp: int | None, after_cp: int, mover: str) -> tuple[str, int | None]:
    if before_cp is None:
        return "unclear", None
    sign = 1 if mover == "white" else -1
    loss = sign * (before_cp - after_cp)
    if loss >= 300:
        return "blunder", loss
    if loss >= 150:
        return "mistake", loss
    if loss >= 80:
        return "inaccuracy", loss
    return "sound", loss


def verify_commentary(text: str, claims: object, *, board: chess.Board, previous: chess.Board | None,
                      move: chess.Move | None, facts: dict) -> Verification:
    failures: list[str] = []
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        return Verification(False, ["Commentary must be a short non-empty string."], 0)
    if not isinstance(claims, list):
        return Verification(False, ["The model did not return a claims array."], 0)
    expected_band = evaluation_band(int(facts["eval_cp"]))
    expected_quality = facts.get("quality", "unclear")
    allowed = {"move", "capture", "check", "mate", "castling", "evaluation", "quality", "best_move", "piece_square"}
    valid_claims: list[dict] = []
    claim_values: dict[str, list] = {}
    for claim in claims:
        if not isinstance(claim, dict) or claim.get("type") not in allowed:
            failures.append("Unknown or malformed claim.")
            continue
        kind = claim["type"]
        valid = False
        if kind == "move":
            valid = claim.get("san") == facts.get("san")
        elif kind == "capture":
            valid = claim.get("value") is bool(facts.get("capture"))
        elif kind == "check":
            valid = claim.get("value") is bool(facts.get("check"))
        elif kind == "mate":
            valid = claim.get("value") is bool(facts.get("mate"))
        elif kind == "castling":
            valid = claim.get("value") is bool(facts.get("castling"))
        elif kind == "evaluation":
            valid = claim.get("value") == expected_band
        elif kind == "quality":
            valid = claim.get("value") == expected_quality
        elif kind == "best_move":
            valid = bool(facts.get("best_uci")) and claim.get("uci") == facts.get("best_uci")
        elif kind == "piece_square":
            square, piece = claim.get("square"), claim.get("piece")
            try:
                actual = board.piece_at(chess.parse_square(square))
                valid = actual is not None and actual.symbol().lower() == str(piece).lower()
            except (ValueError, TypeError):
                valid = False
        if not valid:
            failures.append(f"Claim failed verification: {kind}.")
        else:
            valid_claims.append(claim)
            claim_values.setdefault(kind, []).append(claim)

    lower = text.lower()
    def require(kind: str, pattern: str, description: str):
        if re.search(pattern, lower) and kind not in claim_values:
            failures.append(f"Commentary mentions {description} without a declared claim.")

    # Check the meaning in the prose, not only that the JSON claim is true.
    bool_statements = [
        ("capture", r"\b(capture|captures|captured|capturing|takes|took)\b", facts.get("capture", False)),
        ("check", r"\b(check|checks|checking)\b", facts.get("check", False)),
        ("mate", r"\b(checkmate|mate|mates)\b", facts.get("mate", False)),
        ("castling", r"\b(castles|castling|castled)\b", facts.get("castling", False)),
    ]
    for kind, pattern, actual in bool_statements:
        if re.search(pattern, lower):
            require(kind, pattern, kind)
            claim = claim_values.get(kind, [{}])[0]
            negated = bool(re.search(r"\b(no|not|never|without|doesn't|didn't)\b.{0,18}" + pattern, lower))
            stated = not bool(negated)
            if claim and claim.get("value") is not stated:
                failures.append(f"The prose contradicts its {kind} claim.")
            if stated != bool(actual):
                failures.append(f"The prose makes an incorrect {kind} assertion.")

    eval_cues = r"\b(winning|wins|advantage|advantageous|better|equal|balanced|drawn|dead even|even position|edge)\b"
    if re.search(eval_cues, lower):
        require("evaluation", eval_cues, "an evaluation")
        band = claim_values.get("evaluation", [{}])[0].get("value")
        if band:
            is_equal_phrase = bool(re.search(r"\b(equal|balanced|drawn|dead even|even position)\b", lower))
            side_phrase = re.search(r"\b(white|black)\b.{0,35}\b(winning|wins|advantage|advantageous|better|edge)\b", lower)
            if is_equal_phrase and band != "equal":
                failures.append("The prose says the position is equal but the engine evaluation is not equal.")
            if side_phrase:
                side, strength = side_phrase.groups()
                wanted = f"{side}_{'winning' if strength in ('winning', 'wins') else 'advantage'}"
                if band != wanted and not (wanted.endswith("_advantage") and band == f"{side}_winning"):
                    failures.append("The side or strength in the evaluation prose does not match Stockfish.")
            elif not is_equal_phrase and not side_phrase:
                failures.append("Evaluation wording has no side-specific meaning that can be checked.")

    quality_patterns = {
        "blunder": r"\b(blunder|blunders|blundered)\b",
        "mistake": r"\b(mistake|mistakes|mistaken)\b",
        "inaccuracy": r"\b(inaccuracy|inaccurate)\b",
        "sound": r"\b(sound move|good move|solid move)\b",
    }
    for quality, pattern in quality_patterns.items():
        if re.search(pattern, lower):
            require("quality", pattern, "move quality")
            claim = claim_values.get("quality", [{}])[0]
            if claim and claim.get("value") != quality:
                failures.append("The prose move-quality label contradicts its claim.")
            if expected_quality != quality:
                failures.append("The prose move-quality label disagrees with the eval swing.")

    if re.search(r"\b(best move|top engine move|engine's choice|only move)\b", lower):
        require("best_move", r"\b(best move|top engine move|engine's choice|only move)\b", "the engine's preferred move")
        best = facts.get("best_san")
        if best and best.lower() not in lower:
            failures.append("The prose does not name Stockfish's actual best move.")

    piece_names = {"king": "k", "queen": "q", "rook": "r", "bishop": "b", "knight": "n", "pawn": "p"}
    for match in re.finditer(r"\b(white|black)?\s*(king|queen|rook|bishop|knight|pawn)\s+(?:on|at)\s+([a-h][1-8])\b", lower):
        color, name, square = match.groups()
        try:
            actual = board.piece_at(chess.parse_square(square))
            correct = actual is not None and actual.symbol().lower() == piece_names[name]
            if color and actual:
                correct = correct and actual.color == (chess.WHITE if color == "white" else chess.BLACK)
        except ValueError:
            correct = False
        if not correct:
            failures.append(f"Piece-square statement ({match.group(0).strip()}) is false on the board.")
        if not any(c.get("type") == "piece_square" and c.get("piece", "").lower() == piece_names[name] and c.get("square") == square for c in valid_claims):
            failures.append(f"Piece-square statement ({match.group(0).strip()}) has no matching verified claim.")

    # The current verifier has no tactic-proof claim type, so fail closed on tactical prose.
    unsupported = r"\b(attacks?|threatens?|threatening|pressure|pressures|forks?|pins?|skewers?|sacrific(?:e|es|ed|ing)|traps?|initiative|weakness|weaknesses|exposed|trapped|isolated|defends?|protects?|targets?)\b"
    if re.search(unsupported, lower):
        failures.append("Commentary contains a tactical or positional claim this verifier cannot prove.")
    return Verification(not failures, failures, len(claims))
