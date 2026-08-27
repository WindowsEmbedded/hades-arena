"""观测编码：把服务器快照编码为固定长度归一化向量（顺序固定，供策略网络使用）。

观测维度 = 237：
  自身 30 + 敌人 7*6 + 无人机 8*6 + 导弹 8*5 + 最近小行星带 24*3 + 毒圈 5
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np

OBS_DIM = 237
ENEMY_SLOTS = 7
DRONE_SLOTS = 8
MISSILE_SLOTS = 8
BELT_SLOTS = 24

# 主要玩家武器 -> id（未知武器记 0）
WEAPON_IDS = {
    "battery": 1, "mass_battery": 2, "laser": 3, "barrage": 4,
    "dual_laser": 5, "pulse": 6, "dart_launcher": 7, "rocket_launcher": 8,
    "chain_ray": 9,
}
# 无人机类型 -> id
DRONE_TYPE_IDS = {
    "repair": 1, "decoy": 2, "rocket": 3, "chain_ray_turret": 4,
    "laser_turret": 5, "drone_squad": 6, "delta_drones": 7, "cerb_drone": 8,
}
SHIELD_IDS = {
    "none": 0, "alpha": 1, "impulse": 2, "regen": 3, "omega": 4,
    "motion": 5, "blast": 6, "ally": 7,
}


def _clip(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


class GameState:
    """解析并保存对局快照，提供观测向量。"""

    def __init__(self, map_info: Dict[str, Any], own_id: Optional[str]) -> None:
        self.own_id = own_id
        self.min_x = float(map_info["min_x"])
        self.max_x = float(map_info["max_x"])
        self.min_y = float(map_info["min_y"])
        self.max_y = float(map_info["max_y"])
        # 地图尺度：坐标归一化除数
        self.scale = max(self.max_x - self.min_x, self.max_y - self.min_y) or 1.0
        self.belts: List[Dict[str, Any]] = list(map_info.get("belts", []))
        self.ships: Dict[str, Dict[str, Any]] = {}
        self.missiles: List[Dict[str, Any]] = []
        self.circle: Dict[str, Any] = {"radius": 0.0, "next_radius": 0.0,
                                       "next_shrink_at": 0.0}
        self.hidden: set = set()
        self.time_left = 0.0
        self.remaining = 0

    def update_state(self, snap: Dict[str, Any]) -> None:
        self.ships = {s["id"]: s for s in snap.get("ships", [])}
        self.missiles = list(snap.get("missiles", []))
        self.circle = snap.get("circle", self.circle)
        self.hidden = set(snap.get("hidden_belt_ids", []))
        self.time_left = float(snap.get("time_left", 0.0))
        self.remaining = int(snap.get("remaining", 0))

    def own(self) -> Optional[Dict[str, Any]]:
        return self.ships.get(self.own_id) if self.own_id else None

    def enemies(self) -> List[Dict[str, Any]]:
        return [s for s in self.ships.values()
                if s.get("player_id", 0) != 0 and s.get("id") != self.own_id]

    def drones(self) -> List[Dict[str, Any]]:
        return [s for s in self.ships.values() if s.get("drone_type")]

    def nearest_belts(self, n: int) -> List[Dict[str, Any]]:
        own = self.own()
        belts = [b for b in self.belts if b.get("id") not in self.hidden]
        if own is not None:
            belts.sort(key=lambda b: (b["x"] - own["x"]) ** 2 + (b["y"] - own["y"]) ** 2)
        return belts[:n]

    # ------------------------------------------------------------------
    def obs(self) -> np.ndarray:
        o = np.zeros(OBS_DIM, dtype=np.float32)
        own = self.own()
        if own is not None and own.get("alive"):
            o[0] = _clip((own["x"] - self.min_x) / self.scale)
            o[1] = _clip((own["y"] - self.min_y) / self.scale)
            o[2] = _clip(own.get("hp", 0) / max(own.get("max_hp", 1), 1))
            o[3] = math.sin(own.get("heading", 0))
            o[4] = math.cos(own.get("heading", 0))
            o[5] = WEAPON_IDS.get(own.get("weapon", ""), 0) / 10.0
            o[6] = 1.0
            o[7] = _clip(own.get("emp_ticks", 0) / 20.0)
            o[8] = _clip(own.get("teleport_cd", 0) / 60.0)
            o[9] = 1.0 if own.get("teleport_phase") in ("prep", "picking") else 0.0
            o[10] = _clip(own.get("delta_cd", 0) / 60.0)
            o[11] = _clip(own.get("omega_cd", 0) / 60.0)
            o[12] = _clip(own.get("suspend_cd", 0) / 60.0)
            o[13] = _clip(own.get("bomb_cd", 0) / 60.0)
            o[14] = _clip(own.get("leap_cd", 0) / 60.0)
            o[15] = 1.0 if own.get("leap_phase") == "prep" else 0.0
            dcs = own.get("drone_cds") or {}
            o[16] = _clip(dcs.get(list(dcs.keys())[0], 0) / 60.0) if dcs else 0.0
            o[17] = _clip(list(dcs.values())[1] / 60.0) if len(dcs) > 1 else 0.0
            o[18] = _clip(own.get("shield_hp", 0) / 20000.0)
            o[19] = 1.0 if own.get("shield_phase") in ("active", "impulse") else 0.0
            o[20] = _clip(own.get("shield_timer", 0) / 60.0)
            o[21] = _clip(own.get("fortify_cd", 0) / 60.0)
            o[22] = _clip(own.get("destiny_cd", 0) / 60.0)
            o[23] = _clip(own.get("barrier_cd", 0) / 60.0)
            o[24] = _clip(own.get("vengeance_cd", 0) / 60.0)
            o[25] = _clip(own.get("bond_cd", 0) / 60.0)
            o[26] = _clip(len(own.get("waypoints") or []) / 5.0)
            o[27] = _clip(own.get("laser_ramp", 0) / 10.0)
            o[28] = _clip(own.get("damage_mult", 1) / 4.0)
            o[29] = SHIELD_IDS.get(own.get("shield", "none"), 0) / 8.0

        # 敌人
        p = 30
        for i, e in enumerate(sorted(self.enemies(),
                                      key=lambda s: (s["x"] - (own["x"] if own else 0)) ** 2
                                                    + (s["y"] - (own["y"] if own else 0)) ** 2)[:ENEMY_SLOTS]):
            base = p + i * 6
            o[base] = 1.0 if e.get("alive") else 0.0
            if e.get("alive"):
                o[base + 1] = _clip((e["x"] - (own["x"] if own else 0)) / self.scale + 0.5)
                o[base + 2] = _clip((e["y"] - (own["y"] if own else 0)) / self.scale + 0.5)
                o[base + 3] = _clip(e.get("hp", 0) / max(e.get("max_hp", 1), 1))
                o[base + 4] = WEAPON_IDS.get(e.get("weapon", ""), 0) / 10.0
                o[base + 5] = _clip(math.hypot(e["x"] - (own["x"] if own else 0),
                                               e["y"] - (own["y"] if own else 0)) / self.scale)
        p += ENEMY_SLOTS * 6

        # 无人机
        ox, oy = (own["x"], own["y"]) if own else (0.0, 0.0)
        for i, d in enumerate(self.drones()[:DRONE_SLOTS]):
            base = p + i * 6
            o[base] = 1.0 if d.get("alive") else 0.0
            if d.get("alive"):
                o[base + 1] = 1.0 if d.get("drone_owner") == self.own_id else 0.0
                o[base + 2] = _clip((d["x"] - ox) / self.scale + 0.5)
                o[base + 3] = _clip((d["y"] - oy) / self.scale + 0.5)
                o[base + 4] = _clip(d.get("hp", 0) / max(d.get("max_hp", 1), 1))
                o[base + 5] = DRONE_TYPE_IDS.get(d.get("drone_type", ""), 0) / 10.0
        p += DRONE_SLOTS * 6

        # 导弹
        for i, m in enumerate(self.missiles[:MISSILE_SLOTS]):
            base = p + i * 5
            o[base] = 1.0
            o[base + 1] = 1.0 if str(m.get("from")) == str(self.own_id) else 0.0
            o[base + 2] = _clip((m["x"] - ox) / self.scale + 0.5)
            o[base + 3] = _clip((m["y"] - oy) / self.scale + 0.5)
            o[base + 4] = _clip(m.get("hp", 0) / max(m.get("max_hp", 1), 1))
        p += MISSILE_SLOTS * 5

        # 最近小行星带
        for i, b in enumerate(self.nearest_belts(BELT_SLOTS)):
            base = p + i * 3
            o[base] = _clip((b["x"] - ox) / self.scale + 0.5)
            o[base + 1] = _clip((b["y"] - oy) / self.scale + 0.5)
            o[base + 2] = 1.0 if b.get("id") in self.hidden else 0.0
        p += BELT_SLOTS * 3

        # 毒圈
        o[p] = _clip(self.circle.get("radius", 0) / self.scale)
        o[p + 1] = _clip(self.circle.get("next_radius", 0) / self.scale)
        o[p + 2] = _clip(self.circle.get("next_shrink_at", 0) / 20.0)
        dist = math.hypot(ox, oy)
        o[p + 3] = _clip(dist / self.scale)
        o[p + 4] = 1.0 if dist < self.circle.get("next_radius", 0) else 0.0
        return o
