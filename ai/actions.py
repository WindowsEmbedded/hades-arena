"""动作空间与执行：移动（选小行星带） + 常用模组。

动作 = 两个离散头：
  移动头 17：最近 16 个小行星带 + 原地等待（16）
  模组头 6 ：无 / 护盾 / 传送 / EMP / 维修无人机 / 放缓时间
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .state import GameState

MOVE_HOLD = 16
N_MOVE = 17

MOD_NONE, MOD_SHIELD, MOD_TELEPORT, MOD_EMP, MOD_REPAIR, MOD_SUSPEND = range(6)
N_MODULE = 6
MODULE_NAMES = ["无", "护盾", "传送", "EMP", "维修无人机", "放缓时间"]


def candidate_belts(state: GameState, n: int = 16) -> List[Dict[str, Any]]:
    return state.nearest_belts(n)


def choose_belt(state: GameState, move_idx: int) -> Optional[Dict[str, Any]]:
    belts = candidate_belts(state)
    if 0 <= move_idx < len(belts):
        return belts[move_idx]
    return None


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

    if module_idx == MOD_SHIELD:
        if own.get("shield") not in (None, "none") and own.get("shield_phase") == "ready":
            msgs.append({"type": "activate_shield"})
    elif module_idx == MOD_TELEPORT:
        if ("teleport" in (own.get("combat_modules") or [])
                and own.get("teleport_cd", 0) <= 0 and belt is not None):
            phase = own.get("teleport_phase")
            if phase == "ready":
                msgs.append({"type": "activate_module", "module": "teleport"})
            if phase in ("ready", "picking"):
                msgs.append({"type": "set_teleport_target",
                             "x": belt["x"], "y": belt["y"]})
    elif module_idx == MOD_EMP:
        if "emp" in (own.get("combat_modules") or []) and own.get("emp_cd", 0) <= 0:
            msgs.append({"type": "activate_module", "module": "emp"})
    elif module_idx == MOD_REPAIR:
        dcs = own.get("drone_cds") or {}
        if "repair" in (own.get("drone_modules") or []) and dcs.get("repair", 0) <= 0:
            tx, ty = (belt["x"], belt["y"]) if belt else (own["x"], own["y"])
            msgs.append({"type": "activate_drone", "module": "repair", "x": tx, "y": ty})
    elif module_idx == MOD_SUSPEND:
        if "suspend" in (own.get("combat_modules") or []) and own.get("suspend_cd", 0) <= 0:
            msgs.append({"type": "activate_module", "module": "suspend"})
    return msgs
