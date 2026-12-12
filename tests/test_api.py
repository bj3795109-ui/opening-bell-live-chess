from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

import main


def test_config_metrics_and_play_rooms_gated():
    with TestClient(main.app) as client:
        assert client.get("/api/config").json()["play_rooms"] is True
        m = client.get("/api/metrics").json()
        assert "rates" in m and m["openings_book"] > 3000
        assert client.post("/api/play-rooms", json={}).status_code in (401, 404)


def test_play_room_time_controls_and_invite_urls():
    p1 = {"id": "u1", "username": "Alice"}
    p2 = {"id": "u2", "username": "Bob"}
    with TestClient(main.app) as client:
        created_ids = []
        for mins in (5, 10, 15, 30):
            with patch("main.current_user_from_cookies", AsyncMock(return_value=p1)):
                res = client.post("/api/play-rooms", json={"color": "white", "minutes": mins, "increment": 10})
            assert res.status_code == 200
            room = res.json()
            created_ids.append(room["id"])
            assert room["time_control"] == f"{mins}+10"
            assert room["white_clock"] == mins * 60
            assert room["black_clock"] == mins * 60
            assert room["invite_player_url"] == f"/?room={room['id']}&role=play"
            assert room["watch_url"] == f"/?room={room['id']}&role=watch"

            fetched = client.get(f"/api/rooms/{room['id']}")
            assert fetched.status_code == 200
            assert fetched.json()["id"] == room["id"]

        with patch("main.current_user_from_cookies", AsyncMock(return_value=p2)):
            joined = client.post(f"/api/play-rooms/{created_ids[0]}/join")
        assert joined.status_code == 200
        jdata = joined.json()
        assert jdata["white"] == "Alice"
        assert jdata["black"] == "Bob"
        assert jdata["clock_updated_at"] is not None

        # Non-creator cannot delete another user's 2P room; creator can delete it cleanly
        with patch("main.current_user_from_cookies", AsyncMock(return_value={"id": "u3", "username": "Other"})):
            assert client.delete(f"/api/rooms/{created_ids[0]}").status_code == 403
        with patch("main.current_user_from_cookies", AsyncMock(return_value=p1)):
            del_res = client.delete(f"/api/rooms/{created_ids[0]}")
        assert del_res.status_code == 200 and del_res.json()["deleted"] is True
        assert client.get(f"/api/rooms/{created_ids[0]}").status_code == 404

        for rid in created_ids[1:]:
            main.ROOMS.pop(rid, None)
            main.GAME_STATE.pop(rid, None)


def test_cross_origin_websocket_rejected():
    with TestClient(main.app) as client:
        try:
            with client.websocket_connect("/ws/rooms/x", headers={"origin": "https://evil.example", "host": "testserver"}):
                raise AssertionError("should not connect")
        except Exception as exc:  # noqa: BLE001
            assert "4403" in repr(exc) or "disconnect" in repr(exc).lower() or exc.__class__.__name__ == "WebSocketDisconnect"
