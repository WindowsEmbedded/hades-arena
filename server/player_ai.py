"""Server-side Blue Star player AI.

The controller uses only the same authoritative actions available to human
players. It never writes health, shield or position fields directly.
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

import game


DECISION_SECONDS = {
    "very_low": 2.0,
    "low": 1.0,
    "mid": 0.5,
    "high": 0.2,
    "off": 0.2,
}


class AIController:
    def __init__(self, g: game.Game, ship_id: Optional[str],
                 difficulty: str = "high") -> None:
        self.g = g
        self.ship_id = ship_id
        self.difficulty = difficulty if difficulty in DECISION_SECONDS else "high"
        self.rng = random.Random(f"{g.tick}:{ship_id}:{self.difficulty}")
        self.decision_ticks = 0
        self.focus_target_id: Optional[str] = None
        self.last_destination: Optional[Tuple[float, float]] = None

    @property
    def ship(self) -> Optional[game.Ship]:
        return self.g.ships.get(self.ship_id) if self.ship_id else None

    def step(self) -> None:
        if self.decision_ticks > 0:
            self.decision_ticks -= 1
            return
        interval = DECISION_SECONDS.get(self.difficulty, 0.2)
        self.decision_ticks = max(1, round(interval / game.TICK_DT))
        self._decide()

    def _decide(self) -> None:
        ship = self.ship
        if ship is None or not ship.alive or self.g.over:
            return
        enemies = self._enemy_ships(ship)
        focus = self._choose_focus(ship, enemies)
        self.focus_target_id = focus.id if focus else None
        safe_belts = self._safe_belts()
        self._use_shield(ship, enemies)
        self._set_delta_second_waypoint(ship, focus)
        self._use_drone(ship, focus)
        self._use_combat_module(ship, enemies, focus, safe_belts)
        self._move(ship, focus, safe_belts)

    def _enemy_ships(self, ship: game.Ship) -> List[game.Ship]:
        return [
            other for other in self.g.ships.values()
            if (other.alive and other.team != ship.team
                and other.id != ship.id and not other.drone_type)
        ]

    def _weapon_range(self, ship: game.Ship) -> float:
        cfg = self.g._weapon_config(ship) if ship.weapon in game.WEAPONS else {}
        return float(cfg.get("range", 120.0) or 120.0)

    def _weapon_min_range(self, ship: game.Ship) -> float:
        cfg = self.g._weapon_config(ship) if ship.weapon in game.WEAPONS else {}
        return float(cfg.get("min_range", 0.0))

    def _choose_focus(self, ship: game.Ship,
                      enemies: List[game.Ship]) -> Optional[game.Ship]:
        if not enemies:
            return None
        weapon_range = self._weapon_range(ship)
        best: Optional[game.Ship] = None
        best_score = -1e30
        for enemy in enemies:
            distance = math.hypot(enemy.x - ship.x, enemy.y - ship.y)
            hp_ratio = max(0.0, enemy.hp / max(1.0, enemy.max_hp))
            threat = 0.65 if enemy.target_id == ship.id else 0.0
            if enemy.drone_type:
                threat += 0.1
            score = (
                1.8 * (1.0 - hp_ratio)
                - 0.35 * distance / max(1.0, weapon_range)
                + threat
            )
            if score > best_score:
                best, best_score = enemy, score
        return best

    def _safe_belts(self) -> List[Dict[str, Any]]:
        safe = []
        for belt in self.g.belts:
            if belt.get("hidden"):
                continue
            from_center = math.hypot(belt["x"], belt["y"])
            if from_center > max(0.0, self.g.circle_next_radius - 12.0):
                continue
            safe.append(belt)
        return safe

    @staticmethod
    def _predicted_position(target: game.Ship) -> Tuple[float, float]:
        if target.waypoints:
            return target.waypoints[-1]
        if target.parked_at is not None:
            return target.parked_at
        return target.x, target.y

    def _preferred_distance(self, ship: game.Ship, hp_ratio: float) -> float:
        weapon_range = self._weapon_range(ship)
        min_range = self._weapon_min_range(ship)
        if hp_ratio < 0.35:
            return weapon_range * 1.15
        if min_range > 0:
            return min_range + (weapon_range - min_range) * 0.55
        return weapon_range * 0.78

    def _choose_belt(self, ship: game.Ship, focus: Optional[game.Ship],
                     safe_belts: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not safe_belts:
            return None
        desired = self._preferred_distance(ship, ship.hp / max(1.0, ship.max_hp))
        target_xy = self._predicted_position(focus) if focus else (0.0, 0.0)
        best = None
        best_score = 1e30
        for belt in safe_belts:
            path = math.hypot(belt["x"] - ship.x, belt["y"] - ship.y)
            distance = math.hypot(belt["x"] - target_xy[0], belt["y"] - target_xy[1])
            score = abs(distance - desired) + path * 0.12
            if self.g._sector_of(belt["x"], belt["y"]) == (0, 0):
                score += 240.0
            # Separate from other idle ships enough to avoid exact overlap.
            for other in self.g.ships.values():
                if (other.alive and other.id != ship.id and other.player_id != 0
                        and other.waypoints == [] and other.parked_at is None):
                    if math.hypot(other.x - belt["x"], other.y - belt["y"]) < 20.0:
                        score += 25.0
            if score < best_score:
                best, best_score = belt, score
        return best

    def _move(self, ship: game.Ship, focus: Optional[game.Ship],
              safe_belts: List[Dict[str, Any]]) -> None:
        belt = self._choose_belt(ship, focus, safe_belts)
        if belt is None:
            return
        target = (belt["x"], belt["y"])
        if ship.waypoints and ship.waypoints[-1] == target:
            return
        if (not ship.waypoints and ship.parked_at is not None
                and math.hypot(ship.parked_at[0] - target[0],
                               ship.parked_at[1] - target[1]) < 1.0):
            return
        current_goal = ship.waypoints[-1] if ship.waypoints else None
        current_safe = True
        if current_goal:
            current_safe = (
                math.hypot(*current_goal) <= max(0.0, self.g.circle_next_radius - 6.0)
                and self.g._sector_of(*current_goal) != (0, 0)
            )
        if ship.waypoints and current_safe:
            return
        route = [*ship.waypoints, target] if ship.waypoints else [target]
        if self.g.apply_cmd(ship.id, route):
            self.last_destination = target

    def _enemies_near(self, ship: game.Ship, radius: float) -> List[game.Ship]:
        return [
            other for other in self._enemy_ships(ship)
            if math.hypot(other.x - ship.x, other.y - ship.y) <= radius
        ]

    def _use_shield(self, ship: game.Ship, enemies: List[game.Ship]) -> None:
        if ship.shield in ("none", "regen", "motion") and ship.shield != "motion":
            return
        weapon_range = self._weapon_range(ship)
        threatened = bool(self._enemies_near(ship, weapon_range * 1.3))
        allies_near = any(
            other.alive and other.team == ship.team and other.id != ship.id
            for other in self.g.ships.values()
        )
        if ship.shield == "motion":
            if ship.speed <= 0.5:
                return
        elif ship.shield == "ally":
            if not allies_near and not threatened:
                return
        elif not threatened and ship.hp / max(1.0, ship.max_hp) > 0.72:
            return
        self.g.activate_shield(ship.id)

    def _set_delta_second_waypoint(self, ship: game.Ship,
                                   focus: Optional[game.Ship]) -> None:
        missile = next((
            ms for ms in self.g.missiles
            if (ms.from_id == ship.id and ms.weapon == "delta_rocket"
                and ms.delta_leg == 0 and ms.additional_waypoint is None)
        ), None)
        if missile is None or focus is None:
            return
        tx, ty = self._predicted_position(focus)
        self.g.set_delta_waypoint(ship.id, missile.id, tx, ty)

    def _ready_module(self, ship: game.Ship, module: str) -> bool:
        if module == "teleport":
            return ship.teleport_phase == "ready"
        if module == "destiny":
            return ship.destiny_phase == "ready"
        if module == "bond":
            return ship.bond_phase == "ready"
        if module == "delta_rocket":
            return ship.delta_cd_ticks <= 0 and ship.rocket_phase != "aiming"
        if module == "omega_rocket":
            return ship.omega_cd_ticks <= 0 and ship.rocket_phase != "aiming"
        if module == "leap":
            return ship.leap_phase == "ready"
        cooldown_fields = {
            "emp": "emp_cd_ticks", "fortify": "fortify_cd_ticks",
            "amplifier": "amplifier_cd_ticks", "barrier": "barrier_cd_ticks",
            "suspend": "suspend_cd_ticks", "remote_bomb": "bomb_cd_ticks",
        }
        field = cooldown_fields.get(module)
        return field is None or getattr(ship, field, 0) <= 0

    def _use_combat_module(self, ship: game.Ship, enemies: List[game.Ship],
                           focus: Optional[game.Ship],
                           safe_belts: List[Dict[str, Any]]) -> None:
        modules = [m for m in ship.combat_modules if m and self._ready_module(ship, m)]
        if not modules:
            return
        hp_ratio = ship.hp / max(1.0, ship.max_hp)
        near = self._enemies_near(ship, 160.0)
        focus_dist = (math.hypot(focus.x - ship.x, focus.y - ship.y)
                      if focus else 1e9)

        if "emp" in modules and (len(near) >= 2 or any(
                self.g._missile_team(ms) != ship.team
                and math.hypot(ms.x - ship.x, ms.y - ship.y) <= 120.0
                for ms in self.g.missiles)):
            if self.g.activate_module(ship.id, "emp"):
                return
        if "teleport" in modules:
            unsafe = math.hypot(ship.x, ship.y) > max(0.0, self.g.circle_next_radius - 8.0)
            if (unsafe or hp_ratio < 0.24) and safe_belts:
                destinations = [
                    b for b in safe_belts
                    if math.hypot(b["x"] - ship.x, b["y"] - ship.y) <= 1400.0
                ]
                if destinations:
                    chosen = min(destinations, key=lambda b: math.hypot(
                        b["x"] - self._predicted_position(focus)[0],
                        b["y"] - self._predicted_position(focus)[1])) if focus else destinations[0]
                    if self.g.activate_module(ship.id, "teleport"):
                        self.g.set_teleport_target(
                            ship.id, chosen["x"], chosen["y"])
                        return
        if "fortify" in modules and hp_ratio < 0.62 and near:
            if self.g.activate_module(ship.id, "fortify"):
                return
        if "amplifier" in modules and focus_dist <= 130.0:
            if self.g.activate_module(ship.id, "amplifier"):
                return
        if "barrier" in modules and (len(near) >= 2 or hp_ratio < 0.45):
            if self.g.activate_module(ship.id, "barrier"):
                return
        if "destiny" in modules and focus is not None:
            if self.g.activate_module(ship.id, "destiny"):
                return
        if "bond" in modules and focus is not None and focus_dist <= 280.0:
            if (focus.hp / max(1.0, focus.max_hp) < 0.65
                    and self.g.activate_module(ship.id, "bond")):
                self.g.set_bond_target(ship.id, focus.id)
                return
        if "suspend" in modules and focus_dist <= 240.0:
            if self.g.activate_module(ship.id, "suspend"):
                return
        if "remote_bomb" in modules and focus is not None and focus_dist <= 100.0:
            if self.g.activate_module(ship.id, "remote_bomb"):
                return
        if "leap" in modules and hp_ratio < 0.28:
            if self.g.activate_module(ship.id, "leap"):
                return
        if "delta_rocket" in modules and focus is not None:
            tx, ty = self._predicted_position(focus)
            if self.g.activate_module(ship.id, "delta_rocket"):
                self.g.set_rocket_target(ship.id, tx, ty)
                return
        if "omega_rocket" in modules and focus is not None and focus_dist <= 1000.0:
            tx, ty = self._predicted_position(focus)
            if self.g.activate_module(ship.id, "omega_rocket"):
                self.g.set_rocket_target(ship.id, tx, ty)
                return

    def _use_drone(self, ship: game.Ship, focus: Optional[game.Ship]) -> None:
        if focus is None:
            return
        for module in ship.drone_modules:
            if not module or ship.drone_cds.get(module, 0) > 0:
                continue
            cfg = game.DRONE_MODULES.get(module)
            if cfg is None:
                continue
            if module == "repair" and ship.hp / max(1.0, ship.max_hp) > 0.72:
                continue
            tx, ty = self._predicted_position(focus)
            if module in ("repair", "decoy"):
                tx = (ship.x + tx) / 2.0
                ty = (ship.y + ty) / 2.0
            dx, dy = tx - ship.x, ty - ship.y
            dist = math.hypot(dx, dy)
            allowance = float(cfg.get("range", 0.0))
            if dist > allowance and dist > 0:
                tx = ship.x + dx / dist * allowance * 0.9
                ty = ship.y + dy / dist * allowance * 0.9
            if self.g.activate_drone(ship.id, module, tx, ty):
                return
