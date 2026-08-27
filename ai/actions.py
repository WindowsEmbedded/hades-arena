"""动作空间与执行：移动（选小行星带） + 全模组。

动作 = 两个离散头：
  移动头 17：最近 16 个小行星带 + 原地等待（16）
  模组头 22：无 / 护盾 / 12 种可激活战斗模组 / 8 种无人机部署
可用性由装备标志掩蔽（见 policy.py），不可用动作不会被采样。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .state import (COMBAT_MODULE_ORDER, DRONE_MODULE_ORDER,
                    OBS_COMBAT_FLAG0, OBS_DRONE_FLAG0, GameState)

MOVE_HOLD = 16
N_MOVE = 17

MOD_NONE = 0
MOD_SHIELD = 1
MOD_EMP = 2
MOD_FORTIFY = 3
MOD_TELEPORT = 4
MOD_AMPLIFIER = 5
MOD_BARRIER = 6
MOD_BOND = 7
MOD_DELTA_ROCKET = 8
MOD_OMEGA_ROCKET = 9
MOD_SUSPEND = 10
MOD_REMOTE_BOMB = 11
MOD_DESTINY = 12
MOD_LEAP = 13
DRONE_REPAIR = 14
DRONE_DECOY = 15
DRONE_ROCKET = 16
DRONE_CHAIN_RAY = 17
DRONE_LASER_TURRET = 18
DRONE_SQUAD = 19
DRONE_DELTA = 20
DRONE_CERB = 21
N_MODULE = 22

# 动作 -> 观测装备标志位索引（None = 恒可用）；与 policy.py 的掩蔽共用
_ACTIVATABLE_COMBAT = [
    ("emp", MOD_EMP), ("fortify", MOD_FORTIFY), ("teleport", MOD_TELEPORT),
    ("amplifier", MOD_AMPLIFIER), ("barrier", MOD_BARRIER), ("bond", MOD_BOND),
    ("delta_rocket", MOD_DELTA_ROCKET), ("omega_rocket", MOD_OMEGA_ROCKET),
    ("suspend", MOD_SUSPEND), ("remote_bomb", MOD_REMOTE_BOMB),
    ("destiny", MOD_DESTINY), ("leap", MOD_LEAP),
]
_DRONE_ACTIONS = [
    ("repair", DRONE_REPAIR), ("decoy", DRONE_DECOY), ("rocket", DRONE_ROCKET),
    ("chain_ray_turret", DRONE_CHAIN_RAY), ("laser_turret", DRONE_LASER_TURRET),
    ("drone_squad", DRONE_SQUAD), ("delta_drones", DRONE_DELTA),
    ("cerb_drone", DRONE_CERB),
]
MODULE_OBS_INDEX: List[Optional[int]] = [None] * N_MODULE
MODULE_OBS_INDEX[MOD_SHIELD] = 29  # shield_type_id 所在观测位
for key, idx in _ACTIVATABLE_COMBAT:
    MODULE_OBS_INDEX[idx] = OBS_COMBAT_FLAG0 + COMBAT_MODULE_ORDER.index(key)
for key, idx in _DRONE_ACTIONS:
    MODULE_OBS_INDEX[idx] = OBS_DRONE_FLAG0 + DRONE_MODULE_ORDER.index(key)

MODULE_NAMES = ["无", "护盾", "电磁脉冲", "固若金汤", "瞬间传送", "武器增幅器",
                "屏障", "捆绑", "德尔塔火箭", "奥米加火箭", "放缓时间", "远程炸弹",
                "命中注定", "信仰之跃", "维修无人机", "诱饵无人机", "火箭无人机",
                "链式射线无人机", "激光炮塔", "无人机小队", "德尔塔无人机", "冥犬无人机"]


def candidate_belts(state: GameState, n: int = 16) -> List[Dict[str, Any]]:
    return state.nearest_belts(n)


def choose_belt(state: GameState, move_idx: int) -> Optional[Dict[str, Any]]:
    belts = candidate_belts(state)
    if 0 <= move_idx < len(belts):
        return belts[move_idx]
    return None


def nearest_enemy(state: GameState) -> Optional[Dict[str, Any]]:
    own = state.own()
    if own is None:
        return None
    foes = [e for e in state.enemies() if e.get("alive")]
    if not foes:
        return None
    return min(foes, key=lambda e: (e["x"] - own["x"]) ** 2 + (e["y"] - own["y"]) ** 2)


def module_available(state: GameState, module_idx: int) -> bool:
    """该模组动作在当前配装下是否可用（与 plan_messages 的装备判断一致）。"""
    if module_idx == MOD_NONE:
        return True
    own = state.own()
    if own is None or not own.get("alive"):
        return False
    if module_idx == MOD_SHIELD:
        return own.get("shield") not in (None, "none")
    for key, idx in _ACTIVATABLE_COMBAT:
        if idx == module_idx:
            return key in (own.get("combat_modules") or [])
    for key, idx in _DRONE_ACTIONS:
        if idx == module_idx:
            return key in (own.get("drone_modules") or [])
    return False


def plan_messages(state: GameState, move_idx: int, module_idx: int) -> List[Dict[str, Any]]:
    """根据策略输出生成待发送的协议消息（可能为空列表）。"""
    msgs: List[Dict[str, Any]] = []
    own = state.own()
    if own is None or not own.get("alive"):
        return msgs
    belt = choose_belt(state, move_idx)
    # 移动：仅在空闲（waypoints 为空）时下发目的地
    if move_idx != MOVE_HOLD and not own.get("waypoints") and belt is not None:
        msgs.append({"type": "cmd", "waypoints": [[belt["x"], belt["y"]]]})
    if not module_available(state, module_idx):
        return msgs

    def ready(cd: float) -> bool:
        return own.get(cd, 0) <= 0

    if module_idx == MOD_SHIELD:
        if own.get("shield_phase") == "ready":
            msgs.append({"type": "activate_shield"})
    elif module_idx == MOD_EMP:
        if ready("emp_cd"):
            msgs.append({"type": "activate_module", "module": "emp"})
    elif module_idx == MOD_FORTIFY:
        if ready("fortify_cd"):
            msgs.append({"type": "activate_module", "module": "fortify"})
    elif module_idx == MOD_TELEPORT:
        if ready("teleport_cd") and belt is not None:
            phase = own.get("teleport_phase")
            if phase == "ready":
                msgs.append({"type": "activate_module", "module": "teleport"})
            if phase in ("ready", "picking"):
                msgs.append({"type": "set_teleport_target",
                             "x": belt["x"], "y": belt["y"]})
    elif module_idx == MOD_AMPLIFIER:
        if ready("amplifier_cd"):
            msgs.append({"type": "activate_module", "module": "amplifier"})
    elif module_idx == MOD_BARRIER:
        if ready("barrier_cd"):
            msgs.append({"type": "activate_module", "module": "barrier"})
    elif module_idx == MOD_BOND:
        foe = nearest_enemy(state)
        if ready("bond_cd") and foe is not None:
            msgs.append({"type": "activate_module", "module": "bond"})
            msgs.append({"type": "set_bond_target", "target_id": foe["id"]})
    elif module_idx == MOD_DELTA_ROCKET:
        if ready("delta_cd") and belt is not None:
            msgs.append({"type": "activate_module", "module": "delta_rocket"})
            msgs.append({"type": "set_rocket_target", "x": belt["x"], "y": belt["y"]})
    elif module_idx == MOD_OMEGA_ROCKET:
        if ready("omega_cd") and belt is not None:
            msgs.append({"type": "activate_module", "module": "omega_rocket"})
            msgs.append({"type": "set_rocket_target", "x": belt["x"], "y": belt["y"]})
    elif module_idx == MOD_SUSPEND:
        if ready("suspend_cd"):
            msgs.append({"type": "activate_module", "module": "suspend"})
    elif module_idx == MOD_REMOTE_BOMB:
        if ready("bomb_cd"):
            msgs.append({"type": "activate_module", "module": "remote_bomb"})
    elif module_idx == MOD_DESTINY:
        if ready("destiny_cd"):
            msgs.append({"type": "activate_module", "module": "destiny"})
    elif module_idx == MOD_LEAP:
        if ready("leap_cd") and own.get("leap_phase") == "ready":
            msgs.append({"type": "activate_module", "module": "leap"})
    else:
        # 无人机部署
        key = next((k for k, idx in _DRONE_ACTIONS if idx == module_idx), None)
        if key is not None:
            dcs = own.get("drone_cds") or {}
            if dcs.get(key, 0) <= 0:
                tx, ty = (belt["x"], belt["y"]) if belt else (own["x"], own["y"])
                msgs.append({"type": "activate_drone", "module": key, "x": tx, "y": ty})
    return msgs
