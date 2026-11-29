"""观战（Spectate）功能的服务端集成测试。

直接起真实的 websockets 服务，驱动 加入 -> 开局 -> 观战 的完整流程。
"""
import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import websockets  # noqa: E402

import game  # noqa: E402
import main as server_main  # noqa: E402


def _reset_room() -> None:
    rm = server_main.room
    rm.players = {}
    rm.spectators = {}
    rm.ai_players = []
    rm.ai_controllers = []
    rm.ai_count = 0
    rm.ai_template = server_main._normalize_loadout({})
    rm.next_pid = 1
    rm.target_count = 5
    rm.cerberus_level = "off"
    rm.status = "lobby"
    rm.host_ws = None
    rm.game = None
    rm.loop_task = None


class SpectatorFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        _reset_room()
        self.server = await websockets.serve(server_main.handler, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self._socks = []
        self._drains = []
        self._stores = {}

    async def asyncTearDown(self) -> None:
        for ws in self._socks:
            await ws.close()
        for t in self._drains:
            t.cancel()
        self.server.close()
        await self.server.wait_closed()
        _reset_room()

    def _spawn(self, ws):
        """持续读取某连接的消息并存入列表，避免发送端缓冲阻塞。"""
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

    async def _join(self, name: str, spectate: bool = False):
        ws = await websockets.connect(f"ws://127.0.0.1:{self.port}")
        self._socks.append(ws)
        store = self._spawn(ws)
        await ws.send(json.dumps({
            "type": "join", "name": name, "weapon": "battery",
            "shield": "none", "combat_modules": [], "drone_modules": [],
            "spectate": spectate,
        }))
        return ws, store

    @staticmethod
    def _wait_for(store, mtype, pred=None, timeout=5.0):
        deadline = asyncio.get_event_loop().time() + timeout
        async def wait():
            while True:
                for m in store:
                    if m.get("type") == mtype and (pred is None or pred(m)):
                        return m
                if asyncio.get_event_loop().time() > deadline:
                    raise AssertionError(f"未在 {timeout}s 内收到 {mtype}，已收: "
                                         f"{[m.get('type') for m in store][:20]}")
                await asyncio.sleep(0.02)
        return wait()

    async def _start_full_game(self, count=2):
        socks, stores = [], []
        for i in range(count):
            ws, store = await self._join(f"P{i + 1}")
            socks.append(ws)
            stores.append(store)
        for store in stores:
            await self._wait_for(store, "welcome")
        await socks[0].send(json.dumps({
            "type": "start", "player_count": count, "cerberus_level": "off",
        }))
        for store in stores:
            await self._wait_for(store, "game_start")
        return socks, stores

    async def test_spectate_after_full_start(self):
        (p1, p2), (s1, s2) = await self._start_full_game()
        spec, ss = await self._join("观众", spectate=True)
        welcome = await self._wait_for(ss, "welcome")
        self.assertTrue(welcome.get("spectator"))
        gs = await self._wait_for(ss, "game_start")
        self.assertIsNone(gs.get("your_ship"))
        self.assertTrue(gs.get("spectator"))
        await self._wait_for(ss, "state")
        self.assertEqual(len(server_main.room.players), 2)
        self.assertEqual(len(server_main.room.spectators), 1)

    async def test_spectate_rejected_when_not_full(self):
        (p1, p2, p3), (s1, s2, s3) = await self._start_full_game(count=3)
        # 一名玩家中途退出 -> 对局中但未满员（2/3）-> 观战被拒
        await p3.close()
        for _ in range(50):
            if len(server_main.room.players) == 2:
                break
            await asyncio.sleep(0.02)
        spec, ss = await self._join("观众", spectate=True)
        err = await self._wait_for(ss, "error")
        self.assertIn("未满员", err.get("message", ""))

    async def test_spectate_cap_20(self):
        await self._start_full_game(count=2)
        for i in range(20):
            _, ss = await self._join(f"观众{i}", spectate=True)
            await self._wait_for(ss, "welcome")
        self.assertEqual(len(server_main.room.spectators), 20)
        spec, ss = await self._join("观众满", spectate=True)
        err = await self._wait_for(ss, "error")
        self.assertIn("已满", err.get("message", ""))

    async def test_spectator_cmd_ignored(self):
        (p1, p2), (_s1, _s2) = await self._start_full_game(count=2)
        spec, ss = await self._join("观众", spectate=True)
        await self._wait_for(ss, "state")
        ship = next(s for s in server_main.room.game.ships.values() if s.id == "1")
        start_pos = (ship.x, ship.y)
        # 观战者发送移动指令：应被忽略，舰船位置不变
        await spec.send(json.dumps({"type": "cmd", "waypoints": [[500.0, 500.0]]}))
        await asyncio.sleep(0.3)
        self.assertEqual((ship.x, ship.y), start_pos)

    async def test_activate_weapon_message_updates_snapshot(self):
        (p1, _p2), (s1, _s2) = await self._start_full_game(count=2)
        ship = next(s for s in server_main.room.game.ships.values() if s.id == "1")
        ship.weapon = "laser"
        ship.weapon_variant = "dark"
        ship.weapon_effect_phase = "ready"
        await p1.send(json.dumps({"type": "activate_weapon"}))
        state = await self._wait_for(
            s1, "state",
            lambda m: next((s for s in m.get("ships", []) if s["id"] == "1"), {})
            .get("weapon_effect_phase") == "active",
        )
        snap = next(s for s in state["ships"] if s["id"] == "1")
        self.assertEqual(snap["weapon_variant"], "dark")
        self.assertGreater(snap["weapon_effect_ticks"], 0)
        self.assertGreater(snap["weapon_effect_cd"], 0)

    async def test_ai_count_template_and_start_with_ai(self):
        p1, s1 = await self._join("Host")
        await self._wait_for(s1, "welcome")
        await p1.send(json.dumps({
            "type": "set_room_settings", "player_count": 2, "cerberus_level": "high",
        }))
        await self._wait_for(s1, "lobby_state", lambda m: m.get("target_count") == 2)
        await p1.send(json.dumps({"type": "set_ai_count", "count": 1}))
        lobby = await self._wait_for(
            s1, "lobby_state", lambda m: m.get("ai_count") == 1)
        self.assertEqual(len(lobby["players"]), 2)
        self.assertTrue(any(p.get("is_ai") for p in lobby["players"]))
        await p1.send(json.dumps({
            "type": "set_ai_template", "weapon": "laser", "weapon_variant": "dark",
            "shield": "omega", "shield_variant": "light",
            "combat_modules": ["emp", "", "", ""],
            "combat_module_variants": ["none", "none", "none", "none"],
            "drone_modules": ["repair", ""],
            "drone_module_variants": ["none", "none"],
        }))
        updated = await self._wait_for(
            s1, "lobby_state",
            lambda m: m.get("ai_template", {}).get("weapon") == "laser",
        )
        template = updated["ai_template"]
        self.assertEqual(template["weapon_variant"], "dark")
        self.assertEqual(template["shield_variant"], "light")
        self.assertEqual(template["combat_modules"][0], "emp")
        self.assertEqual(template["drone_modules"][0], "repair")
        ai_record = next(p for p in updated["players"] if p.get("is_ai"))
        self.assertEqual(ai_record["shield"], "omega")
        self.assertEqual(ai_record["shield_variant"], "light")
        await p1.send(json.dumps({
            "type": "start", "player_count": 2, "cerberus_level": "high",
        }))
        start = await self._wait_for(s1, "game_start")
        self.assertEqual(len(start["players"]), 2)
        state = await self._wait_for(s1, "state")
        self.assertEqual(len([s for s in state["ships"] if s["player_id"] != 0]), 2)

    async def test_set_delta_waypoint_message_updates_missile(self):
        (p1, _p2), (s1, _s2) = await self._start_full_game(count=2)
        g = server_main.room.game
        ship = g.ships["1"]
        ship.combat_modules = ["delta_rocket"]
        ship.combat_module_variants = ["dark"]
        ship.delta_cd_ticks = 0
        self.assertTrue(g.activate_module("1", "delta_rocket"))
        self.assertTrue(g.set_rocket_target("1", ship.x + 100.0, ship.y))
        state = await self._wait_for(
            s1, "state",
            lambda m: any(ms.get("weapon") == "delta_rocket"
                          and ms.get("can_set_delta_waypoint")
                          for ms in m.get("missiles", [])),
        )
        missile = next(ms for ms in state["missiles"]
                       if ms["weapon"] == "delta_rocket")
        await p1.send(json.dumps({
            "type": "set_delta_waypoint",
            "missile_id": missile["id"],
            "x": ship.x,
            "y": ship.y + 120.0,
        }))
        updated = await self._wait_for(
            s1, "state",
            lambda m: any(ms.get("id") == missile["id"]
                          and ms.get("additional_waypoint")
                          for ms in m.get("missiles", [])),
        )
        delta = next(ms for ms in updated["missiles"] if ms["id"] == missile["id"])
        self.assertEqual(delta["additional_waypoint"], [round(ship.x, 1), round(ship.y + 120.0, 1)])

    async def test_game_continues_and_ends_for_spectators(self):
        (p1, p2, p3), (_s1, _s2, _s3) = await self._start_full_game(count=3)
        spec, ss = await self._join("观众", spectate=True)
        await self._wait_for(ss, "state")
        # 两名玩家退出，剩 1 名玩家 + 观战者：对局继续推进（状态持续到达）
        await p1.close()
        await p2.close()
        for _ in range(100):
            if len(server_main.room.players) == 1:
                break
            await asyncio.sleep(0.02)
        self.assertEqual(len(server_main.room.players), 1)
        self.assertEqual(len(server_main.room.spectators), 1)
        count_before = len(ss)
        for _ in range(100):
            if len(ss) > count_before:
                break
            await asyncio.sleep(0.02)
        self.assertGreater(len(ss), count_before)  # 对局仍在推进（状态持续到达）
        # 最后一名玩家退出 -> 对局结束，观战者收到 game_over 排名
        await p3.close()
        for _ in range(100):
            if len(server_main.room.players) == 0:
                break
            await asyncio.sleep(0.02)
        server_main.room.game.elapsed = game.MATCH_SECONDS - 0.05
        over = await self._wait_for(ss, "game_over")
        self.assertIsInstance(over.get("ranking"), list)

    async def test_spectate_in_lobby_is_normal_join(self):
        # 未开局时 spectate 标记被忽略，按普通玩家加入
        ws, store = await self._join("A", spectate=True)
        welcome = await self._wait_for(store, "welcome")
        self.assertNotIn("spectator", welcome)
        self.assertEqual(len(server_main.room.players), 1)
        self.assertEqual(len(server_main.room.spectators), 0)

    async def test_spectator_stays_into_next_match(self):
        (p1, p2), (_s1, _s2) = await self._start_full_game(count=2)
        spec, ss = await self._join("观众", spectate=True)
        await self._wait_for(ss, "game_start")
        # 结束本局：观战连接保留（留在对局）
        server_main.room.game.elapsed = game.MATCH_SECONDS - 0.05
        await self._wait_for(ss, "game_over")
        self.assertEqual(len(server_main.room.spectators), 1)  # 留在对局的观战连接保留
        # 房主重新开局 -> 观战者收到第二个 game_start（复用画面继续观看）
        await p1.send(json.dumps({"type": "start", "player_count": 2, "cerberus_level": "off"}))
        for _ in range(100):
            if sum(1 for m in ss if m.get("type") == "game_start") >= 2:
                break
            await asyncio.sleep(0.02)
        gs2 = [m for m in ss if m.get("type") == "game_start"][-1]
        self.assertTrue(gs2.get("spectator"))
        self.assertIsNone(gs2.get("your_ship"))

    async def test_spectator_cleanup_on_disconnect(self):
        await self._start_full_game(count=2)
        spec, ss = await self._join("观众", spectate=True)
        await self._wait_for(ss, "welcome")
        await spec.close()
        for _ in range(50):
            if len(server_main.room.spectators) == 0:
                break
            await asyncio.sleep(0.02)
        self.assertEqual(len(server_main.room.spectators), 0)

    async def test_variant_fields_round_trip(self):
        ws = await websockets.connect(f"ws://127.0.0.1:{self.port}")
        self._socks.append(ws)
        store = self._spawn(ws)
        await ws.send(json.dumps({
            "type": "join", "name": "Variant",
            "weapon": "laser", "weapon_variant": "light",
            "shield": "omega", "shield_variant": "dark",
            "combat_modules": ["emp", "", "", ""],
            "combat_module_variants": ["light", "none", "none", "none"],
            "drone_modules": ["", ""],
            "drone_module_variants": ["none", "none"],
        }))
        lobby = await self._wait_for(store, "lobby_state",
                                     lambda m: any(p["name"] == "Variant"
                                                   for p in m.get("players", [])))
        me = next(p for p in lobby["players"] if p["name"] == "Variant")
        self.assertEqual(me["weapon"], "laser")
        self.assertEqual(me["weapon_variant"], "light")
        self.assertEqual(me["shield"], "omega")
        self.assertEqual(me["shield_variant"], "dark")
        self.assertEqual(me["combat_module_variants"][0], "none")
        await ws.send(json.dumps({"type": "set_weapon", "weapon": "laser", "variant": "dark"}))
        lobby2 = await self._wait_for(store, "lobby_state",
                                      lambda m: next((p for p in m.get("players", [])
                                                      if p["name"] == "Variant"), {})
                                      .get("weapon_variant") == "dark")
        me2 = next(p for p in lobby2["players"] if p["name"] == "Variant")
        self.assertEqual(me2["weapon_variant"], "dark")



if __name__ == "__main__":
    unittest.main()
