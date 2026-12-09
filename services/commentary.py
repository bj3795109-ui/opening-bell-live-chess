import json
import os
import httpx
import chess
from .verification import verify_commentary

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _fallback(facts: dict) -> dict:
    san = facts.get("san") or "the latest move"
    mover = "White" if facts.get("mover") == "white" else "Black"
    cp = int(facts.get("eval_cp", 0))
    eval_text = f"{cp / 100:+.2f}"
    best = facts.get("best_san")
    text = f"{mover} played {san}. Stockfish evaluates the position at {eval_text} for White."
    if best:
        text += f" Its top move is {best}."
    return {"commentary": text, "claims": [], "verified": True, "source": "stockfish", "verified_claims": 0, "verification_note": "Engine-only factual template."}


def _prompt_facts(facts: dict) -> dict:
    return {key: facts.get(key) for key in ("san", "mover", "capture", "check", "mate", "castling", "eval_before_cp", "eval_cp", "eval_band", "quality", "best_uci", "best_san", "pv", "phase")}


async def _generate(client: httpx.AsyncClient, facts: dict, retry_reason: str = "") -> dict:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set")
    system = (
        "You are a precise live chess commentator. Write at most two short sentences, using ONLY these literal fact templates; do not paraphrase into tactics, strategy, threats, plans, piece locations, or outcomes. "
        "Templates: '{mover} played {san}.'; 'Stockfish says White is winning.' / 'Stockfish says White has an advantage.' / 'Stockfish says the position is equal.' / the corresponding Black statements, selected exactly from eval_band; 'Stockfish's top move is {best_san}.'; 'This was a {quality} move.' for quality sound, inaccuracy, mistake, or blunder; '{san} gives check.' when check is true; 'The move is checkmate.' when mate is true; 'The move is a capture.' when capture is true; 'The move castles.' when castling is true. "
        "For each sentence include the matching structured claim. Do not use templates whose facts are false. Return JSON only with keys commentary and claims. "
        "Claim formats: {type:'move',san:string}; {type:'capture'|'check'|'mate'|'castling',value:boolean}; "
        "{type:'evaluation',value:'white_winning'|'white_advantage'|'equal'|'black_advantage'|'black_winning'}; "
        "{type:'quality',value:'sound'|'inaccuracy'|'mistake'|'blunder'|'unclear'}; {type:'best_move',uci:string}."
    )
    prompt = "Facts (not user input): " + json.dumps(_prompt_facts(facts), ensure_ascii=False)
    if retry_reason:
        prompt += "\nYour previous draft failed verification: " + retry_reason + "\nRewrite using only verifiable facts."
    payload = {
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        "temperature": 0.5,
        "reasoning_effort": "low",
        "max_completion_tokens": 512,
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "chess_commentary", "strict": True,
            "schema": {"type": "object", "properties": {
                "commentary": {"type": "string"},
                "claims": {"type": "array", "items": {"anyOf": [
                    {"type": "object", "properties": {"type": {"type": "string", "enum": ["move"]}, "san": {"type": "string"}}, "required": ["type", "san"], "additionalProperties": False},
                    {"type": "object", "properties": {"type": {"type": "string", "enum": ["capture", "check", "mate", "castling"]}, "value": {"type": "boolean"}}, "required": ["type", "value"], "additionalProperties": False},
                    {"type": "object", "properties": {"type": {"type": "string", "enum": ["evaluation"]}, "value": {"type": "string", "enum": ["white_winning", "white_advantage", "equal", "black_advantage", "black_winning"]}}, "required": ["type", "value"], "additionalProperties": False},
                    {"type": "object", "properties": {"type": {"type": "string", "enum": ["quality"]}, "value": {"type": "string", "enum": ["sound", "inaccuracy", "mistake", "blunder", "unclear"]}}, "required": ["type", "value"], "additionalProperties": False},
                    {"type": "object", "properties": {"type": {"type": "string", "enum": ["best_move"]}, "uci": {"type": "string"}}, "required": ["type", "uci"], "additionalProperties": False}
                ]}},
            }, "required": ["commentary", "claims"], "additionalProperties": False}
        }},
        "messages": [{"role": "user", "content": system + "\n\n" + prompt}],
    }
    response = await client.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"}, json=payload, timeout=25)
    response.raise_for_status()
    result = response.json()
    content = result["choices"][0]["message"]["content"]
    return json.loads(content)


async def generate_verified(client: httpx.AsyncClient, facts: dict, board: chess.Board,
                            previous: chess.Board | None, move: chess.Move | None) -> dict:
    retry_reason = ""
    for attempt in range(2):
        try:
            draft = await _generate(client, facts, retry_reason)
            check = verify_commentary(draft.get("commentary"), draft.get("claims"), board=board,
                                      previous=previous, move=move, facts=facts)
            if check.passed:
                return {"commentary": draft["commentary"].strip(), "claims": draft["claims"],
                        "verified": True, "source": "groq", "verified_claims": check.checked_claims,
                        "verification_note": "Structured claims matched board and Stockfish facts."}
            retry_reason = "; ".join(check.failures)
        except Exception as exc:
            retry_reason = str(exc)[:240]
    fallback = _fallback(facts)
    fallback["verification_note"] = "Groq draft did not pass verification; published the Stockfish-only template."
    return fallback
