"""WebSocket 客户端：连接现有服务器，作为普通玩家行动（可被 Electron 观战/对战）。"""
from __future__ import annotations

import asyncio
import json
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import websockets

from .actions import plan_messages
from .state import GameState

# 轨迹条目: (obs, move, module, (logp_move, logp_module), value, reward, done)
RolloutEntry = Tuple[np.ndarray, int, int, Tuple[float, float], float, float, bool]


class AIClient:
    """一个 AI 玩家连接。is_host=True 时作为房主在人数齐后自动开局（自对弈用）。"""

    def __init__(
        self,
        url: str,
        name: str,
        policy: Any,
        weapon: str = "battery",
        shield: str = "alpha",
        combat_modules: Sequence[str] = ("teleport", "emp", "suspend", ""),
        drone_modules: Sequence[str] = ("repair", ""),
        is_host: bool = False,
        target_count: int = 5,
        cerberus_level: str = "off",
        max_episodes: Optional[int] = None,
        on_episode: Optional[Callable[["AIClient", List[RolloutEntry]], None]] = None,
        verbose: bool = False,
        seed: int = 0,
    ) -> None:
        self.url = url
        self.name = name
        self.policy = policy
        self.weapon = weapon
        self.shield = shield
        self.combat_modules = list(combat_modules)
        self.drone_modules = list(drone_modules)
        self.is_host = is_host
        self.target_count = target_count
        self.cerberus_level = cerberus_level
        self.max_episodes = max_episodes
        self.on_episode = on_episode
        self.verbose = verbose
        np.random.seed(seed)

        self.player_id: Optional[int] = None
        self.own_id: Optional[str] = None
        self.state: Optional[GameState] = None
        self.episodes_done = 0
        self.rollout: List[RolloutEntry] = []
        self._pending: Optional[Tuple[np.ndarray, int, int, Tuple[float, float], float]] = None
        self._prev_hp: Optional[float] = None
        self._prev_enemy_hp: Dict[str, float] = {}
        self.last_reward = 0.0

    # ------------------------------------------------------------------
    async def run(self) -> None:
        """连接并游玩；max_episodes 达到后返回。"""
        async with websockets.connect(self.url) as ws:
            self.ws = ws
            await ws.send(json.dumps({
                "type": "join",
                "name": self.name,
                "weapon": self.weapon,
                "shield": self.shield,
                "combat_modules": self.combat_modules,
                "drone_modules": self.drone_modules,
            }))
            async for raw in ws:
                msg = json.loads(raw)
                mtype = msg.get("type")
                if mtype == "welcome":
                    self.player_id = msg.get("player_id")
                    self.is_host = self.is_host or bool(msg.get("is_host"))
                elif mtype == "lobby_state":
                    if self.is_host and msg.get("status") in ("lobby", "waiting"):
                        players = msg.get("players") or []
                        if len(players) >= self.target_count:
                            await ws.send(json.dumps({
                                "type": "start",
                                "player_count": self.target_count,
                                "cerberus_level": self.cerberus_level,
                            }))
                elif mtype == "game_start":
                    self.state = GameState(msg["map"], msg.get("your_ship"))
                    self.own_id = msg.get("your_ship")
                    self._reset_episode()
                elif mtype == "state":
                    if self.state is not None:
                        self.state.update_state(msg)
                        await self._step()
                elif mtype == "error":
                    print(f"[{self.name}] 服务器拒绝：{msg.get('message')}")
                    return
                elif mtype == "game_over":
                    self._terminal(msg.get("ranking") or [])
                    self.episodes_done += 1
                    if self.verbose:
                        print(f"[{self.name}] 第 {self.episodes_done} 局结束，"
                              f"回合奖励 {self.last_reward:.2f}")
                    if self.on_episode is not None:
                        self.on_episode(self, self.rollout)
                    self.rollout = []
                    if self.max_episodes is not None and self.episodes_done >= self.max_episodes:
                        break

    # ------------------------------------------------------------------
    def _reset_episode(self) -> None:
        self.rollout = []
        self._pending = None
        self._prev_hp = None
        self._prev_enemy_hp = {}
        self.last_reward = 0.0

    async def _step(self) -> None:
        # 1) 结算上一步（状态差值 -> 奖励），追加到轨迹
        r = self._tick_reward()
        if self._pending is not None:
            obs, move, mod, logp, value = self._pending
            self.rollout.append((obs, move, mod, logp, value, r, False))
            self._pending = None
        # 2) 决策并发送
        if self.state is None:
            return
        obs = self.state.obs()
        move, mod, logp, value = self.policy.act(obs)
        self._pending = (obs, move, mod, logp, value)
        for m in plan_messages(self.state, move, mod):
            await self.ws.send(json.dumps(m))

    def _tick_reward(self) -> float:
        """基于快照差值计算本 tick 奖励（自身血量变化 + 对敌伤害 - 毒圈危险 + 存活）。"""
        state = self.state
        if state is None:
            return 0.0
        own = state.own()
        if own is None:
            return 0.0
        r = 0.0
        hp = own.get("hp", 0.0)
        mhp = max(own.get("max_hp", 1.0), 1.0)
        if self._prev_hp is not None:
            r += (hp - self._prev_hp) / mhp
        self._prev_hp = hp

        enemies = {e["id"]: e for e in state.enemies()}
        for eid, prev in self._prev_enemy_hp.items():
            cur = enemies.get(eid)
            if cur is not None:
                r += max(0.0, prev - cur.get("hp", 0.0)) / max(cur.get("max_hp", 1.0), 1.0)
        self._prev_enemy_hp = {eid: e.get("hp", 0.0) for eid, e in enemies.items()}

        dist = math.hypot(own["x"], own["y"])
        if dist < state.circle.get("next_radius", 0.0):
            r -= 0.01  # 处于下次缩圈区域
        r += 0.001  # 存活奖励
        return r

    def _terminal(self, ranking: List[Dict[str, Any]]) -> None:
        r = self._tick_reward()
        r += self._placement_bonus(ranking)
        if self._pending is not None:
            obs, move, mod, logp, value = self._pending
            self.rollout.append((obs, move, mod, logp, value, r, True))
            self._pending = None
        self.last_reward = r

    def _placement_bonus(self, ranking: List[Dict[str, Any]]) -> float:
        place = 0
        for i, row in enumerate(sorted(ranking, key=lambda x: x.get("rank", 99))):
            if str(row.get("player_id")) == str(self.player_id) \
               or (self.own_id and str(row.get("id")) == str(self.own_id)):
                place = i + 1
                break
        return {1: 10.0, 2: 7.0, 3: 5.0, 4: 3.0, 5: 2.0, 6: 1.0}.get(place, 0.0)
