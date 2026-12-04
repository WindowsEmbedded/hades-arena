"""Authoritative game simulation for the Hades Star-style MVP.

Values come from the userxinos.github.io/HadesSpace wiki data
(Blue Star / BS numbers): battleship lv7 + lv15 weapon modules.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

TICK_RATE = 20
TICK_DT = 1.0 / TICK_RATE

# --- Blue Star combat values ---
MAX_SPEED = 20.0           # AU/s for battleships and mobile drones
ACCEL_PER_TICK = 40.0      # SpeedIncrPerTick
ACCEL = ACCEL_PER_TICK / TICK_DT   # AU/s^2
SHIP_HP = 10000.0          # battleship lv7 HP
SHIP_RADIUS = 50.0         # AU (rendering / hit visuals only)
ARRIVE_EPS = 2.0           # AU
PARK_OFFSET_AU = 35.0      # ship parks below the asteroid after arrival
MATCH_SECONDS = 220.0      # Blue Star Lifetime

# Blue Star center-sector environmental damage: one ordinary weapon hit per
# second to every player ship/drone occupying the center sector.
CENTER_SECTOR_DAMAGE = 150.0
CENTER_SECTOR_DAMAGE_INTERVAL = 1.0

# shrinking circle (toxic zone)
CIRCLE_CENTER = (0.0, 0.0)
CIRCLE_SHRINK_INTERVAL = 20.0
CIRCLE_MIN_RADIUS = 60.0   # 10th shrink lands exactly on 60 AU
# center-sector belts: 3 belts on an equilateral triangle around the center;
# parked ships (35 AU below) must be outside the 10th circle (60 AU) yet still
# inside the 9th circle, so exactly the 10th shrink removes them
CENTER_BELT_MIN_DIST = 105.0
CENTER_BELT_MAX_DIST = 126.0

HEX_EDGE = 180.0           # hex circumradius (AU): sector diameter 360 = 3 × weapon range 120

# --- 2026.1 module variants -------------------------------------------------
# Base module key stays unchanged; variant effects are composed on top of the
# base stats instead of replacing them.
MODULE_VARIANTS: Dict[str, Dict[str, Set[str]]] = {
    "weapon": {
        "laser": {"light", "dark"},
        "rocket_launcher": {"light", "dark"},
    },
    "shield": {"omega": {"light", "dark"}},
    "combat": {
        "fortify": {"light", "dark"},
        "delta_rocket": {"light", "dark"},
    },
    "drone": {
        "rocket": {"light", "dark"},
        "cerb_drone": {"light", "dark"},
    },
}
# (category, base module, variant) -> variant-only additions. The base module
# always remains active; these entries only add or modify behavior.
VARIANT_EFFECTS: Dict[Tuple[str, str, str], Dict[str, Any]] = {
    ("weapon", "laser", "dark"): {
        "activation": {
            "duration": 32.0,
            "cooldown": 60.0,
            "damage_multiplier": 3.0,
        },
    },
    ("weapon", "laser", "light"): {
        "activation": {
            "duration": 40.0,
            "cooldown": 60.0,
            "heal_rate_pct": 200.0,
        },
    },
    ("weapon", "rocket_launcher", "dark"): {
        "extra_projectile_strengths": [1.0, 1.0],
        "lane_offset_au": 10.0,
    },
    ("weapon", "rocket_launcher", "light"): {
        "explosion_heal_total": 2000.0,
    },
    ("shield", "omega", "dark"): {
        "enemy_shield_absorption_pct": 25.0,
        "aura_duration": 4.5,
    },
    ("shield", "omega", "light"): {
        "equip_hp_boost_pct": 150.0,
    },
    ("combat", "delta_rocket", "dark"): {
        "delta_speed_incr_pct": 700.0,
        "delta_damage_incr_pct": 450.0,
    },
    ("combat", "delta_rocket", "light"): {
        "projectile_speed_incr_pct": 200.0,
    },
    ("drone", "rocket", "light"): {
        "rocket_hp_boost_pct": 200.0,
    },
    ("drone", "rocket", "dark"): {
        "shield_disable_seconds": 25.0,  # DisableShieldTicks 500 / 20
    },
}


def normalize_variant(category: str, base: str, variant: Any) -> str:
    """Return a valid variant for this base module, else 'none'."""
    if not base or not isinstance(variant, str):
        return "none"
    allowed = MODULE_VARIANTS.get(category, {}).get(base, set())
    return variant if variant in allowed else "none"


def compose_module_stats(base_cfg: Dict[str, Any], category: str, base: str,
                         variant: str) -> Dict[str, Any]:
    """Compose base module stats with additive variant stat modifiers.

    Aura/global effects are intentionally handled separately in the update
    loop; they never replace the base module effect.
    """
    cfg = dict(base_cfg)
    effect = VARIANT_EFFECTS.get((category, base, variant), {})
    for key, delta in (effect.get("statAdd") or {}).items():
        cfg[key] = cfg.get(key, 0) + delta
    return cfg
HEX_RINGS = 3              # HexGridMaxRadius (center + 3 rings)

WEAPONS: Dict[str, Dict[str, Any]] = {
    "battery": {
        "label": "火炮",
        "dps": 704.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 1, "switch_ticks": 40,
    },
    "mass_battery": {
        "label": "大型火炮",
        "dps": 564.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 3, "switch_ticks": 0,
    },
    "laser": {
        "label": "激光",
        "dps": None, "range": 120.0, "interval": 0.2,
        "interval_ticks": 4, "max_targets": 1, "switch_ticks": 0,
        "ramp": ((0.0, 158.0), (3.0, 356.0), (6.0, 2000.0)),
    },
    "barrage": {
        "label": "密集弹幕",
        "dps": 564.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 1, "switch_ticks": 40,
        "add_dps_per_target": 676.0, "max_extra_targets": 2,
    },
    "dual_laser": {
        "label": "双重激光",
        "range": 120.0, "interval": 0.2,
        "interval_ticks": 4, "max_targets": 2, "switch_ticks": 0,
        "ramp": ((0.0, 566.0), (3.0, 840.0), (6.0, 2264.0)),
    },
    "pulse": {
        "label": "脉冲",
        "dps": 1500.0, "range": 120.0, "interval": 12.0,
        "interval_ticks": 240, "max_targets": 1, "switch_ticks": 0,
    },
    "dart_launcher": {
        "label": "达特发射器",
        "range": 234.0, "interval": 10.0, "interval_ticks": 200,
        "max_targets": 1, "switch_ticks": 0,
        "missile": {"speed": 25.0, "damage": 18000.0, "blast": 60.0, "hp": 250.0},
        "ships_only": True,
    },
    "rocket_launcher": {
        "label": "火箭发射器",
        "range": 312.0, "interval": 6.0, "interval_ticks": 120,
        "max_targets": 1, "switch_ticks": 0,
        "min_range": 156.0,
        "missile": {"speed": 25.0, "damage": 9850.0, "blast": 120.0, "hp": 1000.0,
                    "suppression": {"damage": 2500.0, "blast": 80.0}},
        "ships_only": True,
    },
    "chain_ray": {
        "label": "链式射线",
        "dps": 630.0, "range": 160.0, "interval": 0.2,
        "interval_ticks": 4, "max_targets": 1, "switch_ticks": 60,
        "link_range": 360.0, "link_dps_pct": 0.2,
        "link_range_per_link": 32.0, "max_incoming_links": 2,
    },
    "sentinel_battery": {
        "label": "哨兵火炮", "hidden": True,
        "dps": 200.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 1, "switch_ticks": 40,
    },
    "guardian_battery": {
        "label": "守卫火炮", "hidden": True,
        "dps": 50.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 1, "switch_ticks": 40,
    },
    "colossus_laser": {
        "label": "巨像激光", "hidden": True,
        "range": 120.0, "interval": 0.2,
        "interval_ticks": 4, "max_targets": 1, "switch_ticks": 0,
        "ramp": ((0.0, 60.0), (3.0, 150.0), (6.0, 500.0)),
    },
    "interceptor_mbattery": {
        "label": "拦截者多管", "hidden": True,
        "dps": 90.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 4, "switch_ticks": 0,
    },
    "bomber_launcher": {
        "label": "轰炸火箭", "hidden": True,
        "range": 400.0, "interval": 24.0, "interval_ticks": 480,
        "max_targets": 1, "switch_ticks": 0,
        "missile": {"speed": 25.0, "damage": 2000.0, "blast": 120.0, "hp": 900.0,
                    "suppression": {"damage": 500.0, "blast": 60.0}},
    },
    "phoenix_dual_laser": {
        "label": "凤凰双联激光", "hidden": True,
        "range": 120.0, "interval": 0.2,
        "interval_ticks": 4, "max_targets": 2, "switch_ticks": 0,
        "ramp": ((0.0, 120.0), (3.0, 300.0), (6.0, 450.0)),
    },
    "storm_darts": {
        "label": "风暴飞镖", "hidden": True,
        "range": 200.0, "interval": 5.0, "interval_ticks": 100,
        "max_targets": 16, "switch_ticks": 0,
        "missile": {"speed": 25.0, "damage": 1200.0, "blast": 100.0, "hp": 250.0},
    },
    # --- drone weapons (wiki BS lv15; ranges /10) ---
    "drone_chain_ray": {
        "label": "链式射线（无人机）", "hidden": True,
        "dps": 800.0, "range": 160.0, "interval": 0.2,
        "interval_ticks": 4, "max_targets": 1, "switch_ticks": 60,
    },
    "drone_battery_squad": {
        "label": "无人机炮", "hidden": True,
        "dps": 206.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 1, "switch_ticks": 0,
    },
    "drone_battery_delta": {
        "label": "无人机炮", "hidden": True,
        "dps": 400.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 1, "switch_ticks": 0,
    },
    "drone_battery_cerb": {
        "label": "冥犬无人机炮", "hidden": True,
        "dps": 1500.0, "range": 120.0, "interval": 0.5,
        "interval_ticks": 10, "max_targets": 1, "switch_ticks": 40,
    },
    "drone_laser": {
        "label": "激光炮塔", "hidden": True,
        "range": 120.0, "interval": 0.2,
        "interval_ticks": 4, "max_targets": 3, "switch_ticks": 0,
        "ramp": ((0.0, 200.0), (5.0, 1512.0), (10.0, 2400.0)),
    },
    "drone_rocket": {
        "label": "无人机火箭", "hidden": True,
        "range": 600.0, "min_range": 140.0, "interval": 12.0, "interval_ticks": 240,
        "max_targets": 1, "switch_ticks": 0,
        "missile": {"speed": 100.0, "damage": 5100.0, "blast": 100.0, "hp": 500.0},
    },
}

CERBERUS_COLOR = "#FEAFCD"

# Cerberus ship configs: Blue Star wiki values (ranges /10, speed BLS 100 == 21 AU/s)
CERBERUS_TYPES: Dict[str, Dict[str, Any]] = {
    "sentinel":    {"label": "哨兵",   "hp": 600.0,   "speed": 21.0,  "weapon": "sentinel_battery"},
    "guardian":    {"label": "守卫",   "hp": 5600.0,  "speed": 23.1,  "weapon": "guardian_battery"},
    "colossus":    {"label": "巨型舰", "hp": 15000.0, "speed": 25.2,  "weapon": "colossus_laser"},
    "interceptor": {"label": "拦截者", "hp": 4500.0,  "speed": 54.6,  "weapon": "interceptor_mbattery"},
    "bomber":    {"label": "轰炸舰", "hp": 32000.0, "speed": 16.8,  "weapon": "bomber_launcher"},
    "phoenix":   {"label": "凤凰舰", "hp": 30000.0, "speed": 18.9,  "weapon": "phoenix_dual_laser", "shield": "ally"},
    "storm":     {"label": "风暴舰", "hp": 18000.0, "speed": 1.26,  "weapon": "storm_darts"},
}

# Spawn composition per difficulty and ring (center/r1/r2/r3); every sector in a
# ring rolls one variant; counts are (lo, hi) inclusive ranges.
CERBERUS_GROUPS: Dict[str, Dict[str, List[Dict[str, Tuple[int, int]]]]] = {
    "very_low": {
        "center": [{"guardian": (1, 1)}],
        "r1": [{"sentinel": (0, 1)}],
        "r2": [{"sentinel": (1, 1), "guardian": (0, 1)}],
        "r3": [{"sentinel": (0, 1)}],
    },
    "low": {
        "center": [{}],
        "r1": [{"interceptor": (0, 1)}],
        "r2": [{"sentinel": (0, 1), "guardian": (0, 1)}],
        "r3": [{}],
    },
    "mid": {
        "center": [{"colossus": (1, 1)}, {}, {"colossus": (1, 1)}],
        "r1": [{"colossus": (1, 1)}, {"guardian": (1, 1), "interceptor": (1, 2)}, {}],
        "r2": [
            {"guardian": (0, 1), "interceptor": (1, 2)},
            {"sentinel": (1, 1), "guardian": (0, 1)},
            {"interceptor": (0, 1)},
        ],
        "r3": [{"sentinel": (1, 2)}],
    },
    "high": {
        "center": [{"storm": (1, 1)}, {"bomber": (1, 1)}, {"phoenix": (0, 1)}],
        "r1": [{"bomber": (1, 1)}, {"colossus": (1, 2)}, {"guardian": (1, 1), "colossus": (1, 1)}],
        "r2": [{"colossus": (1, 2)}, {"guardian": (0, 1), "colossus": (0, 1)}, {}],
        "r3": [{}, {"interceptor": (1, 2)}, {"interceptor": (1, 2)}],
    },
}

CERBERUS_LEVELS = ("off", "very_low", "low", "mid", "high")
CERBERUS_LEVEL_LABELS = {"off": "关", "very_low": "很低", "low": "低", "mid": "中", "high": "高"}

# Combat modules: Blue Star wiki lv15 values (ranges/durations /10, CD seconds)
COMBAT_MODULES: Dict[str, Dict[str, Any]] = {
    "emp":      {"label": "电磁脉冲", "range": 120.0, "duration": 12.5, "recharge": 60.0},
    "solitude": {"label": "单枪匹马", "dps_boost_pct": 103.0},
    "fortify":  {"label": "固若金汤", "duration": 12.0, "recharge": 60.0, "dps_boost_pct": 60.0},
    "teleport": {"label": "瞬间传送", "prep": 5.0, "recharge": 30.0, "range": 1400.0},
    "amplifier": {"label": "武器增幅器", "range": 130.0, "duration": 30.0, "recharge": 60.0, "amplify_x": 4.0},
    "destiny":   {"label": "命中注定", "range": 100.0, "prep": 3.0, "recharge": 60.0, "damage": 15200.0},
    "barrier":   {"label": "屏障", "range": 220.0, "duration": 27.0, "recharge": 60.0, "teleport_damage": 14000.0},
    "vengeance": {"label": "报仇雪恨", "range": 300.0, "prep": 10.0, "recharge": 60.0, "threshold": 2000.0, "damage": 18988.0},
    "bond":        {"label": "捆绑", "range": 280.0, "duration": 26.0, "recharge": 60.0},
    "delta_rocket": {"label": "德尔塔火箭", "recharge": 60.0,
                     "rocket": {"speed": 35.0, "hp": 320.0, "damage": 10000.0, "blast": 90.0}},
    "omega_rocket": {"label": "奥米加火箭", "range": 1000.0, "recharge": 60.0,
                     "rocket": {"speed": 15.0, "hp": 2900.0, "damage": 22000.0, "blast": 120.0,
                                "suppression_damage": 6000.0, "suppression_blast": 60.0}},
    "suspend":     {"label": "放缓时间", "range": 240.0, "duration": 30.0, "recharge": 60.0,
                    "slow_factor": 0.38, "dmg_factor": 0.32},
    "remote_bomb": {"label": "远程炸弹", "recharge": 60.0, "trigger": 15.0,
                    "bomb": {"hp": 7100.0, "damage": 34000.0, "blast": 120.0,
                             "suppression_damage": 7500.0, "suppression_blast": 80.0}},
    "leap":      {"label": "信仰之跃", "prep": 10.0, "recharge": 60.0,
                  "range": 200.0, "damage": 25000.0, "breaks_bond": True},
}
COMBAT_MODULE_KEYS = tuple(COMBAT_MODULES.keys())

# Drone modules: wiki Blue Star lv15 values (ranges /10, damage/HP/DPS as-is)
DRONE_MODULES: Dict[str, Dict[str, Any]] = {
    "repair": {
        "label": "维修无人机",
        "recharge": 60.0, "range": 1000.0,
        "drone": {"hp": 1000.0, "speed": 20.0, "lifetime": 40.0,
                  "heal_base": 1750.0, "heal_combat": 7000.0,
                  "heal_range": 100.0, "heal_max_ships": 3},
        "sprite": "repair",
    },
    "decoy": {
        "label": "诱饵无人机",
        "recharge": 60.0, "range": 1000.0,
        "drone": {"hp": 4000.0, "speed": 20.0, "lifetime": 40.0},
        "taunt": True, "sprite": "decoy",
    },
    "rocket": {
        "label": "火箭无人机",
        "recharge": 60.0, "range": 600.0,
        "drone": {"hp": 300.0, "speed": 20.0, "lifetime": 48.0},
        "weapon": "drone_rocket", "sprite": "rocket",
    },
    "chain_ray_turret": {
        "label": "链式射线无人机",
        "recharge": 60.0, "range": 1000.0,
        "drone": {"hp": 3000.0, "speed": 20.0, "lifetime": 180.0},
        "weapon": "drone_chain_ray", "sprite": "alpha",
    },
    "laser_turret": {
        "label": "激光炮塔",
        "recharge": 60.0, "range": 1000.0,
        "drone": {"hp": 3800.0, "speed": 20.0, "lifetime": 30.0, "setup": 5.0},
        "weapon": "drone_laser", "sprite": "turret",
    },
    "drone_squad": {
        "label": "无人机小队",
        "recharge": 60.0, "range": 550.0,
        "count": 6,
        "offsets": [(150.0, 150.0), (-150.0, 150.0), (-200.0, 0.0),
                    (200.0, 0.0), (150.0, -150.0), (-150.0, -150.0)],
        "drone": {"hp": 500.0, "speed": 20.0, "lifetime": 180.0},
        "weapon": "drone_battery_squad", "sprite": "alpha",
    },
    "delta_drones": {
        "label": "德尔塔无人机",
        "recharge": 60.0, "range": 1000.0,
        "count": 2, "prep": 5.0,
        "offsets": [(-200.0, 0.0), (200.0, 0.0)],
        "drone": {"hp": 2000.0, "speed": 20.0, "lifetime": 180.0},
        "weapon": "drone_battery_delta", "sprite": "alpha",
    },
    "cerb_drone": {
        "label": "冥犬无人机",
        "recharge": 60.0, "range": 550.0,
        "drone": {"hp": 20000.0, "speed": 20.0, "lifetime": 120.0},
        "weapon": "drone_battery_cerb", "cerb": True, "sprite": "cerb",
    },
}
DRONE_MODULE_KEYS = tuple(DRONE_MODULES.keys())

SHIELDS: Dict[str, Dict[str, Any]] = {
    "alpha": {
        "label": "阿尔法护盾",
        "duration": 20.0,   # Blue Star EffectDurationx10BS 200 / 10
        "recharge": 60.0,   # Blue Star ActivationDelayBLS 60
    },
    "impulse": {
        "label": "脉冲护盾",
        "duration": 45.0,       # EffectDurationx10BS 450 / 10
        "recharge": 60.0,       # ActivationDelayBLS 60 (CD counts from activation)
        "strength": 6390.0,     # ShieldStrengthPvP lv15
        "impulse_range": 80.0,  # ImpulseRange 800 / 10
        "impulse_dps": 2400.0,  # ImpulseDPS_PVP lv15
        "impulse_seconds": 10.0,  # ImpulseDuration: impulse phase length
        "speed_boost": 3.0,       # 300% speed while in the impulse phase
    },
    "regen": {
        "label": "再生护盾",
        "strength": 11000.0,   # ShieldStrengthPvP lv15
        "regen_delay": 6.0,    # ShieldRegenDelay
        "time_to_full": 48.0,  # TimeToFullyRegen
    },
    "omega": {
        "label": "奥米加护盾",
        "duration": 45.0,   # EffectDurationx10BS 450 / 10
        "recharge": 60.0,   # ActivationDelayBLS 60 (CD counts from activation)
        "strength": 11000.0,  # ShieldStrengthPvP lv15
    },
    "blast": {
        "label": "防爆护盾",
        "duration": 45.0,   # EffectDurationx10BS 450 / 10
        "recharge": 60.0,   # ActivationDelayBLS 60 (CD counts from activation)
        "strength": 20000.0,  # ShieldStrengthPvP lv15
        "range": 180.0,     # EffectRadius 1800 / 10
    },
    "ally": {
        "label": "同盟护盾",
        "duration": 45.0,   # EffectDurationx10BS 450 / 10
        "recharge": 60.0,   # ActivationDelayBLS 60 (CD counts from activation)
        "strength": 20000.0,  # ShieldStrengthPvP lv15
        "range": 160.0,     # EffectRadius 1600 / 10
    },
    "motion": {
        "label": "运动护盾",
        "motion_pct": 0.85,  # MotionShieldPct raw 15 = 15% damage taken => absorbs 85% at max level
    },
}

PLAYER_COLORS = [
    "#e5484d", "#3e9b4f", "#3b82f6", "#f5a524",
    "#a855f7", "#14b8a6", "#f97316", "#ec4899",
]


def hex_center(q: int, r: int) -> Tuple[float, float]:
    """Axial hex coordinate to world position (AU), flat-top layout."""
    x = 1.5 * HEX_EDGE * q
    y = math.sqrt(3.0) * HEX_EDGE * (r + q / 2.0)
    return x, y


def _round_axial(qf: float, rf: float) -> Tuple[int, int]:
    """Round fractional axial coordinates to the nearest hex center."""
    sf = -qf - rf
    q = round(qf)
    r = round(rf)
    s = round(sf)
    dq = abs(q - qf)
    dr = abs(r - rf)
    ds = abs(s - sf)
    if dq > dr and dq > ds:
        q = -r - s
    elif dr > ds:
        r = -q - s
    return int(q), int(r)


def sector_centers() -> List[Tuple[int, int, int]]:
    """All sector axial coords for center + HEX_RINGS rings."""
    out: List[Tuple[int, int, int]] = []
    for k in range(HEX_RINGS + 1):
        for q in range(-k, k + 1):
            for r in range(-k, k + 1):
                s = -q - r
                if max(abs(q), abs(r), abs(s)) == k:
                    out.append((q, r, k))
    return out


def _map_radius() -> float:
    """Tightest circle (map center) covering every sector vertex."""
    mx = 0.0
    for q, r, _k in sector_centers():
        cx, cy = hex_center(q, r)
        for i in range(6):
            a = math.pi / 3.0 * i
            mx = max(mx, math.hypot(cx + HEX_EDGE * math.cos(a), cy + HEX_EDGE * math.sin(a)))
    return mx


_SECTOR_CENTERS = tuple(sector_centers())
_SECTOR_KEYS = frozenset((q, r) for q, r, _k in _SECTOR_CENTERS)
_SECTOR_POSITIONS = tuple((q, r, *hex_center(q, r)) for q, r, _k in _SECTOR_CENTERS)


# initial circle hugs the outermost sectors; 10 shrinks by t=200s reach 60 AU
CIRCLE_RADIUS_0 = round(_map_radius(), 1)
CIRCLE_SHRINK_AMOUNT = (CIRCLE_RADIUS_0 - CIRCLE_MIN_RADIUS) / 10.0


_MAP_BOUNDS_CACHE: Optional[Dict[str, float]] = None


def map_bounds() -> Dict[str, float]:
    global _MAP_BOUNDS_CACHE
    if _MAP_BOUNDS_CACHE is not None:
        return _MAP_BOUNDS_CACHE
    xs: List[float] = []
    ys: List[float] = []
    half_w = HEX_EDGE
    half_h = math.sqrt(3.0) / 2.0 * HEX_EDGE
    for q, r, _k in sector_centers():
        cx, cy = hex_center(q, r)
        xs.extend((cx - half_w, cx + half_w))
        ys.extend((cy - half_h, cy + half_h))
    _MAP_BOUNDS_CACHE = {
        "min_x": min(xs), "max_x": max(xs),
        "min_y": min(ys), "max_y": max(ys),
    }
    return _MAP_BOUNDS_CACHE


def point_in_hex(dx: float, dy: float, r: float) -> bool:
    """True if (dx, dy) is inside the flat-top hexagon with circumradius r."""
    apothem = math.sqrt(3.0) / 2.0 * r
    for k in range(6):
        a = math.pi / 6.0 + k * math.pi / 3.0
        if dx * math.cos(a) + dy * math.sin(a) > apothem + 1e-9:
            return False
    return True


def random_point_in_hex(cx: float, cy: float, r: float, rng: random.Random) -> Tuple[float, float]:
    """Uniform-ish random point inside a flat-top hexagon (circumradius r)."""
    half_h = math.sqrt(3.0) / 2.0 * r
    for _ in range(128):
        x = cx + rng.uniform(-r, r)
        y = cy + rng.uniform(-half_h, half_h)
        if point_in_hex(x - cx, y - cy, r):
            return x, y
    return cx, cy


def generate_belts(rng: Optional[random.Random] = None) -> List[Dict[str, Any]]:
    """Random asteroid belts: 3 near the center sector center, 4-6 per other sector."""
    rng = rng or random.Random()
    belts: List[Dict[str, Any]] = []
    bid = 1
    for q, r, k in sector_centers():
        cx, cy = hex_center(q, r)
        if k == 0:
            # 3 belts evenly spaced 120° apart on a circle: an equilateral triangle
            rad = rng.uniform(CENTER_BELT_MIN_DIST, CENTER_BELT_MAX_DIST)
            start = rng.uniform(0.0, 2.0 * math.pi)
            for i in range(3):
                ang = start + 2.0 * math.pi * i / 3.0
                x, y = cx + math.cos(ang) * rad, cy + math.sin(ang) * rad
                belts.append({"id": bid, "x": round(x, 1), "y": round(y, 1), "hidden": False})
                bid += 1
        else:
            count = rng.randint(4, 6)
            placed: List[Tuple[float, float]] = []
            attempts = 0
            while len(placed) < count and attempts < 300:
                attempts += 1
                x, y = random_point_in_hex(cx, cy, HEX_EDGE, rng)
                if all(math.hypot(x - px, y - py) >= 90.0 for px, py in placed):
                    placed.append((x, y))
            for x, y in placed:
                belts.append({"id": bid, "x": round(x, 1), "y": round(y, 1), "hidden": False})
                bid += 1
    return belts


def snap_to_belt(x: float, y: float, belts: Sequence[Dict[str, Any]]) -> Tuple[float, float]:
    visible = [b for b in belts if not b.get("hidden")] or list(belts)
    best = min(visible, key=lambda b: (b["x"] - x) ** 2 + (b["y"] - y) ** 2)
    return best["x"], best["y"]


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _dist(ax: float, ay: float, bx: float, by: float) -> float:
    return math.hypot(ax - bx, ay - by)


@dataclass
class Ship:
    id: str
    player_id: int
    name: str
    weapon: str
    color: str
    x: float
    y: float
    heading: float = 0.0
    speed: float = 0.0
    max_speed: float = 0.0  # per-entity max speed (0 = MAX_SPEED, used by drones)
    weapon_variant: str = "none"
    shield_variant: str = "none"
    combat_module_variants: List[str] = field(default_factory=list)
    drone_module_variants: List[str] = field(default_factory=list)
    hp: float = SHIP_HP
    max_hp: float = SHIP_HP
    alive: bool = True
    waypoints: List[Tuple[float, float]] = field(default_factory=list)
    pending_dest: Optional[Tuple[float, float]] = None
    pending_prev_heading: Optional[float] = None
    parked_at: Optional[Tuple[float, float]] = None
    parked_slot: Optional[int] = None
    target_id: Optional[str] = None
    switch_ticks: int = 0
    fire_ticks: int = 0
    laser_ramp: float = 0.0
    dual_ramps: List[float] = field(default_factory=lambda: [0.0, 0.0])
    weapon_effect_phase: str = "ready"  # ready | active | cooldown
    weapon_effect_ticks: int = 0
    weapon_effect_cd_ticks: int = 0
    damage_mult: float = 1.0
    team: int = 0
    chain_mode: str = "attack"  # attack | support (chain ray)
    chain_links: int = 0        # incoming support links
    chain_linked_to: Optional[str] = None  # ship id this support ray boosts
    shield: str = "none"
    shield_phase: str = "ready"  # ready | active | cooling
    shield_ticks: int = 0       # effect remaining while active
    shield_impulse_ticks: int = 0  # impulse phase remaining (impulse shield)
    shield_cd_ticks: int = 0    # cooldown remaining, counted from activation
    shield_hp: float = 0.0      # impulse/regen shield strength remaining
    shield_regen_ticks: int = 0  # regen shield: ticks until regeneration starts
    shield_disabled_ticks: int = 0  # Dark Rocket Drone shield suppression
    omega_dark_aura_ticks: int = 0  # dark Omega shield-effectiveness debuff
    speed_mult: float = 1.0     # impulse speed boost while in the impulse phase
    death_order: Optional[int] = None
    cerberus_type: Optional[str] = None  # cerberus ship kind (players: None)
    ai_ticks: int = 0
    cerberus_sector: Optional[Tuple[int, int]] = None  # home sector for activation
    cerberus_awake: bool = False  # chases only while a player is in its home sector
    cerberus_pause_ticks: int = 0  # random wait between chases after arriving
    shield_range: Optional[float] = None  # per-ship shield radius override
    combat_modules: List[str] = field(default_factory=list)  # up to 4, no duplicates
    emp_ticks: int = 0          # disabled by EMP: cannot move or fire
    emp_cd_ticks: int = 0
    fortify_ticks: int = 0      # active remaining
    fortify_cd_ticks: int = 0
    teleport_phase: str = "ready"  # ready | prep | cooldown
    teleport_ticks: int = 0
    teleport_cd_ticks: int = 0
    teleport_target: Optional[Tuple[float, float]] = None
    amplifier_ticks: int = 0    # active remaining
    amplifier_cd_ticks: int = 0
    destiny_phase: str = "ready"  # ready | prep | cooldown
    destiny_ticks: int = 0
    destiny_cd_ticks: int = 0
    barrier_ticks: int = 0      # active remaining
    barrier_cd_ticks: int = 0
    vengeance_phase: str = "idle"  # idle | prep | cooldown
    vengeance_ticks: int = 0
    vengeance_cd_ticks: int = 0
    bond_phase: str = "ready"  # ready | picking | active | cooldown
    bond_target_id: Optional[str] = None
    bond_ticks: int = 0
    bond_cd_ticks: int = 0
    bond_offset: Tuple[float, float] = (0.0, 0.0)
    rocket_phase: str = "ready"  # ready | aiming
    rocket_module: str = ""
    delta_cd_ticks: int = 0
    omega_cd_ticks: int = 0
    suspend_ticks: int = 0
    suspend_cd_ticks: int = 0
    bomb_cd_ticks: int = 0
    drone_type: Optional[str] = None      # drone kind (players/cerberus: None)
    drone_owner: Optional[str] = None     # launching player ship id
    drone_modules: List[str] = field(default_factory=list)  # up to 2, no duplicates
    drone_cds: Dict[str, int] = field(default_factory=dict)  # per-module cooldown ticks
    drone_lifetime_ticks: int = 0         # remaining lifetime before auto-expiry
    drone_setup_ticks: int = 0            # laser turret setup time remaining
    drone_rocket_ticks: int = 0           # rocket drone launcher countdown
    drone_delta_ticks: int = 0            # delta drone teleport countdown
    drone_delta_target: Optional[Tuple[float, float]] = None
    turret_ramps: Dict[str, float] = field(default_factory=dict)  # laser turret per-target ramps
    leap_phase: str = "ready"             # ready | prep | cooldown
    leap_ticks: int = 0
    leap_cd_ticks: int = 0
    leap_target: Optional[Tuple[float, float]] = None  # landing belt park position


@dataclass
class Missile:
    id: int
    from_id: str
    x: float
    y: float
    dest_x: float
    dest_y: float
    weapon: str
    speed: float
    damage: float
    blast: float
    hp: float
    max_hp: float = 1.0
    suppression_damage: float = 0.0
    suppression_blast: float = 0.0
    emp_ticks: int = 0
    is_bomb: bool = False
    bomb_trigger_ticks: int = 0
    variant: str = "none"
    area_heal_total: float = 0.0
    target_id: Optional[str] = None
    shield_disable_ticks: int = 0
    delta_leg: int = 0
    additional_waypoint: Optional[Tuple[float, float]] = None


class Game:
    def __init__(
        self,
        players: Sequence[Any],
        spawn_positions: Optional[Sequence[Tuple[float, float]]] = None,
        rng: Optional[random.Random] = None,
        cerberus_level: str = "off",
        enable_center_damage: bool = True,
    ) -> None:
        self.ships: Dict[str, Ship] = {}
        self.belts: List[Dict[str, Any]] = generate_belts(rng)
        self._belt_sectors: Dict[int, Optional[Tuple[int, int]]] = {
            belt["id"]: self._sector_of(belt["x"], belt["y"]) for belt in self.belts
        }
        self._ai_safe_belts_key: Optional[Tuple[float, int]] = None
        self._ai_safe_belts_cache: List[Dict[str, Any]] = []
        self._rng = rng
        self.cerberus_level = cerberus_level if cerberus_level in CERBERUS_LEVELS else "off"
        self._enable_center_damage = enable_center_damage
        self._cerberus_id = 0
        self.tick = 0
        self.elapsed = 0.0
        self.over = False
        self.ranking: List[Dict[str, Any]] = []
        self.events: List[Dict[str, Any]] = []
        self._death_counter = 0
        self.circle_radius = CIRCLE_RADIUS_0
        self.circle_next_radius = max(CIRCLE_MIN_RADIUS, CIRCLE_RADIUS_0 - CIRCLE_SHRINK_AMOUNT)
        self.circle_next_shrink_at = CIRCLE_SHRINK_INTERVAL
        self.circle_shrinks_done = 0
        self.missiles: List[Missile] = []
        self._missile_id = 0
        self._drone_id = 0
        self._parked_slots: Dict[Tuple[float, float], List[int]] = {}
        self._spawn(players, spawn_positions)
        self._spawn_cerberus()

    def _spawn(self, players, spawn_positions) -> None:
        ring_centers = sorted(
            [(q, r) for q, r, k in sector_centers() if k == HEX_RINGS],
            key=lambda qr: math.atan2(hex_center(*qr)[1], hex_center(*qr)[0]),
        )
        n = len(players)
        self._player_spawn_sectors: Set[Tuple[int, int]] = set()
        for i, p in enumerate(players):
            if spawn_positions and i < len(spawn_positions):
                x, y = spawn_positions[i]
            else:
                q, r = ring_centers[(i * len(ring_centers)) // n % len(ring_centers)]
                x, y = hex_center(q, r)
            self._player_spawn_sectors.add(self._sector_of(x, y))
            color = PLAYER_COLORS[(p.id - 1) % len(PLAYER_COLORS)]
            ship = Ship(id=str(p.id), player_id=p.id, name=p.name, weapon=p.weapon,
                        color=color, x=x, y=y)
            ship.shield = getattr(p, "shield", "none")
            ship.team = getattr(p, "team", p.id)
            ship.weapon_variant = normalize_variant(
                "weapon", ship.weapon, getattr(p, "weapon_variant", "none"))
            ship.shield_variant = normalize_variant(
                "shield", ship.shield, getattr(p, "shield_variant", "none"))
            shield_effect = VARIANT_EFFECTS.get(
                ("shield", ship.shield, ship.shield_variant), {})
            hp_boost_pct = float(shield_effect.get("equip_hp_boost_pct", 0.0))
            if hp_boost_pct > 0:
                ship.max_hp = round(ship.max_hp * (1.0 + hp_boost_pct / 100.0), 1)
                ship.hp = ship.max_hp
            raw_combat = list(getattr(p, "combat_modules", []))
            raw_combat_variants = list(getattr(p, "combat_module_variants", []))
            pairs = [(m, raw_combat_variants[i] if i < len(raw_combat_variants) else "none")
                     for i, m in enumerate(raw_combat) if m in COMBAT_MODULES][:4]
            ship.combat_modules = [m for m, _v in pairs]
            ship.combat_module_variants = [
                normalize_variant("combat", m, v) for m, v in pairs]
            raw_drone = list(getattr(p, "drone_modules", []))
            raw_drone_variants = list(getattr(p, "drone_module_variants", []))
            dpairs = [(m, raw_drone_variants[i] if i < len(raw_drone_variants) else "none")
                      for i, m in enumerate(raw_drone) if m in DRONE_MODULES][:2]
            ship.drone_modules = [m for m, _v in dpairs]
            ship.drone_module_variants = [
                normalize_variant("drone", m, v) for m, v in dpairs]
            ship.shield_phase = "ready"
            ship.shield_ticks = 0
            if ship.shield == "regen":
                ship.shield_phase = "active"  # passive shield: always on, starts full
                ship.shield_hp = SHIELDS["regen"]["strength"]
            if ship.weapon == "pulse":
                ship.fire_ticks = WEAPONS["pulse"]["interval_ticks"]  # first shot after 12s
            self.ships[ship.id] = ship

    # ---------- cerberus ----------

    def _spawn_cerberus(self) -> None:
        """Spawn Cerberus per the Blue Star wiki group table for the chosen level.

        Each ring (center / r1 / r2 / r3) picks one variant and spawns its
        composition once inside a random sector of that ring.
        """
        if self.cerberus_level == "off":
            return
        rng = self._rng or random
        groups = CERBERUS_GROUPS[self.cerberus_level]
        ring_sectors: Dict[int, List[Tuple[int, int]]] = {0: [(0, 0)]}
        for k in range(1, HEX_RINGS + 1):
            ring_sectors[k] = [(q, r) for q, r, kk in sector_centers() if kk == k]
        for ring_key, ring in (("center", 0), ("r1", 1), ("r2", 2), ("r3", 3)):
            variants = groups[ring_key]
            for q, r in ring_sectors[ring]:
                variant = rng.choice(variants)
                if not variant:
                    continue
                cx, cy = hex_center(q, r)
                for ctype, (lo, hi) in variant.items():
                    if ctype == "interceptor" and (q, r) in self._player_spawn_sectors:
                        continue  # never spawn interceptors in player spawn sectors
                    for _ in range(rng.randint(lo, hi)):
                        self._add_cerberus(ctype, cx, cy, q, r)

    def _add_cerberus(self, ctype: str, cx: float, cy: float,
                      q: int, r: int, exact: bool = False) -> None:
        cfg = CERBERUS_TYPES[ctype]
        rng = self._rng or random
        if exact:
            x, y = cx, cy
        elif ctype == "storm":
            # storms spawn directly on their 140 AU orbit ring
            ang = rng.uniform(0.0, 2.0 * math.pi)
            x, y = cx + math.cos(ang) * 140.0, cy + math.sin(ang) * 140.0
        else:
            ang = rng.uniform(0.0, 2.0 * math.pi)
            rad = rng.uniform(0.0, HEX_EDGE * math.sqrt(3.0) / 2.0)  # inside the hex
            x, y = cx + math.cos(ang) * rad, cy + math.sin(ang) * rad
        self._cerberus_id += 1
        ship = Ship(
            id=f"c{self._cerberus_id}", player_id=0, name=cfg["label"],
            weapon=cfg["weapon"], color=CERBERUS_COLOR,
            x=x, y=y, hp=cfg["hp"], max_hp=cfg["hp"],
        )
        ship.team = 0
        ship.cerberus_type = ctype
        ship.ai_ticks = 0
        ship.cerberus_sector = (q, r)
        if cfg.get("shield"):
            # e.g. Phoenix: permanent ally shield protecting nearby Cerberus
            ship.shield = cfg["shield"]
            ship.shield_phase = "active"
            ship.shield_hp = SHIELDS[cfg["shield"]]["strength"]
            ship.shield_range = 140.0  # PhoenixShield EffectRadius 1400 / 10
        self.ships[ship.id] = ship

    def _sector_of(self, x: float, y: float) -> Optional[Tuple[int, int]]:
        """Return the containing/nearest sector using direct axial rounding."""
        q = (2.0 * x) / (3.0 * HEX_EDGE)
        r = y / (math.sqrt(3.0) * HEX_EDGE) - q / 2.0
        sector = _round_axial(q, r)
        if sector in _SECTOR_KEYS:
            return sector
        # Points just outside the playable bound may round beyond ring 3.
        # Preserve the previous nearest-center behavior for that rare case.
        nearest = min(
            _SECTOR_POSITIONS,
            key=lambda center: _dist(x, y, center[2], center[3]),
        )
        return nearest[0], nearest[1]

    def _belt_sector(self, belt: Dict[str, Any]) -> Optional[Tuple[int, int]]:
        return self._belt_sectors.get(belt["id"])

    def _ai_safe_belts(self) -> List[Dict[str, Any]]:
        """Visible next-circle belts shared by every AI at this shrink stage."""
        key = (self.circle_next_radius, self.circle_shrinks_done)
        if key != self._ai_safe_belts_key:
            limit = max(0.0, self.circle_next_radius - 12.0)
            self._ai_safe_belts_cache = [
                belt for belt in self.belts
                if not belt.get("hidden") and math.hypot(belt["x"], belt["y"]) <= limit
            ]
            self._ai_safe_belts_key = key
        return self._ai_safe_belts_cache

    def _cerberus_goal(self, target: Ship) -> Tuple[float, float]:
        """Chase destination: the target's docking belt, its sailing destination,
        or the belt nearest to the target."""
        if target.parked_at is not None:
            return target.parked_at
        if target.waypoints:
            return target.waypoints[-1]
        belts = [b for b in self.belts if not b.get("hidden")]
        if belts:
            best = min(belts, key=lambda b: _dist(target.x, target.y, b["x"], b["y"]))
            return best["x"], best["y"]
        return target.x, target.y

    def _ai_cerberus(self, ship: Ship) -> None:
        """Chase while a player is in the home sector, then stand by.

        The chase goal is the target's docking belt (or its sailing destination);
        once every player leaves the home sector the cerberus stops caring.
        """
        if ship.cerberus_type == "interceptor":
            self._ai_cerberus_patrol(ship)
            return
        if ship.cerberus_type == "bomber":
            self._ai_cerberus_bomber(ship)
            return
        if ship.cerberus_type == "storm":
            self._ai_cerberus_storm(ship)
            return
        home = ship.cerberus_sector
        targets = [
            s for s in self.ships.values()
            if s.alive and s.player_id != 0 and self._sector_of(s.x, s.y) == home
        ]
        if not targets:
            ship.cerberus_awake = False
            ship.cerberus_pause_ticks = 0
            return  # stand by, but never interrupt an in-progress sail
        ship.cerberus_awake = True
        if ship.waypoints:
            return  # finish the current sail first; never interrupt it
        w = WEAPONS[ship.weapon]
        target = min(targets, key=lambda s: _dist(ship.x, ship.y, s.x, s.y))
        if _dist(ship.x, ship.y, target.x, target.y) <= w["range"]:
            ship.cerberus_pause_ticks = 0
            return  # in range: stop and fire
        if ship.cerberus_pause_ticks > 0:
            ship.cerberus_pause_ticks -= 1
            return  # waiting a few seconds before the next chase
        rng = self._rng or random
        ship.cerberus_pause_ticks = rng.randint(40, 160)  # random 2-8s wait
        goal = self._clamp_to_home(ship, self._cerberus_goal(target))
        ship.waypoints = [goal]

    def _ai_cerberus_patrol(self, ship: Ship) -> None:
        """Interceptor: patrol the whole map, one random leg every 8-15s."""
        ship.cerberus_awake = True
        if ship.waypoints:
            return  # finish the current patrol leg first
        if ship.cerberus_pause_ticks > 0:
            ship.cerberus_pause_ticks -= 1
            return  # waiting between patrol legs
        rng = self._rng or random
        ship.cerberus_pause_ticks = rng.randint(160, 300)  # 8-15s
        belts = [b for b in self.belts if not b.get("hidden")]
        if not belts:
            return
        b = rng.choice(belts)
        ship.waypoints = [(b["x"], b["y"])]

    def _clamp_to_home(self, ship: Ship, goal: Tuple[float, float]) -> Tuple[float, float]:
        """Sentinel/Guardian/Colossus never leave their home sector."""
        if ship.cerberus_sector is None:
            return goal
        q, r = ship.cerberus_sector
        cx, cy = hex_center(q, r)
        rad = HEX_EDGE * math.sqrt(3.0) / 2.0  # hex inradius: strictly inside the hex
        dx = goal[0] - cx
        dy = goal[1] - cy
        d = math.hypot(dx, dy)
        if d <= rad:
            return goal
        return (cx + dx / d * rad, cy + dy / d * rad)

    def _adjacent_sectors(self, q: int, r: int) -> Set[Tuple[int, int]]:
        return {(q + 1, r), (q - 1, r), (q, r + 1), (q, r - 1),
                (q + 1, r - 1), (q - 1, r + 1)}

    def _bomber_area(self, ship: Ship) -> Set[Tuple[int, int]]:
        """Bomber attack area: its own sector plus the surrounding ring."""
        if ship.cerberus_sector is None:
            return set()
        home = ship.cerberus_sector
        return {home} | self._adjacent_sectors(home[0], home[1])

    def _players_in_sectors(self, sectors: Set[Tuple[int, int]]) -> List[Ship]:
        return [s for s in self.ships.values()
                if s.alive and s.player_id != 0
                and self._sector_of(s.x, s.y) in sectors]

    def _ai_cerberus_bomber(self, ship: Ship) -> None:
        """Bomber: engage players in own+adjacent sectors and flee from the
        nearest one toward the farthest belt inside its home sector."""
        area = self._bomber_area(ship)
        targets = self._players_in_sectors(area)
        if not targets:
            ship.cerberus_awake = False
            ship.cerberus_pause_ticks = 0
            return
        ship.cerberus_awake = True
        if ship.waypoints:
            return
        home = ship.cerberus_sector
        if home is None:
            return
        nearest = min(targets, key=lambda s: _dist(ship.x, ship.y, s.x, s.y))
        belts = [b for b in self.belts
                 if not b.get("hidden") and self._belt_sector(b) == home]
        if not belts:
            return
        far = max(belts, key=lambda b: _dist(nearest.x, nearest.y, b["x"], b["y"]))
        ship.waypoints = [self._clamp_to_home(ship, (far["x"], far["y"]))]

    def _ai_cerberus_storm(self, ship: Ship) -> None:
        """Storm: continuously orbit a circle around its home sector center."""
        ship.cerberus_awake = True
        if ship.waypoints or ship.cerberus_sector is None:
            return
        q, r = ship.cerberus_sector
        cx, cy = hex_center(q, r)
        rad = 140.0  # inside the hex inradius
        ang = math.atan2(ship.y - cy, ship.x - cx)
        step = CERBERUS_TYPES["storm"]["speed"] * 2.0 / rad  # ~2s of travel per leg
        ang2 = ang + step
        ship.waypoints = [(cx + rad * math.cos(ang2), cy + rad * math.sin(ang2))]

    # ---------- commands ----------

    def apply_pending(self, ship_id: str, raw_waypoint) -> bool:
        """Set or clear the unconfirmed destination shown to all players.

        While pending, the ship pre-rotates toward the destination; clearing
        (cancel) rotates it back to the previous heading.
        """
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive:
            return False
        if raw_waypoint is None:
            if ship.pending_dest is not None and ship.pending_prev_heading is not None:
                ship.heading = ship.pending_prev_heading
            ship.pending_dest = None
            ship.pending_prev_heading = None
            return True
        try:
            bx, by = snap_to_belt(float(raw_waypoint[0]), float(raw_waypoint[1]), self.belts)
        except (TypeError, ValueError, IndexError):
            return False
        if ship.pending_dest is None:
            ship.pending_prev_heading = ship.heading
        ship.pending_dest = (bx, by)
        ship.heading = math.atan2(by - ship.y, bx - ship.x)
        return True

    def apply_cmd(self, ship_id: str, raw_waypoints: Sequence) -> bool:
        """Validate and apply a move command.

        Rules:
        - waypoints must snap to asteroid belts;
        - idle ship: first command sets the destination (belts only);
        - sailing ship: destination is locked; only append new belts or
          truncate appended tail (keep at least the destination).
        """
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive:
            return False
        wps: List[Tuple[float, float]] = []
        for item in raw_waypoints:
            try:
                bx, by = snap_to_belt(float(item[0]), float(item[1]), self.belts)
            except (TypeError, ValueError, IndexError):
                continue
            if not wps or (bx, by) != wps[-1]:
                wps.append((bx, by))
        old = list(ship.waypoints)
        if not old:
            if not wps:
                return False
            self._unpark_ship(ship)
            ship.waypoints = wps
            ship.pending_dest = None
            ship.pending_prev_heading = None
            return True
        # destination is locked: only prefix truncation or append
        if len(wps) >= 1 and wps == old[:len(wps)]:
            ship.waypoints = wps
            return True
        if len(wps) > len(old) and wps[:len(old)] == old:
            ship.waypoints = wps
            return True
        return False

    # ---------- simulation ----------

    def update(self, dt: float = TICK_DT) -> None:
        if self.over:
            return
        self.tick += 1
        self.elapsed += dt
        for ship in self.ships.values():
            if ship.alive and ship.cerberus_type:
                self._ai_cerberus(ship)
        for ship in self.ships.values():
            if ship.alive:
                self._move(ship, dt)
        self._update_chain_links()
        for ship in self.ships.values():
            if ship.alive:
                self._combat(ship, dt)
        self._update_missiles(dt)
        self._update_drones(dt)
        self._update_shields(dt)
        self._apply_center_sector_damage()
        self._update_combat_modules(dt)
        self._resolve_deaths()
        self._apply_circle()
        self._resolve_deaths()
        self._check_end()

    def _update_chain_links(self) -> None:
        """Recompute chain-ray support links each tick (support -> attack, same team).

        A support-mode ray links to the nearest friendly attack-mode chain-ray ship
        within link_range that still has spare incoming-link capacity. In the current
        FFA each ship has its own team, so links only form when ships share a team id
        (e.g. future chain-ray drones / team play); iteration order is by ship id.
        """
        for s in self.ships.values():
            s.chain_links = 0
            s.chain_linked_to = None
        supporters = [
            s for s in self.ships.values()
            if s.alive and s.weapon == "chain_ray" and s.chain_mode == "support"
        ]
        supported = [
            s for s in self.ships.values()
            if s.alive and s.weapon == "chain_ray" and s.chain_mode == "attack"
        ]
        w = WEAPONS["chain_ray"]
        for sup in supporters:
            best: Optional[Ship] = None
            best_d: Optional[float] = None
            for tgt in supported:
                if tgt.team != sup.team or tgt.id == sup.id:
                    continue
                if tgt.chain_links >= w["max_incoming_links"]:
                    continue
                d = _dist(sup.x, sup.y, tgt.x, tgt.y)
                if d > w["link_range"]:
                    continue
                if best_d is None or d < best_d:
                    best, best_d = tgt, d
            if best is not None:
                sup.chain_linked_to = best.id
                best.chain_links += 1

    def _apply_center_sector_damage(self) -> None:
        """Damage player ships and player-owned drones once per second.

        The fixed hit flows through the normal direct-damage path, so shields
        and other ordinary-weapon defenses apply exactly as they do to weapons.
        Cerberus ships and drones are environmental actors and are unaffected.
        """
        if not self._enable_center_damage:
            return
        interval_ticks = round(CENTER_SECTOR_DAMAGE_INTERVAL / TICK_DT)
        if interval_ticks <= 0 or self.tick % interval_ticks != 0:
            return
        for ship in self.ships.values():
            is_player_ship = ship.player_id != 0 and not ship.drone_type
            is_player_drone = bool(ship.drone_type and ship.drone_owner)
            if (not ship.alive or not (is_player_ship or is_player_drone)
                    or self._sector_of(ship.x, ship.y) != (0, 0)):
                continue
            self._apply_damage(ship, CENTER_SECTOR_DAMAGE)

    def _solitude_active(self, ship: Ship) -> bool:
        """Solitude: exactly one enemy battleship (players only) in the same sector."""
        if "solitude" not in ship.combat_modules:
            return False
        sec = self._sector_of(ship.x, ship.y)
        if sec is None:
            return False
        foes = [s for s in self.ships.values()
                if s.alive and s.player_id != 0 and s.team != ship.team
                and self._sector_of(s.x, s.y) == sec]
        return len(foes) == 1

    def _update_combat_modules(self, dt: float) -> None:
        for ship in self.ships.values():
            if not ship.alive:
                continue
            if ship.weapon_effect_ticks > 0:
                ship.weapon_effect_ticks -= 1
                if ship.weapon_effect_ticks <= 0:
                    ship.weapon_effect_phase = (
                        "cooldown" if ship.weapon_effect_cd_ticks > 0 else "ready")
            if ship.weapon_effect_cd_ticks > 0:
                ship.weapon_effect_cd_ticks -= 1
            if ship.weapon_effect_phase == "cooldown" and ship.weapon_effect_cd_ticks <= 0:
                ship.weapon_effect_phase = "ready"
            if ship.emp_ticks > 0:
                ship.emp_ticks -= 1
            if ship.emp_cd_ticks > 0:
                ship.emp_cd_ticks -= 1
            if ship.fortify_ticks > 0:
                ship.fortify_ticks -= 1
            if ship.fortify_cd_ticks > 0:
                ship.fortify_cd_ticks -= 1
            if ship.teleport_cd_ticks > 0:
                ship.teleport_cd_ticks -= 1
            if ship.teleport_phase == "cooldown" and ship.teleport_cd_ticks <= 0:
                ship.teleport_phase = "ready"
            if ship.teleport_phase == "prep":
                ship.teleport_ticks -= 1
                if ship.teleport_ticks <= 0:
                    self._do_teleport(ship)
            if ship.amplifier_ticks > 0:
                ship.amplifier_ticks -= 1
            if ship.amplifier_cd_ticks > 0:
                ship.amplifier_cd_ticks -= 1
            if ship.barrier_ticks > 0:
                ship.barrier_ticks -= 1
            if ship.barrier_cd_ticks > 0:
                ship.barrier_cd_ticks -= 1
            if ship.destiny_cd_ticks > 0:
                ship.destiny_cd_ticks -= 1
            if ship.destiny_phase == "cooldown" and ship.destiny_cd_ticks <= 0:
                ship.destiny_phase = "ready"
            if ship.destiny_phase == "prep":
                ship.destiny_ticks -= 1
                if ship.destiny_ticks <= 0:
                    self._do_destiny(ship)
            if ship.vengeance_cd_ticks > 0:
                ship.vengeance_cd_ticks -= 1
                if ship.vengeance_cd_ticks <= 0 and ship.vengeance_phase == "cooldown":
                    ship.vengeance_phase = "idle"
            if ("vengeance" in ship.combat_modules
                    and ship.vengeance_phase == "idle"
                    and ship.hp < COMBAT_MODULES["vengeance"]["threshold"]):
                ship.vengeance_phase = "prep"
                ship.vengeance_ticks = round(COMBAT_MODULES["vengeance"]["prep"] / TICK_DT)
            if ship.vengeance_phase == "prep":
                ship.vengeance_ticks -= 1
                if ship.vengeance_ticks <= 0:
                    self._do_vengeance(ship)
            if ship.bond_cd_ticks > 0:
                ship.bond_cd_ticks -= 1
                if ship.bond_cd_ticks <= 0 and ship.bond_phase == "cooldown":
                    ship.bond_phase = "ready"
            if ship.bond_phase == "active":
                ship.bond_ticks -= 1
                if ship.bond_ticks <= 0:
                    ship.bond_phase = "cooldown"
                    ship.bond_target_id = None
                else:
                    tgt = self.ships.get(ship.bond_target_id) if ship.bond_target_id else None
                    if tgt is None or not tgt.alive:
                        ship.bond_phase = "cooldown"
                        ship.bond_target_id = None
                    else:
                        tgt.x = ship.x + ship.bond_offset[0]
                        tgt.y = ship.y + ship.bond_offset[1]
                        tgt.speed = 0.0
                        tgt.waypoints = []
            if ship.suspend_ticks > 0:
                ship.suspend_ticks -= 1
            if ship.suspend_cd_ticks > 0:
                ship.suspend_cd_ticks -= 1
            if ship.delta_cd_ticks > 0:
                ship.delta_cd_ticks -= 1
            if ship.omega_cd_ticks > 0:
                ship.omega_cd_ticks -= 1
            if ship.bomb_cd_ticks > 0:
                ship.bomb_cd_ticks -= 1
            if ship.leap_cd_ticks > 0:
                ship.leap_cd_ticks -= 1
                if ship.leap_cd_ticks <= 0 and ship.leap_phase == "cooldown":
                    ship.leap_phase = "ready"
            if ship.leap_phase == "prep":
                ship.leap_ticks -= 1
                if ship.leap_ticks <= 0:
                    self._do_leap(ship)
            if ship.drone_cds:
                for k in list(ship.drone_cds):
                    if ship.drone_cds[k] > 0:
                        ship.drone_cds[k] -= 1
                    else:
                        del ship.drone_cds[k]
            self._recompute_damage_mult(ship)

    def _recompute_damage_mult(self, ship: Ship) -> None:
        mult = 1.0
        if self._solitude_active(ship):
            mult *= 1.0 + COMBAT_MODULES["solitude"]["dps_boost_pct"] / 100.0
        if ship.fortify_ticks > 0:
            mult *= 1.0 + COMBAT_MODULES["fortify"]["dps_boost_pct"] / 100.0
        mult *= self._amplifier_mult(ship)
        mult *= self._suspend_dmg_factor(ship)
        ship.damage_mult = mult

    def _suspend_factors(self, ship: Ship) -> Tuple[float, float]:
        """(speed factor, damage factor) from the strongest enemy suspend covering the ship."""
        cfg = COMBAT_MODULES["suspend"]
        for s in self.ships.values():
            if (s.alive and s.suspend_ticks > 0 and s.team != ship.team
                    and _dist(s.x, s.y, ship.x, ship.y) <= cfg["range"]):
                return cfg["slow_factor"], cfg["dmg_factor"]
        return 1.0, 1.0

    def _suspend_slow(self, ship: Ship) -> float:
        return self._suspend_factors(ship)[0]

    def _suspend_dmg_factor(self, ship: Ship) -> float:
        return self._suspend_factors(ship)[1]

    def _amplifier_mult(self, ship: Ship) -> float:
        """Highest active amplifier covering this ship (affects every team)."""
        amp = COMBAT_MODULES["amplifier"]
        best = 1.0
        for s in self.ships.values():
            if (s.alive and s.amplifier_ticks > 0
                    and _dist(s.x, s.y, ship.x, ship.y) <= amp["range"]):
                best = max(best, amp["amplify_x"])
        return best

    def _do_teleport(self, ship: Ship) -> None:
        ship.teleport_phase = "cooldown"
        target = ship.teleport_target
        ship.teleport_target = None
        if target is None:
            return  # no target picked: teleport fails, cooldown keeps counting
        tx, ty = target
        self.events.append({"kind": "teleport", "from": ship.id, "x": tx, "y": ty})
        self._land_at(ship, tx, ty)

    def _barrier_covers(self, x: float, y: float, team: int,
                        exclude_id: Optional[str] = None) -> bool:
        b = COMBAT_MODULES["barrier"]
        for s in self.ships.values():
            if s.id == exclude_id:
                continue
            if (s.alive and s.barrier_ticks > 0 and s.team != team
                    and _dist(s.x, s.y, x, y) <= b["range"]):
                return True
        return False

    def _inside_enemy_barrier(self, ship: Ship) -> bool:
        return self._barrier_covers(ship.x, ship.y, ship.team,
                                    exclude_id=ship.bond_target_id if ship.bond_phase == "active" else None)

    def _is_bond_target(self, ship: Ship) -> bool:
        for s in self.ships.values():
            if s.alive and s.bond_phase == "active" and s.bond_target_id == ship.id:
                return True
        return False

    def _missile_inside_enemy_barrier(self, ms: Missile) -> bool:
        mteam = self._missile_team(ms)
        if mteam is None:
            return False
        return self._barrier_covers(ms.x, ms.y, mteam)

    def _land_at(self, ship: Ship, x: float, y: float) -> None:
        """Jump/teleport to a belt position, then park; barrier/vengeance/bond hooks."""
        self._break_bonds(ship)
        ship.x, ship.y = x, y
        ship.waypoints = []
        ship.speed = 0.0
        if self._barrier_covers(x, y, ship.team,
                                exclude_id=ship.bond_target_id if ship.bond_phase == "active" else None):
            self._apply_damage(ship, COMBAT_MODULES["barrier"]["teleport_damage"])
        self._park_ship(ship, x, y)
        ship.heading = math.pi / 4.0
        # jumping cancels an in-progress vengeance prep
        ship.vengeance_phase = "idle"
        ship.vengeance_ticks = 0

    def _break_bonds(self, ship: Ship) -> None:
        """Any jump/teleport breaks bonds where this ship is owner or target."""
        for s in self.ships.values():
            if s.bond_phase == "active" and (s.bond_target_id == ship.id or s.id == ship.id):
                s.bond_phase = "cooldown"
                s.bond_target_id = None

    def _is_teleport_class_prep(self, ship: Ship) -> bool:
        """True while a ship is charging a module that relocates it.

        Teleport and Destiny both move the ship after their wind-up. Leap also
        relocates a ship, but is intentionally excluded from this rule.
        """
        return ship.teleport_phase == "prep" or ship.destiny_phase == "prep"

    def _move(self, ship: Ship, dt: float) -> None:
        if (ship.emp_ticks > 0 or ship.fortify_ticks > 0
                or ship.teleport_phase == "prep" or ship.destiny_phase == "prep"
                or ship.leap_phase == "prep"
                or self._inside_enemy_barrier(ship) or self._is_bond_target(ship)):
            ship.speed = 0.0
            if ship.teleport_phase == "prep" or ship.leap_phase == "prep":
                ship.heading = math.pi / 4.0  # rest orientation while charging
            return  # disabled/immobilized/charging/inside barrier or bonded
        if ship.waypoints:
            tx, ty = ship.waypoints[0]
            dx, dy = tx - ship.x, ty - ship.y
            d = math.hypot(dx, dy)
            if d <= ARRIVE_EPS or d <= ship.speed * dt:
                ship.x, ship.y = tx, ty
                ship.waypoints.pop(0)
                ship.speed = 0.0  # stop at each waypoint
                if not ship.waypoints:
                    if ship.cerberus_type:
                        return  # cerberus: stop at the waypoint, no parking
                    self._park_ship(ship, tx, ty)
                    ship.heading = math.pi / 4.0  # rest orientation
                return
            braking = ship.speed * ship.speed / (2.0 * ACCEL)
            if d <= braking:
                ship.speed = max(0.0, ship.speed - ACCEL * dt)
            else:
                ship.speed = min((ship.max_speed or MAX_SPEED) * ship.speed_mult * self._suspend_slow(ship),
                                 ship.speed + ACCEL * dt)
            ship.heading = math.atan2(dy, dx)
            move = ship.speed * dt
            ship.x += math.cos(ship.heading) * move
            ship.y += math.sin(ship.heading) * move
        else:
            ship.speed = max(0.0, ship.speed - ACCEL * dt)
            if ship.speed <= 0.0 and ship.pending_dest is None:
                ship.heading = math.pi / 4.0  # rest orientation: 45 deg
            move = ship.speed * dt
            ship.x += math.cos(ship.heading) * move
            ship.y += math.sin(ship.heading) * move
        bounds = map_bounds()
        ship.x = _clamp(ship.x, bounds["min_x"], bounds["max_x"])
        ship.y = _clamp(ship.y, bounds["min_y"], bounds["max_y"])

    def _enemies_in_range(self, ship: Ship, weapon_cfg: Dict[str, Any],
                          range_override: Optional[float] = None) -> List[Ship]:
        rng = weapon_cfg["range"] if range_override is None else range_override
        foes = [
            s for s in self.ships.values()
            if s.alive and s.team != ship.team
            and not (weapon_cfg.get("ships_only") and s.drone_type)
            and weapon_cfg.get("min_range", 0.0) <= _dist(ship.x, ship.y, s.x, s.y) <= rng
        ]
        # decoy drones taunt: idle weapons prefer them
        foes.sort(key=lambda s: (0 if s.drone_type == "decoy" else 1,
                                 _dist(ship.x, ship.y, s.x, s.y)))
        return foes


    def _ramp_dps(self, ramp_time: float, ramp: Sequence[Tuple[float, float]]) -> float:
        for t, dps in reversed(ramp):
            if ramp_time >= t:
                return dps
        return ramp[0][1]

    def _weapon_config(self, ship: Ship) -> Dict[str, Any]:
        return compose_module_stats(
            WEAPONS[ship.weapon], "weapon", ship.weapon, ship.weapon_variant)

    def _weapon_variant_effect(self, ship: Ship) -> Dict[str, Any]:
        """Return additive weapon-variant behavior configured for this ship."""
        return VARIANT_EFFECTS.get(("weapon", ship.weapon, ship.weapon_variant), {})

    def _combat_module_variant(self, ship: Ship, module: str) -> str:
        try:
            index = ship.combat_modules.index(module)
        except ValueError:
            return "none"
        if index >= len(ship.combat_module_variants):
            return "none"
        return ship.combat_module_variants[index]

    def _combat_module_effect(self, ship: Ship, module: str) -> Dict[str, Any]:
        variant = self._combat_module_variant(ship, module)
        return VARIANT_EFFECTS.get(("combat", module, variant), {})

    def _drone_module_effect(self, ship: Ship, module: str) -> Dict[str, Any]:
        try:
            index = ship.drone_modules.index(module)
        except ValueError:
            return {}
        variant = (ship.drone_module_variants[index]
                   if index < len(ship.drone_module_variants) else "none")
        return VARIANT_EFFECTS.get(("drone", module, variant), {})

    def _rocket_effect_owner(self, ship: Ship) -> Ship:
        if ship.drone_owner:
            owner = self.ships.get(ship.drone_owner)
            if owner is not None:
                return owner
        return ship

    def _rocket_hp_multiplier(self, ship: Ship) -> float:
        owner = self._rocket_effect_owner(ship)
        effect = self._drone_module_effect(owner, "rocket")
        return 1.0 + float(effect.get("rocket_hp_boost_pct", 0.0)) / 100.0

    def _drone_rocket_shield_disable_ticks(self, ship: Ship) -> int:
        if ship.weapon != "drone_rocket":
            return 0
        owner = self._rocket_effect_owner(ship)
        effect = self._drone_module_effect(owner, "rocket")
        return round(float(effect.get("shield_disable_seconds", 0.0)) / TICK_DT)

    def _projectile_speed_multiplier(self, ship: Ship) -> float:
        """Light Delta Rocket boosts every missile launched by its owner ship."""
        effect = self._combat_module_effect(ship, "delta_rocket")
        return 1.0 + float(effect.get("projectile_speed_incr_pct", 0.0)) / 100.0

    def _weapon_activation(self, ship: Ship) -> Dict[str, Any]:
        """Return the active-variant descriptor, or an empty mapping."""
        return self._weapon_variant_effect(ship).get("activation") or {}

    def _weapon_effect_active(self, ship: Ship) -> bool:
        return ship.weapon_effect_phase == "active" and bool(self._weapon_activation(ship))

    def _apply_weapon_effect_damage(self, ship: Ship, dmg: float) -> float:
        if self._weapon_effect_active(ship):
            dmg *= float(self._weapon_activation(ship).get("damage_multiplier", 1.0))
        return dmg

    def _heal_from_laser_damage(self, ship: Ship, dealt: float) -> None:
        """Light Laser heals from HP actually removed by one direct beam hit."""
        if not self._weapon_effect_active(ship) or dealt <= 0:
            return
        rate = float(self._weapon_activation(ship).get("heal_rate_pct", 0.0))
        amount = min(max(0.0, ship.max_hp - ship.hp), dealt * rate / 100.0)
        if amount <= 0:
            return
        ship.hp += amount
        self.events.append({
            "kind": "repair",
            "from": ship.id,
            "to": ship.id,
            "amount": round(amount, 1),
            "source": "light_laser",
        })

    def _laser_dps(self, ship: Ship) -> float:
        ramp = self._weapon_config(ship)["ramp"]
        for t, dps in reversed(ramp):
            if ship.laser_ramp >= t:
                return dps
        return ramp[0][1]

    def _chain_ray_stats(self, ship: Ship) -> Tuple[float, float]:
        """Effective (dps, range) of an attack-mode chain ray with support links."""
        w = WEAPONS["chain_ray"]
        n = ship.chain_links
        dps = w["dps"] * (1.0 + w["link_dps_pct"] * n)
        rng = w["range"] + w["link_range_per_link"] * n
        return dps, rng

    def _combat_bomber(self, ship: Ship, w: Dict[str, Any]) -> None:
        """Fire one missile at every enemy ship in the bomber's attack area."""
        ship.fire_ticks -= 1
        if ship.fire_ticks > 0:
            return
        for t in self._players_in_sectors(self._bomber_area(ship)):
            self._launch_missile(ship, t, w)
        ship.fire_ticks = w["interval_ticks"]

    def _combat(self, ship: Ship, dt: float) -> None:
        if ship.cerberus_type and not ship.cerberus_awake:
            return  # dormant until a player arrives in its home sector
        if ship.emp_ticks > 0:
            return  # disabled by EMP: cannot fire
        if ship.drone_type and ship.weapon not in WEAPONS:
            return  # support drones (repair/decoy) carry no weapon
        if ship.drone_type == "laser_turret":
            self._combat_drone_laser(ship, dt)
            return
        w = self._weapon_config(ship)
        if ship.weapon == "bomber_launcher":
            self._combat_bomber(ship, w)
            return
        eff_range = w["range"]
        eff_dps: Optional[float] = w.get("dps")
        if ship.weapon == "chain_ray":
            if ship.chain_mode == "support":
                return  # support rays do not attack or intercept anything
            eff_dps, eff_range = self._chain_ray_stats(ship)
        ship.fire_ticks -= 1
        if ship.switch_ticks > 0:
            ship.switch_ticks -= 1

        # validate current target (removed entities such as destroyed drones too)
        tgt = self.ships.get(ship.target_id) if ship.target_id else None
        if ship.target_id and (tgt is None or not tgt.alive
                               or _dist(ship.x, ship.y, tgt.x, tgt.y) > eff_range
                               or _dist(ship.x, ship.y, tgt.x, tgt.y) < w.get("min_range", 0.0)):
            ship.target_id = None
            if ship.weapon == "laser":
                ship.laser_ramp = 0.0
            elif ship.weapon in ("battery", "chain_ray"):
                ship.switch_ticks = max(ship.switch_ticks, w["switch_ticks"])

        # Fortify taunt: single-target cerberus prefer the fortified enemy in range
        if ship.cerberus_type and w["max_targets"] == 1 and "missile" not in w:
            fortified = [f for f in self._enemies_in_range(ship, w, eff_range)
                         if f.fortify_ticks > 0]
            if fortified:
                ship.target_id = fortified[0].id
                ship.switch_ticks = 0

        # acquire new target
        if ship.target_id is None and ship.switch_ticks <= 0:
            foes = self._enemies_in_range(ship, w, eff_range)
            if foes:
                ship.target_id = foes[0].id

        # fire
        if ship.fire_ticks <= 0:
            if "missile" in w:
                # launcher: fire a missile at the current target (if any)
                tgt = self.ships.get(ship.target_id) if ship.target_id else None
                if tgt is not None and tgt.alive and _dist(ship.x, ship.y, tgt.x, tgt.y) <= eff_range:
                    if w["max_targets"] > 1:
                        # barrage launcher (e.g. Storm): one missile per target in range
                        for _tid, obj in self._multi_targets(ship, w):
                            self._launch_missile(ship, obj, w)
                    else:
                        self._launch_missile(ship, tgt, w)
                    ship.fire_ticks = w["interval_ticks"]
                return
            if ship.weapon == "pulse":
                # fires every 12s cycle from match start, regardless of targets;
                # damages every enemy ship in range (missiles excluded)
                foes = self._enemies_in_range(ship, w)
                dmg = self._reduce_aoe(ship.x, ship.y, ship.team,
                                       w["dps"] * w["interval"] * ship.damage_mult)
                self.events.append({"kind": "pulse", "from": ship.id,
                                    "x": ship.x, "y": ship.y, "range": w["range"]})
                for f in foes:
                    self._apply_damage(f, dmg)
                    self.events.append({"kind": "shot", "from": ship.id,
                                        "to": f.id, "weapon": ship.weapon})
                ship.fire_ticks = w["interval_ticks"]
                return
            # regular weapon: keep attacking its ship target; missiles are only
            # intercepted when the weapon is idle (no ship target in range)
            tgt = self.ships.get(ship.target_id) if ship.target_id else None
            if tgt is not None and tgt.alive and _dist(ship.x, ship.y, tgt.x, tgt.y) <= eff_range:
                if w["max_targets"] > 1 and "ramp" not in w:
                    targets = self._multi_targets(ship, w)
                    dmg = (eff_dps if eff_dps is not None else w["dps"]) * w["interval"] * ship.damage_mult
                    for _tid, obj in targets:
                        self._apply_target_damage(ship, obj, dmg)
                elif ship.weapon == "barrage":
                    # single target; bonus damage per extra enemy in range (capped)
                    foes = self._enemies_in_range(ship, w)
                    extras = sum(1 for f in foes if f.id != tgt.id)
                    dmg = (w["dps"] + w["add_dps_per_target"]
                           * min(w["max_extra_targets"], extras)) * w["interval"] * ship.damage_mult
                    self._apply_damage(tgt, dmg)
                    self.events.append({"kind": "shot", "from": ship.id,
                                        "to": tgt.id, "weapon": ship.weapon})
                elif "ramp" in w and w["max_targets"] > 1:
                    # two beams (player dual laser / Phoenix); ramps persist as long
                    # as 2+ targets stay in range
                    targets = self._multi_targets(ship, w)
                    if len(targets) >= 2:
                        for i, (_tid, obj) in enumerate(targets[:2]):
                            ramp = ship.dual_ramps[i]
                            dmg = self._ramp_dps(ramp, w["ramp"]) * w["interval"] * ship.damage_mult
                            ship.dual_ramps[i] = ramp + w["interval"]
                            self._apply_target_damage(ship, obj, dmg)
                    else:
                        ship.dual_ramps = [0.0, 0.0]
                        for _tid, obj in targets:
                            dmg = w["ramp"][0][1] * w["interval"] * ship.damage_mult  # base stage
                            self._apply_target_damage(ship, obj, dmg)
                else:
                    if "ramp" in w:
                        dps = self._ramp_dps(ship.laser_ramp, w["ramp"])
                        dmg = dps * w["interval"] * ship.damage_mult
                        ship.laser_ramp += w["interval"]
                    else:
                        dmg = (eff_dps if eff_dps is not None else w["dps"]) * w["interval"] * ship.damage_mult
                    dmg = self._apply_weapon_effect_damage(ship, dmg)
                    dealt = self._apply_damage(tgt, dmg)
                    if ship.weapon == "laser" and ship.weapon_variant == "light":
                        self._heal_from_laser_damage(ship, dealt)
                    self.events.append({"kind": "shot", "from": ship.id,
                                        "to": tgt.id, "weapon": ship.weapon})
                ship.fire_ticks = w["interval_ticks"]
            else:
                # idle: intercept the nearest hostile missile in range
                hostile = [
                    ms for ms in self.missiles
                    if self._missile_team(ms) != ship.team
                    and _dist(ship.x, ship.y, ms.x, ms.y) <= eff_range
                ]
                if hostile:
                    ms = min(hostile, key=lambda m: _dist(ship.x, ship.y, m.x, m.y))
                    shot = self._damage_per_shot(ship, w, eff_dps)
                    shot = self._apply_weapon_effect_damage(ship, shot)
                    mteam = self._missile_team(ms)
                    if mteam is not None:
                        shot = self._ally_absorb(mteam, ms.x, ms.y, shot)
                    ms.hp -= shot
                    self.events.append({"kind": "shot", "from": ship.id,
                                        "to": f"m{ms.id}", "weapon": ship.weapon,
                                        "to_x": ms.x, "to_y": ms.y})
                    if ms.hp <= 0:
                        if ms in self.missiles:
                            self.missiles.remove(ms)
                        self._destroy_missile(ms, ship)
                    ship.fire_ticks = w["interval_ticks"]


    def _park_ship(self, ship: Ship, ax: float, ay: float) -> None:
        """Park the ship below the asteroid, stacked under earlier arrivals."""
        key = (round(ax, 1), round(ay, 1))
        slots = self._parked_slots.setdefault(key, [])
        slot = 0
        while slot in slots:
            slot += 1
        slots.append(slot)
        ship.parked_at = key
        ship.parked_slot = slot
        if ship.drone_type:
            if slot == 0:
                # a lone drone sits exactly on its drop point
                ship.x, ship.y = ax, ay
            else:
                # sharing the spot with the ship/other drones: spread horizontally
                side = 1 if slot % 2 == 0 else -1
                ship.x = ax + side * PARK_OFFSET_AU * ((slot + 1) // 2)
                ship.y = ay
        else:
            ship.x = ax
            ship.y = ay - PARK_OFFSET_AU * (slot + 1)

    def _unpark_ship(self, ship: Ship) -> None:
        if ship.parked_at is None:
            return
        slots = self._parked_slots.get(ship.parked_at)
        if slots is not None and ship.parked_slot in slots:
            slots.remove(ship.parked_slot)
        ship.parked_at = None
        ship.parked_slot = None

    def _shield_variant_effect(self, ship: Ship) -> Dict[str, Any]:
        return VARIANT_EFFECTS.get(("shield", ship.shield, ship.shield_variant), {})

    def _dark_omega_effect_on(self, target: Ship) -> Tuple[float, float]:
        """Return (damage bypass ratio, remaining seconds) for a target.

        Dark Omega auras follow their caster's current sector. Multiple
        casters do not stack; choose the strongest bypass and, on a tie, the
        longest remaining duration.
        """
        target_sector = self._sector_of(target.x, target.y)
        best_bypass = 0.0
        best_ticks = 0
        for source in self.ships.values():
            if (not source.alive or source.team == target.team
                    or source.shield != "omega" or source.shield_variant != "dark"
                    or source.omega_dark_aura_ticks <= 0):
                continue
            if self._sector_of(source.x, source.y) != target_sector:
                continue
            effect = self._shield_variant_effect(source)
            absorption = float(effect.get("enemy_shield_absorption_pct", 100.0))
            bypass = max(0.0, min(1.0, 1.0 - absorption / 100.0))
            if (bypass > best_bypass + 1e-9
                    or (abs(bypass - best_bypass) <= 1e-9
                        and source.omega_dark_aura_ticks > best_ticks)):
                best_bypass = bypass
                best_ticks = source.omega_dark_aura_ticks
        return best_bypass, round(best_ticks * TICK_DT, 1)

    def _apply_damage(self, target: Ship, dmg: float) -> float:
        """Apply direct damage and return the HP actually removed.

        The return value excludes shield absorption, invincibility, ally
        absorption and overkill. Light Laser uses it as its healing base.
        """
        bypass, _ticks = (0.0, 0.0) if target.shield == "blast" else self._dark_omega_effect_on(target)
        bypass_damage = dmg * bypass
        dmg -= bypass_damage
        shield_disabled = target.shield_disabled_ticks > 0
        if shield_disabled:
            pass  # Dark Rocket Drone suppresses all of the target's own shields
        elif target.shield == "motion":
            # motion shield: absorbs a fixed % of damage only while moving
            if target.speed > 0.5:
                dmg *= (1.0 - SHIELDS["motion"]["motion_pct"])
        elif (target.shield_phase in ("impulse", "active") and target.shield in SHIELDS
              and target.shield not in ("blast", "ally")):  # blast/ally never absorb their own direct damage
            if target.shield == "alpha":
                dmg = 0.0  # fully blocks only the non-bypassed portion
            if target.shield == "regen":
                # passive shield: absorb up to its strength; shield damage resets regen delay
                absorbed = min(target.shield_hp, dmg)
                if absorbed > 0:
                    target.shield_hp -= absorbed
                    target.shield_regen_ticks = round(SHIELDS["regen"]["regen_delay"] / TICK_DT)
                dmg -= absorbed
                dmg = max(0.0, dmg)
            elif target.shield != "alpha":
                # impulse shield: absorb up to its strength
                absorbed = min(target.shield_hp, dmg)
                target.shield_hp -= absorbed
                if target.shield_hp <= 0:
                    target.shield_phase = "cooling"  # shield broken; cd keeps counting
                    target.shield_ticks = 0
                    target.speed_mult = 1.0
                dmg -= absorbed
                dmg = max(0.0, dmg)
        dmg = self._ally_absorb(target.team, target.x, target.y, dmg, exclude_id=target.id)
        dmg += bypass_damage
        hp_before = target.hp
        target.hp -= dmg
        return max(0.0, hp_before - max(0.0, target.hp))

    def _damage_per_shot(self, ship: Ship, w: Dict[str, Any],
                         eff_dps: Optional[float] = None) -> float:
        if ship.weapon == "dual_laser":
            return w["ramp"][0][1] * w["interval"] * ship.damage_mult  # base ramp stage
        if "ramp" in w:
            return w["ramp"][0][1] * w["interval"] * ship.damage_mult  # base ramp stage
        return (eff_dps if eff_dps is not None else w["dps"]) * w["interval"] * ship.damage_mult


    def _missile_team(self, ms: Missile) -> Optional[int]:
        ship = self.ships.get(ms.from_id)
        return ship.team if ship else None

    def _reduce_aoe(self, x: float, y: float, source_team: Optional[int],
                    amount: float) -> float:
        """Blast shields covering the AoE origin reduce the damage amount.

        Active blast shields of enemy teams within range absorb up to their
        remaining strength, weakest shield first; the leftover damage is then
        applied to every object in the AoE as usual. Direct weapon damage is
        never routed through here.
        """
        cfg = SHIELDS["blast"]
        shields = [
            s for s in self.ships.values()
            if s.alive and s.shield == "blast" and s.shield_phase == "active"
            and s.shield_disabled_ticks <= 0
            and s.team != source_team
            and _dist(s.x, s.y, x, y) <= cfg["range"]
        ]
        shields.sort(key=lambda s: s.shield_hp)
        for s in shields:
            if amount <= 0:
                break
            bypass, _ticks = self._dark_omega_effect_on(s)
            absorbed = min(s.shield_hp, amount * (1.0 - bypass))
            s.shield_hp -= absorbed
            amount -= absorbed
            if s.shield_hp <= 0:
                s.shield_phase = "cooling"
                s.shield_ticks = 0
        return amount

    def _ally_absorb(self, team: int, x: float, y: float, dmg: float,
                     exclude_id: Optional[str] = None) -> float:
        """Ally shields of the same team absorb damage for friendly ships/missiles.

        The activating battleship itself is not covered by its own shield
        (AreaShieldCoversOwnShip=0); other friendly ships and missiles in the
        160 AU effect area are. Weakest shield absorbs first.
        """
        cfg = SHIELDS["ally"]
        shields = [
            s for s in self.ships.values()
            if s.alive and s.shield == "ally" and s.shield_phase == "active"
            and s.shield_disabled_ticks <= 0
            and s.team == team and s.id != exclude_id
            and _dist(s.x, s.y, x, y) <= (s.shield_range or cfg["range"])
        ]
        shields.sort(key=lambda s: s.shield_hp)
        for s in shields:
            if dmg <= 0:
                break
            absorbed = min(s.shield_hp, dmg)
            s.shield_hp -= absorbed
            dmg -= absorbed
            if s.shield_hp <= 0:
                s.shield_phase = "cooling"
                s.shield_ticks = 0
        return dmg

    def _multi_targets(self, ship: Ship, w: Dict[str, Any]) -> List[Tuple[str, Any]]:
        """Enemy ships and hostile missiles in range, nearest first."""
        foes = self._enemies_in_range(ship, w)
        missiles = [
            ms for ms in self.missiles
            if self._missile_team(ms) != ship.team
            and _dist(ship.x, ship.y, ms.x, ms.y) <= w["range"]
        ]
        items: List[Tuple[str, Any]] = [(f.id, f) for f in foes] + [(f"m{ms.id}", ms) for ms in missiles]
        items.sort(key=lambda it: _dist(ship.x, ship.y, it[1].x, it[1].y))
        return items[: w["max_targets"]]

    def _current_targets(self, ship: Ship) -> List[str]:
        """Target ids the ship is currently attacking: its locked ship target,
        multi-target extras (ships + missiles), or the missile it intercepts when idle."""
        if ship.weapon not in WEAPONS:
            return []  # support drones carry no weapon
        w = self._weapon_config(ship)
        if ship.weapon == "bomber_launcher":
            return [t.id for t in self._players_in_sectors(self._bomber_area(ship))]
        eff_range = w["range"]
        if ship.weapon == "chain_ray":
            if ship.chain_mode == "support":
                return []  # support rays target nothing
            eff_range = self._chain_ray_stats(ship)[1]
        targets: List[str] = []
        tgt = self.ships.get(ship.target_id) if ship.target_id else None
        if tgt is not None and tgt.alive and _dist(ship.x, ship.y, tgt.x, tgt.y) <= eff_range:
            targets.append(tgt.id)
        if w["max_targets"] > 1:
            for tid, _obj in self._multi_targets(ship, w):
                if tid not in targets:
                    targets.append(tid)
            targets = targets[: w["max_targets"]]
        elif not targets and "missile" not in w and ship.weapon != "pulse":
            # single-target weapon with no ship target: intercept the nearest missile
            hostile = [
                ms for ms in self.missiles
                if self._missile_team(ms) != ship.team
                and _dist(ship.x, ship.y, ms.x, ms.y) <= eff_range
            ]
            if hostile:
                ms = min(hostile, key=lambda m: _dist(ship.x, ship.y, m.x, m.y))
                targets.append(f"m{ms.id}")
        return targets


    def _apply_target_damage(self, ship: Ship, target: Any, dmg: float) -> None:
        if isinstance(target, Missile):
            mteam = self._missile_team(target)
            if mteam is not None:
                dmg = self._ally_absorb(mteam, target.x, target.y, dmg)
            target.hp -= dmg
            self.events.append({"kind": "shot", "from": ship.id, "to": f"m{target.id}",
                                "weapon": ship.weapon, "to_x": target.x, "to_y": target.y})
            if target.hp <= 0:
                if target in self.missiles:
                    self.missiles.remove(target)
                self._destroy_missile(target, ship)
        else:
            self._apply_damage(target, dmg)
            self.events.append({"kind": "shot", "from": ship.id,
                                "to": target.id, "weapon": ship.weapon})

    def _launch_missile(self, ship: Ship, tgt: Ship, w: Dict[str, Any]) -> None:
        ms = w["missile"]
        effect = self._weapon_variant_effect(ship)
        extra_strengths = [float(v) for v in effect.get("extra_projectile_strengths", [])]
        strengths = [1.0, *extra_strengths]
        lane_offset = float(effect.get("lane_offset_au", 0.0))
        projectile_speed = ms["speed"] * self._projectile_speed_multiplier(ship)
        dx, dy = tgt.x - ship.x, tgt.y - ship.y
        distance = math.hypot(dx, dy) or 1.0
        px, py = -dy / distance, dx / distance
        heal_total = float(effect.get("explosion_heal_total", 0.0))
        hp = ms["hp"] * self._rocket_hp_multiplier(ship)
        shield_disable_ticks = self._drone_rocket_shield_disable_ticks(ship)
        for index, strength in enumerate(strengths):
            lane = (index - (len(strengths) - 1) / 2.0) * lane_offset
            self._missile_id += 1
            self.missiles.append(Missile(
                id=self._missile_id,
                from_id=ship.id,
                x=ship.x + px * lane, y=ship.y + py * lane,
                dest_x=tgt.x + px * lane, dest_y=tgt.y + py * lane,
                weapon=ship.weapon,
                speed=projectile_speed, damage=ms["damage"] * ship.damage_mult * strength,
                blast=ms["blast"], hp=hp,
                max_hp=hp,
                suppression_damage=ms.get("suppression", {}).get("damage", 0.0),
                suppression_blast=ms.get("suppression", {}).get("blast", 0.0),
                variant=ship.weapon_variant,
                area_heal_total=heal_total,
                target_id=tgt.id if isinstance(tgt, Ship) else None,
                shield_disable_ticks=shield_disable_ticks,
            ))
        self.events.append({"kind": "missile_launch", "from": ship.id,
                            "to": tgt.id, "weapon": ship.weapon})

    def _update_missiles(self, dt: float) -> None:
        remaining: List[Missile] = []
        for ms in self.missiles:
            if ms.emp_ticks > 0:
                ms.emp_ticks -= 1
                remaining.append(ms)
                continue
            if ms.is_bomb:
                if self._update_bomb(ms):
                    remaining.append(ms)
                continue
            if ms.weapon != "delta_rocket" and self._missile_inside_enemy_barrier(ms):
                remaining.append(ms)
                continue
            dx, dy = ms.dest_x - ms.x, ms.dest_y - ms.y
            d = math.hypot(dx, dy)
            step = ms.speed * dt
            if d <= step:
                ms.x, ms.y = ms.dest_x, ms.dest_y
                if (ms.weapon == "delta_rocket" and ms.delta_leg == 0
                        and ms.additional_waypoint is not None):
                    ms.dest_x, ms.dest_y = ms.additional_waypoint
                    ms.additional_waypoint = None
                    ms.delta_leg = 1
                    effect = VARIANT_EFFECTS.get(
                        ("combat", "delta_rocket", ms.variant), {})
                    ms.speed *= 1.0 + float(effect.get("delta_speed_incr_pct", 0.0)) / 100.0
                    ms.damage *= 1.0 + float(effect.get("delta_damage_incr_pct", 0.0)) / 100.0
                    remaining.append(ms)
                else:
                    self._explode_missile(ms)
            else:
                ms.x += dx / d * step
                ms.y += dy / d * step
                remaining.append(ms)
        self.missiles = remaining

    def _update_bomb(self, ms: Missile) -> bool:
        """Stationary remote bomb: arms when an enemy enters its blast range, then explodes."""
        if ms.bomb_trigger_ticks == 0:
            team = self._missile_team(ms)
            for s in self.ships.values():
                if (s.alive and team is not None and s.team != team
                        and _dist(s.x, s.y, ms.x, ms.y) <= ms.blast):
                    ms.bomb_trigger_ticks = round(COMBAT_MODULES["remote_bomb"]["trigger"] / TICK_DT)
                    break
            return True
        ms.bomb_trigger_ticks -= 1
        if ms.bomb_trigger_ticks <= 0:
            self._explode_missile(ms)  # full area damage
            return False
        return True

    def _explode_missile(self, ms: Missile) -> None:
        self.events.append({"kind": "missile_hit", "x": ms.dest_x, "y": ms.dest_y,
                            "weapon": ms.weapon, "from": ms.from_id})
        source_team = self._missile_team(ms)
        dmg = self._reduce_aoe(ms.dest_x, ms.dest_y, source_team, ms.damage)
        for ship in self.ships.values():
            if (ship.alive and ship.id != ms.from_id
                    and (source_team is None or ship.team != source_team)
                    and _dist(ship.x, ship.y, ms.dest_x, ms.dest_y) <= ms.blast):
                self._apply_damage(ship, dmg)
        if ms.weapon == "rocket_launcher" and ms.area_heal_total > 0:
            self._heal_rocket_explosion(ms, source_team)
        if ms.shield_disable_ticks > 0 and ms.target_id:
            target = self.ships.get(ms.target_id)
            if (target is not None and target.alive
                    and (source_team is None or target.team != source_team)
                    and _dist(target.x, target.y, ms.dest_x, ms.dest_y) <= ms.blast):
                target.shield_disabled_ticks = max(
                    target.shield_disabled_ticks, ms.shield_disable_ticks)
                target.speed_mult = 1.0
                self.events.append({
                    "kind": "shield_disabled",
                    "from": ms.from_id,
                    "to": target.id,
                    "x": round(target.x, 1),
                    "y": round(target.y, 1),
                    "duration": round(ms.shield_disable_ticks * TICK_DT, 1),
                })

    def _heal_rocket_explosion(self, ms: Missile, source_team: Optional[int]) -> None:
        """Spread the Light Rocket healing budget over wounded allies in range.

        Healing is divided evenly among all wounded friendly ships/drones. When
        one target cannot use its full share because it reached max HP, the
        unused budget is redistributed among the remaining wounded targets.
        """
        if source_team is None:
            return
        candidates = sorted(
            (ship for ship in self.ships.values()
             if (ship.alive and ship.team == source_team and ship.hp < ship.max_hp
                 and _dist(ship.x, ship.y, ms.dest_x, ms.dest_y) <= ms.blast)),
            key=lambda ship: ship.id,
        )
        recipients = list(candidates)
        healed_by_id: Dict[str, float] = {}
        budget = float(ms.area_heal_total)
        while candidates and budget > 1e-9:
            share = budget / len(candidates)
            applied = 0.0
            remaining: List[Ship] = []
            for ship in candidates:
                give = min(share, max(0.0, ship.max_hp - ship.hp))
                if give > 0:
                    ship.hp += give
                    budget -= give
                    applied += give
                    healed_by_id[ship.id] = healed_by_id.get(ship.id, 0.0) + give
                if ship.hp < ship.max_hp:
                    remaining.append(ship)
            if applied <= 1e-9:
                break
            candidates = remaining
        for ship in recipients:
            amount = healed_by_id.get(ship.id, 0.0)
            if amount > 0:
                self.events.append({
                    "kind": "repair",
                    "from": ms.from_id,
                    "to": ship.id,
                    "amount": round(amount, 1),
                    "source": "light_rocket",
                })

    def _destroy_missile(self, ms: Missile, shooter: Ship) -> None:
        self.events.append({"kind": "missile_destroyed", "x": ms.x, "y": ms.y,
                            "weapon": ms.weapon})
        if ms.suppression_damage > 0:
            source_team = self._missile_team(ms)
            dmg = self._reduce_aoe(ms.x, ms.y, source_team, ms.suppression_damage)
            for ship in self.ships.values():
                if (ship.alive and ship.id != ms.from_id
                        and (source_team is None or ship.team != source_team)
                        and _dist(ship.x, ship.y, ms.x, ms.y) <= ms.suppression_blast):
                    self._apply_damage(ship, dmg)

    # ---------- drones ----------

    def activate_drone(self, ship_id: str, module: str, x: float, y: float) -> bool:
        """Deploy a drone module at a map location within its effect radius."""
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or module not in ship.drone_modules:
            return False
        cfg = DRONE_MODULES[module]
        if ship.drone_cds.get(module, 0) > 0:
            return False
        if _dist(ship.x, ship.y, x, y) > cfg["range"]:
            return False
        ship.drone_cds[module] = round(cfg["recharge"] / TICK_DT)
        self._spawn_drones(ship, module, x, y)
        self.events.append({"kind": "drone_launch", "from": ship.id,
                            "module": module, "x": round(x, 1), "y": round(y, 1)})
        return True

    def _spawn_drones(self, owner: Ship, module: str, tx: float, ty: float) -> None:
        """Spawn the drone(s) for a module. Most fly to the drop point; the laser
        turret is placed there, and delta drones teleport after a short prep."""
        cfg = DRONE_MODULES[module]
        dcfg = cfg["drone"]
        weapon = cfg.get("weapon", "")
        team = 0 if cfg.get("cerb") else owner.team
        sprite = cfg.get("sprite", "alpha")
        rng = self._rng or random

        def make(sx: float, sy: float,
                 dest: Optional[Tuple[float, float]] = None) -> Ship:
            self._drone_id += 1
            d = Ship(id=f"d{self._drone_id}", player_id=0, name=cfg["label"],
                     weapon=weapon, color=CERBERUS_COLOR if cfg.get("cerb") else owner.color,
                     x=sx, y=sy)
            d.team = team
            d.drone_type = module
            d.drone_owner = owner.id
            d.max_hp = dcfg["hp"]
            d.hp = dcfg["hp"]
            d.max_speed = dcfg["speed"]
            d.drone_lifetime_ticks = round(dcfg["lifetime"] / TICK_DT)
            d.drone_setup_ticks = round(dcfg.get("setup", 0.0) / TICK_DT)
            if weapon == "drone_rocket":
                d.fire_ticks = WEAPONS["drone_rocket"]["interval_ticks"]
            if dest is not None:
                d.waypoints = [dest]
            self.ships[d.id] = d
            return d

        if module == "laser_turret":
            d = make(tx, ty)
            self._park_ship(d, tx, ty)  # parked in place (horizontal slot)
        elif module == "delta_drones":
            for ox, oy in cfg.get("offsets", [(-200.0, 0.0), (200.0, 0.0)]):
                d = make(owner.x + ox, owner.y + oy)
                d.drone_delta_ticks = round(cfg.get("prep", 5.0) / TICK_DT)
                d.drone_delta_target = (tx, ty)
        elif module == "drone_squad":
            for _ in cfg.get("offsets", []):
                make(owner.x, owner.y, (tx, ty))
        else:
            make(owner.x, owner.y, (tx, ty))

    def _update_drones(self, dt: float) -> None:
        expired: List[Ship] = []
        for ship in self.ships.values():
            if not ship.alive or not ship.drone_type:
                continue
            if ship.drone_type == "cerb_drone":
                self._ai_cerb_drone(ship)
            if ship.drone_setup_ticks > 0:
                ship.drone_setup_ticks -= 1
            if ship.drone_type == "delta_drones" and ship.drone_delta_ticks > 0:
                ship.drone_delta_ticks -= 1
                if ship.drone_delta_ticks <= 0 and ship.drone_delta_target:
                    self._unpark_ship(ship)
                    tx, ty = ship.drone_delta_target
                    ship.drone_delta_target = None
                    self.events.append({"kind": "drone_teleport", "id": ship.id,
                                        "x": round(tx, 1), "y": round(ty, 1)})
                    ship.x, ship.y = tx, ty
                    ship.waypoints = []
                    ship.speed = 0.0
                    self._park_ship(ship, tx, ty)
            ship.drone_lifetime_ticks -= 1
            if ship.drone_lifetime_ticks <= 0:
                expired.append(ship)
        for ship in expired:
            self._expire_drone(ship)

    def _expire_drone(self, ship: Ship) -> None:
        if ship.drone_type == "repair":
            self._drone_repair(ship, base=True)
        self.events.append({"kind": "drone_expired", "id": ship.id,
                            "type": ship.drone_type,
                            "x": round(ship.x, 1), "y": round(ship.y, 1)})
        self._unpark_ship(ship)
        self.ships.pop(ship.id, None)

    def _drone_repair(self, drone: Ship, base: bool) -> None:
        """Repair drone heals friendly battleships in range when it expires/dies."""
        cfg = DRONE_MODULES["repair"]["drone"]
        amount = cfg["heal_base"] if base else cfg["heal_combat"]
        friends = [
            s for s in self.ships.values()
            if s.alive and s.id != drone.id and s.player_id != 0 and s.team == drone.team
            and s.hp < s.max_hp
            and _dist(s.x, s.y, drone.x, drone.y) <= cfg["heal_range"]
        ]
        friends.sort(key=lambda s: _dist(s.x, s.y, drone.x, drone.y))
        healed = 0.0
        for f in friends[: int(cfg["heal_max_ships"])]:
            if healed >= amount:
                break
            give = min(f.max_hp - f.hp, amount - healed)
            if give > 0:
                f.hp += give
                healed += give
                self.events.append({"kind": "repair", "to": f.id, "amount": round(give, 1)})

    def _ai_cerb_drone(self, ship: Ship) -> None:
        """Hostile cerberus drone: chases the nearest player after deployment."""
        if ship.waypoints:
            return  # still sailing (to the drop point or a chase goal)
        players = [s for s in self.ships.values() if s.alive and s.player_id != 0]
        if not players:
            return
        tgt = min(players, key=lambda s: _dist(ship.x, ship.y, s.x, s.y))
        if _dist(ship.x, ship.y, tgt.x, tgt.y) <= WEAPONS["drone_battery_cerb"]["range"]:
            ship.target_id = tgt.id
            return
        belts = [b for b in self.belts if not b.get("hidden")]
        if belts:
            bx, by = min(belts, key=lambda b: _dist(b["x"], b["y"], tgt.x, tgt.y))["x"],                      min(belts, key=lambda b: _dist(b["x"], b["y"], tgt.x, tgt.y))["y"]
            ship.waypoints = [(bx, by)]
        else:
            ship.waypoints = [(tgt.x, tgt.y)]

    def _combat_drone_laser(self, ship: Ship, dt: float) -> None:
        """Laser turret: 3 independent ramping beams after its setup time."""
        if ship.drone_setup_ticks > 0:
            return
        w = WEAPONS["drone_laser"]
        ship.fire_ticks -= 1
        if ship.fire_ticks > 0:
            return
        foes = self._enemies_in_range(ship, w)
        targets = foes[: w["max_targets"]]
        keep = set()
        for t in targets:
            keep.add(t.id)
            ramp = ship.turret_ramps.get(t.id, 0.0)
            dps = self._ramp_dps(ramp, w["ramp"])
            dmg = dps * w["interval"] * ship.damage_mult
            ship.turret_ramps[t.id] = ramp + w["interval"]
            self._apply_damage(t, dmg)
            self.events.append({"kind": "shot", "from": ship.id,
                                "to": t.id, "weapon": ship.weapon})
        for tid in list(ship.turret_ramps):
            if tid not in keep:
                del ship.turret_ramps[tid]
        ship.fire_ticks = w["interval_ticks"]

    # ---------- Leap ----------

    def _leap_target(self, ship: Ship) -> Optional[Tuple[float, float]]:
        """Nearest friendly ship/drone engaged in combat -> landing belt position."""
        best = None
        best_dist = float("inf")
        for s in self.ships.values():
            if not s.alive or s.id == ship.id or s.team != ship.team:
                continue
            if not self._engaged_in_combat(s):
                continue
            d = _dist(ship.x, ship.y, s.x, s.y)
            if d < best_dist:
                best_dist = d
                best = s
        if best is None:
            return None
        if best.waypoints:
            wx, wy = best.waypoints[0]
            if not self._belt_hidden(wx, wy):
                return (wx, wy)
        belts = [b for b in self.belts if not b.get("hidden")]
        if not belts:
            return None
        b = min(belts, key=lambda x: _dist(x["x"], x["y"], best.x, best.y))
        return (b["x"], b["y"])

    def _belt_hidden(self, x: float, y: float) -> bool:
        return any(b.get("hidden") and abs(b["x"] - x) < 0.5 and abs(b["y"] - y) < 0.5
                   for b in self.belts)

    def _engaged_in_combat(self, s: Ship) -> bool:
        """Player-target combat only (cerberus combat does not count)."""
        if s.target_id and not s.target_id.startswith(("m", "d")):
            t = self.ships.get(s.target_id)
            if t is not None and t.alive and t.player_id != 0 and t.team != s.team:
                return True
        for p in self.ships.values():
            if (p.alive and p.player_id != 0 and p.team != s.team
                    and p.target_id == s.id):
                return True
        return False

    def cancel_leap(self, ship_id: str) -> None:
        ship = self.ships.get(ship_id)
        if ship is None or ship.leap_phase != "prep":
            return
        ship.leap_phase = "ready"
        ship.leap_ticks = 0
        ship.leap_cd_ticks = 0
        ship.leap_target = None

    def _do_leap(self, ship: Ship) -> None:
        ship.leap_phase = "cooldown"
        cfg = COMBAT_MODULES["leap"]
        tx, ty = ship.leap_target or (ship.x, ship.y)
        ship.leap_target = None
        self.events.append({"kind": "leap", "from": ship.id,
                            "x": round(tx, 1), "y": round(ty, 1)})
        self._unpark_ship(ship)
        self._land_at(ship, tx, ty)
        dmg = self._reduce_aoe(tx, ty, ship.team, cfg["damage"])
        for s in self.ships.values():
            if (s.alive and s.id != ship.id and s.team != ship.team
                    and _dist(s.x, s.y, tx, ty) <= cfg["range"]):
                self._apply_damage(s, dmg)

    def _update_shields(self, dt: float) -> None:
        for ship in self.ships.values():
            if not ship.alive:
                continue
            if ship.omega_dark_aura_ticks > 0:
                ship.omega_dark_aura_ticks -= 1
            if ship.shield_disabled_ticks > 0:
                ship.shield_disabled_ticks -= 1
                ship.speed_mult = 1.0
                continue
            if ship.shield not in SHIELDS:
                continue
            if ship.shield == "regen":
                # passive shield: always active; regenerates after a delay without shield damage
                if ship.shield_regen_ticks > 0:
                    ship.shield_regen_ticks -= 1
                cfg = SHIELDS["regen"]
                if ship.shield_regen_ticks <= 0 and ship.shield_hp < cfg["strength"]:
                    ship.shield_hp = min(cfg["strength"],
                                         ship.shield_hp + cfg["strength"] / cfg["time_to_full"] * dt)
                continue
            if ship.shield == "motion":
                # passive shield: effective only while the ship is actively moving
                ship.shield_phase = "active" if ship.speed > 0.5 else "ready"
                continue
            if ship.cerberus_type:
                continue  # cerberus shields (e.g. Phoenix ally shield) are permanent
            if ship.shield_phase == "ready":
                continue
            ship.shield_cd_ticks -= 1
            if ship.shield_cd_ticks <= 0:
                ship.shield_phase = "ready"
                ship.shield_ticks = 0
                ship.shield_impulse_ticks = 0
                ship.shield_cd_ticks = 0
                ship.speed_mult = 1.0
                continue
            if ship.shield_phase == "impulse":
                ship.shield_ticks -= 1
                ship.shield_impulse_ticks -= 1
                if ship.shield_impulse_ticks <= 0 or (not ship.waypoints and ship.speed <= 0.5):
                    # impulse phase ends (boost done, or fully stopped / parked at an asteroid)
                    ship.shield_phase = "active"
                    ship.speed_mult = 1.0
                    if ship.shield_ticks <= 0:
                        ship.shield_phase = "cooling"
                else:
                    cfg = SHIELDS[ship.shield]
                    foes = [
                        s for s in self.ships.values()
                        if s.alive and s.team != ship.team
                        and _dist(ship.x, ship.y, s.x, s.y) <= cfg["impulse_range"]
                    ]
                    dmg = self._reduce_aoe(ship.x, ship.y, ship.team,
                                           cfg["impulse_dps"] * dt)
                    for f in foes:
                        self._apply_damage(f, dmg)
                    # the impulse aura also damages hostile missiles in range
                    for ms in list(self.missiles):
                        if (self._missile_team(ms) != ship.team
                                and _dist(ship.x, ship.y, ms.x, ms.y) <= cfg["impulse_range"]):
                            mteam = self._missile_team(ms)
                            admg = dmg
                            if mteam is not None:
                                admg = self._ally_absorb(mteam, ms.x, ms.y, admg)
                            ms.hp -= admg
                            if ms.hp <= 0:
                                if ms in self.missiles:
                                    self.missiles.remove(ms)
                                self._destroy_missile(ms, ship)
                    if self.tick % 10 == 0:
                        self.events.append({"kind": "pulse", "from": ship.id,
                                            "x": ship.x, "y": ship.y,
                                            "range": cfg["impulse_range"]})
            elif ship.shield_phase == "active":
                ship.shield_ticks -= 1
                if ship.shield_ticks <= 0:
                    ship.shield_phase = "cooling"

    def activate_module(self, ship_id: str, module: str) -> bool:
        """Activate an equipped combat module; cooldown starts at activation."""
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or module not in ship.combat_modules:
            return False
        cfg = COMBAT_MODULES[module]
        if module == "emp":
            if ship.emp_cd_ticks > 0:
                return False
            ship.emp_cd_ticks = round(cfg["recharge"] / TICK_DT)
            r = cfg["range"]
            ticks = round(cfg["duration"] / TICK_DT)
            for f in self.ships.values():
                if f.alive and f.team != ship.team and _dist(ship.x, ship.y, f.x, f.y) <= r:
                    f.emp_ticks = ticks
            for ms in self.missiles:
                if self._missile_team(ms) != ship.team and _dist(ship.x, ship.y, ms.x, ms.y) <= r:
                    ms.emp_ticks = ticks
            self.events.append({"kind": "emp", "from": ship.id,
                                "x": ship.x, "y": ship.y, "range": r})
            return True
        if module == "fortify":
            if ship.fortify_cd_ticks > 0:
                return False
            ship.fortify_cd_ticks = round(cfg["recharge"] / TICK_DT)
            ship.fortify_ticks = round(cfg["duration"] / TICK_DT)
            self._recompute_damage_mult(ship)
            return True
        if module == "teleport":
            if ship.teleport_phase != "ready":
                return False
            ship.teleport_phase = "picking"  # choose a belt first; no prep/cd yet
            ship.teleport_target = None
            return True
        if module == "amplifier":
            if ship.amplifier_cd_ticks > 0:
                return False
            ship.amplifier_cd_ticks = round(cfg["recharge"] / TICK_DT)
            ship.amplifier_ticks = round(cfg["duration"] / TICK_DT)
            self.events.append({"kind": "amplifier", "from": ship.id,
                                "x": ship.x, "y": ship.y, "range": cfg["range"]})
            self._recompute_damage_mult(ship)
            return True
        if module == "barrier":
            if ship.barrier_cd_ticks > 0:
                return False
            ship.barrier_cd_ticks = round(cfg["recharge"] / TICK_DT)
            ship.barrier_ticks = round(cfg["duration"] / TICK_DT)
            return True
        if module == "bond":
            if ship.bond_phase != "ready":
                return False
            ship.bond_phase = "picking"
            ship.bond_target_id = None
            return True
        if module == "delta_rocket":
            if ship.delta_cd_ticks > 0 or ship.rocket_phase == "aiming":
                return False
            ship.rocket_phase = "aiming"
            ship.rocket_module = "delta_rocket"
            return True
        if module == "omega_rocket":
            if ship.omega_cd_ticks > 0 or ship.rocket_phase == "aiming":
                return False
            ship.rocket_phase = "aiming"
            ship.rocket_module = "omega_rocket"
            return True
        if module == "suspend":
            if ship.suspend_cd_ticks > 0:
                return False
            ship.suspend_cd_ticks = round(cfg["recharge"] / TICK_DT)
            ship.suspend_ticks = round(cfg["duration"] / TICK_DT)
            return True
        if module == "remote_bomb":
            if ship.bomb_cd_ticks > 0:
                return False
            ship.bomb_cd_ticks = round(cfg["recharge"] / TICK_DT)
            self._place_bomb(ship)
            return True
        if module == "destiny":
            if ship.destiny_phase != "ready":
                return False
            if not self._destiny_can_activate(ship):
                return False
            ship.destiny_phase = "prep"
            ship.destiny_ticks = round(cfg["prep"] / TICK_DT)
            ship.destiny_cd_ticks = round(cfg["recharge"] / TICK_DT)
            ship.waypoints = []
            ship.speed = 0.0
            # A bond cannot hold a ship through a teleport-class wind-up.
            self._break_bonds(ship)
            return True
        if module == "leap":
            if ship.leap_phase != "ready":
                return False
            target = self._leap_target(ship)
            if target is None:
                return False  # no friendly unit engaged in combat / no landing belt
            ship.leap_phase = "prep"
            ship.leap_ticks = round(cfg["prep"] / TICK_DT)
            ship.leap_cd_ticks = round(cfg["recharge"] / TICK_DT)
            ship.leap_target = target
            ship.waypoints = []
            ship.speed = 0.0
            self.events.append({"kind": "leap_prep", "from": ship.id,
                                "x": round(target[0], 1), "y": round(target[1], 1)})
            return True
        return False

    def _destiny_can_activate(self, ship: Ship) -> bool:
        sec = self._sector_of(ship.x, ship.y)
        if sec is None:
            return False
        foes = [s for s in self.ships.values()
                if s.alive and s.team != ship.team
                and self._sector_of(s.x, s.y) == sec]
        if not foes:
            return False
        neighbors = self._adjacent_sectors(sec[0], sec[1])
        return any(not b.get("hidden") and self._belt_sector(b) in neighbors
                   for b in self.belts)

    def _do_destiny(self, ship: Ship) -> None:
        ship.destiny_phase = "cooldown"
        cfg = COMBAT_MODULES["destiny"]
        dmg = self._reduce_aoe(ship.x, ship.y, ship.team, cfg["damage"])
        self.events.append({"kind": "destiny", "from": ship.id,
                            "x": ship.x, "y": ship.y, "range": cfg["range"]})
        for f in self.ships.values():
            if f.alive and f.team != ship.team and _dist(ship.x, ship.y, f.x, f.y) <= cfg["range"]:
                self._apply_damage(f, dmg)
        sec = ship.cerberus_sector if ship.cerberus_type else self._sector_of(ship.x, ship.y)
        neighbors = self._adjacent_sectors(sec[0], sec[1]) if sec else set()
        belts = [b for b in self.belts if not b.get("hidden")
                 and self._belt_sector(b) in neighbors]
        rng = self._rng or random
        if belts:
            b = rng.choice(belts)
            self._land_at(ship, b["x"], b["y"])

    def _do_vengeance(self, ship: Ship) -> None:
        ship.vengeance_phase = "cooldown"
        ship.vengeance_cd_ticks = round(COMBAT_MODULES["vengeance"]["recharge"] / TICK_DT)
        cfg = COMBAT_MODULES["vengeance"]
        dmg = self._reduce_aoe(ship.x, ship.y, ship.team, cfg["damage"])
        self.events.append({"kind": "vengeance", "from": ship.id,
                            "x": ship.x, "y": ship.y, "range": cfg["range"]})
        for f in self.ships.values():
            if f.alive and f.team != ship.team and _dist(ship.x, ship.y, f.x, f.y) <= cfg["range"]:
                self._apply_damage(f, dmg)

    def set_bond_target(self, ship_id: str, target_id: str) -> bool:
        ship = self.ships.get(ship_id)
        tgt = self.ships.get(target_id)
        if ship is None or tgt is None or not ship.alive or not tgt.alive:
            return False
        if ship.bond_phase != "picking":
            return False
        if tgt.team == ship.team or _dist(ship.x, ship.y, tgt.x, tgt.y) > COMBAT_MODULES["bond"]["range"]:
            return False
        if self._is_teleport_class_prep(tgt):
            return False
        # using Bond on the original ship breaks that link (break-free)
        if tgt.bond_phase == "active" and tgt.bond_target_id == ship.id:
            tgt.bond_phase = "cooldown"
            tgt.bond_target_id = None
        ship.bond_phase = "active"
        ship.bond_target_id = target_id
        ship.bond_ticks = round(COMBAT_MODULES["bond"]["duration"] / TICK_DT)
        ship.bond_cd_ticks = round(COMBAT_MODULES["bond"]["recharge"] / TICK_DT)
        ship.bond_offset = (tgt.x - ship.x, tgt.y - ship.y)
        return True

    def cancel_bond(self, ship_id: str) -> bool:
        ship = self.ships.get(ship_id)
        if ship is None or ship.bond_phase != "picking":
            return False
        ship.bond_phase = "ready"
        return True

    def _launch_rocket(self, ship: Ship, module: str, x: float, y: float) -> None:
        rcfg = COMBAT_MODULES[module]["rocket"]
        variant = self._combat_module_variant(ship, module)
        hp = rcfg["hp"] * self._rocket_hp_multiplier(ship)
        self._missile_id += 1
        self.missiles.append(Missile(
            id=self._missile_id, from_id=ship.id,
            x=ship.x, y=ship.y, dest_x=x, dest_y=y,
            weapon=module,
            speed=rcfg["speed"] * self._projectile_speed_multiplier(ship),
            damage=rcfg["damage"], blast=rcfg["blast"], hp=hp,
            max_hp=hp,
            suppression_damage=rcfg.get("suppression_damage", 0.0),
            suppression_blast=rcfg.get("suppression_blast", 0.0),
            variant=variant,
        ))
        self.events.append({"kind": "missile_launch", "from": ship.id, "to": "", "weapon": module})

    def _place_bomb(self, ship: Ship) -> None:
        bcfg = COMBAT_MODULES["remote_bomb"]["bomb"]
        self._missile_id += 1
        self.missiles.append(Missile(
            id=self._missile_id, from_id=ship.id,
            x=ship.x, y=ship.y, dest_x=ship.x, dest_y=ship.y,
            weapon="remote_bomb",
            speed=0.0, damage=bcfg["damage"], blast=bcfg["blast"], hp=bcfg["hp"],
            max_hp=bcfg["hp"],
            suppression_damage=bcfg["suppression_damage"],
            suppression_blast=bcfg["suppression_blast"],
            is_bomb=True, bomb_trigger_ticks=0,
        ))
        self.events.append({"kind": "missile_launch", "from": ship.id, "to": "", "weapon": "remote_bomb"})

    def set_rocket_target(self, ship_id: str, x: float, y: float) -> bool:
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or ship.rocket_phase != "aiming":
            return False
        module = ship.rocket_module
        if module not in ("delta_rocket", "omega_rocket"):
            return False
        if (module == "omega_rocket"
                and _dist(ship.x, ship.y, x, y) > COMBAT_MODULES["omega_rocket"]["range"]):
            return False
        self._launch_rocket(ship, module, x, y)
        cd = round(COMBAT_MODULES[module]["recharge"] / TICK_DT)
        if module == "delta_rocket":
            ship.delta_cd_ticks = cd
        else:
            ship.omega_cd_ticks = cd
        ship.rocket_phase = "ready"
        ship.rocket_module = ""
        return True

    def set_delta_waypoint(self, ship_id: str, missile_id: int,
                           x: float, y: float) -> bool:
        """Attach the one-time second waypoint while a Delta is on leg one."""
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive:
            return False
        for ms in self.missiles:
            if (ms.id != missile_id or ms.from_id != ship_id
                    or ms.weapon != "delta_rocket" or ms.delta_leg != 0
                    or ms.additional_waypoint is not None):
                continue
            bounds = map_bounds()
            ms.additional_waypoint = (
                _clamp(x, bounds["min_x"], bounds["max_x"]),
                _clamp(y, bounds["min_y"], bounds["max_y"]),
            )
            return True
        return False

    def cancel_rocket(self, ship_id: str) -> bool:
        ship = self.ships.get(ship_id)
        if ship is None or ship.rocket_phase != "aiming":
            return False
        ship.rocket_phase = "ready"
        ship.rocket_module = ""
        return True

    def cancel_destiny(self, ship_id: str) -> bool:
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or ship.destiny_phase != "prep":
            return False
        ship.destiny_phase = "ready"
        ship.destiny_ticks = 0
        ship.destiny_cd_ticks = 0
        return True

    def set_teleport_target(self, ship_id: str, x: float, y: float) -> bool:
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or ship.teleport_phase != "picking":
            return False
        if _dist(ship.x, ship.y, x, y) > COMBAT_MODULES["teleport"]["range"]:
            return False
        ship.teleport_phase = "prep"
        ship.teleport_ticks = round(COMBAT_MODULES["teleport"]["prep"] / TICK_DT)
        ship.teleport_cd_ticks = round(COMBAT_MODULES["teleport"]["recharge"] / TICK_DT)
        ship.teleport_target = (x, y)
        ship.waypoints = []  # the old route becomes invalid
        ship.speed = 0.0
        # Break an existing bond as soon as the wind-up starts, not only when
        # the ship finally lands.
        self._break_bonds(ship)
        return True

    def cancel_teleport(self, ship_id: str) -> bool:
        """Cancel picking/prep without consuming the cooldown."""
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or ship.teleport_phase not in ("picking", "prep"):
            return False
        ship.teleport_phase = "ready"
        ship.teleport_ticks = 0
        ship.teleport_cd_ticks = 0
        ship.teleport_target = None
        return True

    def activate_shield(self, ship_id: str) -> bool:
        """Player-activated shield; cooldown starts counting from activation."""
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or ship.shield not in SHIELDS:
            return False
        if ship.shield_disabled_ticks > 0:
            return False
        if ship.shield in ("regen", "motion"):
            return False  # passive shields: always active, no activation
        if ship.shield_phase != "ready":
            return False
        cfg = SHIELDS[ship.shield]
        if ship.shield == "impulse" and ship.speed <= 0.5:
            return False  # impulse shield can only be activated while moving
        ship.shield_phase = "impulse" if ship.shield == "impulse" else "active"
        ship.shield_ticks = round(cfg["duration"] / TICK_DT)
        ship.shield_cd_ticks = round(cfg["recharge"] / TICK_DT)
        ship.shield_hp = cfg.get("strength", 0.0)
        aura_duration = float(self._shield_variant_effect(ship).get("aura_duration", 0.0))
        if aura_duration > 0:
            ship.omega_dark_aura_ticks = round(aura_duration / TICK_DT)
        if ship.shield == "impulse":
            ship.shield_impulse_ticks = round(cfg["impulse_seconds"] / TICK_DT)
            ship.speed_mult = cfg.get("speed_boost", 1.0)
        return True

    def activate_weapon(self, ship_id: str) -> bool:
        """Activate the equipped weapon variant; cooldown starts immediately."""
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or ship.weapon_effect_phase != "ready":
            return False
        activation = self._weapon_activation(ship)
        if not activation:
            return False
        ship.weapon_effect_phase = "active"
        ship.weapon_effect_ticks = round(float(activation["duration"]) / TICK_DT)
        ship.weapon_effect_cd_ticks = round(float(activation["cooldown"]) / TICK_DT)
        return True

    def toggle_chain_mode(self, ship_id: str) -> bool:
        """Flip a chain ray between attack and support mode."""
        ship = self.ships.get(ship_id)
        if ship is None or not ship.alive or ship.weapon != "chain_ray":
            return False
        ship.chain_mode = "support" if ship.chain_mode == "attack" else "attack"
        ship.target_id = None
        ship.switch_ticks = 0
        return True

    def _resolve_deaths(self) -> None:
        dead = [ship for ship in self.ships.values() if ship.alive and ship.hp <= 0]
        for ship in dead:
            ship.alive = False
            ship.waypoints = []
            ship.target_id = None
            if ship.drone_type:
                if ship.drone_type == "repair":
                    self._drone_repair(ship, base=False)  # destroyed early: higher heal
                self.events.append({"kind": "drone_destroyed", "id": ship.id,
                                    "type": ship.drone_type,
                                    "x": round(ship.x, 1), "y": round(ship.y, 1)})
                self._unpark_ship(ship)
                self.ships.pop(ship.id, None)
                continue
            self._unpark_ship(ship)
            self._death_counter += 1
            ship.death_order = self._death_counter
            if ship.cerberus_type == "phoenix":
                self._spawn_phoenix_sentinels(ship)

    def _spawn_phoenix_sentinels(self, ship: Ship) -> None:
        """Phoenix spawns 3 Sentinels (30-60 AU around) when destroyed."""
        rng = self._rng or random
        home = ship.cerberus_sector or (0, 0)
        for _ in range(3):
            ang = rng.uniform(0.0, 2.0 * math.pi)
            rad = rng.uniform(30.0, 60.0)
            x = ship.x + math.cos(ang) * rad
            y = ship.y + math.sin(ang) * rad
            self._add_cerberus("sentinel", x, y, home[0], home[1], exact=True)

    def _apply_circle(self) -> None:
        """Shrink the circle when due; kill ships and hide belts outside it.

        Shrinks 1-10 reduce by CIRCLE_SHRINK_AMOUNT (10th lands exactly on 60 AU);
        the 11th shrink removes all remaining area (radius 0).
        """
        while self.elapsed >= self.circle_next_shrink_at and self.circle_shrinks_done < 11:
            self.circle_shrinks_done += 1
            if self.circle_shrinks_done == 11:
                self.circle_radius = 0.0  # removes everything
                self.circle_next_shrink_at += CIRCLE_SHRINK_INTERVAL
                continue
            self.circle_radius = self.circle_next_radius
            if self.circle_shrinks_done == 10:
                self.circle_radius = CIRCLE_MIN_RADIUS  # exactly 60 AU
                self.circle_next_radius = 0.0
            else:
                self.circle_next_radius = max(CIRCLE_MIN_RADIUS, self.circle_next_radius - CIRCLE_SHRINK_AMOUNT)
            self.circle_next_shrink_at += CIRCLE_SHRINK_INTERVAL
        cx, cy = CIRCLE_CENTER
        for belt in self.belts:
            if not belt.get("hidden") and math.hypot(belt["x"] - cx, belt["y"] - cy) > self.circle_radius:
                belt["hidden"] = True
        for ship in self.ships.values():
            if ship.alive and math.hypot(ship.x - cx, ship.y - cy) > self.circle_radius:
                ship.hp = 0.0

    def _check_end(self) -> None:
        alive = [s for s in self.ships.values() if s.alive and s.player_id != 0]
        if self.elapsed >= MATCH_SECONDS or len(alive) <= 1:
            self.over = True
            self.ranking = self._compute_ranking(alive)

    def _compute_ranking(self, alive: List[Ship]) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        for s in alive:
            result.append({
                "id": s.id, "player_id": s.player_id, "name": s.name,
                "weapon": s.weapon, "weapon_variant": s.weapon_variant,
                "alive": True, "rank": 1, "hp": round(s.hp, 1),
            })
        dead = sorted(
            (s for s in self.ships.values() if not s.alive and s.player_id != 0),
            key=lambda s: -(s.death_order or 0),
        )
        rank = 1
        for s in dead:
            rank += 1
            result.append({
                "id": s.id, "player_id": s.player_id, "name": s.name,
                "weapon": s.weapon, "weapon_variant": s.weapon_variant,
                "alive": False, "rank": rank, "hp": 0.0,
            })
        return result

    # ---------- output ----------

    def map_info(self) -> Dict[str, Any]:
        sectors = [
            {"q": q, "r": r, "x": round(cx, 1), "y": round(cy, 1)}
            for q, r, _k in sector_centers()
            for cx, cy in [hex_center(q, r)]
        ]
        return {
            "edge": HEX_EDGE,
            "rings": HEX_RINGS,
            "sectors": sectors,
            "belts": self.belts,
            **map_bounds(),
        }

    def snapshot(self) -> Dict[str, Any]:
        ships = []
        for s in self.ships.values():
            shield_bypass, shield_bypass_ticks = self._dark_omega_effect_on(s)
            ships.append({
                "id": s.id,
                "player_id": s.player_id,
                "name": s.name,
                "color": s.color,
                "x": round(s.x, 1),
                "y": round(s.y, 1),
                "heading": round(s.heading, 4),
                "hp": round(s.hp, 1),
                "max_hp": s.max_hp,
                "weapon": s.weapon,
                "weapon_variant": s.weapon_variant,
                "alive": s.alive,
                "target_id": s.target_id,
                "targets": self._current_targets(s),
                "laser_ramp": round(s.laser_ramp, 2),
                "weapon_effect_phase": s.weapon_effect_phase,
                "weapon_effect_ticks": round(s.weapon_effect_ticks * TICK_DT, 1),
                "weapon_effect_cd": round(s.weapon_effect_cd_ticks * TICK_DT, 1),
                "fire_ticks": s.fire_ticks,
                "shield": s.shield,
                "shield_variant": s.shield_variant,
                "shield_phase": s.shield_phase,
                "shield_timer": round(
                    (s.shield_impulse_ticks if s.shield_phase == "impulse"
                     else s.shield_ticks if s.shield_phase == "active"
                     else s.shield_cd_ticks if s.shield_phase == "cooling" else 0) * TICK_DT, 1
                ),
                "shield_hp": round(s.shield_hp, 1),
                "shield_regen_ticks": round(s.shield_regen_ticks * TICK_DT, 1),
                "shield_disabled_ticks": round(s.shield_disabled_ticks * TICK_DT, 1),
                "shield_bypass_pct": round(shield_bypass * 100.0, 1),
                "shield_bypass_ticks": shield_bypass_ticks,
                "omega_dark_aura_ticks": round(s.omega_dark_aura_ticks * TICK_DT, 1),
                "dual_ramps": [round(v, 2) for v in s.dual_ramps],
                "damage_mult": s.damage_mult,
                "combat_modules": s.combat_modules,
                "combat_module_variants": s.combat_module_variants,
                "emp_ticks": s.emp_ticks,
                "emp_cd": round(s.emp_cd_ticks * TICK_DT, 1),
                "fortify_ticks": round(s.fortify_ticks * TICK_DT, 1),
                "fortify_cd": round(s.fortify_cd_ticks * TICK_DT, 1),
                "teleport_phase": s.teleport_phase,
                "teleport_ticks": round(s.teleport_ticks * TICK_DT, 1),
                "teleport_cd": round(s.teleport_cd_ticks * TICK_DT, 1),
                "teleport_target": list(s.teleport_target) if s.teleport_target else None,
                "amplifier_ticks": round(s.amplifier_ticks * TICK_DT, 1),
                "amplifier_cd": round(s.amplifier_cd_ticks * TICK_DT, 1),
                "destiny_phase": s.destiny_phase,
                "destiny_ticks": round(s.destiny_ticks * TICK_DT, 1),
                "destiny_cd": round(s.destiny_cd_ticks * TICK_DT, 1),
                "barrier_ticks": round(s.barrier_ticks * TICK_DT, 1),
                "barrier_cd": round(s.barrier_cd_ticks * TICK_DT, 1),
                "vengeance_phase": s.vengeance_phase,
                "vengeance_ticks": round(s.vengeance_ticks * TICK_DT, 1),
                "vengeance_cd": round(s.vengeance_cd_ticks * TICK_DT, 1),
                "bond_phase": s.bond_phase,
                "bond_target_id": s.bond_target_id,
                "bond_ticks": round(s.bond_ticks * TICK_DT, 1),
                "bond_cd": round(s.bond_cd_ticks * TICK_DT, 1),
                "rocket_phase": s.rocket_phase,
                "rocket_module": s.rocket_module,
                "delta_cd": round(s.delta_cd_ticks * TICK_DT, 1),
                "omega_cd": round(s.omega_cd_ticks * TICK_DT, 1),
                "suspend_ticks": round(s.suspend_ticks * TICK_DT, 1),
                "suspend_cd": round(s.suspend_cd_ticks * TICK_DT, 1),
                "bomb_cd": round(s.bomb_cd_ticks * TICK_DT, 1),
                "chain_mode": s.chain_mode,
                "chain_links": s.chain_links,
                "chain_linked_to": s.chain_linked_to,
                "cerberus_type": s.cerberus_type,
                "cerberus_sector": list(s.cerberus_sector) if s.cerberus_sector else None,
                "drone_type": s.drone_type,
                "drone_owner": s.drone_owner,
                "drone_modules": s.drone_modules,
                "drone_module_variants": s.drone_module_variants,
                "drone_cds": {k: round(v * TICK_DT, 1) for k, v in s.drone_cds.items()},
                "drone_lifetime": round(s.drone_lifetime_ticks * TICK_DT, 1),
                "drone_setup": round(s.drone_setup_ticks * TICK_DT, 1),
                "leap_phase": s.leap_phase,
                "leap_ticks": round(s.leap_ticks * TICK_DT, 1),
                "leap_cd": round(s.leap_cd_ticks * TICK_DT, 1),
                "leap_target": list(s.leap_target) if s.leap_target else None,
                "waypoints": [[round(px, 1), round(py, 1)] for px, py in s.waypoints],
                "pending_dest": [round(s.pending_dest[0], 1), round(s.pending_dest[1], 1)] if s.pending_dest else None,
            })
        events = self.events
        self.events = []
        return {
            "tick": self.tick,
            "t": round(self.elapsed, 2),
            "remaining": sum(1 for s in self.ships.values() if s.alive and s.player_id != 0),
            "time_left": round(max(0.0, MATCH_SECONDS - self.elapsed), 2),
            "ships": ships,
            "events": events,
            "missiles": [
                {"id": ms.id, "from": ms.from_id,
                 "x": round(ms.x, 1), "y": round(ms.y, 1),
                 "dest_x": round(ms.dest_x, 1), "dest_y": round(ms.dest_y, 1),
                 "weapon": ms.weapon,
                 "variant": ms.variant,
                 "area_heal_total": round(ms.area_heal_total, 1),
                 "speed": round(ms.speed, 1),
                 "damage": round(ms.damage, 1),
                 "delta_leg": ms.delta_leg,
                 "additional_waypoint": (
                     [round(ms.additional_waypoint[0], 1),
                      round(ms.additional_waypoint[1], 1)]
                     if ms.additional_waypoint else None),
                 "can_set_delta_waypoint": (
                     ms.weapon == "delta_rocket" and ms.delta_leg == 0
                     and ms.additional_waypoint is None),
                 "hp": round(ms.hp, 1), "max_hp": ms.max_hp,
                 "emp_ticks": ms.emp_ticks,
                 "is_bomb": ms.is_bomb,
                 "bomb_trigger_ticks": ms.bomb_trigger_ticks,
                 "target_id": ms.target_id,
                 "shield_disable_ticks": round(ms.shield_disable_ticks * TICK_DT, 1)}
                for ms in self.missiles
            ],
            "circle": {
                "x": CIRCLE_CENTER[0],
                "y": CIRCLE_CENTER[1],
                "radius": round(self.circle_radius, 1),
                "next_radius": round(self.circle_next_radius, 1),
                "next_shrink_at": round(self.circle_next_shrink_at, 2),
                "interval": CIRCLE_SHRINK_INTERVAL,
            },
            "hidden_belt_ids": [b["id"] for b in self.belts if b.get("hidden")],
        }
