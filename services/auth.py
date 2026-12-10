import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

try:
    import psycopg
except ImportError:  # pragma: no cover - optional unless DATABASE_URL is set
    psycopg = None

ROOT = Path(__file__).resolve().parent.parent
SESSION_COOKIE = "openingbell_session"
OAUTH_COOKIE = "openingbell_oauth"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
OAUTH_TTL_SECONDS = 60 * 10  # 10 minutes
RESERVED_USERNAMES = {"guest", "viewer", "a viewer", "system"}

_DB_LOCK = threading.Lock()
_PG_INIT_LOCK = threading.Lock()
_PG_READY_URL: str | None = None
_SECRET_LOCK = threading.Lock()
_CACHED_SECRET: bytes | None = None
_DUMMY_HASH: str | None = None


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _database_url() -> str | None:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return None
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def _db_path() -> Path:
    configured = os.getenv("AUTH_DB_PATH")
    return Path(configured) if configured else (ROOT / ".data" / "users.db")


def _get_secret() -> bytes:
    global _CACHED_SECRET
    env_secret = os.getenv("AUTH_SECRET")
    if env_secret:
        return hashlib.sha256(env_secret.encode("utf-8")).digest()
    with _SECRET_LOCK:
        if _CACHED_SECRET is not None:
            return _CACHED_SECRET
        secret_file = ROOT / ".data" / "auth_secret"
        try:
            secret_file.parent.mkdir(parents=True, exist_ok=True)
            if secret_file.is_file():
                raw = secret_file.read_text(encoding="utf-8").strip()
                if raw:
                    _CACHED_SECRET = hashlib.sha256(raw.encode("utf-8")).digest()
                    return _CACHED_SECRET
            generated = secrets.token_hex(32)
            secret_file.write_text(generated, encoding="utf-8")
            _CACHED_SECRET = hashlib.sha256(generated.encode("utf-8")).digest()
            return _CACHED_SECRET
        except OSError:
            _CACHED_SECRET = secrets.token_bytes(32)
            return _CACHED_SECRET


def _connect_sqlite() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            username_lower TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at REAL NOT NULL,
            google_sub TEXT,
            email TEXT
        )
        """
    )
    cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "google_sub" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
    if "email" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL")
    return conn


def _connect_pg(url: str):
    global _PG_READY_URL
    if psycopg is None:
        raise RuntimeError("psycopg is required when DATABASE_URL is set")
    conn = psycopg.connect(url, connect_timeout=10)
    if _PG_READY_URL != url:
        with _PG_INIT_LOCK:
            if _PG_READY_URL != url:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS users (
                            id SERIAL PRIMARY KEY,
                            username TEXT NOT NULL,
                            username_lower TEXT NOT NULL UNIQUE,
                            password_hash TEXT NOT NULL,
                            created_at DOUBLE PRECISION NOT NULL,
                            google_sub TEXT,
                            email TEXT
                        )
                        """
                    )
                    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub TEXT")
                    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT")
                    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users (google_sub) WHERE google_sub IS NOT NULL")
                conn.commit()
                _PG_READY_URL = url
    return conn


def init_auth_db() -> None:
    url = _database_url()
    if url:
        try:
            with _connect_pg(url):
                pass
        except Exception:
            pass
        return
    with _DB_LOCK:
        conn = _connect_sqlite()
        try:
            conn.commit()
        finally:
            conn.close()


def validate_username(raw: str) -> str:
    if not isinstance(raw, str):
        raise AuthError("Username is required.", 400)
    clean = re.sub(r"\s+", " ", raw.strip())
    if len(clean) < 2 or len(clean) > 24:
        raise AuthError("Username must be 2–24 characters.", 400)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{1,23}", clean):
        raise AuthError("Use letters, numbers, spaces, hyphens, or underscores (start with a letter or number).", 400)
    if clean.lower() in RESERVED_USERNAMES:
        raise AuthError("That username is reserved. Please choose another.", 400)
    return clean


def validate_password(password: str) -> None:
    if not isinstance(password, str) or len(password) < 6 or len(password) > 128:
        raise AuthError("Password must be 6–128 characters.", 400)


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    computed = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(computed, expected)


def _dummy_hash() -> str:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = _hash_password("opening-bell-dummy-password")
    return _DUMMY_HASH


def register_user(username: str, password: str) -> dict:
    clean_name = validate_username(username)
    validate_password(password)
    pw_hash = _hash_password(password)
    now = time.time()
    url = _database_url()
    if url:
        try:
            with _connect_pg(url) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO users (username, username_lower, password_hash, created_at) VALUES (%s, %s, %s, %s) RETURNING id",
                        (clean_name, clean_name.lower(), pw_hash, now),
                    )
                    user_id = cur.fetchone()[0]
                conn.commit()
        except psycopg.errors.UniqueViolation as exc:
            raise AuthError("That username is already taken.", 409) from exc
        return {"id": int(user_id), "username": clean_name}
    with _DB_LOCK:
        conn = _connect_sqlite()
        try:
            cur = conn.execute(
                "INSERT INTO users (username, username_lower, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (clean_name, clean_name.lower(), pw_hash, now),
            )
            conn.commit()
            user_id = cur.lastrowid
        except sqlite3.IntegrityError:
            raise AuthError("That username is already taken.", 409)
        finally:
            conn.close()
    return {"id": int(user_id), "username": clean_name}


def authenticate_user(username: str, password: str) -> dict:
    if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or not password:
        raise AuthError("Username and password are required.", 400)
    lookup = re.sub(r"\s+", " ", username.strip()).lower()
    url = _database_url()
    if url:
        with _connect_pg(url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, username, password_hash FROM users WHERE username_lower = %s",
                    (lookup,),
                )
                row = cur.fetchone()
    else:
        with _DB_LOCK:
            conn = _connect_sqlite()
            try:
                row = conn.execute(
                    "SELECT id, username, password_hash FROM users WHERE username_lower = ?",
                    (lookup,),
                ).fetchone()
            finally:
                conn.close()
    if not row:
        _verify_password(password, _dummy_hash())
        raise AuthError("Invalid username or password.", 401)
    if not _verify_password(password, row[2]):
        raise AuthError("Invalid username or password.", 401)
    return {"id": int(row[0]), "username": row[1]}


def get_user_by_id(user_id: int) -> dict | None:
    url = _database_url()
    if url:
        with _connect_pg(url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, username FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
    else:
        with _DB_LOCK:
            conn = _connect_sqlite()
            try:
                row = conn.execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
            finally:
                conn.close()
    if not row:
        return None
    return {"id": int(row[0]), "username": row[1]}


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def google_oauth_enabled() -> bool:
    return bool(os.getenv("GOOGLE_CLIENT_ID", "").strip() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip())


def _sanitize_oauth_username(display_name: str | None, email: str) -> str:
    raw = (display_name or "").strip() or email.split("@", 1)[0]
    cleaned = re.sub(r"[^A-Za-z0-9 _-]", "", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"^[^A-Za-z0-9]+", "", cleaned)[:24].strip()
    if len(cleaned) < 2 or cleaned.lower() in RESERVED_USERNAMES:
        cleaned = "Player"
    return cleaned


def upsert_google_user(sub: str, email: str, display_name: str | None = None) -> dict:
    base = _sanitize_oauth_username(display_name, email)
    now = time.time()
    url = _database_url()
    if url:
        with _connect_pg(url) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, username FROM users WHERE google_sub = %s", (sub,))
                existing = cur.fetchone()
                if existing:
                    return {"id": int(existing[0]), "username": existing[1]}
            for idx in range(12):
                candidate = base if idx == 0 else (f"{base[:20]}_{idx + 1}" if idx < 10 else f"{base[:19]}_{secrets.token_hex(2)}")
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO users (username, username_lower, password_hash, created_at, google_sub, email) "
                            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                            (candidate, candidate.lower(), "!oauth", now, sub, email),
                        )
                        user_id = cur.fetchone()[0]
                    conn.commit()
                    return {"id": int(user_id), "username": candidate}
                except psycopg.errors.UniqueViolation:
                    conn.rollback()
                    with conn.cursor() as cur:
                        cur.execute("SELECT id, username FROM users WHERE google_sub = %s", (sub,))
                        existing = cur.fetchone()
                        if existing:
                            return {"id": int(existing[0]), "username": existing[1]}
        raise AuthError("Could not allocate a unique username for Google sign-in.", 500)
    with _DB_LOCK:
        conn = _connect_sqlite()
        try:
            existing = conn.execute("SELECT id, username FROM users WHERE google_sub = ?", (sub,)).fetchone()
            if existing:
                return {"id": int(existing[0]), "username": existing[1]}
            for idx in range(12):
                candidate = base if idx == 0 else (f"{base[:20]}_{idx + 1}" if idx < 10 else f"{base[:19]}_{secrets.token_hex(2)}")
                try:
                    cur = conn.execute(
                        "INSERT INTO users (username, username_lower, password_hash, created_at, google_sub, email) VALUES (?, ?, ?, ?, ?, ?)",
                        (candidate, candidate.lower(), "!oauth", now, sub, email),
                    )
                    conn.commit()
                    return {"id": int(cur.lastrowid), "username": candidate}
                except sqlite3.IntegrityError:
                    existing = conn.execute("SELECT id, username FROM users WHERE google_sub = ?", (sub,)).fetchone()
                    if existing:
                        return {"id": int(existing[0]), "username": existing[1]}
            raise AuthError("Could not allocate a unique username for Google sign-in.", 500)
        finally:
            conn.close()


def sign_token(payload: dict, ttl_seconds: int) -> str:
    body = {**payload, "exp": int(time.time()) + ttl_seconds}
    payload_b64 = _b64_encode(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    sig = hmac.new(_get_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64_encode(sig)}"


def verify_token(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(_get_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
        provided_sig = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) <= time.time():
            return None
        return payload
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def create_session_token(user: dict) -> str:
    return sign_token({"uid": int(user["id"]), "u": user["username"]}, SESSION_TTL_SECONDS)


def verify_session_token(token: str | None) -> dict | None:
    payload = verify_token(token)
    if not payload or "uid" not in payload:
        return None
    try:
        uid = int(payload["uid"])
    except (ValueError, TypeError):
        return None
    return get_user_by_id(uid)
