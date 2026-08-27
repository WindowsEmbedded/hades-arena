"""读取用户在大厅导出的 AI 模组配置（默认 ai/loadout.json）。

文件缺失或非法时回退内置默认配装。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent.parent

# 合法取值集合（与服务器一致）
WEAPONS = {"battery", "mass_battery", "laser", "barrage", "dual_laser", "pulse",
           "dart_launcher", "rocket_launcher", "chain_ray"}
SHIELDS = {"alpha", "impulse", "regen", "omega", "motion", "blast", "ally"}
COMBAT_MODULES = {"emp", "solitude", "fortify", "teleport", "amplifier", "destiny",
                  "barrier", "vengeance", "bond", "delta_rocket", "omega_rocket",
                  "suspend", "remote_bomb", "leap"}
DRONE_MODULES = {"repair", "decoy", "rocket", "chain_ray_turret", "laser_turret",
                 "drone_squad", "delta_drones", "cerb_drone"}

DEFAULT_LOADOUT: Dict[str, Any] = {
    "weapon": "battery",
    "shield": "alpha",
    "combat_modules": ["teleport", "emp", "suspend", ""],
    "drone_modules": ["repair", ""],
}


def validate_loadout(data: Any) -> Dict[str, Any]:
    """校验并规范化配置：武器/护盾合法、战斗模组<=4、无人机<=2、去空去重。"""
    if not isinstance(data, dict):
        return dict(DEFAULT_LOADOUT)
    weapon = data.get("weapon") if data.get("weapon") in WEAPONS else DEFAULT_LOADOUT["weapon"]
    shield = data.get("shield") if data.get("shield") in SHIELDS else DEFAULT_LOADOUT["shield"]
    combat = [m for m in (data.get("combat_modules") or []) if m in COMBAT_MODULES]
    seen = set()
    combat = [m for m in combat if not (m in seen or seen.add(m))]
    combat = (combat + [""] * 4)[:4]
    drones = [m for m in (data.get("drone_modules") or []) if m in DRONE_MODULES]
    seen = set()
    drones = [m for m in drones if not (m in seen or seen.add(m))]
    drones = (drones + [""] * 2)[:2]
    return {"weapon": weapon, "shield": shield,
            "combat_modules": combat, "drone_modules": drones}


def load_loadout(path: Optional[str] = None) -> Dict[str, Any]:
    """读取配置文件；path 为空时默认 ai/loadout.json，缺失/非法回退默认配装。"""
    p = Path(path) if path else ROOT / "ai" / "loadout.json"
    if not p.is_file():
        return dict(DEFAULT_LOADOUT)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return dict(DEFAULT_LOADOUT)
    return validate_loadout(data)
