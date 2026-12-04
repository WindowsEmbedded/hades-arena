"""Multi-room WebSocket integration tests."""
import asyncio
import json
import os
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import websockets  # noqa: E402

import game  # noqa: E402
import main as server_main  # noqa: E402


def _reset_runtime(max_rooms=10, idle_timeout=900):
    for room in list(server_main.room_manager.rooms.values()):
        if room.loop_task is not None:
            room.loop_task.cancel()
    server_main.room_manager = server_main.RoomManager(
        max_rooms=max_rooms,
        idle_timeout=idle_timeout,
        rng=random.Random(12345),
    )
    server_main.sessions = {}


def _loadout(**overrides):
    data = {
        "name": "Player",
        "weapon": "battery",
        "shield": "none",
        "combat_modules": [],
        "drone_modules": [],
    }
    data.update(overrides)
    return data


class ServerConfigTest(unittest.TestCase):
    def test_loads_custom_and_rejects_invalid_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "server-config.json"
            path.write_text('{"max_rooms": 7}', encoding="utf-8")
            self.assertEqual(server_main.load_server_config(path), {"max_rooms": 7})
            path.write_text('{"max_rooms": 0}', encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "正整数"):
                server_main.load_server_config(path)
            path.write_text("not json", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "无法读取"):
                server_main.load_server_config(path)

    def test_missing_config_uses_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            self.assertEqual(server_main.load_server_config(missing),
                             {"max_rooms": server_main.DEFAULT_MAX_ROOMS})


class RoomManagerTest(unittest.TestCase):
    def test_room_number_collision_retries_and_blank_name_is_generated(self):
        class SequenceRandom:
            def __init__(self):
                self.values = iter([123456, 123456, 654321])

            def randint(self, _low, _high):
                return next(self.values)

        manager = server_main.RoomManager(10, rng=SequenceRandom())
        first = manager.create_room("")
        second = manager.create_room("")
        self.assertEqual(first.number, 123456)
        self.assertEqual(second.number, 654321)
        self.assertEqual(first.name, "房间 123456")
        self.assertEqual(second.name, "房间 654321")


class MultiRoomFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        _reset_runtime()
        self.server = await websockets.serve(server_main.handler, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self._socks = []
        self._drains = []
        self._stores = {}
        self._player_seq = 0

    async def asyncTearDown(self):
        for ws in self._socks:
            await ws.close()
        for task in self._drains:
            task.cancel()
        self.server.close()
        await self.server.wait_closed()
        _reset_runtime()

    def _spawn(self, ws):
        store = []
        self._stores[ws] = store

        async def drain():
            try:
                async for raw in ws:
                    store.append(json.loads(raw))
            except Exception:
                pass
        self._drains.append(asyncio.create_task(drain()))
        return store

    async def _connect(self):
        ws = await websockets.connect(f"ws://127.0.0.1:{self.port}")
        self._socks.append(ws)
        store = self._spawn(ws)
        await self._wait_for(store, "room_list")
        return ws, store

    def _unique_name(self, prefix):
        self._player_seq += 1
        return f"{prefix}{self._player_seq}"

    async def _create(self, ws, store, name=None, room_name="房间"):
        name = name or self._unique_name("Host")
        await ws.send(json.dumps({
            "type": "create_room",
            "room_name": room_name,
            **_loadout(name=name),
        }))
        welcome = await self._wait_for(store, "welcome")
        lobby = await self._wait_for(
            store, "lobby_state",
            lambda m: m.get("room_no") == welcome["room_no"],
        )
        return welcome["room_no"], lobby

    async def _join(self, ws, store, room_no, name=None):
        name = name or self._unique_name("Guest")
        await ws.send(json.dumps({
            "type": "join_room",
            "room_no": room_no,
            **_loadout(name=name),
        }))
        welcome = await self._wait_for(
            store, "welcome", lambda m: m.get("room_no") == room_no)
        return welcome

    @staticmethod
    def _wait_for(store, mtype, pred=None, timeout=5.0):
        deadline = asyncio.get_event_loop().time() + timeout

        async def wait():
            while True:
                for msg in store:
                    if msg.get("type") == mtype and (pred is None or pred(msg)):
                        return msg
                if asyncio.get_event_loop().time() > deadline:
                    raise AssertionError(
                        f"未在 {timeout}s 内收到 {mtype}，已收: "
                        f"{[m.get('type') for m in store][:30]}")
                await asyncio.sleep(0.02)
        return wait()

    async def _start_players(self, count=2):
        ws, store = await self._connect()
        room_no, _ = await self._create(ws, store, name="P1")
        socks, stores = [ws], [store]
        for i in range(2, count + 1):
            other, other_store = await self._connect()
            await self._join(other, other_store, room_no, name=f"P{i}")
            socks.append(other)
            stores.append(other_store)
        await ws.send(json.dumps({
            "type": "start", "player_count": count, "cerberus_level": "off",
        }))
        for other_store in stores:
            await self._wait_for(other_store, "game_start")
        return room_no, socks, stores

    async def test_room_numbers_and_duplicate_names(self):
        a, sa = await self._connect()
        b, sb = await self._connect()
        no1, _ = await self._create(a, sa, room_name="同名")
        no2, _ = await self._create(b, sb, room_name="同名")
        self.assertEqual(len(str(no1)), 6)
        self.assertEqual(len(str(no2)), 6)
        self.assertNotEqual(no1, no2)
        room1 = server_main.room_manager.get_room(no1)
        room2 = server_main.room_manager.get_room(no2)
        self.assertEqual(room1.name, "同名")
        self.assertEqual(room2.name, "同名")

    async def test_room_list_and_exact_search(self):
        host, hs = await self._connect()
        room_no, _ = await self._create(host, hs, room_name="搜索目标")
        guest, gs = await self._connect()
        await guest.send(json.dumps({"type": "search_room", "room_no": room_no}))
        result = await self._wait_for(gs, "room_search_result")
        self.assertEqual(result["room"]["room_no"], room_no)
        self.assertEqual(result["room"]["name"], "搜索目标")
        await self._join(guest, gs, room_no, name="搜到的玩家")
        room = server_main.room_manager.get_room(room_no)
        self.assertEqual(len(room.players), 2)

    async def test_duplicate_nickname_is_rejected_case_insensitively(self):
        first, fs = await self._connect()
        await self._create(first, fs, name="Alice", room_name="Alice房")
        duplicate, ds = await self._connect()
        await duplicate.send(json.dumps({
            "type": "create_room", "room_name": "冒名房",
            **_loadout(name="  Ａlice  "),
        }))
        error = await self._wait_for(ds, "error")
        self.assertEqual(error["code"], "name_taken")
        self.assertFalse(any(m.get("type") == "welcome" for m in ds))
        self.assertEqual(len(server_main.room_manager.rooms), 1)

    async def test_duplicate_spectator_name_cannot_interrupt_running_player(self):
        room_no, socks, stores = await self._start_players(2)
        impostor, impostor_store = await self._connect()
        await impostor.send(json.dumps({
            "type": "join_room", "room_no": room_no, **_loadout(name="P1"),
        }))
        error = await self._wait_for(impostor_store, "error")
        self.assertEqual(error["code"], "name_taken")
        room = server_main.room_manager.get_room(room_no)
        self.assertEqual(len(room.players), 2)
        self.assertEqual(len(room.spectators), 0)
        self.assertFalse(any(m.get("type") == "game_over" for m in stores[0]))

    async def test_disconnect_releases_nickname(self):
        first, fs = await self._connect()
        room_no, _ = await self._create(first, fs, name="ReleaseMe")
        await first.close()
        for _ in range(100):
            if all(s.name_key != "releaseme" for s in server_main.sessions.values()):
                break
            await asyncio.sleep(0.02)
        second, ss = await self._connect()
        await second.send(json.dumps({
            "type": "create_room", "room_name": "复用昵称",
            **_loadout(name="ReleaseMe"),
        }))
        await self._wait_for(ss, "welcome")
        self.assertIsNone(server_main.room_manager.get_room(room_no))

    async def test_idle_session_is_kicked_and_releases_nickname(self):
        ws, store = await self._connect()
        await self._create(ws, store, name="IdleName")
        session = next(s for s in server_main.sessions.values()
                       if s.name_key == "idlename")
        session.last_activity -= server_main.SESSION_IDLE_TIMEOUT + 1.0
        await server_main._kick_idle_sessions()
        await asyncio.wait_for(ws.wait_closed(), timeout=2.0)
        for _ in range(100):
            if all(s.name_key != "idlename" for s in server_main.sessions.values()):
                break
            await asyncio.sleep(0.02)
        replacement, replacement_store = await self._connect()
        await replacement.send(json.dumps({
            "type": "create_room", **_loadout(name="IdleName"),
        }))
        await self._wait_for(replacement_store, "welcome")

    async def test_quick_join_reuses_existing_open_room(self):
        a, sa = await self._connect()
        b, sb = await self._connect()
        await a.send(json.dumps({"type": "quick_join", **_loadout(name="A")}))
        first = await self._wait_for(sa, "welcome")
        await b.send(json.dumps({"type": "quick_join", **_loadout(name="B")}))
        second = await self._wait_for(sb, "welcome")
        self.assertEqual(first["room_no"], second["room_no"])
        self.assertEqual(len(server_main.room_manager.rooms), 1)

    async def test_room_limit_and_slot_release(self):
        _reset_runtime(max_rooms=2)
        a, sa = await self._connect()
        b, sb = await self._connect()
        c, sc = await self._connect()
        no1, _ = await self._create(a, sa)
        await self._create(b, sb)
        await c.send(json.dumps({"type": "create_room", **_loadout(name="C")}))
        error = await self._wait_for(sc, "error")
        self.assertEqual(error["code"], "max_rooms")
        self.assertEqual(len(server_main.room_manager.rooms), 2)
        await a.send(json.dumps({"type": "leave_room"}))
        await self._wait_for(sc, "room_list", lambda m: len(m.get("rooms", [])) == 1)
        await c.send(json.dumps({"type": "create_room", **_loadout(name="C")}))
        await self._wait_for(sc, "welcome")
        self.assertIsNone(server_main.room_manager.get_room(no1))
        self.assertEqual(len(server_main.room_manager.rooms), 2)

    async def test_pre_room_loadout_is_applied_on_create(self):
        ws, store = await self._connect()
        await ws.send(json.dumps({
            "type": "create_room",
            "room_name": "配置房",
            **_loadout(name="Builder", weapon="laser", weapon_variant="dark",
                      shield="omega", shield_variant="light",
                      combat_modules=["emp", "", "", ""],
                      combat_module_variants=["light", "none", "none", "none"]),
        }))
        lobby = await self._wait_for(store, "lobby_state")
        me = next(p for p in lobby["players"] if p["name"] == "Builder")
        self.assertEqual(me["weapon"], "laser")
        self.assertEqual(me["weapon_variant"], "dark")
        self.assertEqual(me["shield"], "omega")
        self.assertEqual(me["combat_module_variants"][0], "none")

    async def test_host_transfer_and_empty_room_removal(self):
        a, sa = await self._connect()
        b, sb = await self._connect()
        room_no, _ = await self._create(a, sa, name="Host")
        await self._join(b, sb, room_no, name="Next")
        await a.close()
        lobby = await self._wait_for(
            sb, "lobby_state",
            lambda m: any(p.get("name") == "Next" and p.get("host")
                          for p in m.get("players", [])),
        )
        room = server_main.room_manager.get_room(room_no)
        self.assertTrue(next(p for p in lobby["players"] if p["name"] == "Next")["host"])
        await b.close()
        for _ in range(100):
            if server_main.room_manager.get_room(room_no) is None:
                break
            await asyncio.sleep(0.02)
        self.assertIsNone(server_main.room_manager.get_room(room_no))

    async def test_full_lobby_rejects_join(self):
        a, sa = await self._connect()
        room_no, _ = await self._create(a, sa)
        await a.send(json.dumps({
            "type": "set_room_settings", "player_count": 2, "cerberus_level": "off",
        }))
        await self._wait_for(sa, "lobby_state", lambda m: m.get("target_count") == 2)
        await a.send(json.dumps({"type": "set_ai_count", "count": 1}))
        await self._wait_for(sa, "lobby_state",
                             lambda m: m.get("ai_count") == 1)
        b, sb = await self._connect()
        await b.send(json.dumps({
            "type": "join_room", "room_no": room_no, **_loadout(name="Late"),
        }))
        error = await self._wait_for(sb, "error")
        self.assertEqual(error["code"], "room_full")

    async def test_playing_room_accepts_spectator_even_after_disconnect(self):
        room_no, socks, _ = await self._start_players(3)
        await socks[2].close()
        room = server_main.room_manager.get_room(room_no)
        for _ in range(100):
            if len(room.players) == 2:
                break
            await asyncio.sleep(0.02)
        spec, ss = await self._connect()
        welcome = await self._join(spec, ss, room_no, name="观众")
        self.assertTrue(welcome.get("spectator"))
        start = await self._wait_for(ss, "game_start")
        self.assertTrue(start.get("spectator"))
        self.assertIsNone(start.get("your_ship"))
        await self._wait_for(ss, "state")

    async def test_spectator_limit_per_room(self):
        room_no, _, _ = await self._start_players(2)
        for i in range(server_main.SPECTATOR_LIMIT):
            spec, ss = await self._connect()
            await self._join(spec, ss, room_no, name=f"观众{i}")
        spec, ss = await self._connect()
        await spec.send(json.dumps({
            "type": "join_room", "room_no": room_no, **_loadout(name="观众满"),
        }))
        error = await self._wait_for(ss, "error")
        self.assertEqual(error["code"], "spectator_full")

    async def test_commands_and_states_are_room_scoped(self):
        room1, _, stores1 = await self._start_players(2)
        other, so = await self._connect()
        room2, _ = await self._create(other, so, name="Other", room_name="另一房")
        self.assertNotEqual(room1, room2)
        await self._wait_for(stores1[0], "state")
        await asyncio.sleep(0.15)
        self.assertFalse(any(m.get("type") == "state" for m in so))
        await other.send(json.dumps({"type": "set_weapon", "weapon": "laser"}))
        lobby2 = await self._wait_for(
            so, "lobby_state",
            lambda m: next((p for p in m.get("players", []) if p["name"] == "Other"), {})
            .get("weapon") == "laser",
        )
        self.assertEqual(len(lobby2["players"]), 1)

    async def test_game_end_closes_room_and_returns_list(self):
        room_no, socks, stores = await self._start_players(2)
        room = server_main.room_manager.get_room(room_no)
        room.game.elapsed = game.MATCH_SECONDS - 0.05
        for store in stores:
            await self._wait_for(store, "game_over")
            await self._wait_for(store, "room_closed")
        self.assertIsNone(server_main.room_manager.get_room(room_no))
        await socks[0].send(json.dumps({
            "type": "create_room", "room_name": "下一局", **_loadout(name="Again"),
        }))
        await self._wait_for(stores[0], "welcome",
                             lambda m: m.get("room_name") == "下一局")

    async def test_idle_room_is_destroyed_and_activity_refreshes(self):
        _reset_runtime(idle_timeout=1.0)
        ws, store = await self._connect()
        room_no, _ = await self._create(ws, store)
        room = server_main.room_manager.get_room(room_no)
        room.last_activity = time.monotonic() - 10.0
        await ws.send(json.dumps({"type": "set_weapon", "weapon": "laser"}))
        await asyncio.sleep(0.05)
        self.assertGreater(room.last_activity, time.monotonic() - 1.0)
        self.assertNotIn(room, server_main.room_manager.expire_idle())
        room.last_activity = time.monotonic() - 2.0
        expired = server_main.room_manager.expire_idle()
        self.assertIn(room, expired)
        await server_main.destroy_room(room, "idle_timeout")
        await self._wait_for(store, "room_closed",
                             lambda m: m.get("reason") == "idle_timeout")
        self.assertIsNone(server_main.room_manager.get_room(room_no))

    async def test_search_missing_room_does_not_disconnect(self):
        ws, store = await self._connect()
        await ws.send(json.dumps({"type": "search_room", "room_no": 123456}))
        error = await self._wait_for(store, "error")
        self.assertEqual(error["code"], "room_not_found")
        await ws.send(json.dumps({"type": "list_rooms"}))
        await self._wait_for(store, "room_list")


if __name__ == "__main__":
    unittest.main()
