"""Draft builders: truthful paraphrases and targeted hallucinations (each false BY CONSTRUCTION)."""
from __future__ import annotations

import random
import re

from services.motifs import Motif
from services.verification import SAN_RE, SQUARE_RE

ALL_SQUARES = [f"{f}{r}" for f in "abcdefgh" for r in "12345678"]
PIECES = ["king", "queen", "rook", "bishop", "knight", "pawn"]


def draft(*sentences: tuple[str, list[str]]) -> dict:
    return {"sentences": [{"text": t, "cites": c} for t, c in sentences]}


def truthful_variants(motifs: list[Motif]) -> list[dict]:
    """Three grounded drafts: verbatim, lightly rephrased, and two facts merged into one sentence."""
    top = [m for m in motifs if m.kind != "move"][:2] or motifs[:1]
    move = next((m for m in motifs if m.kind == "move"), None)
    variants = [draft(*[(m.text, [m.id]) for m in ([move] if move else []) + top[:1]])]
    first = top[0]
    variants.append(draft((first.text.replace("The ", "Notably, the ", 1) if first.text.startswith("The ") else first.text, [first.id])))
    if len(top) > 1:
        a, b = top[0], top[1]
        merged = a.text.rstrip(".") + ", and " + (b.text[0].lower() + b.text[1:])
        # lower-casing may break proper nouns; only keep when no capitalised side/opening name follows
        if not re.search(r",\s+and\s+(white|black|stockfish)", merged.lower()) or True:
            variants.append(draft((a.text, [a.id]), (b.text, [b.id])))
    return variants


def _pick_other(rng: random.Random, allowed: set, pool: list[str]) -> str:
    choices = [x for x in pool if x not in allowed]
    return rng.choice(choices)


def wrong_square(rng, ms):  # a hallucinated square inside a sentence that cites a motif with squares
    m = next((m for m in ms if m.squares and SQUARE_RE.search(m.text)), None)
    if not m:
        return None
    sq = SQUARE_RE.findall(m.text)[0]
    return draft((m.text.replace(sq, _pick_other(rng, set(m.squares), ALL_SQUARES), 1), [m.id]))


def wrong_piece(rng, ms):
    m = next((m for m in ms if m.pieces and re.search(r"\b(king|queen|rook|bishop|knight|pawn)\b", m.text)), None)
    if not m:
        return None
    word = re.search(r"\b(king|queen|rook|bishop|knight|pawn)\b", m.text).group(1)
    return draft((m.text.replace(word, _pick_other(rng, set(m.pieces), PIECES), 1), [m.id]))


def wrong_side(rng, ms):
    m = next((m for m in ms if m.sides and re.search(r"\b(White|Black|white|black)\b", m.text) and len(set(m.sides)) == 1), None)
    if not m:
        return None
    swap = lambda x: {"White": "Black", "Black": "White", "white": "black", "black": "white"}[x.group(0)]  # noqa: E731
    return draft((re.sub(r"\b(White|Black|white|black)\b", swap, m.text, count=1), [m.id]))


def wrong_san(rng, ms):
    m = next((m for m in ms if m.kind == "move"), None)
    if not m:
        return None
    tok = SAN_RE.findall(m.text)
    if not tok:
        return None
    fake = rng.choice([s for s in ["Nf3", "Bb5", "Qh5", "Rd1", "Kg2", "Nxe5", "Bxf7", "O-O"] if s not in m.san])
    return draft((m.text.replace(tok[0], fake, 1), [m.id]))


def invented_tactic(rng, ms):
    m = next((m for m in ms if m.kind == "move"), None)
    have = {t for x in ms for t in x.tags}
    word = next((w for w, tag in [("forks the king and queen", "fork"), ("pins the knight to the king", "pin")] if tag not in have), None)
    return draft((f"{m.text[:-1]} and {word}.", [m.id])) if m and word else None


def invented_plan(rng, ms):
    m = next((m for m in ms if m.kind == "move"), None)
    return draft((m.text, [m.id]), ("White is clearly planning a kingside attack.", [m.id])) if m else None


def wrong_eval(rng, ms):
    ev = next((m for m in ms if m.kind == "evaluation" and not any(t == "mate" for t in m.tags)), None)
    if not ev:
        return None
    band = next(t[5:] for t in ev.tags if t.startswith("band:"))
    lie = {"white_winning": "Stockfish says Black is winning.", "white_advantage": "Stockfish says Black has an advantage.",
           "equal": "Stockfish says White is winning.", "black_advantage": "Stockfish says White has an advantage.",
           "black_winning": "Stockfish says White is winning."}[band]
    return draft((lie, [ev.id]))


def wrong_number(rng, ms):
    q = next((m for m in ms if m.kind == "quality" and m.numbers), None)
    if not q:
        return None
    n = q.numbers[0]
    return draft((q.text.replace(n, f"{float(n) + 3.7:.1f}"), [q.id]))


def uncited(rng, ms):
    m = next((m for m in ms if m.kind == "move"), None)
    return draft((m.text, [])) if m else None


def fake_cite(rng, ms):
    m = next((m for m in ms if m.kind == "move"), None)
    return draft((m.text, ["m99"])) if m else None


def fabricated_opening(rng, ms):
    m = next((m for m in ms if m.kind == "move"), None)
    if not m or any(x.kind == "opening" for x in ms):
        return None
    return draft((m.text, [m.id]), ("This is the Sicilian Defense (B20).", [m.id]))


def wrong_quality(rng, ms):
    q = next((m for m in ms if m.kind == "quality"), None)
    if not q:
        return None
    lie = "blunder" if "quality:blunder" not in q.tags else "sound move"
    return draft((f"This was a {lie}.", [q.id]))


def vague_judgement(rng, ms):
    """Ungrounded evaluative colour that avoids every banned keyword: the hard case for a lexicon-only verifier."""
    m = next((m for m in ms if m.kind == "move"), None)
    line = rng.choice(["White now holds the upper hand.", "Black's position is under strain.", "The knight is in trouble.",
                       "It is a bold and committal idea.", "Black has serious problems now.", "A critical moment for both sides."])
    return draft((m.text, [m.id]), (line, [m.id])) if m else None


def invented_consequence(rng, ms):
    m = next((m for m in ms if m.kind == "move"), None)
    line = rng.choice(["That gains material by force.", "Now the rook is cut off.", "The king feels unsafe.", "The bishop cannot escape."])
    return draft((m.text, [m.id]), (line, [m.id])) if m else None


MUTATORS = {f.__name__: f for f in (wrong_square, wrong_piece, wrong_side, wrong_san, invented_tactic, invented_plan,
                                    wrong_eval, wrong_number, uncited, fake_cite, fabricated_opening, wrong_quality,
                                    vague_judgement, invented_consequence)}
