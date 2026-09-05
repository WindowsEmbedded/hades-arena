"""回放录制测试：确定性 seed、录制文件结构与房主开关集成流程。"""
import asyncio
import gzip
import json
import os
import random
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import websockets  # noqa: E402

import game  # noqa: E402
import main as server_main  # noqa: E402
import replay_rec  # noqa: E402


def _make_players(weapons, rng=None):
    return [
        SimpleNamespace(
            id=i + 1,
            name=f"P{i + 1}",
            weapon=weapons[i],
            shield="none",
            team=i + 1,
            combat_modules=["", "", "", ""],
            drone_modules=["", ""],
        )
        for i in range(len(weapons))
    ]


class DeterminismTest(unittest.TestCase):
    def test_same_seed_produces_identical_game(self):
        rng1 = random.Random(20260827)
        rng2 = random.Random(20260827)
        g1 = game.Game(_make_players(["battery", "laser"]), rng=rng1)
        g2 = game.Game(_make_players(["battery", "laser"]), rng=rng2)
        for _ in range(400):
            g1.update()
            g2.update()
        s1 = g1.snapshot()
        s2 = g2.snapshot()
        self.assertEqual(json.dumps(s1, sort_keys=True), json.dumps(s2, sort_keys=True))
        self.assertEqual(g1.map_info()["belts"], g2.map_info()["belts"])

    def test_seed_replay_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_dir = os.environ.get("HS_REPLAY_DIR")
            os.environ["HS_REPLAY_DIR"] = tmp
            try:
                rec = replay_rec.ReplayRecorder.open("test-match", {"seed": 7, "players": []})
                rec.log_cmd(1, "1", {"type": "cmd", "waypoints": [[1.0, 2.0]]})
                rec.log_frame(2, {"tick": 2, "t": 0.1, "ships": [], "missiles": []})
                rec.close([{"id": "1", "rank": 1}], final_tick=20)
                files = list(replay_rec.replay_dir().glob("*.harena.jsonl.gz"))
                self.assertEqual(len(files), 1)
                with gzip.open(files[0], "rt", encoding="utf-8") as fh:
                    lines = [json.loads(line) for line in fh]
                self.assertEqual(lines[0]["type"], "meta")
                self.assertEqual(lines[0]["seed"], 7)
                types = [ln["type"] for ln in lines]
                self.assertIn("cmd", types)
                self.assertIn("frame", types)
                self.assertEqual(types[-1], "end")
            finally:
                if old_dir is None:
                    os.environ.pop("HS_REPLAY_DIR", None)
                else:
                    os.environ["HS_REPLAY_DIR"] = old_dir


def _reset_room() -> None:
    rm = server_main.room
    rm.players = {}
    rm.spectators = {}
    rm.next_pid = 1
    rm.target_count = 5
    rm.cerberus_level = "off"
    rm.status = "lobby"
    rm.host_ws = None
    rm.game = None
    rm.loop_task = None
    rm.queue = asyncio.Queue()
    rm.record_replay = False
    rm.recorder = None


class ReplayFlowTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        _reset_room()
        self._orig_match_seconds = game.MATCH_SECONDS
        game.MATCH_SECONDS = 1.0  # 缩短对局让测试快速结束
        self._tmp = tempfile.TemporaryDirectory()
        self._old_dir = os.environ.get("HS_REPLAY_DIR")
        os.environ["HS_REPLAY_DIR"] = self._tmp.name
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
        if self._old_dir is None:
            os.environ.pop("HS_REPLAY_DIR", None)
        else:
            os.environ["HS_REPLAY_DIR"] = self._old_dir
        self._tmp.cleanup()
        game.MATCH_SECONDS = self._orig_match_seconds
        _reset_room()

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

    async def _join(self, name: str):
        ws = await websockets.connect(f"ws://127.0.0.1:{self.port}")
        self._socks.append(ws)
        store = self._spawn(ws)
        await ws.send(json.dumps({
            "type": "join", "name": name, "weapon": "battery",
            "shield": "none", "combat_modules": [], "drone_modules": [],
        }))
        return ws, store

    async def _wait_for(self, store, mtype, pred=None, timeout=5.0,
                         since: int = 0):
        deadline = asyncio.get_event_loop().time() + timeout

        async def wait():
            while True:
                for m in store[since:]:
                    if m.get("type") == mtype and (pred is None or pred(m)):
                        return m
                if asyncio.get_event_loop().time() > deadline:
                    raise AssertionError(
                        f"未在 {timeout}s 内收到 {mtype}，已收: "
                        f"{[m.get('type') for m in store][:20]}")
                await asyncio.sleep(0.02)
        return await wait()

    async def _start(self, record: bool):
        p1, s1 = await self._join("房主")
        p2, s2 = await self._join("玩家2")
        await self._wait_for(s1, "welcome")
        await self._wait_for(s2, "welcome")
        before = len(s1)
        await p1.send(json.dumps({"type": "set_record", "record": record}))
        ls = await self._wait_for(s1, "lobby_state",
                                  lambda m: m.get("record_replay") is record,
                                  since=before)
        self.assertTrue(ls["record_replay"])
        await p1.send(json.dumps({
            "type": "start", "player_count": 2, "cerberus_level": "off"}))
        await self._wait_for(s1, "game_start")
        await self._wait_for(s2, "game_start")
        return p1, p2, s1, s2

    async def test_non_host_cannot_toggle_record(self):
        p1, _s1 = await self._join("房主")
        p2, s2 = await self._join("玩家2")
        await self._wait_for(s2, "welcome")
        before = len(s2)
        # 非房主尝试开启录制应被忽略
        await p2.send(json.dumps({"type": "set_record", "record": True}))
        # 房主改一次武器触发新的 lobby_state，再检查录制开关仍为关
        await p1.send(json.dumps({"type": "set_weapon", "weapon": "laser"}))
        ls = await self._wait_for(s2, "lobby_state",
                                  lambda m: "record_replay" in m
                                  and any(p.get("weapon") == "laser"
                                          for p in m.get("players", [])),
                                  since=before)
        self.assertFalse(ls["record_replay"])

    async def test_recorded_match_writes_replay_file(self):
        p1, _p2, s1, s2 = await self._start(record=True)
        gs = await self._wait_for(s1, "game_start")
        self.assertTrue(gs["record_replay"])
        await self._wait_for(s2, "game_over", timeout=8.0)
        # game_loop 在广播 game_over 后收尾落盘
        files = list(replay_rec.replay_dir().glob("*.harena.jsonl.gz"))
        deadline = asyncio.get_event_loop().time() + 3.0
        while not files and asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(0.05)
            files = list(replay_rec.replay_dir().glob("*.harena.jsonl.gz"))
        self.assertEqual(len(files), 1)
        with gzip.open(files[0], "rt", encoding="utf-8") as fh:
            lines = [json.loads(line) for line in fh]
        meta = lines[0]
        self.assertEqual(meta["type"], "meta")
        self.assertTrue(meta["seed"])
        self.assertEqual(len(meta["players"]), 2)
        types = [ln["type"] for ln in lines]
        self.assertIn("frame", types)
        self.assertEqual(types[-1], "end")
        self.assertTrue(lines[-1]["ranking"])
        self.assertIsNone(server_main.room.recorder)


if __name__ == "__main__":
    unittest.main()
