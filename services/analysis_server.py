"""gRPC server exposing the analysis core (engine pool + motifs). Run with `python worker.py`."""
from __future__ import annotations

import os

import chess
import grpc

from . import analysis_core, engine
from .rpc import analysis_pb2 as pb, analysis_pb2_grpc as pbg


def reply_from_dict(d: dict) -> "pb.AnalyzeReply":
    return pb.AnalyzeReply(
        eval_cp=d["eval_cp"], best_uci=d.get("best_uci") or "", best_san=d.get("best_san") or "", pv=d.get("pv", []),
        depth=d.get("depth", 0), is_mate=bool(d.get("is_mate")), has_mate_in=d.get("mate_in") is not None,
        mate_in=d.get("mate_in") or 0, eval_band=d["eval_band"], quality=d["quality"],
        has_loss=d.get("quality_loss") is not None, quality_loss=d.get("quality_loss") or 0, phase=d["phase"],
        san=d.get("san") or "", mover=d.get("mover") or "", capture=d["capture"], check=d["check"], mate=d["mate"],
        castling=d["castling"], cache_hit=d.get("cache_hit", False), engine_ms=d.get("engine_ms", 0),
        motifs=[pb.Motif(**m) for m in d["motifs"]])


def dict_from_reply(r: "pb.AnalyzeReply", before_cp: int | None) -> dict:
    return {
        "eval_cp": r.eval_cp, "best_uci": r.best_uci or None, "best_san": r.best_san or None, "pv": list(r.pv),
        "depth": r.depth, "is_mate": r.is_mate, "mate_in": r.mate_in if r.has_mate_in else None,
        "eval_band": r.eval_band, "eval_before_cp": before_cp, "quality": r.quality,
        "quality_loss": r.quality_loss if r.has_loss else None, "phase": r.phase, "san": r.san or None,
        "mover": r.mover or None, "capture": r.capture, "check": r.check, "mate": r.mate, "castling": r.castling,
        "cache_hit": r.cache_hit, "engine_ms": r.engine_ms,
        "motifs": [{"id": m.id, "kind": m.kind, "text": m.text, "weight": m.weight, "squares": list(m.squares),
                    "pieces": list(m.pieces), "sides": list(m.sides), "san": list(m.san), "numbers": list(m.numbers),
                    "tags": list(m.tags)} for m in r.motifs],
    }


class AnalysisService(pbg.AnalysisServicer):
    async def Analyze(self, request, context):  # noqa: N802
        try:
            result = await analysis_core.analyze(
                request.fen, request.prev_fen or None, request.move_uci or None,
                request.before_cp if request.has_before_cp else None, request.time_ms / 1000 if request.time_ms else None)
        except (ValueError, chess.InvalidMoveError, chess.IllegalMoveError) as exc:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))
        except RuntimeError as exc:
            await context.abort(grpc.StatusCode.UNAVAILABLE, str(exc))
        return reply_from_dict(result)

    async def Health(self, request, context):  # noqa: N802
        s = engine.engine_status()
        return pb.HealthReply(ready=s["ready"], pool_size=s["pool_size"], engine_path=s["path"] or "", error=s["error"] or "")


async def serve(address: str | None = None) -> None:
    address = address or os.getenv("ANALYSIS_LISTEN", "0.0.0.0:50051")
    if not await engine.start_engine():
        raise SystemExit(engine.engine_status()["error"])
    server = grpc.aio.server(maximum_concurrent_rpcs=int(os.getenv("ANALYSIS_MAX_RPCS", "64")))
    pbg.add_AnalysisServicer_to_server(AnalysisService(), server)
    server.add_insecure_port(address)  # put behind a private network / mTLS proxy in production
    await server.start()
    print(f"analysis worker listening on {address} (pool={engine.pool_size()})", flush=True)
    try:
        await server.wait_for_termination()
    finally:
        await engine.stop_engine()
