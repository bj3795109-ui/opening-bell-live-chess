"""Claims-first verifier (v2).

The LLM must return sentences that each CITE motif ids (see services/motifs.py). A sentence passes only if
everything checkable in it is grounded in the motifs it cites:

  * squares, SAN moves, piece names, sides (White/Black) and numbers must appear in a cited motif;
  * tactical / evaluative vocabulary (fork, pin, hanging, check, blunder, winning, opening, ...) requires a
    cited motif carrying the matching tag; evaluation words must also agree with the engine band;
  * unverifiable vocabulary (plans, intentions, pressure, sacrifice, "brilliant", ...) is rejected outright;
  * negations next to checkable vocabulary are rejected (cannot be proven by the motif set).

The verifier is deliberately fail-closed: a rejected draft is retried once, then replaced by a deterministic
rendering of the motifs. It is a grounding check, not a proof of full semantic truth: see README "Limits".
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .motifs import Motif

MAX_SENTENCES = 3
MAX_SENTENCE_CHARS = 240

SAN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:O-O-O|O-O|[KQRBN][a-h]?[1-8]?x?[a-h][1-8][+#]?|[a-h]x[a-h][1-8](?:=[QRBN])?[+#]?|[a-h][1-8]=[QRBN][+#]?)(?![A-Za-z0-9])")
SQUARE_RE = re.compile(r"(?<![A-Za-z0-9])[a-h][1-8](?![A-Za-z0-9])")
PIECE_RE = re.compile(r"\b(king|queen|rook|bishop|knight|pawn)s?\b", re.I)
SIDE_RE = re.compile(r"\b(white|black)\b", re.I)
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])[+-]?\d+(?:\.\d+)?(?![A-Za-z0-9])")
NEGATION_RE = re.compile(r"\b(not|no|never|isn't|aren't|wasn't|doesn't|didn't|without|neither|nor)\b|n't", re.I)
PIECE_WORD = {"king": "king", "queen": "queen", "rook": "rook", "bishop": "bishop", "knight": "knight", "pawn": "pawn"}

# vocabulary -> tag a cited motif must carry
LEXICON: list[tuple[str, re.Pattern, str]] = [
    ("fork", re.compile(r"\bfork(?:s|ed|ing)?\b", re.I), "fork"),
    ("pin", re.compile(r"\bpin(?:s|ned|ning)?\b", re.I), "pin"),
    ("attack", re.compile(r"\battack(?:s|ed|ing)?\b|\bthreat(?:en|ens|ened|ening)?\b", re.I), "attack"),
    ("hanging", re.compile(r"\b(?:hanging|en prise|undefended|unprotected|loose|less valuable)\b", re.I), "hanging"),
    ("check", re.compile(r"\bchecks?\b|\bchecking\b|\bgives check\b", re.I), "check"),
    ("mate", re.compile(r"\b(?:checkmate|mates?|mating|forced)\b", re.I), "mate"),
    ("capture", re.compile(r"\bcaptur\w*\b|\btakes\b|\btook\b|\btaking\b", re.I), "capture"),
    ("castling", re.compile(r"\bcastl\w*\b", re.I), "castling"),
    ("promotion", re.compile(r"\bpromot\w*\b", re.I), "promotion"),
    ("discovered", re.compile(r"\bdiscover\w*\b|\buncover\w*\b", re.I), "discovered"),
    ("blunder", re.compile(r"\bblunder\w*\b", re.I), "quality:blunder"),
    ("mistake", re.compile(r"\bmistake\w*\b", re.I), "quality:mistake"),
    ("inaccuracy", re.compile(r"\binaccura\w*\b", re.I), "quality:inaccuracy"),
    ("sound", re.compile(r"\b(?:sound|solid|accurate)\b", re.I), "quality:sound"),
    ("best_move", re.compile(r"\b(?:top choice|top move|best move|preferred|engine'?s? (?:choice|pick))\b", re.I), "best_move"),
    ("evaluation", re.compile(r"\b(?:winning|advantage|ahead|better|equal|level|even|balanced|edge)\b", re.I), "evaluation"),
    ("material", re.compile(r"\bmaterial\b|\bup \d+\b|\bpoints?\b", re.I), "material"),
    ("opening", re.compile(r"\b(?:opening|gambit|variation|defen[cs]e)\b", re.I), "opening"),
]
LEX_BY_NAME = [(name, rx) for name, rx, _ in LEXICON]
UNSUPPORTED = re.compile(
    r"\b(?:plan|plans|planning|strateg\w*|initiative|pressure|pressures|dominat\w*|crushing|brilliant|masterful|decisive|devastating|"
    r"sacrific\w*|trap\w*|weak\w*|isolated|space|tempo|outpost|compensation|dynamic|positional|likely|probably|should|intend\w*|"
    r"aims?|hopes?|wants?|because|since|in order|defends?|protects?|develops?|control\w*|threat\w*|only move|clearly|obviously|slight\w*|small|big|huge|massive|significant\w*|overwhelming\w*|tiny)\b", re.I)
CAPITALIZED_MID = re.compile(r"(?<=[a-z,;] )([A-Z][a-z]+)")  # proper nouns mid-sentence (openings, players)
OPENING_RE = re.compile(r"This is the (.+) \([A-E]\d\d\)\.")
# Neutral connective vocabulary a sentence may use besides words found in the facts it cites.
NEUTRAL_WORDS = frozenset("""
a an the and or but of on at in by to with for from as is are was were be been being it its this that these those there here
has have had into onto over than then also still just only again once now while after before when which s notably meanwhile
play plays played move moves moved lands land goes put puts sits stands says say sees see shows show gives give gave makes made
costs cost costing about around roughly top first next both side sides piece pieces square squares position game board engine
stockfish mover current latest turn turns total another other same each all any one
""".split())
WORD_RE = re.compile(r"[A-Za-z]+")


def _stems(word: str) -> set[str]:
    """Cheap inflection folding so "pins" matches a cited "pinned" (grounding is about content, not suffixes)."""
    w = word.lower()
    out = {w}
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            base = w[: -len(suf)]
            out |= {base, base + "e"}
            if len(base) >= 2 and base[-1] == base[-2]:
                out.add(base[:-1])
    return out
URL_OR_MD = re.compile(r"https?://|[*_`#\[\]<>]")


@dataclass
class Verification:
    passed: bool
    failures: list[str] = field(default_factory=list)
    checked_claims: int = 0
    sentences: int = 0


def _norm_san(s: str) -> str:
    return s.rstrip("+#")


def _numbers_equal(a: str, b: str) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-9
    except ValueError:
        return a == b


def _band_of(motifs_by_id: dict[str, Motif]) -> str | None:
    for m in motifs_by_id.values():
        for t in m.tags:
            if t.startswith("band:"):
                return t[5:]
    return None


def verify_sentence(text: str, cited: list[Motif], band: str | None, strict_lexical: bool = True) -> list[str]:
    fails: list[str] = []
    if not isinstance(text, str) or not text.strip():
        return ["empty sentence"]
    if len(text) > MAX_SENTENCE_CHARS:
        fails.append("sentence too long")
    if URL_OR_MD.search(SAN_RE.sub(" ", text)):
        fails.append("markup or URL not allowed")

    # opening names legitimately contain piece words and "Attack"/"Defense": scrub the exact cited name first
    for m in cited:
        if m.kind == "opening":
            found = OPENING_RE.match(m.text)
            if found:
                text = text.replace(found.group(1), "OPENINGNAME")
    text_for_pieces = re.sub(r"(\d+(?:\.\d+)?)\s+(?:pawns?|points?)\b", r"\1", text, flags=re.I)  # "2.6 pawns" is a unit, not a piece

    allowed_tags = {t for m in cited for t in m.tags}
    allowed_squares = {s for m in cited for s in m.squares}
    allowed_san = {_norm_san(s) for m in cited for s in m.san}
    allowed_squares |= {x for s in allowed_san for x in SQUARE_RE.findall(s)}
    allowed_pieces = {p for m in cited for p in m.pieces}
    allowed_sides = {s for m in cited for s in m.sides}
    allowed_numbers = [n for m in cited for n in m.numbers]
    cited_text = " ".join(m.text for m in cited)

    # SAN tokens
    scrubbed = text_for_pieces
    for tok in SAN_RE.findall(text):
        if _norm_san(tok) not in allowed_san:
            fails.append(f"move {tok} is not supported by the cited facts")
    scrubbed = SAN_RE.sub(" ", scrubbed)
    # squares
    for sq in SQUARE_RE.findall(scrubbed):
        if sq not in allowed_squares:
            fails.append(f"square {sq} is not supported by the cited facts")
    scrubbed_no_sq = SQUARE_RE.sub(" ", scrubbed)
    # pieces
    for m in PIECE_RE.finditer(scrubbed_no_sq):
        if PIECE_WORD[m.group(1).lower()] not in allowed_pieces:
            fails.append(f"piece '{m.group(1).lower()}' is not supported by the cited facts")
    # sides
    for m in SIDE_RE.finditer(scrubbed_no_sq):
        if m.group(1).lower() not in allowed_sides:
            fails.append(f"side '{m.group(1)}' is not supported by the cited facts")
    # numbers (ignore SAN/square residue already removed)
    for n in NUMBER_RE.findall(scrubbed_no_sq):
        if not any(_numbers_equal(n.lstrip("+"), a.lstrip("+")) or _numbers_equal(n, a) for a in allowed_numbers):
            fails.append(f"number {n} is not supported by the cited facts")
    # proper nouns must come from the cited facts (openings)
    for noun in CAPITALIZED_MID.findall(scrubbed_no_sq):
        if noun not in {"White", "Black", "Stockfish"} and noun not in cited_text:
            fails.append(f"name '{noun}' is not supported by the cited facts")

    if strict_lexical:
        # every remaining word must come from the cited facts or be neutral glue: blocks vague, ungrounded judgement
        vocab = {w.lower() for m in cited for w in WORD_RE.findall(OPENING_RE.sub("OPENINGNAME", m.text) if m.kind == "opening" else m.text)}
        vocab |= {w for m in cited for w in (m.pieces + m.sides)} | NEUTRAL_WORDS | {"openingname"}
        body = re.sub(r"\b[A-E]\d\d\b", " ", SQUARE_RE.sub(" ", SAN_RE.sub(" ", text)))  # ECO codes are grounded by the opening fact
        vocab_stems = set().union(*(_stems(v) for v in vocab))
        stray = sorted({w.lower() for w in WORD_RE.findall(body) if w.lower() not in vocab and not (_stems(w) & vocab_stems)})
        if stray:
            fails.append("ungrounded wording not found in the cited facts: " + ", ".join(stray[:4]))

    for code in re.findall(r"\b[A-E]\d\d\b", text):
        if code not in cited_text:
            fails.append(f"ECO code {code} is not supported by the cited facts")

    if UNSUPPORTED.search(text):
        fails.append(f"unverifiable wording: '{UNSUPPORTED.search(text).group(0)}'")

    hits = [(name, tag) for name, rx, tag in LEXICON if rx.search(text)]

    for name, tag in hits:
        # 'check' vocabulary may also be satisfied by a mate; evaluation words by a mate line
        ok = tag in allowed_tags or (tag == "check" and "mate" in allowed_tags)
        if name == "evaluation" and not ok and "material" in allowed_tags:
            words = {w.lower() for w in dict(LEX_BY_NAME)["evaluation"].findall(text)}
            ok = words <= {"level", "even", "balanced", "ahead"}
        if not ok:
            fails.append(f"'{name}' wording needs a cited fact tagged '{tag}'")
    if hits and NEGATION_RE.search(text):
        fails.append("negated claims cannot be verified")

    # evaluation wording must agree with Stockfish's band (each side is paired with the verdict word next to it)
    if any(n == "evaluation" for n, _ in hits) and band and "evaluation" in allowed_tags and "mate" not in allowed_tags:
        low = re.sub(r"material\s+(?:is\s+)?(?:level|even|balanced)", " ", text.lower())
        if re.search(r"\b(?:equal|level|even|balanced)\b", low) and band != "equal":
            fails.append("evaluation wording says equal but Stockfish disagrees")
        for m in re.finditer(r"\b(white|black)\b(?:\W+\w+){0,4}?\W+(winning|advantage|ahead|better|edge)\b", low):
            side, word = m.group(1), m.group(2)
            ok_bands = {f"{side}_winning"} if word == "winning" else {f"{side}_winning", f"{side}_advantage"}
            if band not in ok_bands:
                fails.append("evaluation wording contradicts Stockfish's evaluation")
    return fails


def verify_draft(draft: object, motifs: list[Motif], strict_lexical: bool = True) -> Verification:
    """`draft` must look like {"sentences": [{"text": str, "cites": [ids]}]}."""
    by_id = {m.id: m for m in motifs}
    band = _band_of(by_id)
    if not isinstance(draft, dict) or not isinstance(draft.get("sentences"), list):
        return Verification(False, ["draft is not {sentences:[{text,cites}]}"])
    sentences = draft["sentences"]
    if not 1 <= len(sentences) <= MAX_SENTENCES:
        return Verification(False, [f"expected 1-{MAX_SENTENCES} sentences"], 0, len(sentences))
    failures: list[str] = []
    checked = 0
    for i, s in enumerate(sentences, 1):
        if not isinstance(s, dict) or not isinstance(s.get("cites"), list) or not s["cites"]:
            failures.append(f"sentence {i}: must cite at least one fact id")
            continue
        unknown = [c for c in s["cites"] if c not in by_id]
        if unknown:
            failures.append(f"sentence {i}: unknown fact ids {unknown}")
            continue
        cited = [by_id[c] for c in dict.fromkeys(s["cites"])]
        problems = verify_sentence(s.get("text"), cited, band, strict_lexical)
        failures.extend(f"sentence {i}: {p}" for p in problems)
        checked += len(cited)
    return Verification(not failures, failures, checked, len(sentences))


def render_draft(draft: dict) -> str:
    return " ".join(s["text"].strip() for s in draft["sentences"])