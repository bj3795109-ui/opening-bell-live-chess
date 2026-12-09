# Opening Bell — Live Chess Commentary Rooms

Opening Bell now discovers current Lichess TV games, opens one shared upstream stream when the first viewer joins, evaluates each new position with Stockfish, and publishes Groq commentary only when its structured claims pass the board/engine verifier. If Groq is missing, unavailable, or fails verification twice, the room shows a factual Stockfish-only note.

## Deploy on Render

This workspace includes `render.yaml` for a free Docker web service. Connect a Git repository containing this project to Render, choose the Blueprint flow, and provide `GROQ_API_KEY` when prompted. Render supplies the public HTTPS URL and WebSocket TLS. The free service has 0.1 CPU and 512 MB RAM, spins down after 15 minutes without inbound HTTP or WebSocket messages, may restart, and has ephemeral storage. This deployment limits live engine streams to one game and Stockfish to one thread. It is intended for a pilot; Stockfish speed and availability are not guaranteed on the free CPU plan. Render says its free Docker hosting requires no credit card; if your account flow requests one, do not add it.

## Run locally (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Keep your existing .env and GROQ_API_KEY. If starting fresh:
Copy-Item .env.example .env
uvicorn main:app --reload
```

Open `http://127.0.0.1:8000`, choose a current Lichess TV game, and join its room. The sidebar refreshes every 30 seconds. Open the same room link in another browser to see the shared board, analysis, commentary and chat. Chat is shared by game, so viewers joining through different room links for the same Lichess game see the same messages. It keeps the latest 100 messages in memory, limits each viewer to five messages per 10 seconds, and resets when the server restarts. `GET /api/health` reports Lichess, Stockfish, Groq and active stream status.

## Stockfish

This workspace has a local Stockfish 19 Windows x86-64 executable under `.local-engine/`; it is ignored by Git and not bundled with the source. On another machine, install Stockfish and set `STOCKFISH_PATH` in `.env`. Stockfish is GPL-3.0; see the [official source and license](https://github.com/official-stockfish/Stockfish).

## Live source and delay

The app uses Lichess's public TV channels endpoint to discover games, then opens `/api/stream/game/{gameId}` only while viewers are in that game's room. Lichess documents this public game stream as delayed by three moves. The app keeps at most five game streams active by default (configurable up to Lichess's documented eight-stream per-IP limit). No Lichess account or token is used.

## Verification behavior

For each move, Stockfish computes a centipawn evaluation, best move, principal variation, depth and move-quality category. Groq receives only those facts plus deterministic move facts. It must return a short JSON commentary and typed claims. The verifier checks declared move, capture, check, mate, castling, evaluation, quality, best-move and piece-square claims; it also rejects detectable factual language without matching claims. A failed draft is regenerated once. If it still fails, only the deterministic Stockfish template is published. This is a conservative prototype verifier, not a proof that every possible natural-language implication is covered; commentary about tactics/plans without supported claim types should be rejected.

Rooms/chat/event sequence/history are currently kept in memory and reset when the server restarts. Finished-game retention, SQLite replay, broader prose-claim coverage, moderation, production rate limits, and multi-worker deployment still need work.
