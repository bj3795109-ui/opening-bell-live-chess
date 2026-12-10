from __future__ import annotations
import asyncio, base64, hashlib, hmac, json, os, re, secrets
from collections import defaultdict, deque
from collections.abc import Mapping
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode
import chess, httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from services.auth import (
    AuthError,
    OAUTH_COOKIE,
    OAUTH_TTL_SECONDS,
    SESSION_COOKIE,
    SESSION_TTL_SECONDS,
    authenticate_user,
    create_session_token,
    google_oauth_enabled,
    init_auth_db,
    register_user,
    sign_token,
    upsert_google_user,
    verify_session_token,
    verify_token,
)
from services.commentary import generate_verified
from services.engine import engine_status, evaluate, start_engine, stop_engine
load_dotenv()
LICHESS = "https://lichess.org"
CHANNELS = ["best", "blitz", "bullet", "rapid", "classical"]
SPEED_NAMES = {"best": "Top rated", "blitz": "Blitz", "bullet": "Bullet", "rapid": "Rapid", "classical": "Classical"}
MAX_LIVE_GAMES = max(1, min(8, int(os.getenv("MAX_LIVE_GAMES", "5"))))
ROOMS: dict[str, dict[str, Any]] = {}
MEMBERS: dict[str, dict[WebSocket, str]] = defaultdict(dict)
CHAT_HISTORY: dict[str, deque[dict[str, Any]]] = defaultdict(lambda: deque(maxlen=100))
CHAT_LOCKS: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
CHAT_RATE: dict[WebSocket, deque[float]] = defaultdict(deque)
GAME_STATE: dict[str, dict[str, Any]] = {}
GAME_LOCKS: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
JOINING: set[WebSocket] = set()
PENDING: dict[WebSocket, list[dict[str, Any]]] = defaultdict(list)
INGEST_TASKS: dict[str, asyncio.Task] = {}
HTTP: httpx.AsyncClient | None = None
TV_REFRESHED_AT = 0.0
TV_ERROR: str | None = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global HTTP
    HTTP = httpx.AsyncClient(headers={"User-Agent": "OpeningBell/0.2 (live chess commentary prototype)"}, timeout=httpx.Timeout(15.0, connect=15.0, read=None))
    await asyncio.to_thread(init_auth_db)
    await start_engine()
    yield
    for task in list(INGEST_TASKS.values()): task.cancel()
    if INGEST_TASKS: await asyncio.gather(*INGEST_TASKS.values(), return_exceptions=True)
    await stop_engine()
    await HTTP.aclose()
    HTTP = None

app = FastAPI(title="Opening Bell — Live Chess Rooms", lifespan=lifespan)

@app.middleware("http")
async def no_stale_static_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path in {"/", "/index.html", "/app.js", "/styles.css"}:
        response.headers.setdefault("Cache-Control", "no-cache")
    return response
class CreateRoom(BaseModel):
    game_id: str
    display_name: str = Field(default="Guest", max_length=24)

class AuthCredentials(BaseModel):
    username: str
    password: str

def _is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"

def _set_session_cookie(response: Response, request: Request, user: dict[str, Any]) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=create_session_token(user),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )

async def current_user_from_cookies(cookies: Mapping[str, str]) -> dict[str, Any] | None:
    token = cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return await asyncio.to_thread(verify_session_token, token)

def room_id_for(game_id: str) -> str: return f"lichess-{game_id}"
def viewers_for_game(game_id: str) -> int: return sum(len(MEMBERS[rid]) for rid, room in ROOMS.items() if room.get("game_id") == game_id)
def chat_members_for_game(game_id: str) -> list[tuple[str, WebSocket]]:
    return [(rid, ws) for rid, room in ROOMS.items() if room.get("game_id") == game_id for ws in list(MEMBERS[rid])]
def public_room(room: dict[str, Any]) -> dict[str, Any]:
    game_id = room["game_id"]; state = GAME_STATE.get(game_id, {})
    return {**room, "viewer_count": viewers_for_game(game_id), "fen": state.get("fen", room.get("fen", chess.STARTING_FEN)),
            "last_move": state.get("last_move"), "eval_cp": state.get("eval_cp"), "eval_before_cp": state.get("eval_before_cp"),
            "best_san": state.get("best_san"), "pv": state.get("pv", []), "depth": state.get("depth"),
            "last_seq": state.get("last_seq", 0), "status": state.get("status", "waiting"),
            "latest_commentary": state.get("latest_commentary"), "engine_ready": engine_status()["ready"],
            "lichess_url": f"https://lichess.org/{game_id}"}

async def refresh_tv_rooms(force: bool = False) -> None:
    global TV_REFRESHED_AT, TV_ERROR
    now = asyncio.get_running_loop().time()
    if not force and now - TV_REFRESHED_AT < 25: return
    TV_REFRESHED_AT = now
    if HTTP is None: TV_ERROR = "Application is starting"; return
    try:
        response = await HTTP.get(f"{LICHESS}/api/tv/channels", timeout=15); response.raise_for_status(); channels = response.json(); seen = set()
        for channel in CHANNELS:
            game = channels.get(channel) or {}; game_id = game.get("gameId")
            if not game_id or game_id in seen: continue
            seen.add(game_id); rid = room_id_for(game_id); user = game.get("user") or {}; player = user.get("name") or "Lichess player"; color = game.get("color", "white")
            current = ROOMS.get(rid, {})
            ROOMS[rid] = {**current, "id": rid, "game_id": game_id, "channel": channel,
                          "event": f"Lichess TV · {SPEED_NAMES.get(channel, channel.title())}", "speed": SPEED_NAMES.get(channel, channel.title()),
                          "white": current.get("white") or (player if color == "white" else "White"),
                          "black": current.get("black") or (player if color == "black" else "Black"),
                          "white_rating": current.get("white_rating") or (game.get("rating") if color == "white" else None),
                          "black_rating": current.get("black_rating") or (game.get("rating") if color == "black" else None),
                          "source": "lichess", "status": current.get("status", "waiting")}
        for rid, old in list(ROOMS.items()):
            if not old.get("custom") and old.get("game_id") not in seen and viewers_for_game(old.get("game_id", "")) == 0:
                ROOMS.pop(rid, None)
        TV_ERROR = None
    except (httpx.HTTPError, ValueError, KeyError) as exc: TV_ERROR = f"Could not refresh the Lichess TV list: {exc}"

@app.get("/api/auth/me")
async def auth_me(request: Request):
    user = await current_user_from_cookies(request.cookies)
    return {"authenticated": user is not None, "user": user, "google_enabled": google_oauth_enabled()}


def _safe_next_url(raw: str | None) -> str:
    if not raw or not raw.startswith("/") or raw.startswith("//"):
        return "/"
    return raw


def _google_redirect_uri(request: Request) -> str:
    configured = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    if configured:
        return configured
    scheme = "https" if _is_https(request) else request.url.scheme
    raw_host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    host = raw_host.split(",")[0].strip()
    return f"{scheme}://{host}/api/auth/google/callback"


def _auth_error_redirect(message: str, next_url: str = "/") -> RedirectResponse:
    sep = "&" if "?" in next_url else "?"
    return RedirectResponse(url=f"{next_url}{sep}{urlencode({'auth_error': message})}", status_code=302)


@app.get("/api/auth/google/login")
async def google_login(request: Request, next: str = "/"):
    next_url = _safe_next_url(next)
    if not google_oauth_enabled():
        return _auth_error_redirect("Google sign-in is not configured on this server yet.", next_url)
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    params = urlencode({
        "client_id": client_id,
        "redirect_uri": _google_redirect_uri(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    resp = RedirectResponse(url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}", status_code=302)
    resp.set_cookie(
        key=OAUTH_COOKIE,
        value=sign_token({"state": state, "verifier": verifier, "next": next_url}, OAUTH_TTL_SECONDS),
        max_age=OAUTH_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )
    return resp


@app.get("/api/auth/google/callback")
async def google_callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    oauth_data = verify_token(request.cookies.get(OAUTH_COOKIE))
    next_url = _safe_next_url(oauth_data.get("next") if oauth_data else "/")
    if error:
        resp = _auth_error_redirect("Google sign-in was cancelled.", next_url)
        resp.delete_cookie(OAUTH_COOKIE, path="/")
        return resp
    if not oauth_data or not code or not state or not hmac.compare_digest(str(oauth_data.get("state", "")), state):
        resp = _auth_error_redirect("Google sign-in session expired. Please try again.", next_url)
        resp.delete_cookie(OAUTH_COOKIE, path="/")
        return resp
    if HTTP is None or not google_oauth_enabled():
        resp = _auth_error_redirect("Google sign-in is unavailable right now.", next_url)
        resp.delete_cookie(OAUTH_COOKIE, path="/")
        return resp
    try:
        token_res = await HTTP.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": os.getenv("GOOGLE_CLIENT_ID", "").strip(),
                "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
                "redirect_uri": _google_redirect_uri(request),
                "grant_type": "authorization_code",
                "code_verifier": oauth_data["verifier"],
            },
            timeout=15,
        )
        token_res.raise_for_status()
        access_token = token_res.json().get("access_token")
        if not access_token:
            raise ValueError("Missing access token")
        info_res = await HTTP.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        info_res.raise_for_status()
        profile = info_res.json()
        sub = str(profile.get("sub") or "").strip()
        email = str(profile.get("email") or "").strip()
        if not sub or not email or profile.get("email_verified") is False:
            raise ValueError("Unverified Google account")
        user = await asyncio.to_thread(upsert_google_user, sub, email, profile.get("name"))
    except Exception:
        resp = _auth_error_redirect("Could not complete Google sign-in. Please try again.", next_url)
        resp.delete_cookie(OAUTH_COOKIE, path="/")
        return resp
    resp = RedirectResponse(url=next_url, status_code=302)
    resp.delete_cookie(OAUTH_COOKIE, path="/")
    _set_session_cookie(resp, request, user)
    return resp

@app.post("/api/auth/register")
async def auth_register(body: AuthCredentials, request: Request, response: Response):
    try:
        user = await asyncio.to_thread(register_user, body.username, body.password)
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    _set_session_cookie(response, request, user)
    return {"authenticated": True, "user": user}

@app.post("/api/auth/login")
async def auth_login(body: AuthCredentials, request: Request, response: Response):
    try:
        user = await asyncio.to_thread(authenticate_user, body.username, body.password)
    except AuthError as exc:
        raise HTTPException(exc.status_code, exc.message) from exc
    _set_session_cookie(response, request, user)
    return {"authenticated": True, "user": user}

@app.post("/api/auth/logout")
async def auth_logout(request: Request, response: Response):
    response.delete_cookie(key=SESSION_COOKIE, httponly=True, samesite="lax", secure=_is_https(request), path="/")
    return {"authenticated": False, "user": None}

@app.get("/api/health")
async def health():
    await refresh_tv_rooms(); eng = engine_status()
    return {"ok": True, "lichess_connected": TV_ERROR is None, "lichess_error": TV_ERROR, "engine_ready": eng["ready"], "engine_path": eng["path"],
            "engine_error": eng["error"], "groq_configured": bool(os.getenv("GROQ_API_KEY")), "websocket": "ready",
            "active_game_streams": sum(not t.done() for t in INGEST_TASKS.values()), "stream_limit": MAX_LIVE_GAMES}

@app.get("/api/rooms")
async def list_rooms():
    await refresh_tv_rooms()
    return sorted([public_room(room) for room in ROOMS.values()], key=lambda r: CHANNELS.index(r["channel"]) if r.get("channel") in CHANNELS else 99)

@app.get("/api/rooms/{room_id}")
async def get_room(room_id: str):
    await refresh_tv_rooms(); room = ROOMS.get(room_id)
    if not room: raise HTTPException(404, "That Lichess TV game is no longer listed.")
    return public_room(room)

@app.post("/api/rooms")
async def create_room(body: CreateRoom, request: Request):
    await refresh_tv_rooms(); game = next((r for r in ROOMS.values() if r["game_id"] == body.game_id), None)
    if not game: raise HTTPException(404, "Choose a current Lichess TV game first.")
    user = await current_user_from_cookies(request.cookies)
    rid = f"room-{body.game_id}-{os.urandom(3).hex()}"; name = user["username"] if user else (re.sub(r"[^\w -]", "", body.display_name).strip()[:24] or "Guest")
    ROOMS[rid] = {**game, "id": rid, "custom": True, "created_by": name}
    return {**public_room(ROOMS[rid]), "share_url": f"/?room={rid}"}

async def broadcast_game(game_id: str, event: dict[str, Any]) -> None:
    stale = []
    for rid, room in list(ROOMS.items()):
        if room.get("game_id") != game_id: continue
        for ws in list(MEMBERS[rid]):
            if ws in JOINING: PENDING[ws].append(event); continue
            try: await ws.send_json(event)
            except Exception: stale.append((rid, ws))
    for rid, ws in stale: MEMBERS[rid].pop(ws, None)

async def emit_game_event(game_id: str, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    async with GAME_LOCKS[game_id]:
        state = GAME_STATE.setdefault(game_id, {"history": deque(maxlen=240), "commentaries": deque(maxlen=35), "last_seq": 0})
        state["last_seq"] += 1
        event = {"type": "game_event", "event_type": event_type, "game_id": game_id, "seq": state["last_seq"], "time": datetime.now(timezone.utc).timestamp(), **data}
        if event_type == "position":
            state.update({k: data[k] for k in ("fen", "last_move", "move_uci", "mover", "ply", "white_clock", "black_clock", "fullmove_number") if k in data}); state["status"] = "live"
        elif event_type == "evaluation": state.update({k: data[k] for k in ("eval_cp", "eval_before_cp", "best_uci", "best_san", "pv", "depth", "quality", "quality_loss") if k in data})
        elif event_type == "commentary": state["latest_commentary"] = data; state["commentaries"].append(event)
        elif event_type == "status": state["status"] = data.get("status", "live"); state["status_message"] = data.get("message")
        state["history"].append(event); await broadcast_game(game_id, event); return event

def update_players_from_metadata(game_id: str, metadata: dict[str, Any]) -> None:
    players = metadata.get("players")
    if not isinstance(players, dict): return
    room = next((r for r in ROOMS.values() if r.get("game_id") == game_id), None)
    if not room: return
    for color in ("white", "black"):
        player = players.get(color) or {}; user = player.get("user") or {}
        if user.get("name"): room[color] = user["name"]
        if player.get("rating"): room[f"{color}_rating"] = player["rating"]

def phase_for(board: chess.Board) -> str:
    if board.fullmove_number <= 12: return "opening"
    if len(board.piece_map()) <= 12: return "endgame"
    return "middlegame"

def quality_facts(before_cp: int | None, after_cp: int, mover: str) -> tuple[str, int | None]:
    if before_cp is None: return "unclear", None
    loss = (1 if mover == "white" else -1) * (before_cp - after_cp)
    if loss >= 300: return "blunder", loss
    if loss >= 150: return "mistake", loss
    if loss >= 80: return "inaccuracy", loss
    return "sound", loss

async def analyze_position(game_id: str, board: chess.Board, previous_board: chess.Board | None, move: chess.Move | None, san: str | None) -> None:
    state = GAME_STATE.setdefault(game_id, {"history": deque(maxlen=240), "commentaries": deque(maxlen=35), "last_seq": 0}); before_cp = state.get("eval_cp")
    try: analysis = await evaluate(board.fen())
    except Exception as exc:
        await emit_game_event(game_id, "status", {"status": "engine_unavailable", "message": str(exc)[:160]}); return
    mover = "white" if previous_board and previous_board.turn == chess.WHITE else "black"
    quality, loss = quality_facts(before_cp, analysis["eval_cp"], mover) if san else ("unclear", None)
    eval_class = "white_winning" if analysis["eval_cp"] >= 350 else "white_advantage" if analysis["eval_cp"] >= 150 else "black_winning" if analysis["eval_cp"] <= -350 else "black_advantage" if analysis["eval_cp"] <= -150 else "equal"
    evaluation = {**analysis, "eval_before_cp": before_cp, "quality": quality, "quality_loss": loss, "eval_band": eval_class, "phase": phase_for(board)}
    await emit_game_event(game_id, "evaluation", evaluation)
    if not san:
        score = analysis["eval_cp"] / 100
        text = f"Stockfish evaluates the current position at {score:+.2f} for White."
        if analysis.get("best_san"):
            text += f" Its top move is {analysis['best_san']}."
        await emit_game_event(game_id, "commentary", {"commentary": text, "claims": [], "verified": True,
            "source": "stockfish", "verified_claims": 0, "verification_note": "Deterministic Stockfish position summary.",
            "san": "Current position", "move_number": board.fullmove_number, "eval_cp": analysis["eval_cp"], "quality": "unclear"})
        return
    capture = bool(previous_board and move and previous_board.is_capture(move)); check = board.is_check(); mate = board.is_checkmate(); castling = bool(previous_board and move and previous_board.is_castling(move))
    facts = {**evaluation, "san": san, "mover": mover, "capture": capture, "check": check, "mate": mate, "castling": castling, "move_number": board.fullmove_number}
    commentary = await generate_verified(HTTP, facts, board, previous_board, move)
    await emit_game_event(game_id, "commentary", {**commentary, "san": san, "move_number": board.fullmove_number, "eval_cp": analysis["eval_cp"], "quality": quality})

async def process_stream_entry(game_id: str, entry: Any) -> None:
    if isinstance(entry, list):
        for item in entry: await process_stream_entry(game_id, item)
        return
    if not isinstance(entry, dict): return
    if "players" in entry and "fen" not in entry:
        update_players_from_metadata(game_id, entry)
        room = next((r for r in ROOMS.values() if r.get("game_id") == game_id), {})
        await emit_game_event(game_id, "metadata", {"white": room.get("white", "White"), "black": room.get("black", "Black"), "white_rating": room.get("white_rating"), "black_rating": room.get("black_rating")})
        if entry.get("status") and entry.get("status") != "started":
            await emit_game_event(game_id, "status", {"status": "finished", "message": f"Game finished: {entry['status']}"})
            GAME_STATE.setdefault(game_id, {})["finished"] = True
        return
    fen = entry.get("fen")
    if not fen: return
    try: board = chess.Board(fen)
    except ValueError: return
    state = GAME_STATE.setdefault(game_id, {"history": deque(maxlen=240), "commentaries": deque(maxlen=35), "last_seq": 0}); previous_fen = state.get("fen")
    if previous_fen == fen: return
    previous_board = chess.Board(previous_fen) if previous_fen else None
    if previous_board and board.ply() <= previous_board.ply(): return
    move = None; san = None; uci = entry.get("lm")
    if previous_board and uci:
        try: move = previous_board.parse_uci(uci); san = previous_board.san(move)
        except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError): move = None; san = None
    await emit_game_event(game_id, "position", {"fen": fen, "last_move": san, "move_uci": uci,
        "from_square": chess.square_name(move.from_square) if move else None, "to_square": chess.square_name(move.to_square) if move else None,
        "mover": ("white" if previous_board.turn == chess.WHITE else "black") if previous_board else None,
        "ply": board.ply(), "fullmove_number": board.fullmove_number, "white_clock": entry.get("wc"), "black_clock": entry.get("bc")})
    await analyze_position(game_id, board, previous_board, move, san)

async def game_ingest_loop(game_id: str) -> None:
    delay = 2
    while viewers_for_game(game_id) > 0 and HTTP is not None:
        try:
            async with HTTP.stream("GET", f"{LICHESS}/api/stream/game/{game_id}", headers={"Accept": "application/x-ndjson"}, timeout=None) as response:
                response.raise_for_status(); await emit_game_event(game_id, "status", {"status": "live", "message": "Connected to Lichess"}); delay = 2
                async for line in response.aiter_lines():
                    if viewers_for_game(game_id) == 0: return
                    if not line.strip(): continue
                    try:
                        await process_stream_entry(game_id, json.loads(line))
                        if GAME_STATE.get(game_id, {}).get("finished"):
                            return
                    except (json.JSONDecodeError, ValueError) as exc:
                        await emit_game_event(game_id, "status", {"status": "feed_error", "message": str(exc)[:120]})
        except asyncio.CancelledError: raise
        except (httpx.HTTPError, ValueError) as exc:
            await emit_game_event(game_id, "status", {"status": "reconnecting", "message": f"Lichess stream reconnecting: {exc}"[:180]}); await asyncio.sleep(delay); delay = min(delay * 2, 20)

def start_game_stream(game_id: str) -> bool:
    task = INGEST_TASKS.get(game_id)
    if task and not task.done() and task.cancelling() == 0: return True
    if sum(not t.done() for t in INGEST_TASKS.values()) >= MAX_LIVE_GAMES: return False
    task = asyncio.create_task(game_ingest_loop(game_id), name=f"lichess-{game_id}")
    INGEST_TASKS[game_id] = task
    def clear_finished(done: asyncio.Task) -> None:
        if INGEST_TASKS.get(game_id) is done:
            INGEST_TASKS.pop(game_id, None)
    task.add_done_callback(clear_finished)
    return True

@app.websocket("/ws/rooms/{room_id}")
async def room_socket(websocket: WebSocket, room_id: str):
    await refresh_tv_rooms(); room = ROOMS.get(room_id)
    if not room: await websocket.close(code=4404, reason="Lichess game not found"); return
    game_id = room["game_id"]
    user = await current_user_from_cookies(websocket.cookies)
    authenticated = user is not None
    name = user["username"] if user else "A viewer"
    try: last_seq = max(0, int(websocket.query_params.get("last_seq", "0")))
    except ValueError: last_seq = 0
    await websocket.accept(); MEMBERS[room_id][websocket] = name; JOINING.add(websocket); PENDING[websocket] = []
    can_stream = start_game_stream(game_id)
    async with GAME_LOCKS[game_id]:
        state = GAME_STATE.get(game_id, {}); events = list(state.get("history", [])); snapshot_seq = state.get("last_seq", 0)
        replay = [event for event in events if event.get("seq", 0) > last_seq]
        await websocket.send_json({"type": "snapshot", "room": public_room(room), "fen": state.get("fen", chess.STARTING_FEN),
            "last_seq": snapshot_seq, "eval_cp": state.get("eval_cp"), "best_san": state.get("best_san"), "pv": state.get("pv", []),
            "depth": state.get("depth"), "latest_commentary": state.get("latest_commentary"), "commentaries": list(state.get("commentaries", [])),
            "events": replay, "chat": list(CHAT_HISTORY[game_id]), "stream_available": can_stream, "status": state.get("status", "waiting"),
            "engine": engine_status(), "authenticated": authenticated, "username": user["username"] if user else None})
        pending = PENDING.pop(websocket, []); JOINING.discard(websocket)
        for event in pending:
            if event.get("seq", 0) > snapshot_seq: await websocket.send_json(event)
    await broadcast_game(game_id, {"type": "presence", "viewer_count": viewers_for_game(game_id), "name": name, "action": "joined"})
    if not can_stream: await websocket.send_json({"type": "room_error", "message": f"Live stream limit reached ({MAX_LIVE_GAMES} games). Try again shortly."})
    try:
        while True:
            data = await websocket.receive_json()
            if data.get("type") == "keepalive": await websocket.send_json({"type": "keepalive_ack"}); continue
            if data.get("type") != "chat": await websocket.send_json({"type": "error", "message": "Unsupported room event."}); continue
            if not authenticated:
                await websocket.send_json({"type": "error", "message": "Please sign in to send messages."})
                continue
            text = str(data.get("text", "")).strip()
            if not text or len(text) > 400:
                await websocket.send_json({"type": "error", "message": "Messages must be 1–400 characters."})
                continue
            now = asyncio.get_running_loop().time()
            sent = CHAT_RATE[websocket]
            while sent and now - sent[0] >= 10:
                sent.popleft()
            if len(sent) >= 5:
                await websocket.send_json({"type": "error", "message": "Slow mode: wait a few seconds before sending again."})
                continue
            sent.append(now)
            msg = {"type": "chat", "name": name, "text": text, "time": datetime.now(timezone.utc).timestamp()}
            async with CHAT_LOCKS[game_id]:
                CHAT_HISTORY[game_id].append(msg)
                stale = []
                for member_room, member in chat_members_for_game(game_id):
                    try:
                        await member.send_json(msg)
                    except Exception:
                        stale.append((member_room, member))
                for member_room, member in stale:
                    MEMBERS[member_room].pop(member, None)
    except WebSocketDisconnect: pass
    finally:
        MEMBERS[room_id].pop(websocket, None); JOINING.discard(websocket); PENDING.pop(websocket, None); CHAT_RATE.pop(websocket, None)
        await broadcast_game(game_id, {"type": "presence", "viewer_count": viewers_for_game(game_id), "name": name, "action": "left"})
        if viewers_for_game(game_id) == 0:
            task = INGEST_TASKS.get(game_id)
            if task and not task.done(): task.cancel()

app.mount("/", StaticFiles(directory="web", html=True), name="web")

