from __future__ import annotations
import asyncio, base64, hashlib, hmac, json, os, re, secrets, time
from collections import defaultdict, deque
from collections.abc import Mapping
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode, urlparse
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
from services import metrics
from services.analysis_client import AnalysisClient
from services.commentary import compose
from services.motifs import Motif
from services.openings import book_size
load_dotenv()
ANALYSIS = AnalysisClient()
PLAY_ROOMS = os.getenv("DISABLE_PLAY_ROOMS", "0") != "1"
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
MOVE_LOCKS: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
ANALYSIS_LOCKS: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
ANALYSIS_TASKS: set[asyncio.Task] = set()
CLOCK_TASKS: dict[str, asyncio.Task] = {}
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
    await ANALYSIS.start()
    yield
    for task in list(INGEST_TASKS.values()): task.cancel()
    if INGEST_TASKS: await asyncio.gather(*INGEST_TASKS.values(), return_exceptions=True)
    for task in list(ANALYSIS_TASKS): task.cancel()
    if ANALYSIS_TASKS: await asyncio.gather(*ANALYSIS_TASKS, return_exceptions=True)
    for task in list(CLOCK_TASKS.values()): task.cancel()
    if CLOCK_TASKS: await asyncio.gather(*CLOCK_TASKS.values(), return_exceptions=True)
    CLOCK_TASKS.clear()
    GAME_LOCKS.clear(); MOVE_LOCKS.clear(); ANALYSIS_LOCKS.clear(); CHAT_LOCKS.clear()
    await ANALYSIS.stop()
    await HTTP.aclose()
    HTTP = None

app = FastAPI(title="Opening Bell — Live Chess Rooms", lifespan=lifespan)

@app.middleware("http")
async def no_stale_static_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path in {"/", "/index.html", "/app.js", "/scene3d.js", "/styles.css"}:
        response.headers.setdefault("Cache-Control", "no-cache")
    return response
class CreateRoom(BaseModel):
    game_id: str
    display_name: str = Field(default="Guest", max_length=24)

class CreatePlayRoom(BaseModel):
    color: str = Field(default="white")
    minutes: int = Field(default=10)
    increment: int = Field(default=10)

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
def _snapshot_clocks(state: dict[str, Any]) -> tuple[float | None, float | None]:
    wc = state.get("white_clock")
    bc = state.get("black_clock")
    if wc is None or bc is None:
        return wc, bc
    wc_f, bc_f = float(wc), float(bc)
    updated = state.get("clock_updated_at")
    if updated is not None and not state.get("finished"):
        elapsed = max(0.0, time.time() - float(updated))
        if state.get("turn", "white") == "white":
            wc_f = max(0.0, wc_f - elapsed)
        else:
            bc_f = max(0.0, bc_f - elapsed)
    return round(wc_f, 2), round(bc_f, 2)

def _remove_room_data(room_id: str) -> dict[str, Any] | None:
    room = ROOMS.pop(room_id, None)
    if not room:
        return None
    MEMBERS.pop(room_id, None)
    game_id = room.get("game_id")
    still_referenced = any(r.get("game_id") == game_id for r in ROOMS.values())
    if game_id and not still_referenced:
        _cancel_clock_task(game_id)
        GAME_STATE.pop(game_id, None)
        CHAT_HISTORY.pop(game_id, None)
        if room.get("source") != "play":
            t = INGEST_TASKS.pop(game_id, None)
            if t and not t.done():
                t.cancel()
    return room

def _cleanup_stale_rooms() -> None:
    now = time.time()
    for rid, room in list(ROOMS.items()):
        if not room.get("custom") and room.get("source") != "play":
            continue
        if MEMBERS.get(rid):
            room["empty_since"] = None
            continue
        empty_since = room.get("empty_since")
        if empty_since is None:
            empty_since = room.get("created_at") or now
            room["empty_since"] = empty_since
        state = GAME_STATE.get(room.get("game_id", ""), {})
        if room.get("source") != "play":
            ttl = 25.0
        elif state.get("finished"):
            ttl = 20.0
        else:
            ttl = 120.0
        if now - float(empty_since) >= ttl:
            _remove_room_data(rid)

def _cancel_clock_task(game_id: str) -> None:
    task = CLOCK_TASKS.pop(game_id, None)
    if task and not task.done():
        task.cancel()

async def _clock_timeout_worker(game_id: str, delay_seconds: float, expected_turn: str) -> None:
    try:
        await asyncio.sleep(max(0.05, delay_seconds))
        timeout_msg = None
        wc = bc = None
        async with MOVE_LOCKS[game_id]:
            room = ROOMS.get(game_id)
            state = GAME_STATE.get(game_id)
            if not room or not state or state.get("finished") or state.get("clock_updated_at") is None:
                return
            if state.get("turn") != expected_turn:
                return
            wc, bc = _snapshot_clocks(state)
            remaining = wc if expected_turn == "white" else bc
            if remaining is None or remaining > 0.05:
                return
            if expected_turn == "white":
                wc = 0.0
                timeout_msg = f"Black wins on time — {room['white']} ran out of time."
            else:
                bc = 0.0
                timeout_msg = f"White wins on time — {room['black']} ran out of time."
            state["white_clock"] = wc
            state["black_clock"] = bc
            state["clock_updated_at"] = None
            state["finished"] = True
            room["status"] = "finished"
        if timeout_msg:
            await emit_game_event(game_id, "status", {
                "status": "finished", "message": timeout_msg,
                "white_clock": wc, "black_clock": bc, "clock_updated_at": None,
            })
    except asyncio.CancelledError:
        pass

def _schedule_clock_timeout(game_id: str, delay_seconds: float | None, expected_turn: str) -> None:
    _cancel_clock_task(game_id)
    if delay_seconds is None:
        return
    task = asyncio.create_task(_clock_timeout_worker(game_id, delay_seconds, expected_turn), name=f"clock-{game_id}")
    CLOCK_TASKS[game_id] = task

def _legal_moves_map(board: chess.Board) -> dict[str, list[str]]:
    moves: dict[str, list[str]] = {}
    for mv in board.legal_moves:
        src = chess.square_name(mv.from_square)
        dst = chess.square_name(mv.to_square)
        bucket = moves.setdefault(src, [])
        if dst not in bucket:
            bucket.append(dst)
    return moves

def _legal_moves_for_state(state: dict[str, Any]) -> dict[str, list[str]]:
    if state.get("finished"):
        return {}
    cached = state.get("legal_moves")
    if isinstance(cached, dict):
        return cached
    try:
        board = chess.Board(state.get("fen", chess.STARTING_FEN))
        legal = _legal_moves_map(board)
        state["legal_moves"] = legal
        return legal
    except ValueError:
        return {}

def public_room(room: dict[str, Any]) -> dict[str, Any]:
    game_id = room["game_id"]; rid = room.get("id", game_id); state = GAME_STATE.get(game_id, {})
    wc, bc = _snapshot_clocks(state) if room.get("source") == "play" else (state.get("white_clock"), state.get("black_clock"))
    return {**room, "source": room.get("source", "lichess"), "viewer_count": viewers_for_game(game_id),
            "fen": state.get("fen", room.get("fen", chess.STARTING_FEN)),
            "turn": state.get("turn", "white"), "finished": state.get("finished", False),
            "status_message": state.get("status_message"),
            "white_clock": wc, "black_clock": bc,
            "clock_updated_at": state.get("clock_updated_at"),
            "increment_seconds": state.get("increment_seconds", room.get("increment_seconds")),
            "legal_moves": _legal_moves_for_state(state) if room.get("source") == "play" else None,
            "last_move": state.get("last_move"), "eval_cp": state.get("eval_cp"), "eval_before_cp": state.get("eval_before_cp"),
            "best_san": state.get("best_san"), "pv": state.get("pv", []), "depth": state.get("depth"),
            "last_seq": state.get("last_seq", 0), "status": state.get("status", room.get("status", "waiting")),
            "latest_commentary": state.get("latest_commentary"), "engine_ready": ANALYSIS.status()["ready"],
            "invite_player_url": f"/?room={rid}&role=play" if room.get("source") == "play" else None,
            "watch_url": f"/?room={rid}&role=watch",
            "lichess_url": None if room.get("source") == "play" else f"https://lichess.org/{game_id}"}

async def refresh_tv_rooms(force: bool = False) -> None:
    global TV_REFRESHED_AT, TV_ERROR
    _cleanup_stale_rooms()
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
    await refresh_tv_rooms(); eng = await ANALYSIS.health()
    return {"ok": True, "lichess_connected": TV_ERROR is None, "lichess_error": TV_ERROR, "engine_ready": eng["ready"], "engine_path": eng.get("path"),
            "engine_error": eng.get("error"), "analysis_mode": eng["mode"], "engine_pool_size": eng.get("pool_size"),
            "llm_configured": bool(os.getenv("GROQ_API_KEY")), "groq_configured": bool(os.getenv("GROQ_API_KEY")), "websocket": "ready",
            "active_game_streams": sum(not t.done() for t in INGEST_TASKS.values()), "stream_limit": MAX_LIVE_GAMES}

@app.get("/api/metrics")
async def get_metrics():
    """Operational counters: LLM call rate, first-draft pass rate, fallback rate, cache hit rates, latency percentiles."""
    return {**metrics.snapshot(), "engine": ANALYSIS.status(), "openings_book": book_size()}

@app.get("/api/config")
async def get_config():
    return {"play_rooms": PLAY_ROOMS, "analysis_mode": ANALYSIS.mode}

@app.get("/api/rooms")
async def list_rooms():
    await refresh_tv_rooms()
    return sorted(
        [public_room(room) for room in ROOMS.values()],
        key=lambda r: (0 if r.get("source") == "play" else 1, CHANNELS.index(r["channel"]) if r.get("channel") in CHANNELS else 99),
    )

@app.get("/api/rooms/{room_id}")
async def get_room(room_id: str):
    if room_id in ROOMS and ROOMS[room_id].get("source") == "play":
        return public_room(ROOMS[room_id])
    await refresh_tv_rooms(); room = ROOMS.get(room_id)
    if not room: raise HTTPException(404, "That Lichess TV game is no longer listed.")
    return public_room(room)

@app.post("/api/rooms")
async def create_room(body: CreateRoom, request: Request):
    await refresh_tv_rooms(); game = next((r for r in ROOMS.values() if r["game_id"] == body.game_id), None)
    if not game: raise HTTPException(404, "Choose a current Lichess TV game first.")
    user = await current_user_from_cookies(request.cookies)
    rid = f"room-{body.game_id}-{os.urandom(3).hex()}"; name = user["username"] if user else (re.sub(r"[^\w -]", "", body.display_name).strip()[:24] or "Guest")
    now_ts = time.time()
    ROOMS[rid] = {**game, "id": rid, "custom": True, "created_by": name, "created_by_user_id": user["id"] if user else None, "created_at": now_ts, "empty_since": now_ts}
    return {**public_room(ROOMS[rid]), "share_url": f"/?room={rid}"}

@app.delete("/api/rooms/{room_id}")
async def delete_room(room_id: str, request: Request):
    room = ROOMS.get(room_id)
    if not room:
        raise HTTPException(404, "Room not found.")
    if not room.get("custom") and room.get("source") != "play":
        raise HTTPException(400, "Default Lichess TV rooms cannot be deleted.")
    user = await current_user_from_cookies(request.cookies)
    allowed_ids = {uid for uid in (room.get("created_by_user_id"), room.get("white_user_id"), room.get("black_user_id")) if uid}
    if room.get("source") == "play":
        if not user or user["id"] not in allowed_ids:
            raise HTTPException(403, "Only the room creator or a seated player can delete this 2-player room.")
    elif allowed_ids:
        if not user or user["id"] not in allowed_ids:
            raise HTTPException(403, "Only the room creator can delete this room.")
    sockets = list(MEMBERS.get(room_id, {}).keys())
    for ws in sockets:
        try:
            await ws.send_json({"type": "room_closed", "message": "This room was deleted."})
            await ws.close(code=1000, reason="Room deleted")
        except Exception:
            pass
    _remove_room_data(room_id)
    return {"deleted": True, "id": room_id}

@app.post("/api/play-rooms")
async def create_play_room(body: CreatePlayRoom, request: Request):
    if not PLAY_ROOMS:
        raise HTTPException(404, "2-player rooms are disabled on this deployment.")
    user = await current_user_from_cookies(request.cookies)
    if not user:
        raise HTTPException(401, "Sign in to start a 2-player game.")
    choice = (body.color or "white").lower()
    if choice not in {"white", "black", "random"}:
        raise HTTPException(400, "Color must be white, black, or random.")
    if body.minutes not in {5, 10, 15, 30}:
        raise HTTPException(400, "Time control must be 5, 10, 15, or 30 minutes.")
    if body.increment not in {0, 10}:
        raise HTTPException(400, "Increment must be 0 or 10 seconds.")
    color = secrets.choice(["white", "black"]) if choice == "random" else choice
    rid = f"play-{secrets.token_hex(4)}"
    base_seconds = float(body.minutes * 60)
    tc_label = f"{body.minutes}+{body.increment}"
    now_ts = time.time()
    ROOMS[rid] = {
        "id": rid, "game_id": rid, "source": "play", "channel": "play",
        "event": f"2-Player Room · {tc_label}", "speed": tc_label,
        "time_control": tc_label, "increment_seconds": body.increment,
        "white": user["username"] if color == "white" else "Open seat",
        "black": user["username"] if color == "black" else "Open seat",
        "white_user_id": user["id"] if color == "white" else None,
        "black_user_id": user["id"] if color == "black" else None,
        "custom": True, "created_by": user["username"], "created_by_user_id": user["id"],
        "created_at": now_ts, "empty_since": now_ts, "status": "waiting",
    }
    GAME_STATE[rid] = {
        "fen": chess.STARTING_FEN, "turn": "white",
        "white_clock": base_seconds, "black_clock": base_seconds,
        "clock_updated_at": None, "increment_seconds": body.increment,
        "history": deque(maxlen=240), "commentaries": deque(maxlen=35),
        "last_seq": 0, "status": "waiting", "finished": False,
    }
    return {**public_room(ROOMS[rid]), "share_url": f"/?room={rid}"}

@app.post("/api/play-rooms/{room_id}/join")
async def join_play_room(room_id: str, request: Request):
    user = await current_user_from_cookies(request.cookies)
    if not user:
        raise HTTPException(401, "Sign in to join as a player.")
    room = ROOMS.get(room_id)
    if not room or room.get("source") != "play":
        raise HTTPException(404, "Playable room not found.")
    state = GAME_STATE.setdefault(room_id, {"fen": chess.STARTING_FEN, "turn": "white", "history": deque(maxlen=240), "commentaries": deque(maxlen=35), "last_seq": 0})
    if state.get("finished"):
        raise HTTPException(400, "This game has already finished.")
    async with MOVE_LOCKS[room_id]:
        if user["id"] in (room.get("white_user_id"), room.get("black_user_id")):
            raise HTTPException(400, "You are already seated in this game.")
        if room.get("white_user_id") is None:
            seat = "white"
        elif room.get("black_user_id") is None:
            seat = "black"
        else:
            raise HTTPException(409, "Both seats are already taken. You can still watch and chat.")
        room[seat] = user["username"]
        room[f"{seat}_user_id"] = user["id"]
        room["status"] = "live"
        if state.get("white_clock") is not None and state.get("clock_updated_at") is None:
            state["clock_updated_at"] = time.time()
            _schedule_clock_timeout(room_id, state["white_clock"], "white")
    await emit_game_event(room_id, "metadata", {
        "white": room["white"], "black": room["black"],
        "white_user_id": room["white_user_id"], "black_user_id": room["black_user_id"],
        "white_clock": state.get("white_clock"), "black_clock": state.get("black_clock"),
        "clock_updated_at": state.get("clock_updated_at"),
    })
    await emit_game_event(room_id, "status", {"status": "live", "message": f"{room['white']} vs {room['black']} · White to move"})
    return public_room(room)

@app.post("/api/play-rooms/{room_id}/resign")
async def resign_play_room(room_id: str, request: Request):
    user = await current_user_from_cookies(request.cookies)
    if not user:
        raise HTTPException(401, "Sign in required.")
    room = ROOMS.get(room_id)
    if not room or room.get("source") != "play":
        raise HTTPException(404, "Playable room not found.")
    async with MOVE_LOCKS[room_id]:
        state = GAME_STATE.setdefault(room_id, {"fen": chess.STARTING_FEN, "turn": "white", "history": deque(maxlen=240), "commentaries": deque(maxlen=35), "last_seq": 0})
        if state.get("finished"):
            raise HTTPException(400, "This game has already finished.")
        if user["id"] == room.get("white_user_id"):
            message = f"Black wins — {room['white']} resigned."
        elif user["id"] == room.get("black_user_id"):
            message = f"White wins — {room['black']} resigned."
        else:
            raise HTTPException(403, "Only seated players can resign.")
        wc, bc = _snapshot_clocks(state)
        state["white_clock"], state["black_clock"] = wc, bc
        state["clock_updated_at"] = None
        state["finished"] = True
        room["status"] = "finished"
        _cancel_clock_task(room_id)
    await emit_game_event(room_id, "status", {"status": "finished", "message": message, "white_clock": wc, "black_clock": bc, "clock_updated_at": None})
    return public_room(room)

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
            state.update({k: data[k] for k in ("fen", "last_move", "move_uci", "mover", "turn", "ply", "white_clock", "black_clock", "clock_updated_at", "legal_moves", "fullmove_number") if k in data}); state["status"] = "live"
        elif event_type == "metadata":
            room = next((r for r in ROOMS.values() if r.get("game_id") == game_id), None)
            if room:
                for key in ("white", "black", "white_user_id", "black_user_id"):
                    if key in data: room[key] = data[key]
        elif event_type == "evaluation": state.update({k: data[k] for k in ("eval_cp", "eval_before_cp", "best_uci", "best_san", "pv", "depth", "quality", "quality_loss") if k in data})
        elif event_type == "commentary": state["latest_commentary"] = data; state["commentaries"].append(event)
        elif event_type == "status":
            state["status"] = data.get("status", "live"); state["status_message"] = data.get("message")
            for k in ("white_clock", "black_clock", "clock_updated_at"):
                if k in data: state[k] = data[k]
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

async def analyze_position(game_id: str, board: chess.Board, previous_board: chess.Board | None, move: chess.Move | None, san: str | None) -> None:
    async with ANALYSIS_LOCKS[game_id]:
        state = GAME_STATE.setdefault(game_id, {"history": deque(maxlen=240), "commentaries": deque(maxlen=35), "last_seq": 0}); before_cp = state.get("eval_cp")
        has_move = bool(previous_board and move and san)
        try:
            result = await ANALYSIS.analyze(board.fen(), previous_board.fen() if has_move else None, move.uci() if has_move else None,
                                            before_cp if has_move else None)
        except Exception as exc:
            metrics.inc("analysis_errors")
            await emit_game_event(game_id, "status", {"status": "engine_unavailable", "message": str(exc)[:160]}); return
        if not result.get("cache_hit"): metrics.observe("analysis_ms", result.get("engine_ms", 0))
        evaluation = {k: result.get(k) for k in ("eval_cp", "best_uci", "best_san", "pv", "depth", "is_mate", "mate_in", "eval_before_cp", "quality",
                                                 "quality_loss", "eval_band", "phase", "cache_hit", "engine_ms")}
        await emit_game_event(game_id, "evaluation", evaluation)
        motifs = [Motif.from_dict(m) for m in result["motifs"]]
        if not has_move:
            score = result["eval_cp"] / 100
            text = f"Stockfish evaluates the current position at {score:+.2f} for White."
            if result.get("best_san"): text += f" Its top move is {result['best_san']}."
            await emit_game_event(game_id, "commentary", {"commentary": text, "claims": [], "verified": True, "source": "engine", "verified_claims": 0,
                "verification_note": "Deterministic Stockfish position summary.", "san": "Current position", "move_number": board.fullmove_number,
                "eval_cp": result["eval_cp"], "quality": "unclear", "motifs": []})
            return
        key = f"{previous_board.epd()}|{move.uci()}|{result['quality']}|{result['eval_band']}"
        commentary = await compose(HTTP, motifs, key)
        await emit_game_event(game_id, "commentary", {**commentary, "san": san, "move_number": board.fullmove_number, "eval_cp": result["eval_cp"], "quality": result["quality"]})

def schedule_analysis(game_id: str, board: chess.Board, previous_board: chess.Board | None, move: chess.Move | None, san: str | None) -> None:
    task = asyncio.create_task(analyze_position(game_id, board, previous_board, move, san), name=f"analyze-{game_id}")
    ANALYSIS_TASKS.add(task)
    task.add_done_callback(ANALYSIS_TASKS.discard)

def _game_over_message(board: chess.Board) -> str:
    outcome = board.outcome(claim_draw=True)
    if outcome is None:
        return "Game finished."
    if outcome.winner is chess.WHITE:
        return "Checkmate — White wins."
    if outcome.winner is chess.BLACK:
        return "Checkmate — Black wins."
    return f"Draw ({outcome.termination.name.lower().replace('_', ' ')})."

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
    origin = websocket.headers.get("origin")
    allowed = {o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()}
    host = (websocket.headers.get("x-forwarded-host") or websocket.headers.get("host") or "").split(",")[0].strip()
    if origin and origin not in allowed and urlparse(origin).netloc != host:
        await websocket.close(code=4403, reason="Cross-origin WebSocket rejected"); return  # blocks cross-site WebSocket hijacking
    room = ROOMS.get(room_id)
    if not room:
        await refresh_tv_rooms()
        room = ROOMS.get(room_id)
    if not room: await websocket.close(code=4404, reason="Game room not found"); return
    game_id = room["game_id"]; is_play = room.get("source") == "play"
    user = await current_user_from_cookies(websocket.cookies)
    authenticated = user is not None
    name = user["username"] if user else "A viewer"
    try: last_seq = max(0, int(websocket.query_params.get("last_seq", "0")))
    except ValueError: last_seq = 0
    await websocket.accept(); MEMBERS[room_id][websocket] = name; room["empty_since"] = None; JOINING.add(websocket); PENDING[websocket] = []
    can_stream = True if is_play else start_game_stream(game_id)
    async with GAME_LOCKS[game_id]:
        state = GAME_STATE.get(game_id, {}); events = list(state.get("history", [])); snapshot_seq = state.get("last_seq", 0)
        replay = [event for event in events if event.get("seq", 0) > last_seq]
        await websocket.send_json({"type": "snapshot", "room": public_room(room), "fen": state.get("fen", chess.STARTING_FEN),
            "last_seq": snapshot_seq, "eval_cp": state.get("eval_cp"), "best_san": state.get("best_san"), "pv": state.get("pv", []),
            "depth": state.get("depth"), "latest_commentary": state.get("latest_commentary"), "commentaries": list(state.get("commentaries", [])),
            "events": replay, "chat": list(CHAT_HISTORY[game_id]), "stream_available": can_stream, "status": state.get("status", room.get("status", "waiting")),
            "engine": ANALYSIS.status(), "authenticated": authenticated, "user_id": user["id"] if user else None, "username": user["username"] if user else None})
        pending = PENDING.pop(websocket, []); JOINING.discard(websocket)
        for event in pending:
            if event.get("seq", 0) > snapshot_seq: await websocket.send_json(event)
    await broadcast_game(game_id, {"type": "presence", "viewer_count": viewers_for_game(game_id), "name": name, "action": "joined"})
    if not can_stream: await websocket.send_json({"type": "room_error", "message": f"Live stream limit reached ({MAX_LIVE_GAMES} games). Try again shortly."})
    try:
        while True:
            data = await websocket.receive_json()
            if data.get("type") == "keepalive": await websocket.send_json({"type": "keepalive_ack"}); continue
            if data.get("type") == "move":
                if not is_play:
                    await websocket.send_json({"type": "error", "message": "Moves are only allowed in 2-player rooms."})
                    continue
                if not authenticated:
                    await websocket.send_json({"type": "error", "message": "Please sign in to make a move."})
                    continue
                if not room.get("white_user_id") or not room.get("black_user_id"):
                    await websocket.send_json({"type": "error", "message": "Waiting for an opponent to join before moving."})
                    continue
                uci = str(data.get("uci", "")).strip().lower()
                err_msg = None; next_board = None; prev_board = None; played_move = None; played_san = None; mover_color = None; next_turn = None; over_msg = None
                async with MOVE_LOCKS[game_id]:
                    state = GAME_STATE.setdefault(game_id, {"fen": chess.STARTING_FEN, "turn": "white", "history": deque(maxlen=240), "commentaries": deque(maxlen=35), "last_seq": 0})
                    if state.get("finished"):
                        err_msg = "This game has already finished."
                    else:
                        board = chess.Board(state.get("fen", chess.STARTING_FEN))
                        expected_uid = room["white_user_id"] if board.turn == chess.WHITE else room["black_user_id"]
                        if user["id"] != expected_uid:
                            err_msg = "Wait for your turn."
                        else:
                            try:
                                played_move = board.parse_uci(uci)
                                if played_move not in board.legal_moves:
                                    raise chess.IllegalMoveError("Illegal move")
                            except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError):
                                err_msg = "Illegal move."
                            else:
                                wc, bc = _snapshot_clocks(state)
                                mover_color = "white" if board.turn == chess.WHITE else "black"
                                remaining = wc if mover_color == "white" else bc
                                if remaining is not None and remaining <= 0:
                                    if mover_color == "white":
                                        wc = 0.0
                                        timeout_msg = f"Black wins on time — {room['white']} ran out of time."
                                    else:
                                        bc = 0.0
                                        timeout_msg = f"White wins on time — {room['black']} ran out of time."
                                    state["white_clock"], state["black_clock"] = wc, bc
                                    state["clock_updated_at"] = None
                                    state["finished"] = True
                                    room["status"] = "finished"
                                    _cancel_clock_task(game_id)
                                    await emit_game_event(game_id, "status", {"status": "finished", "message": timeout_msg, "white_clock": wc, "black_clock": bc, "clock_updated_at": None})
                                    err_msg = "Time expired."
                                else:
                                    prev_board = board.copy()
                                    played_san = board.san(played_move)
                                    board.push(played_move)
                                    next_board = board
                                    next_turn = "white" if board.turn == chess.WHITE else "black"
                                    inc = float(state.get("increment_seconds", 0) or 0)
                                    if wc is not None and bc is not None:
                                        if mover_color == "white":
                                            wc = round(wc + inc, 2)
                                        else:
                                            bc = round(bc + inc, 2)
                                    game_over = board.is_game_over(claim_draw=True)
                                    next_clock_ts = None if game_over else (time.time() if wc is not None else None)
                                    next_legal = {} if game_over else _legal_moves_map(board)
                                    state["turn"] = next_turn
                                    state["white_clock"] = wc
                                    state["black_clock"] = bc
                                    state["clock_updated_at"] = next_clock_ts
                                    state["legal_moves"] = next_legal
                                    room["status"] = "finished" if game_over else "live"
                                    await emit_game_event(game_id, "position", {
                                        "fen": board.fen(), "last_move": played_san, "move_uci": uci,
                                        "from_square": chess.square_name(played_move.from_square),
                                        "to_square": chess.square_name(played_move.to_square),
                                        "mover": mover_color, "turn": next_turn,
                                        "white_clock": wc, "black_clock": bc, "clock_updated_at": next_clock_ts,
                                        "legal_moves": next_legal,
                                        "ply": board.ply(), "fullmove_number": board.fullmove_number,
                                    })
                                    if game_over:
                                        over_msg = _game_over_message(board)
                                        state["finished"] = True
                                        _cancel_clock_task(game_id)
                                        await emit_game_event(game_id, "status", {"status": "finished", "message": over_msg, "white_clock": wc, "black_clock": bc, "clock_updated_at": None})
                                    elif wc is not None and bc is not None:
                                        _schedule_clock_timeout(game_id, wc if next_turn == "white" else bc, next_turn)
                if err_msg:
                    await websocket.send_json({"type": "error", "message": err_msg})
                elif next_board is not None:
                    schedule_analysis(game_id, next_board, prev_board, played_move, played_san)
                continue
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
        if not MEMBERS[room_id] and room_id in ROOMS:
            ROOMS[room_id]["empty_since"] = time.time()
        await broadcast_game(game_id, {"type": "presence", "viewer_count": viewers_for_game(game_id), "name": name, "action": "left"})
        if viewers_for_game(game_id) == 0:
            task = INGEST_TASKS.get(game_id)
            if task and not task.done(): task.cancel()

app.mount("/", StaticFiles(directory="web", html=True), name="web")

