import asyncio

import grpc
import pytest

from services import analysis_core, engine
from services.analysis_client import AnalysisClient
from services.analysis_server import AnalysisService
from services.rpc import analysis_pb2_grpc as pbg
from tests.conftest import needs_engine

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"


@needs_engine
@pytest.mark.asyncio
async def test_core_returns_motifs_and_caches():
    assert await engine.start_engine()
    try:
        r = await analysis_core.analyze(AFTER_E4, START, "e2e4", 20, 0.05)
        assert r["san"] == "e4" and r["motifs"] and r["quality"] in {"sound", "inaccuracy", "mistake", "blunder"}
        again = await analysis_core.analyze(AFTER_E4, START, "e2e4", 20, 0.05)
        assert again["cache_hit"] is True
    finally:
        await engine.stop_engine()


@needs_engine
@pytest.mark.asyncio
async def test_grpc_round_trip_matches_in_process(monkeypatch):
    assert await engine.start_engine()
    server = grpc.aio.server()
    pbg.add_AnalysisServicer_to_server(AnalysisService(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        monkeypatch.setenv("ANALYSIS_GRPC_ADDR", f"127.0.0.1:{port}")
        client = AnalysisClient()
        await client.start()
        remote = await client.analyze(AFTER_E4, START, "e2e4", 20, 0.05)
        local = await analysis_core.analyze(AFTER_E4, START, "e2e4", 20, 0.05)
        assert remote["eval_cp"] == local["eval_cp"] and [m["text"] for m in remote["motifs"]] == [m["text"] for m in local["motifs"]]
        assert (await client.health())["ready"] is True
        with pytest.raises(RuntimeError):  # illegal move surfaces as a clean error, not a crash
            await client.analyze(AFTER_E4, START, "e2e5", 20, 0.05)
        await client.stop()
    finally:
        await server.stop(0)
        await engine.stop_engine()
