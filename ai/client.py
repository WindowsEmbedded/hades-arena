"""WebSocket 客户端：连接现有服务器，作为普通玩家行动（可被 Electron 观战/对战）。"""
from __future__ import annotations

import asyncio
import json
import math
import random
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import websockets
from websockets.exceptions import ConnectionClosed

from .actions import (DRONE_REPAIR, MOD_AMPLIFIER, MOD_BARRIER, MOD_BOND,
                      MOD_DELTA_ROCKET, MOD_DESTINY, MOD_EMP, MOD_FORTIFY, MOD_LEAP,
                      MOD_OMEGA_ROCKET, MOD_REMOTE_BOMB, MOD_SHIELD, MOD_SUSPEND,
                      MOD_TELEPORT, MOVE_HOLD, choose_belt, plan_messages)
from .state import GameState

# 按模组射程的浪费惩罚：附近无敌人时使用 -> 扣分
_COMBAT_RANGE_PEN = {
    MOD_EMP: (120.0, 0.05),
    MOD_FORTIFY: (120.0, 0.05),
    MOD_AMPLIFIER: (130.0, 0.05),
    MOD_BARRIER: (220.0, 0.05),
    MOD_BOND: (280.0, 0.05),
    MOD_DELTA_ROCKET: (600.0, 0.04),
    MOD_OMEGA_ROCKET: (1000.0, 0.04),
    MOD_SUSPEND: (240.0, 0.05),
    MOD_REMOTE_BOMB: (250.0, 0.05),
    MOD_DESTINY: (500.0, 0.05),
}

# 轨迹条目: (obs, move, module, (logp_move, logp_module), value, reward, done)
RolloutEntry = Tuple[np.ndarray, int, int, Tuple[float, float], float, float, bool]


class AIClient:
    """一个 AI 玩家连接。is_host=True 时作为房主在人数齐后自动开局（自对弈用）。"""

    def __init__(
        self,
        url: str,
        name: str,
        policy: Any,
        loadout: Optional[Dict[str, Any]] = None,
        weapon: str = "battery",
        shield: str = "alpha",
        combat_modules: Sequence[str] = ("teleport", "emp", "suspend", ""),
        drone_modules: Sequence[str] = ("repair", ""),
        is_host: bool = False,
        target_count: int = 5,
        cerberus_level: str = "off",
        cerberus_choices: Sequence[str] = (),  # 非空时房主每局从这些难度里随机选（不含「关」）
        max_episodes: Optional[int] = None,
        on_episode: Optional[Callable[["AIClient", List[RolloutEntry]], None]] = None,
        verbose: bool = False,
        seed: int = 0,
    ) -> None:
        self.url = url
        self.name = name
        self.policy = policy
        if loadout:
            weapon = loadout.get("weapon", weapon)
            shield = loadout.get("shield", shield)
            combat_modules = loadout.get("combat_modules", combat_modules)
            drone_modules = loadout.get("drone_modules", drone_modules)
        self.weapon = weapon
        self.shield = shield
        self.combat_modules = list(combat_modules)
        self.drone_modules = list(drone_modules)
        self.is_host = is_host
        self.target_count = target_count
        self.cerberus_level = cerberus_level
        self.cerberus_choices = list(cerberus_choices)
        self.max_episodes = max_episodes
        self.on_episode = on_episode
        self.verbose = verbose
        np.random.seed(seed)

        self.player_id: Optional[int] = None
        self.own_id: Optional[str] = None
        self.state: Optional[GameState] = None
        self.episodes_done = 0
        self._aborted = False  # 连接异常断开
        self._in_game = False  # 是否已收到 game_start（用于自动重开判断）
        self.rollout: List[RolloutEntry] = []
        # (obs, move, module, (logp_move, logp_module), value, action_pen)
        self._pending: Optional[Tuple[np.ndarray, int, int, Tuple[float, float], float, float]] = None
        self._prev_hp: Optional[float] = None
        self._prev_enemy_hp: Dict[str, float] = {}
        self._last_belt: Optional[Tuple[float, float]] = None
        self.last_reward = 0.0
        self._deciding = False  # 是否有决策任务在飞行（避免并发决策/阻塞接收）
        self._episode = 0  # 局号：局间切换时丢弃过期决策结果

    # ------------------------------------------------------------------
    async def run(self) -> None:
        """连接并游玩；max_episodes 达到或连接断开后返回。"""
        async with websockets.connect(self.url, max_queue=512,
                                      ping_interval=30, ping_timeout=90) as ws:
            self.ws = ws
            await ws.send(json.dumps({
                "type": "join",
                "name": self.name,
                "weapon": self.weapon,
                "shield": self.shield,
                "combat_modules": self.combat_modules,
                "drone_modules": self.drone_modules,
            }))
            try:
                async for raw in ws:
                    await self._handle(raw, ws)
            except ConnectionClosed as e:
                if self.max_episodes is not None and self.episodes_done >= self.max_episodes:
                    return  # 正常跑完全部对局
                # 对端直接关闭连接（无 close 帧）：优雅收尾，不把异常抛给调用方
                print(f"[{self.name}] 连接断开：{e}")
                self._aborted = True
                self._in_game = False
                if self._pending is not None and self.on_episode is not None:
                    self._terminal([])
                    if self.rollout:
                        self.on_episode(self, self.rollout)
                    self.rollout = []
            except asyncio.CancelledError:
                raise

    async def _handle(self, raw: Any, ws) -> None:
        """处理一条服务器消息（join/lobby/game_start/state/game_over/error）。"""
        msg = json.loads(raw)
        mtype = msg.get("type")
        if mtype == "welcome":
            self.player_id = msg.get("player_id")
            self.is_host = self.is_host or bool(msg.get("is_host"))
        elif mtype == "lobby_state":
            if self.is_host and msg.get("status") in ("lobby", "waiting"):
                players = msg.get("players") or []
                if len(players) >= self.target_count:
                    await self._send_start(ws)
        elif mtype == "game_start":
            self._in_game = True
            self.state = GameState(msg["map"], msg.get("your_ship"))
            self.own_id = msg.get("your_ship")
            self._reset_episode()
        elif mtype == "state":
            if self.state is not None:
                self.state.update_state(msg)
                await self._step()
        elif mtype == "error":
            print(f"[{self.name}] 服务器拒绝：{msg.get('message')}")
            raise ConnectionClosed(None, None)  # 由 run() 统一收尾
        elif mtype == "game_over":
            self._in_game = False
            self._terminal(msg.get("ranking") or [])
            self.episodes_done += 1
            if self.verbose:
                print(f"[{self.name}] 第 {self.episodes_done} 局结束，"
                      f"回合奖励 {self.last_reward:.2f}")
            if self.on_episode is not None:
                self.on_episode(self, self.rollout)
            self.rollout = []
            if self.is_host and (self.max_episodes is None
                                  or self.episodes_done < self.max_episodes):
                # 训练时自动重新开局（错过 lobby_state 也会兜底重开）
                asyncio.create_task(self._ensure_restart(ws))
            if self.max_episodes is not None and self.episodes_done >= self.max_episodes:
                raise ConnectionClosed(None, None)  # 正常结束：结束接收循环

    # ------------------------------------------------------------------
    async def _send_start(self, ws) -> None:
        """房主开局：每次随机选择冥犬难度（排除「关」），未配置时用固定难度。"""
        level = self.cerberus_level
        if self.cerberus_choices:
            level = random.choice(self.cerberus_choices)
        if self.verbose:
            print(f"[{self.name}] 房主开局 target={self.target_count} 冥犬={level}")
        await ws.send(json.dumps({
            "type": "start",
            "player_count": self.target_count,
            "cerberus_level": level,
        }))

    async def _ensure_restart(self, ws) -> None:
        """对局结束后兜底重开：若一段时间仍未收到新的 game_start 则再发一次 start。"""
        await asyncio.sleep(1.5)
        if not self._in_game:
            await self._send_start(ws)

    # ------------------------------------------------------------------
    def _reset_episode(self) -> None:
        self._episode += 1
        self.rollout = []
        self._pending = None
        self._prev_hp = None
        self._prev_enemy_hp = {}
        self._last_belt = None
        self.last_reward = 0.0

    async def _step(self) -> None:
        # 1) 结算上一步：状态差值奖励 + 上一步动作惩罚，追加到轨迹
        r = self._tick_reward()
        if self._pending is not None:
            obs, move, mod, logp, value, action_pen = self._pending
            self.rollout.append((obs, move, mod, logp, value, r + action_pen, False))
            self._pending = None
        # 2) 派发决策任务（不在此处等待）：PPO 更新持锁期间接收循环始终消费消息
        if self.state is None or self._deciding:
            return
        self._deciding = True
        asyncio.create_task(self._decide())

    async def _decide(self) -> None:
        """在后台线程中采样动作并发送；局号变化时丢弃过期结果。"""
        ep = self._episode
        try:
            state = self.state
            if state is None:
                return
            obs = state.obs()
            move, mod, logp, value = await asyncio.to_thread(self.policy.act, obs)
            if ep != self._episode:
                return  # 已经进入新一局，丢弃过期决策
            msgs = plan_messages(state, move, mod)
            action_pen = self._action_penalty(state, move, mod, msgs)
            self._pending = (obs, move, mod, logp, value, action_pen)
            for m in msgs:
                await self.ws.send(json.dumps(m))
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            print(f"[{self.name}] 决策异常：{e}")
        finally:
            self._deciding = False

    def _action_penalty(self, state: GameState, move_idx: int, module_idx: int,
                        msgs: List[Dict[str, Any]]) -> float:
        """动作惩罚：针对乱跑与浪费模组（仅在实际执行了该动作时计罚）。"""
        pen = 0.0
        own = state.own()
        if own is None or not own.get("alive"):
            return pen
        ox, oy = own["x"], own["y"]
        foes = [e for e in state.enemies() if e.get("alive")]
        nd = min((math.hypot(e["x"] - ox, e["y"] - oy) for e in foes), default=1e9)
        executed = {m.get("type") for m in msgs}

        # ---- 移动：乱跑惩罚 ----
        if "cmd" in executed:
            belt = choose_belt(state, move_idx)
            if belt is not None:
                bx, by = belt["x"], belt["y"]
                if nd < 1e9:
                    nd2 = min((math.hypot(e["x"] - bx, e["y"] - by) for e in foes),
                              default=math.hypot(bx - ox, by - oy))
                    if nd2 > nd + 150:
                        pen -= 0.03  # 目的地更远离敌人 -> 乱跑
                if math.hypot(bx, by) < state.circle.get("next_radius", 0.0):
                    pen -= 0.05  # 驶入下次缩圈区域
                if self._last_belt is not None and (bx, by) != self._last_belt:
                    pen -= 0.01  # 频繁更换目的地
                self._last_belt = (bx, by)
        else:
            self._last_belt = None

        # ---- 模组：浪费惩罚（仅当动作确实发出） ----
        hp_ratio = own.get("hp", 0.0) / max(own.get("max_hp", 1.0), 1.0)
        if module_idx == MOD_SHIELD and "activate_shield" in executed:
            if hp_ratio > 0.7 and nd > 300:
                pen -= 0.05  # 高血量且附近无敌人时开盾
        elif module_idx == MOD_TELEPORT and "activate_module" in executed:
            if nd > 600:
                pen -= 0.05  # 附近没有敌人时传送
            else:
                belt = choose_belt(state, move_idx)
                if belt is not None:
                    bd = math.hypot(belt["x"] - ox, belt["y"] - oy)
                    if bd < 200:
                        pen -= 0.03  # 传送距离过短
        elif module_idx == MOD_LEAP and "activate_module" in executed:
            # 信仰之跃需要友方（本作即己方无人机）交战中，没有己方无人机视为浪费
            if not any(d.get("alive") and d.get("drone_owner") == self.own_id
                       for d in state.drones()):
                pen -= 0.05
        elif "activate_module" in executed and module_idx in _COMBAT_RANGE_PEN:
            rng, pn = _COMBAT_RANGE_PEN[module_idx]
            if nd > rng:
                pen -= pn  # 敌人超出该模组射程时空放
        elif module_idx == DRONE_REPAIR and "activate_drone" in executed:
            if hp_ratio > 0.95:
                pen -= 0.05  # 满血放维修无人机
        elif "activate_drone" in executed:
            if nd > 300:
                pen -= 0.03  # 附近没有敌人时部署无人机
        return pen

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
            obs, move, mod, logp, value, action_pen = self._pending
            self.rollout.append((obs, move, mod, logp, value, r + action_pen, True))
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
