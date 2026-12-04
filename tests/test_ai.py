import math
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import game  # noqa: E402
import player_ai  # noqa: E402


def make_ai_game(modules=None, drones=None, shield="none"):
    players = [
        SimpleNamespace(
            id=1, name="AI", weapon="battery", shield=shield,
            combat_modules=list(modules or []),
            combat_module_variants=["none"] * len(modules or []),
            drone_modules=list(drones or []),
            drone_module_variants=["none"] * len(drones or []),
        ),
        SimpleNamespace(
            id=2, name="Enemy", weapon="battery", shield="none",
            combat_modules=[], combat_module_variants=[],
            drone_modules=[], drone_module_variants=[],
        ),
    ]
    return game.Game(players, spawn_positions=[(0.0, 0.0), (100.0, 0.0)],
                     enable_center_damage=False)


class PlayerAITest(unittest.TestCase):
    def test_decision_interval_matches_cerberus_difficulty(self):
        g = make_ai_game()
        ai = player_ai.AIController(g, "1", "very_low")
        ai.step()
        self.assertEqual(ai.decision_ticks, round(2.0 / game.TICK_DT))
        ai.step()
        self.assertEqual(ai.decision_ticks, round(2.0 / game.TICK_DT) - 1)

    def test_off_uses_high_reaction_speed(self):
        g = make_ai_game()
        ai = player_ai.AIController(g, "1", "off")
        self.assertEqual(player_ai.DECISION_SECONDS[ai.difficulty], 0.2)

    def test_focus_selection_is_fair_to_humans_and_ai(self):
        g = make_ai_game()
        # Add a third, lower-health enemy without marking it human/AI differently.
        extra = game.Ship(
            id="3", player_id=2, name="Low", weapon="battery", color="#fff",
            x=120.0, y=0.0, hp=2000.0, max_hp=10000.0,
        )
        extra.team = 2
        g.ships[extra.id] = extra
        ai = player_ai.AIController(g, "1", "high")
        focus = ai._choose_focus(g.ships["1"], ai._enemy_ships(g.ships["1"]))
        self.assertEqual(focus.id, "3")

    def test_ai_chooses_safe_non_center_belt(self):
        g = make_ai_game()
        ai = player_ai.AIController(g, "1", "high")
        g.circle_next_radius = 500.0
        safe = ai._safe_belts()
        belt = ai._choose_belt(g.ships["1"], g.ships["2"], safe)
        self.assertIsNotNone(belt)
        self.assertLessEqual(math.hypot(belt["x"], belt["y"]), g.circle_next_radius - 12.0)
        self.assertNotEqual(g._sector_of(belt["x"], belt["y"]), (0, 0))

    def test_ai_safe_belt_candidates_are_shared_and_invalidated(self):
        g = make_ai_game()
        first = player_ai.AIController(g, "1", "high")
        second = player_ai.AIController(g, "2", "high")
        g.circle_next_radius = 500.0
        candidates = first._safe_belts()
        self.assertIs(candidates, second._safe_belts())
        g.circle_shrinks_done += 1
        self.assertIsNot(candidates, first._safe_belts())

    def test_ai_activates_shield_under_threat(self):
        g = make_ai_game(shield="omega")
        ai = player_ai.AIController(g, "1", "high")
        ai._use_shield(g.ships["1"], [g.ships["2"]])
        self.assertEqual(g.ships["1"].shield_phase, "active")

    def test_ai_uses_amplifier_and_delta_rocket(self):
        g = make_ai_game(modules=["amplifier", "delta_rocket"])
        ai = player_ai.AIController(g, "1", "high")
        ship, enemy = g.ships["1"], g.ships["2"]
        ai._use_combat_module(ship, [enemy], enemy, ai._safe_belts())
        self.assertGreater(ship.amplifier_ticks, 0)
        ai._use_combat_module(ship, [enemy], enemy, ai._safe_belts())
        self.assertTrue(any(ms.weapon == "delta_rocket" for ms in g.missiles))

    def test_ai_deploys_repair_drone_when_damaged(self):
        g = make_ai_game(drones=["repair"])
        ai = player_ai.AIController(g, "1", "high")
        ship, enemy = g.ships["1"], g.ships["2"]
        ship.hp = 4000.0
        ai._use_drone(ship, enemy)
        self.assertIn("d1", g.ships)
        self.assertEqual(g.ships["d1"].drone_type, "repair")

    def test_ai_actions_use_authoritative_commands(self):
        g = make_ai_game()
        ai = player_ai.AIController(g, "1", "high")
        g.circle_next_radius = 500.0
        ai._decide()
        ship = g.ships["1"]
        self.assertTrue(ship.waypoints)
        goal = ship.waypoints[-1]
        self.assertTrue(any(abs(goal[0] - b["x"]) < 0.01 and abs(goal[1] - b["y"]) < 0.01
                            for b in g.belts))


if __name__ == "__main__":
    unittest.main()
