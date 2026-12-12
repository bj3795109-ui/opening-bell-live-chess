"""Analysis client: in-process by default, gRPC when ANALYSIS_GRPC_ADDR is set.

Same call signature either way, so the web tier can be deployed alone (free tier, local dev) or split from a
horizontally scalable engine tier without code changes.
"""
from __future__ import annotations

import os

import grpc

from . import analysis_core, engine
from .analysis_server import dict_from_reply
from .rpc import analysis_pb2 as pb, analysis_pb2_grpc as pbg


class AnalysisClient:
    def __init__(self) -> None:
        self.addr = os.getenv("ANALYSIS_GRPC_ADDR", "").strip()
        self._channel: grpc.aio.Channel | None = None
        self._stub: pbg.AnalysisStub | None = None
        self.deadline = float(os.getenv("ANALYSIS_DEADLINE_SECONDS", "6"))
        self._remote_ready = False

    @property
    def mode(self) -> str:
        return "grpc" if self.addr else "in-process"

    async def start(self) -> bool:
        if self.addr:
            self._channel = grpc.aio.insecure_channel(self.addr)
            self._stub = pbg.AnalysisStub(self._channel)
            self._remote_ready = True  # optimistic; /api/health refreshes it
            return True
        return await engine.start_engine()

    async def stop(self) -> None:
        if self._channel:
            await self._channel.close()
            self._channel = self._stub = None
        else:
            await engine.stop_engine()

    async def analyze(self, fen: str, prev_fen: str | None = None, move_uci: str | None = None,
                      before_cp: int | None = None, seconds: float | None = None) -> dict:
        if not self._stub:
            return await analysis_core.analyze(fen, prev_fen, move_uci, before_cp, seconds)
        try:
            reply = await self._stub.Analyze(pb.AnalyzeRequest(
                fen=fen, prev_fen=prev_fen or "", move_uci=move_uci or "", has_before_cp=before_cp is not None,
                before_cp=before_cp or 0, time_ms=int(seconds * 1000) if seconds else 0), timeout=self.deadline)
        except grpc.aio.AioRpcError as exc:
            raise RuntimeError(f"analysis service {exc.code().name}: {exc.details()}") from exc
        return dict_from_reply(reply, before_cp)

    def status(self) -> dict:
        """Cheap synchronous status for room payloads."""
        if self.addr:
            return {"mode": self.mode, "ready": self._remote_ready, "path": None, "error": None}
        return {**engine.engine_status(), "mode": self.mode}

    async def health(self) -> dict:
        if not self._stub:
            return {**engine.engine_status(), "mode": self.mode}
        try:
            r = await self._stub.Health(pb.HealthRequest(), timeout=2)
            self._remote_ready = r.ready
            return {"mode": self.mode, "ready": r.ready, "pool_size": r.pool_size, "path": r.engine_path or None, "error": r.error or None}
        except grpc.aio.AioRpcError as exc:
            self._remote_ready = False
            return {"mode": self.mode, "ready": False, "error": f"{exc.code().name}"}
