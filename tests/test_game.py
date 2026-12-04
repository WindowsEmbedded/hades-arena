import math
import os
import random
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

import game  # noqa: E402


def make_game(weapons, positions=None, names=None, rng=None, shields=None):
    players = [
        SimpleNamespace(
            id=i + 1,
            name=(names[i] if names else f"P{i + 1}"),
            weapon=weapons[i],
            shield=(shields[i] if shields else "none"),
        )
        for i in range(len(weapons))
    ]
    return game.Game(players, spawn_positions=positions, rng=rng,
                     enable_center_damage=False)


class HexMapTest(unittest.TestCase):
    def test_37_sectors_center_plus_3_rings(self):
        centers = game.sector_centers()
        self.assertEqual(len(centers), 37)
        by_ring = {}
        for _q, _r, k in centers:
            by_ring[k] = by_ring.get(k, 0) + 1
        self.assertEqual(by_ring, {0: 1, 1: 6, 2: 12, 3: 18})

    def test_adjacent_sector_distance(self):
        x0, y0 = game.hex_center(0, 0)
        x1, y1 = game.hex_center(1, 0)
        self.assertAlmostEqual(x0, 0.0)
        self.assertAlmostEqual(y0, 0.0)
        self.assertAlmostEqual(math.hypot(x1 - x0, y1 - y0), math.sqrt(3) * game.HEX_EDGE)

    def test_fast_sector_lookup_matches_nearest_center(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)])
        centers = [(q, r) for q, r, _k in game.sector_centers()]
        samples = [game.hex_center(q, r) for q, r in centers]
        rng = random.Random(19)
        samples.extend(
            (rng.uniform(-1000.0, 1000.0), rng.uniform(-1000.0, 1000.0))
            for _ in range(1000)
        )
        for x, y in samples:
            actual = g._sector_of(x, y)
            expected = min(
                centers,
                key=lambda qr: game._dist(x, y, *game.hex_center(*qr)),
            )
            actual_distance = game._dist(x, y, *game.hex_center(*actual))
            expected_distance = game._dist(x, y, *game.hex_center(*expected))
            self.assertAlmostEqual(actual_distance, expected_distance, places=7)


class MovementTest(unittest.TestCase):
    def test_ship_reaches_waypoint_and_stops(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 350.0)])
        ship = g.ships["1"]
        ship.waypoints = [(600.0, 0.0)]
        for _ in range(2500):
            g.update()
            if not ship.waypoints:
                break
        self.assertFalse(ship.waypoints)
        for _ in range(30):  # let the ship brake to a stop
            g.update()
        self.assertAlmostEqual(ship.x, 600.0, delta=15.0)
        self.assertAlmostEqual(ship.y, -game.PARK_OFFSET_AU, delta=15.0)
        self.assertLess(ship.speed, 10.0)

    def test_ship_rest_heading_is_45_degrees(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 350.0)])
        ship = g.ships["1"]
        ship.waypoints = [(300.0, 0.0)]
        for _ in range(2500):
            g.update()
            if not ship.waypoints and ship.speed <= 0.0:
                break
        self.assertFalse(ship.waypoints)
        self.assertAlmostEqual(ship.heading, math.pi / 4.0, places=3)

    def test_waypoint_queue_visited_in_order(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 350.0)])
        ship = g.ships["1"]
        ship.waypoints = [(500.0, 0.0), (500.0, 500.0)]
        first_done = False
        for _ in range(3000):
            g.update()
            if len(ship.waypoints) == 1 and not first_done:
                first_done = True
                self.assertAlmostEqual(ship.x, 500.0, delta=8.0)
            if not ship.waypoints:
                break
        self.assertFalse(ship.waypoints)
        self.assertAlmostEqual(ship.x, 500.0, delta=8.0)
        self.assertAlmostEqual(ship.y, 500.0 - game.PARK_OFFSET_AU, delta=8.0)


class CombatTest(unittest.TestCase):
    def test_battery_damage_interval_and_value(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        a, b = g.ships["1"], g.ships["2"]
        for _ in range(10):  # 0.5s at 20Hz
            g.update()
        # both ships fire at each other once
        self.assertAlmostEqual(a.hp, game.SHIP_HP - 704 * 0.5, places=1)
        self.assertAlmostEqual(b.hp, game.SHIP_HP - 704 * 0.5, places=1)

    def test_battery_two_second_target_switch_delay(self):
        g = make_game(["battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (120.0, 0.0)])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        for _ in range(12):  # a fires at b once
            g.update()
        self.assertLess(b.hp, game.SHIP_HP)
        c_hp_before = c.hp
        b.hp = -1.0
        for _ in range(40):  # 2s switch window, no shots at c
            g.update()
        self.assertEqual(c.hp, c_hp_before)
        for _ in range(12):  # after switch, c takes damage
            g.update()
        self.assertLess(c.hp, c_hp_before)

    def test_mass_battery_fires_at_up_to_three_targets(self):
        g = make_game(
            ["mass_battery", "battery", "battery", "battery", "battery"],
            positions=[(0.0, 0.0), (100.0, 0.0), (0.0, 100.0), (-100.0, 0.0), (0.0, -100.0)],
        )
        a = g.ships["1"]
        foes = [g.ships[str(i)] for i in range(2, 6)]
        for _ in range(10):
            g.update()
        damaged = [s for s in foes if s.hp < game.SHIP_HP]
        self.assertEqual(len(damaged), 3)
        for s in damaged:
            self.assertAlmostEqual(s.hp, game.SHIP_HP - 564 * 0.5, places=1)

    def test_laser_ramp_stages(self):
        g = make_game(["laser", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        a, b = g.ships["1"], g.ships["2"]
        for _ in range(60):  # 3s: stage 0 at 158 dps
            g.update()
        self.assertAlmostEqual(game.SHIP_HP - b.hp, 158 * 3.0, delta=1.0)
        for _ in range(60):  # 3s..6s: stage 1 at 356 dps
            g.update()
        self.assertAlmostEqual(game.SHIP_HP - b.hp, 158 * 3.0 + 356 * 3.0, delta=1.0)
        for _ in range(4):  # 0.2s into stage 2 at 2000 dps
            g.update()
        self.assertAlmostEqual(game.SHIP_HP - b.hp, 158 * 3.0 + 356 * 3.0 + 2000 * 0.2, delta=1.0)

    def test_laser_ramp_resets_on_target_loss(self):
        g = make_game(["laser", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        a, b = g.ships["1"], g.ships["2"]
        for _ in range(120):  # reach max ramp
            g.update()
        b.x = 1000.0  # out of range
        for _ in range(2):
            g.update()
        self.assertEqual(a.laser_ramp, 0.0)
        b.x = 100.0
        hp_before = b.hp
        for _ in range(4):  # 0.2s: one shot at stage 0
            g.update()
        self.assertAlmostEqual(hp_before - b.hp, 158 * 0.2, places=1)

    def test_no_regen_in_blue_star(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        a, b = g.ships["1"], g.ships["2"]
        for _ in range(10):
            g.update()
        hp_after_damage = b.hp
        self.assertLess(hp_after_damage, game.SHIP_HP)
        a.x = 1000.0  # move attacker away, no further damage
        a.target_id = None
        for _ in range(200):
            g.update()
        self.assertEqual(b.hp, hp_after_damage)


class BeltLayoutTest(unittest.TestCase):
    def test_center_has_3_belts_near_middle(self):
        belts = game.generate_belts(random.Random(7))
        centers = {game.hex_center(q, r): (q, r) for q, r, _k in game.sector_centers()}
        center_belts = []
        for b in belts:
            nearest = min(centers, key=lambda c: math.hypot(b["x"] - c[0], b["y"] - c[1]))
            if centers[nearest] == (0, 0):
                center_belts.append(b)
        self.assertEqual(len(center_belts), 3)
        for b in center_belts:
            self.assertGreater(math.hypot(b["x"], b["y"]), game.CIRCLE_MIN_RADIUS)

    def test_each_sector_has_4_to_6_belts(self):
        belts = game.generate_belts(random.Random(7))
        centers = {(q, r): game.hex_center(q, r) for q, r, _k in game.sector_centers()}
        counts = {key: 0 for key in centers}
        for b in belts:
            nearest = min(centers, key=lambda key: math.hypot(b["x"] - centers[key][0], b["y"] - centers[key][1]))
            counts[nearest] += 1
        self.assertEqual(counts[(0, 0)], 3)
        for key, n in counts.items():
            if key != (0, 0):
                self.assertGreaterEqual(n, 4)
                self.assertLessEqual(n, 6)
        total = sum(counts.values())
        self.assertGreaterEqual(total, 147)
        self.assertLessEqual(total, 219)

    def test_belts_inside_their_sector(self):
        belts = game.generate_belts(random.Random(7))
        for b in belts:
            dmin = min(
                math.hypot(b["x"] - cx, b["y"] - cy)
                for cx, cy, _k in [(game.hex_center(q, r)) + (0,) for q, r, _k in game.sector_centers()]
            )
            self.assertLess(dmin, game.HEX_EDGE)


class DestinationRuleTest(unittest.TestCase):
    def setUp(self):
        self.g = make_game(
            ["battery", "battery"], positions=[(0.0, 0.0), (0.0, 1000.0)],
            rng=random.Random(42),
        )
        self.ship = self.g.ships["1"]
        self.belts = self.g.belts
        self.belt_pos = [(b["x"], b["y"]) for b in self.belts]
        self.b1 = self.belt_pos[0]
        self.b2 = self.belt_pos[1]

    def test_waypoint_snaps_to_nearest_belt(self):
        self.assertTrue(self.g.apply_cmd("1", [[12345.0, -9999.0]]))
        self.assertIn(tuple(self.ship.waypoints[0]), self.belt_pos)

    def test_destination_locked_while_sailing(self):
        self.g.apply_cmd("1", [self.b1])
        before = list(self.ship.waypoints)
        self.assertFalse(self.g.apply_cmd("1", [self.b2]))
        self.assertEqual(self.ship.waypoints, before)

    def test_append_waypoint_allowed(self):
        self.g.apply_cmd("1", [self.b1])
        self.assertTrue(self.g.apply_cmd("1", [self.b1, self.b2]))
        self.assertEqual(self.ship.waypoints, [self.b1, self.b2])

    def test_cancel_appended_waypoint(self):
        self.g.apply_cmd("1", [self.b1])
        self.g.apply_cmd("1", [self.b1, self.b2])
        self.assertTrue(self.g.apply_cmd("1", [self.b1]))
        self.assertEqual(self.ship.waypoints, [self.b1])

    def test_cannot_stop_while_sailing(self):
        self.g.apply_cmd("1", [self.b1])
        self.assertFalse(self.g.apply_cmd("1", []))
        self.assertEqual(len(self.ship.waypoints), 1)

    def test_pending_destination_shared_and_cleared(self):
        belt = self.belts[0]
        self.assertTrue(self.g.apply_pending("1", [belt["x"], belt["y"]]))
        self.assertEqual(self.ship.pending_dest, (belt["x"], belt["y"]))
        snap = self.g.snapshot()
        ship_snap = next(x for x in snap["ships"] if x["id"] == "1")
        self.assertEqual(ship_snap["pending_dest"], [belt["x"], belt["y"]])
        # confirm clears pending
        self.g.apply_cmd("1", [[belt["x"], belt["y"]]])
        self.assertIsNone(self.ship.pending_dest)
        # explicit clear
        self.g.apply_pending("1", [belt["x"], belt["y"]])
        self.assertTrue(self.g.apply_pending("1", None))
        self.assertIsNone(self.ship.pending_dest)

    def test_pending_pre_rotates_toward_destination_and_back(self):
        self.ship.heading = math.pi / 4.0
        belt = self.belts[0]
        self.g.apply_pending("1", [belt["x"], belt["y"]])
        expected = math.atan2(belt["y"] - self.ship.y, belt["x"] - self.ship.x)
        self.assertAlmostEqual(self.ship.heading, expected, places=5)
        # cancel rotates back to the previous heading
        self.g.apply_pending("1", None)
        self.assertAlmostEqual(self.ship.heading, math.pi / 4.0, places=5)
        self.assertIsNone(self.ship.pending_dest)
        self.assertIsNone(self.ship.pending_prev_heading)

    def test_confirm_clears_pending_without_restore(self):
        belt = self.belts[0]
        self.g.apply_pending("1", [belt["x"], belt["y"]])
        self.g.apply_cmd("1", [[belt["x"], belt["y"]]])
        self.assertIsNone(self.ship.pending_dest)
        self.assertIsNone(self.ship.pending_prev_heading)

    def test_new_destination_after_arrival(self):
        self.g.apply_cmd("1", [self.b1])
        self.ship.waypoints = []  # arrived
        self.assertTrue(self.g.apply_cmd("1", [self.b2]))
        self.assertEqual(self.ship.waypoints, [self.b2])


class ParkingTest(unittest.TestCase):
    def test_two_ships_stack_at_same_asteroid(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 500.0)])
        belt = g.belts[0]
        g._park_ship(g.ships["1"], belt["x"], belt["y"])
        g._park_ship(g.ships["2"], belt["x"], belt["y"])
        self.assertAlmostEqual(g.ships["1"].y, belt["y"] - game.PARK_OFFSET_AU, places=1)
        self.assertAlmostEqual(g.ships["2"].y, belt["y"] - 2 * game.PARK_OFFSET_AU, places=1)

    def test_parking_slot_reused_after_departure(self):
        g = make_game(["battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (0.0, 500.0), (0.0, 900.0)])
        belt = g.belts[0]
        g._park_ship(g.ships["1"], belt["x"], belt["y"])  # slot 0
        g._park_ship(g.ships["2"], belt["x"], belt["y"])  # slot 1
        g._unpark_ship(g.ships["1"])                          # frees slot 0
        g._park_ship(g.ships["3"], belt["x"], belt["y"])  # takes slot 0
        self.assertAlmostEqual(g.ships["3"].y, belt["y"] - game.PARK_OFFSET_AU, places=1)
        self.assertAlmostEqual(g.ships["2"].y, belt["y"] - 2 * game.PARK_OFFSET_AU, places=1)
    def test_ship_parks_below_waypoint_after_arrival(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 350.0)])
        ship = g.ships["1"]
        belt = g.belts[0]
        g.apply_cmd("1", [[belt["x"], belt["y"]]])
        for _ in range(2500):
            g.update()
            if not ship.waypoints and ship.speed <= 0.0:
                break
        self.assertFalse(ship.waypoints)
        self.assertAlmostEqual(ship.x, belt["x"], delta=10.0)
        self.assertAlmostEqual(ship.y, belt["y"] - game.PARK_OFFSET_AU, delta=10.0)


class BarrageTest(unittest.TestCase):
    def test_barrage_bonus_damage_per_extra_enemy(self):
        g = make_game(["barrage", "battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (100.0, 60.0), (0.0, 100.0)])
        for i in range(2, 5):
            g.ships[str(i)].fire_ticks = 10 ** 9  # enemies do not fire
        b = g.ships["2"]
        for _ in range(10):
            g.update()
        # primary + 2 extra enemies: (564 + 676*2) * 0.5
        self.assertAlmostEqual(b.hp, 10000.0 - (564.0 + 676.0 * 2) * 0.5, places=1)

    def test_barrage_no_bonus_with_single_enemy(self):
        g = make_game(["barrage", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        g.ships["2"].fire_ticks = 10 ** 9
        b = g.ships["2"]
        for _ in range(10):
            g.update()
        self.assertAlmostEqual(b.hp, 10000.0 - 564.0 * 0.5, places=1)


class DualLaserTest(unittest.TestCase):
    def test_dual_laser_two_beams_ramp_together(self):
        g = make_game(["dual_laser", "battery", "battery"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (0.0, 100.0)])
        g.ships["2"].fire_ticks = 10 ** 9
        g.ships["3"].fire_ticks = 10 ** 9
        b, c = g.ships["2"], g.ships["3"]
        for _ in range(60):  # 3s: stage 0 (566)
            g.update()
        self.assertAlmostEqual(b.hp, 10000.0 - 566.0 * 3.0, places=1)
        self.assertAlmostEqual(c.hp, 10000.0 - 566.0 * 3.0, places=1)
        for _ in range(60):  # 3s..6s: stage 1 (840)
            g.update()
        self.assertAlmostEqual(b.hp, 10000.0 - (566.0 * 3.0 + 840.0 * 3.0), places=1)
        self.assertAlmostEqual(c.hp, 10000.0 - (566.0 * 3.0 + 840.0 * 3.0), places=1)

    def test_dual_laser_single_beam_stays_base(self):
        g = make_game(["dual_laser", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        g.ships["2"].fire_ticks = 10 ** 9
        b = g.ships["2"]
        for _ in range(120):  # 6s: single beam stays at base 566
            g.update()
        self.assertAlmostEqual(b.hp, 10000.0 - 566.0 * 6.0, places=1)


class DualLaserRampTest(unittest.TestCase):
    def test_ramp_persists_when_target_dies_but_two_remain(self):
        g = make_game(["dual_laser", "battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (0.0, 100.0), (-100.0, 0.0)])
        for i in range(2, 5):
            g.ships[str(i)].fire_ticks = 10 ** 9
        b, c, d = g.ships["2"], g.ships["3"], g.ships["4"]
        for _ in range(60):  # 3s: beams on B and C reach stage 1 (ramp 3.0)
            g.update()
        d_hp_before = d.hp
        b.hp = 0.0  # B dies; C and D remain -> ramps must not reset
        for _ in range(5):  # one more shot at tick 64
            g.update()
        # re-targeted beam (now on D) keeps the stage-1 ramp: 840 * 0.2
        self.assertAlmostEqual(d_hp_before - d.hp, 840.0 * 0.2, places=1)


class DamageMultTest(unittest.TestCase):
    def test_damage_multiplier_applies(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        g.ships["2"].fire_ticks = 10 ** 9
        g.ships["1"].damage_mult = 2.0
        for _ in range(10):
            g.update()
        self.assertAlmostEqual(g.ships["2"].hp, 10000.0 - 704.0 * 0.5 * 2.0, places=1)


class MissileMultiTargetTest(unittest.TestCase):
    def test_mass_battery_targets_missiles(self):
        g = make_game(["mass_battery", "battery", "battery", "rocket_launcher"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (0.0, 100.0), (300.0, 0.0)])
        g.ships["2"].fire_ticks = 10 ** 9
        g.ships["3"].fire_ticks = 10 ** 9
        for _ in range(300):
            g.update()
        missile_shots = [e for e in g.events
                         if e["kind"] == "shot" and isinstance(e.get("to"), str) and e["to"].startswith("m")]
        self.assertTrue(missile_shots)

    def test_missile_snapshot_has_hp(self):
        g = make_game(["dart_launcher", "rocket_launcher"], positions=[(0.0, 0.0), (200.0, 0.0)])
        g.update()
        snap = g.snapshot()
        self.assertTrue(snap["missiles"])
        ms = snap["missiles"][0]
        self.assertIn("hp", ms)
        self.assertIn("max_hp", ms)
        self.assertGreater(ms["max_hp"], 0)

    def test_snapshot_targets_include_all_multi_targets(self):
        g = make_game(["mass_battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (80.0, 0.0), (0.0, 80.0)])
        g.ships["1"].fire_ticks = 10 ** 9
        ms = game.Missile(id=1, from_id="2", x=70.0, y=0.0, dest_x=70.0, dest_y=1000.0,
                          weapon="dart_launcher", speed=25.0, damage=0.0, blast=0.0, hp=250.0)
        g.missiles.append(ms)
        targets = next(x for x in g.snapshot()["ships"] if x["id"] == "1")["targets"]
        self.assertIn("2", targets)   # enemy ship
        self.assertIn("3", targets)   # second enemy ship
        self.assertIn("m1", targets)  # hostile missile

    def test_snapshot_targets_include_intercepted_missile(self):
        g = make_game(["battery", "dart_launcher"], positions=[(0.0, 0.0), (200.0, 0.0)])
        g.ships["1"].fire_ticks = 10 ** 9
        ms = game.Missile(id=1, from_id="2", x=50.0, y=0.0, dest_x=50.0, dest_y=1000.0,
                          weapon="dart_launcher", speed=25.0, damage=0.0, blast=0.0, hp=250.0)
        g.missiles.append(ms)
        targets = next(x for x in g.snapshot()["ships"] if x["id"] == "1")["targets"]
        self.assertEqual(targets, ["m1"])


class PulseTest(unittest.TestCase):
    def test_pulse_aoe_hits_all_enemies_in_range_every_12s(self):
        g = make_game(["pulse", "battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (0.0, 100.0), (-100.0, 0.0)])
        for i in range(2, 5):
            g.ships[str(i)].fire_ticks = 10 ** 9
        for _ in range(239):  # 11.95s: not fired yet
            g.update()
        for i in range(2, 5):
            self.assertEqual(g.ships[str(i)].hp, 10000.0)
        g.update()  # 12s: pulse fires
        for i in range(2, 5):
            self.assertAlmostEqual(g.ships[str(i)].hp, 10000.0 - 18000.0, places=1)

    def test_pulse_fires_even_without_targets(self):
        g = make_game(["pulse", "battery"], positions=[(0.0, 0.0), (1000.0, 0.0)])
        for _ in range(240):  # 12s
            g.update()
        self.assertTrue(any(e["kind"] == "pulse" for e in g.events))
        self.assertEqual(g.ships["2"].hp, 10000.0)  # far enemy untouched

    def test_pulse_damage_equals_dps_times_interval(self):
        g = make_game(["pulse", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        g.ships["2"].fire_ticks = 10 ** 9
        for _ in range(240):
            g.update()
        self.assertAlmostEqual(g.ships["2"].hp, 10000.0 - 1500.0 * 12.0, places=1)


class ShieldTest(unittest.TestCase):
    def test_alpha_shield_starts_ready_and_needs_activation(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)],
                      shields=["none", "alpha"])
        b = g.ships["2"]
        self.assertEqual(b.shield_phase, "ready")
        self.assertFalse(g.activate_shield("1"))  # ship 1 has no shield
        self.assertTrue(g.activate_shield("2"))
        self.assertEqual(b.shield_phase, "active")

    def test_alpha_shield_absorbs_damage_while_active(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)],
                      shields=["none", "alpha"])
        g.ships["2"].fire_ticks = 10 ** 9
        b = g.ships["2"]
        g.activate_shield("2")
        for _ in range(10):
            g.update()
        self.assertEqual(b.hp, 10000.0)  # shield absorbed the shot

    def test_alpha_shield_cd_counts_from_activation(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 500.0)],
                      shields=["alpha", "none"])
        b = g.ships["1"]
        g.activate_shield("1")
        for _ in range(400):  # 20s: shield expires
            g.update()
        self.assertEqual(b.shield_phase, "cooling")
        # cd runs from activation: 40s of the 60s cd remain
        self.assertAlmostEqual(b.shield_cd_ticks * game.TICK_DT, 40.0, places=1)
        self.assertFalse(g.activate_shield("1"))  # cannot reactivate while cooling
        # damage is no longer absorbed during cooldown
        g._apply_damage(b, 100.0)
        self.assertEqual(b.hp, 10000.0 - 100.0)
        for _ in range(800):  # +40s = 60s from activation: ready
            g.update()
        self.assertEqual(b.shield_phase, "ready")
        self.assertTrue(g.activate_shield("1"))

    def test_impulse_shield_requires_movement_to_activate(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                      shields=["impulse", "none"])
        a = g.ships["1"]
        self.assertFalse(g.activate_shield("1"))  # not moving
        a.waypoints = [(300.0, 0.0)]
        g.update()  # starts moving
        self.assertGreater(a.speed, 0.5)
        self.assertTrue(g.activate_shield("1"))
        self.assertEqual(a.shield_phase, "impulse")

    def test_impulse_shield_aura_and_speed_boost(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (50.0, 0.0)],
                      shields=["impulse", "none"])
        g.ships["2"].fire_ticks = 10 ** 9
        a, b = g.ships["1"], g.ships["2"]
        a.waypoints = [(1000.0, 0.0)]
        g.update()
        g.activate_shield("1")
        for _ in range(20):  # 1s of impulse phase
            g.update()
        self.assertLess(b.hp, 10000.0)  # aura damaged the enemy
        self.assertAlmostEqual(a.speed, 20.0 * 3.0, delta=1.0)  # 300% speed boost
        for _ in range(180):  # reach 10s total
            g.update()
        self.assertEqual(a.shield_phase, "active")
        self.assertEqual(a.speed_mult, 1.0)

    def test_impulse_shield_damages_missiles(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 500.0), (0.0, 0.0)],
                      shields=["none", "impulse"])
        g.ships["1"].fire_ticks = 10 ** 9
        a = g.ships["2"]
        a.waypoints = [(300.0, 0.0)]
        g.update()
        self.assertTrue(g.activate_shield("2"))
        hostile = game.Missile(id=1, from_id="1", x=50.0, y=0.0,
                               dest_x=50.0, dest_y=100000.0, weapon="rocket_launcher",
                               speed=0.0, damage=0.0, blast=0.0, hp=1000.0,
                               max_hp=1000.0, suppression_damage=2500.0,
                               suppression_blast=80.0)
        friendly = game.Missile(id=2, from_id="2", x=50.0, y=10.0,
                                dest_x=50.0, dest_y=100000.0, weapon="dart_launcher",
                                speed=0.0, damage=0.0, blast=0.0, hp=250.0, max_hp=250.0)
        g.missiles.extend([hostile, friendly])
        for _ in range(10):  # 0.5s of impulse aura (120 dmg per tick)
            g.update()
        self.assertNotIn(hostile, g.missiles)  # destroyed by the aura
        self.assertIn(friendly, g.missiles)    # own missiles are untouched
        self.assertEqual(friendly.hp, 250.0)

    def test_impulse_shield_boost_survives_waypoint_stops(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                      shields=["impulse", "none"])
        g.ships["2"].fire_ticks = 10 ** 9
        a = g.ships["1"]
        a.waypoints = [(100.0, 0.0), (400.0, 0.0)]
        g.update()
        g.activate_shield("1")
        for _ in range(80):  # reaches the first waypoint, stops briefly, continues
            g.update()
        self.assertEqual(a.shield_phase, "impulse")  # boost persisted through the stop
        self.assertLess(a.shield_impulse_ticks, 200)

    def test_impulse_shield_boost_ends_when_stopped(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                      shields=["impulse", "none"])
        g.ships["2"].fire_ticks = 10 ** 9
        a = g.ships["1"]
        a.waypoints = [(100.0, 0.0)]  # reached quickly while boosted
        g.update()
        g.activate_shield("1")
        for _ in range(120):
            g.update()
        self.assertEqual(a.shield_phase, "active")  # stopped -> boost vanished
        self.assertEqual(a.speed_mult, 1.0)
        self.assertLess(a.shield_impulse_ticks, 200)

    def test_impulse_shield_absorbs_up_to_strength(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                      shields=["impulse", "none"])
        a = g.ships["1"]
        a.waypoints = [(300.0, 0.0)]
        g.update()
        g.activate_shield("1")
        g._apply_damage(a, 5000.0)
        self.assertEqual(a.hp, 10000.0)  # fully absorbed
        g._apply_damage(a, 5000.0)
        # strength 6390: overflow 10000-6390 = 3610 reaches the hull, shield breaks
        self.assertAlmostEqual(a.hp, 10000.0 - 3610.0, places=1)
        self.assertEqual(a.shield_phase, "cooling")

    def test_impulse_shield_cd_from_activation(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                      shields=["impulse", "none"])
        g.ships["2"].fire_ticks = 10 ** 9
        a = g.ships["1"]
        a.waypoints = [(300.0, 0.0)]
        g.update()
        g.activate_shield("1")
        for _ in range(200):  # 10s impulse phase
            g.update()
        self.assertEqual(a.shield_phase, "active")
        self.assertEqual(a.speed_mult, 1.0)
        for _ in range(700):  # total 45s: effect ends
            g.update()
        self.assertEqual(a.shield_phase, "cooling")
        self.assertAlmostEqual(a.shield_cd_ticks * game.TICK_DT, 15.0, places=1)  # 60-45
        for _ in range(300):  # total 60s from activation: ready
            g.update()
        self.assertEqual(a.shield_phase, "ready")

    def test_snapshot_has_shield_fields(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)],
                      shields=["alpha", "none"])
        g.activate_shield("1")
        snap = g.snapshot()
        s1 = next(x for x in snap["ships"] if x["id"] == "1")
        self.assertEqual(s1["shield"], "alpha")
        self.assertEqual(s1["shield_phase"], "active")
        self.assertGreater(s1["shield_timer"], 0)
        self.assertIn("shield_regen_ticks", s1)


class RegenShieldTest(unittest.TestCase):
    def make_regen_game(self):
        return make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                         shields=["regen", "none"])

    def test_regen_shield_starts_full_and_passive(self):
        g = self.make_regen_game()
        a = g.ships["1"]
        self.assertEqual(a.shield_phase, "active")
        self.assertEqual(a.shield_hp, 11000.0)
        self.assertFalse(g.activate_shield("1"))  # passive: cannot activate

    def test_regen_shield_absorbs_damage(self):
        g = self.make_regen_game()
        a = g.ships["1"]
        g._apply_damage(a, 5000.0)
        self.assertEqual(a.hp, 10000.0)             # hull untouched
        self.assertAlmostEqual(a.shield_hp, 6000.0, places=1)

    def test_regen_shield_regenerates_after_delay(self):
        g = self.make_regen_game()
        a = g.ships["1"]
        g._apply_damage(a, 11000.0)                 # fully depleted
        self.assertEqual(a.shield_hp, 0.0)
        self.assertEqual(a.shield_phase, "active")  # stays active and regenerates
        for _ in range(round(6.0 / game.TICK_DT) - 1):  # just before the delay ends
            g.update()
        self.assertEqual(a.shield_hp, 0.0)
        for _ in range(round(48.0 / game.TICK_DT) + 2):  # full regen window
            g.update()
        self.assertAlmostEqual(a.shield_hp, 11000.0, places=1)

    def test_regen_shield_damage_resets_delay(self):
        g = self.make_regen_game()
        a = g.ships["1"]
        g._apply_damage(a, 5000.0)
        for _ in range(round(4.0 / game.TICK_DT)):
            g.update()
        self.assertEqual(a.shield_hp, 6000.0)       # no regen yet (11000 - 5000)
        g._apply_damage(a, 1000.0)                  # shield hit resets the delay
        for _ in range(round(4.0 / game.TICK_DT)):
            g.update()
        self.assertEqual(a.shield_hp, 5000.0)       # still inside the new delay
        for _ in range(round(6.0 / game.TICK_DT)):
            g.update()
        self.assertGreater(a.shield_hp, 5000.0)     # regenerating again

    def test_regen_shield_hull_damage_does_not_reset_delay(self):
        g = self.make_regen_game()
        a = g.ships["1"]
        g._apply_damage(a, 11000.0)                 # break the shield
        for _ in range(round(4.0 / game.TICK_DT)):  # 4s into the 6s delay
            g.update()
        self.assertGreater(a.shield_regen_ticks, 0)
        g._apply_damage(a, 500.0)                   # hull damage while shield is empty
        self.assertLess(a.hp, 10000.0)
        self.assertEqual(a.shield_regen_ticks, round(2.0 / game.TICK_DT))  # delay untouched
        for _ in range(round(2.0 / game.TICK_DT) + 2):  # wait out the remaining delay
            g.update()
        self.assertGreater(a.shield_hp, 0.0)        # regen proceeded without interruption


class OmegaShieldTest(unittest.TestCase):
    def make_omega_game(self):
        return make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                         shields=["omega", "none"])

    def test_omega_shield_activation(self):
        g = self.make_omega_game()
        a = g.ships["1"]
        self.assertEqual(a.shield_phase, "ready")
        self.assertTrue(g.activate_shield("1"))
        self.assertEqual(a.shield_phase, "active")
        self.assertEqual(a.shield_hp, 11000.0)
        self.assertEqual(a.shield_ticks, round(45.0 / game.TICK_DT))
        self.assertEqual(a.shield_cd_ticks, round(60.0 / game.TICK_DT))

    def test_omega_shield_absorbs_damage(self):
        g = self.make_omega_game()
        a = g.ships["1"]
        g.activate_shield("1")
        g._apply_damage(a, 5000.0)
        self.assertEqual(a.hp, 10000.0)                     # hull untouched
        self.assertAlmostEqual(a.shield_hp, 6000.0, places=1)
        self.assertEqual(a.shield_phase, "active")

    def test_omega_shield_breaks_when_depleted(self):
        g = self.make_omega_game()
        a = g.ships["1"]
        g.activate_shield("1")
        g._apply_damage(a, 11000.0)
        self.assertEqual(a.shield_hp, 0.0)
        self.assertEqual(a.shield_phase, "cooling")
        g._apply_damage(a, 500.0)
        self.assertAlmostEqual(a.hp, 10000.0 - 500.0, places=1)  # overflow hits the hull

    def test_omega_shield_expires_after_duration(self):
        g = self.make_omega_game()
        a = g.ships["1"]
        g.activate_shield("1")
        for _ in range(round(45.0 / game.TICK_DT)):
            g.update()
        self.assertEqual(a.shield_phase, "cooling")

    def test_omega_shield_cd_from_activation(self):
        g = self.make_omega_game()
        a = g.ships["1"]
        g.activate_shield("1")
        for _ in range(round(20.0 / game.TICK_DT)):  # 20s after activation
            g.update()
        self.assertEqual(a.shield_phase, "active")   # still inside the 45s duration
        self.assertAlmostEqual(a.shield_cd_ticks * game.TICK_DT, 40.0, places=1)
        for _ in range(round(25.0 / game.TICK_DT)):  # reach 45s: duration ends
            g.update()
        self.assertEqual(a.shield_phase, "cooling")
        for _ in range(round(15.0 / game.TICK_DT)):  # 60s total: ready again
            g.update()
        self.assertEqual(a.shield_phase, "ready")
        self.assertTrue(g.activate_shield("1"))


class OmegaVariantTest(unittest.TestCase):
    def make_omega_game(self, first_variant, second_shield="omega", teams=(1, 2)):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="battery", shield="omega",
                            shield_variant=first_variant, combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield=second_shield,
                            shield_variant="none", combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (100.0, 0.0)],
                      enable_center_damage=False)
        g.ships["1"].team, g.ships["2"].team = teams
        return g

    def test_light_omega_permanently_boosts_max_hp(self):
        g = self.make_omega_game("light")
        ship = g.ships["1"]
        self.assertEqual(ship.max_hp, 25000.0)
        self.assertEqual(ship.hp, 25000.0)
        self.assertTrue(g.activate_shield("1"))
        self.assertEqual(ship.hp, 25000.0)
        snap = next(s for s in g.snapshot()["ships"] if s["id"] == "1")
        self.assertEqual(snap["max_hp"], 25000.0)
        self.assertEqual(snap["shield_variant"], "light")

    def test_dark_omega_starts_short_aura_and_reduces_enemy_absorption(self):
        g = self.make_omega_game("dark")
        source, target = g.ships["1"], g.ships["2"]
        self.assertTrue(g.activate_shield("1"))
        self.assertTrue(g.activate_shield("2"))
        self.assertEqual(source.omega_dark_aura_ticks, round(4.5 / game.TICK_DT))
        self.assertEqual(source.shield_ticks, round(45.0 / game.TICK_DT))
        self.assertEqual(g._dark_omega_effect_on(target)[0], 0.75)
        g._apply_damage(target, 1000.0)
        self.assertAlmostEqual(target.hp, 9250.0, places=3)
        self.assertAlmostEqual(target.shield_hp, 10750.0, places=3)
        snap = {s["id"]: s for s in g.snapshot()["ships"]}
        self.assertEqual(snap["1"]["omega_dark_aura_ticks"], 4.5)
        self.assertEqual(snap["2"]["shield_bypass_pct"], 75.0)
        self.assertEqual(snap["2"]["shield_bypass_ticks"], 4.5)

    def test_dark_omega_partially_bypasses_alpha_shield(self):
        g = self.make_omega_game("dark", second_shield="alpha")
        target = g.ships["2"]
        self.assertTrue(g.activate_shield("1"))
        self.assertTrue(g.activate_shield("2"))
        g._apply_damage(target, 1000.0)
        self.assertAlmostEqual(target.hp, 9250.0, places=3)

    def test_dark_omega_reduces_motion_shield_efficiency(self):
        g = self.make_omega_game("dark", second_shield="motion")
        target = g.ships["2"]
        target.speed = 1.0
        target.shield_phase = "active"
        self.assertTrue(g.activate_shield("1"))
        g._apply_damage(target, 1000.0)
        self.assertAlmostEqual(target.hp, 9212.5, places=3)

    def test_dark_omega_reduces_blast_and_ally_absorption(self):
        blast = self.make_omega_game("dark", second_shield="blast")
        target = blast.ships["2"]
        self.assertTrue(blast.activate_shield("2"))
        self.assertTrue(blast.activate_shield("1"))
        remaining = blast._reduce_aoe(100.0, 0.0, blast.ships["1"].team, 1000.0)
        self.assertAlmostEqual(remaining, 750.0, places=3)
        self.assertAlmostEqual(target.shield_hp, 19750.0, places=3)

        players = [
            SimpleNamespace(id=1, name="Dark", weapon="battery", shield="omega",
                            shield_variant="dark", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="Target", weapon="battery", shield="none",
                            shield_variant="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=3, name="Ally", weapon="battery", shield="ally",
                            shield_variant="none", combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (100.0, 0.0), (150.0, 0.0)],
                      enable_center_damage=False)
        g.ships["1"].team = 1
        g.ships["2"].team = 2
        g.ships["3"].team = 2
        self.assertTrue(g.activate_shield("1"))
        self.assertTrue(g.activate_shield("3"))
        g._apply_damage(g.ships["2"], 1000.0)
        self.assertAlmostEqual(g.ships["2"].hp, 9250.0, places=3)
        self.assertAlmostEqual(g.ships["3"].shield_hp, 19750.0, places=3)

    def test_dark_omega_ignores_friendly_and_other_sector_ships(self):
        g = self.make_omega_game("dark", teams=(1, 1))
        target = g.ships["2"]
        self.assertTrue(g.activate_shield("1"))
        self.assertTrue(g.activate_shield("2"))
        self.assertEqual(g._dark_omega_effect_on(target)[0], 0.0)
        g._apply_damage(target, 1000.0)
        self.assertEqual(target.hp, 10000.0)

        hx, hy = game.hex_center(1, 0)
        g.ships["1"].x, g.ships["1"].y = hx, hy
        self.assertEqual(g._dark_omega_effect_on(target)[0], 0.0)

    def test_dark_omega_does_not_stack_and_survives_shield_break(self):
        players = [
            SimpleNamespace(id=1, name="D1", weapon="battery", shield="omega",
                            shield_variant="dark", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="Target", weapon="battery", shield="omega",
                            shield_variant="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=3, name="D2", weapon="battery", shield="omega",
                            shield_variant="dark", combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(-140.0, 0.0), (0.0, 0.0), (140.0, 0.0)],
                      enable_center_damage=False)
        self.assertTrue(g.activate_shield("1"))
        self.assertTrue(g.activate_shield("3"))
        self.assertEqual(g._dark_omega_effect_on(g.ships["2"])[0], 0.75)
        g.ships["1"].shield_hp = 0.0
        g.ships["1"].shield_phase = "cooling"
        self.assertEqual(g._dark_omega_effect_on(g.ships["2"])[0], 0.75)
        for _ in range(round(4.5 / game.TICK_DT)):
            g.update()
        self.assertEqual(g._dark_omega_effect_on(g.ships["2"])[0], 0.0)


class MotionShieldTest(unittest.TestCase):
    def make_motion_game(self):
        return make_game(["battery", "battery"], positions=[(0.0, 0.0), (500.0, 0.0)],
                         shields=["motion", "none"])

    def test_motion_shield_is_passive(self):
        g = self.make_motion_game()
        a = g.ships["1"]
        self.assertFalse(g.activate_shield("1"))
        self.assertEqual(a.shield_phase, "ready")

    def test_motion_shield_absorbs_while_moving(self):
        g = self.make_motion_game()
        a = g.ships["1"]
        a.waypoints = [(300.0, 0.0)]
        g.update()
        self.assertGreater(a.speed, 0.5)
        self.assertEqual(a.shield_phase, "active")
        g._apply_damage(a, 1000.0)
        self.assertAlmostEqual(a.hp, 10000.0 - 150.0, places=1)  # 85% absorbed

    def test_motion_shield_inactive_when_stopped(self):
        g = self.make_motion_game()
        a = g.ships["1"]
        self.assertLessEqual(a.speed, 0.5)
        g._apply_damage(a, 1000.0)
        self.assertAlmostEqual(a.hp, 10000.0 - 1000.0, places=1)  # no absorption

    def test_motion_shield_phase_follows_movement(self):
        g = self.make_motion_game()
        a = g.ships["1"]
        a.waypoints = [(300.0, 0.0)]
        g.update()
        self.assertEqual(a.shield_phase, "active")
        a.waypoints = []
        for _ in range(300):  # let it brake to a stop
            g.update()
        self.assertLess(a.speed, 0.5)
        self.assertEqual(a.shield_phase, "ready")


class MissileTest(unittest.TestCase):
    def test_dart_hits_and_kills_target(self):
        # rocket-launcher target does not intercept missiles
        g = make_game(["dart_launcher", "rocket_launcher"], positions=[(0.0, 0.0), (200.0, 0.0)])
        b = g.ships["2"]
        for _ in range(300):
            g.update()
            if not b.alive:
                break
        self.assertFalse(b.alive)
        self.assertTrue(any(e["kind"] == "missile_hit" for e in g.events))

    def test_missile_moves_toward_target(self):
        g = make_game(["dart_launcher", "rocket_launcher"], positions=[(0.0, 0.0), (200.0, 0.0)])
        g.ships["1"].fire_ticks = 0
        g.update()
        dart = next(ms for ms in g.missiles if ms.weapon == "dart_launcher")
        self.assertAlmostEqual(dart.x, 1.25, places=2)  # 25 AU/s * 0.05s

    def test_battery_ignores_missile_while_attacking_ship(self):
        g = make_game(["battery", "battery", "rocket_launcher"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (300.0, 0.0)])
        for _ in range(220):
            g.update()
        self.assertTrue(any(e["kind"] == "missile_hit" for e in g.events))
        self.assertFalse(any(e["kind"] == "missile_destroyed" for e in g.events))

    def test_battery_intercepts_dart_when_idle(self):
        g = make_game(["battery", "dart_launcher"], positions=[(0.0, 0.0), (200.0, 0.0)])
        for _ in range(400):
            g.update()
        self.assertTrue(any(e["kind"] == "missile_destroyed" for e in g.events))
        self.assertFalse(any(e["kind"] == "missile_hit" for e in g.events))
        self.assertAlmostEqual(g.ships["1"].hp, 10000.0)  # dart never reached the ship

    def test_rocket_min_range_not_locked(self):
        g = make_game(["rocket_launcher", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        for _ in range(250):
            g.update()
        self.assertEqual(len(g.missiles), 0)
        self.assertFalse(any(e["kind"] == "missile_launch" for e in g.events))
        self.assertIsNone(g.ships["1"].target_id)

    def test_rocket_fires_beyond_min_range(self):
        g = make_game(["rocket_launcher", "battery"], positions=[(0.0, 0.0), (200.0, 0.0)])
        for _ in range(30):
            g.update()
        self.assertTrue(any(e["kind"] == "missile_launch" for e in g.events))

    def test_rocket_suppression_damage(self):
        g = make_game(["battery", "rocket_launcher"], positions=[(0.0, 0.0), (200.0, 0.0)])
        ms = game.Missile(id=1, from_id="2", x=0.0, y=50.0, dest_x=0.0, dest_y=50.0,
                          weapon="rocket_launcher", speed=250.0, damage=9850.0,
                          blast=1200.0, hp=1000.0, suppression_damage=2500.0,
                          suppression_blast=80.0)
        g._destroy_missile(ms, g.ships["2"])
        self.assertAlmostEqual(g.ships["1"].hp, 10000.0 - 2500.0)

    def test_rocket_explosion_does_not_hurt_owner(self):
        g = make_game(["rocket_launcher", "battery"], positions=[(100.0, 0.0), (200.0, 0.0)])
        ms = game.Missile(id=1, from_id="1", x=200.0, y=0.0, dest_x=200.0, dest_y=0.0,
                          weapon="rocket_launcher", speed=25.0, damage=9850.0,
                          blast=120.0, hp=1000.0)
        g._explode_missile(ms)
        self.assertEqual(g.ships["1"].hp, 10000.0)                 # owner in blast range: untouched
        self.assertAlmostEqual(g.ships["2"].hp, 10000.0 - 9850.0)  # enemy ship takes the blast

    def test_rocket_suppression_does_not_hurt_owner(self):
        g = make_game(["battery", "rocket_launcher"], positions=[(0.0, 0.0), (50.0, 0.0)])
        ms = game.Missile(id=1, from_id="2", x=0.0, y=0.0, dest_x=0.0, dest_y=50.0,
                          weapon="rocket_launcher", speed=250.0, damage=9850.0,
                          blast=120.0, hp=1000.0, suppression_damage=2500.0,
                          suppression_blast=80.0)
        g._destroy_missile(ms, g.ships["1"])
        self.assertEqual(g.ships["2"].hp, 10000.0)                 # owner in suppression range: untouched
        self.assertAlmostEqual(g.ships["1"].hp, 10000.0 - 2500.0)  # destroyer still takes suppression


class MovementSpeedTest(unittest.TestCase):
    def test_crossing_the_map_uses_20_au_per_second(self):
        centers = [game.hex_center(q, r) for q, r, _k in game.sector_centers()]
        mx = max(
            math.hypot(a[0] - b[0], a[1] - b[1])
            for a in centers for b in centers
        )
        self.assertEqual(game.MAX_SPEED, 20.0)
        self.assertAlmostEqual(mx / game.MAX_SPEED, 94.5, delta=5.0)


class CenterSectorDamageTest(unittest.TestCase):
    def test_ship_takes_fixed_damage_once_per_second(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="battery", shield="none"),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none"),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (1000.0, 0.0)])
        center, outside = g.ships["1"], g.ships["2"]
        for _ in range(19):
            g.update()
        self.assertEqual(center.hp, game.SHIP_HP)
        g.update()
        self.assertAlmostEqual(center.hp, game.SHIP_HP - 150.0, places=3)
        for _ in range(19):
            g.update()
        self.assertAlmostEqual(center.hp, game.SHIP_HP - 150.0, places=3)
        g.update()
        self.assertAlmostEqual(center.hp, game.SHIP_HP - 300.0, places=3)
        self.assertEqual(outside.hp, game.SHIP_HP)

    def test_player_drone_takes_damage_but_cerberus_does_not(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=["repair"]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(500.0, 0.0), (1000.0, 0.0)])
        self.assertTrue(g.activate_drone("1", "repair", 0.0, 0.0))
        drone = g.ships["d1"]
        drone.x, drone.y = 0.0, 0.0
        drone.waypoints = []
        cerberus = game.Ship(
            id="c-test", player_id=0, name="测试冥犬", weapon="sentinel_battery",
            color=game.CERBERUS_COLOR, x=0.0, y=0.0,
            hp=1000.0, max_hp=1000.0,
        )
        cerberus.cerberus_type = "sentinel"
        cerberus.cerberus_sector = (1, 0)
        g.ships[cerberus.id] = cerberus
        for _ in range(20):
            g.update()
        self.assertEqual(drone.hp, drone.max_hp - 150.0)
        self.assertEqual(cerberus.hp, cerberus.max_hp)

    def test_damage_uses_normal_shield_pipeline(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="battery", shield="regen",
                            combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (1000.0, 0.0)])
        ship = g.ships["1"]
        shield_before = ship.shield_hp
        for _ in range(20):
            g.update()
        self.assertEqual(ship.hp, game.SHIP_HP)
        self.assertAlmostEqual(ship.shield_hp, shield_before - 150.0, places=3)


class CircleTest(unittest.TestCase):
    def test_center_belts_park_outside_final_circle(self):
        belts = game.generate_belts(random.Random(11))
        centers = {game.hex_center(q, r): (q, r) for q, r, _k in game.sector_centers()}
        center_belts = []
        for b in belts:
            nearest = min(centers, key=lambda c: math.hypot(b["x"] - c[0], b["y"] - c[1]))
            if centers[nearest] == (0, 0):
                center_belts.append(b)
        self.assertEqual(len(center_belts), 3)
        for b in center_belts:
            d = math.hypot(b["x"], b["y"])
            self.assertGreaterEqual(d, game.CENTER_BELT_MIN_DIST)
            self.assertLessEqual(d, game.CENTER_BELT_MAX_DIST)
            self.assertGreater(d - game.PARK_OFFSET_AU, game.CIRCLE_MIN_RADIUS)

    def test_center_belts_form_equilateral_triangle(self):
        ninth_radius = game.CIRCLE_MIN_RADIUS + game.CIRCLE_SHRINK_AMOUNT
        rng = random.Random(42)
        for _ in range(30):
            belts = game.generate_belts(rng)
            centers = {game.hex_center(q, r): (q, r) for q, r, _k in game.sector_centers()}
            center_belts = [
                b for b in belts
                if centers[min(centers, key=lambda c: math.hypot(b["x"] - c[0], b["y"] - c[1]))] == (0, 0)
            ]
            self.assertEqual(len(center_belts), 3)
            pts = [(b["x"], b["y"]) for b in center_belts]
            side = [math.hypot(pts[i][0] - pts[(i + 1) % 3][0], pts[i][1] - pts[(i + 1) % 3][1])
                    for i in range(3)]
            # evenly spaced on the same circle -> equilateral triangle
            self.assertAlmostEqual(side[0], side[1], delta=0.5)
            self.assertAlmostEqual(side[1], side[2], delta=0.5)
            radii = [math.hypot(x, y) for x, y in pts]
            self.assertAlmostEqual(radii[0], radii[1], delta=0.5)
            self.assertAlmostEqual(radii[1], radii[2], delta=0.5)
            # exactly the 10th shrink removes the parked ships: outside 60 AU,
            # but still inside the 9th circle
            for b in center_belts:
                d = math.hypot(b["x"], b["y"])
                self.assertGreater(d - game.PARK_OFFSET_AU, game.CIRCLE_MIN_RADIUS)
                self.assertLessEqual(d + game.PARK_OFFSET_AU, ninth_radius + 0.5)

    def test_11th_shrink_removes_everything(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 40.0), (0.0, -40.0)])
        # ships inside the 10th circle (60 AU) fight each other, so give them huge
        # HP to survive until the 11th shrink removes all remaining area
        for s in g.ships.values():
            s.hp = 1e9
        for _ in range(4500):  # 225s
            if g.over:
                break
            g.update()
        self.assertEqual(g.circle_radius, 0.0)
        self.assertFalse(any(s.alive for s in g.ships.values()))
    def test_initial_circle_hugs_outermost_sectors(self):
        mx = 0.0
        for q, r, _k in game.sector_centers():
            cx, cy = game.hex_center(q, r)
            for i in range(6):
                a = math.pi / 3.0 * i
                mx = max(mx, math.hypot(cx + game.HEX_EDGE * math.cos(a), cy + game.HEX_EDGE * math.sin(a)))
        self.assertAlmostEqual(game.CIRCLE_RADIUS_0, round(mx, 1), places=1)
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 350.0)])
        for q, r, _k in game.sector_centers():
            cx, cy = game.hex_center(q, r)
            for i in range(6):
                a = math.pi / 3.0 * i
                self.assertLessEqual(
                    math.hypot(cx + game.HEX_EDGE * math.cos(a), cy + game.HEX_EDGE * math.sin(a)),
                    g.circle_radius + 1e-6,
                )

    def test_circle_reaches_min_radius_by_end(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 80.0), (0.0, -80.0)])
        for _ in range(4000):  # 200s: 10 shrinks
            if g.over:
                break
            g.update()
        self.assertAlmostEqual(g.circle_radius, game.CIRCLE_MIN_RADIUS, places=1)

    def test_circle_shrinks_every_20s(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 1000.0)])
        self.assertAlmostEqual(g.circle_radius, game.CIRCLE_RADIUS_0, places=1)
        for _ in range(400):  # 20s
            g.update()
        self.assertAlmostEqual(g.circle_radius, game.CIRCLE_RADIUS_0 - game.CIRCLE_SHRINK_AMOUNT, places=2)
        self.assertAlmostEqual(g.circle_next_shrink_at, 40.0)

    def test_ships_outside_circle_die(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 500.0)])
        g.circle_radius = 200.0
        g.circle_next_radius = 160.0
        g.circle_next_shrink_at = g.elapsed
        g.update()
        self.assertFalse(g.ships["2"].alive)
        self.assertTrue(g.ships["1"].alive)

    def test_belts_outside_circle_hidden_and_snap_skips(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (0.0, 1000.0)], rng=random.Random(5))
        g.circle_radius = 400.0
        g.circle_next_radius = 360.0
        g.circle_next_shrink_at = g.elapsed
        g.update()
        self.assertTrue(any(b.get("hidden") for b in g.belts))
        hidden = [b for b in g.belts if b.get("hidden")]
        self.assertTrue(hidden)
        bx, by = game.snap_to_belt(hidden[0]["x"], hidden[0]["y"], g.belts)
        self.assertFalse(any(b["x"] == bx and b["y"] == by and b.get("hidden") for b in g.belts))


class WinConditionTest(unittest.TestCase):
    def test_last_ship_standing_wins(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        b = g.ships["2"]
        b.hp = -1.0
        for _ in range(2):
            g.update()
        self.assertTrue(g.over)
        self.assertEqual(g.ranking[0]["id"], "1")
        self.assertTrue(g.ranking[0]["alive"])

    def test_timer_expiry_11th_shrink_kills_everyone(self):
        g = make_game(["battery", "battery"], positions=[(80.0, 0.0), (-80.0, 0.0)])
        g.elapsed = game.MATCH_SECONDS - 0.01
        g.update()
        self.assertTrue(g.over)
        self.assertEqual(g.circle_radius, 0.0)
        self.assertEqual(len(g.ranking), 2)
        self.assertFalse(any(r["alive"] for r in g.ranking))


class ChainRayTest(unittest.TestCase):
    def test_chain_ray_damage_interval_and_value(self):
        g = make_game(["chain_ray", "chain_ray"], positions=[(0.0, 0.0), (100.0, 0.0)])
        a, b = g.ships["1"], g.ships["2"]
        for _ in range(4):  # 0.2s at 20Hz = one beam tick
            g.update()
        self.assertAlmostEqual(a.hp, game.SHIP_HP - 630 * 0.2, places=1)
        self.assertAlmostEqual(b.hp, game.SHIP_HP - 630 * 0.2, places=1)

    def test_chain_ray_range_boundary(self):
        g = make_game(["chain_ray", "battery"], positions=[(0.0, 0.0), (160.0, 0.0)])
        for _ in range(4):
            g.update()
        self.assertLess(g.ships["2"].hp, game.SHIP_HP)  # 160 AU is inside range
        g2 = make_game(["chain_ray", "battery"], positions=[(0.0, 0.0), (161.0, 0.0)])
        for _ in range(20):
            g2.update()
        self.assertEqual(g2.ships["2"].hp, game.SHIP_HP)  # 161 AU is outside range

    def test_chain_ray_three_second_target_switch_delay(self):
        g = make_game(["chain_ray", "battery", "battery"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (120.0, 0.0)])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        for _ in range(4):  # a fires at b once
            g.update()
        self.assertLess(b.hp, game.SHIP_HP)
        c_hp_before = c.hp
        b.hp = -1.0
        for _ in range(60):  # 3s switch window: no shots at c
            g.update()
        self.assertEqual(c.hp, c_hp_before)
        for _ in range(5):  # after the switch window, c takes a beam tick
            g.update()
        self.assertLess(c.hp, c_hp_before)

    def test_chain_ray_support_boosts_damage(self):
        g = make_game(["chain_ray", "chain_ray", "battery"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (140.0, 0.0)])
        a, s1, e = g.ships["1"], g.ships["2"], g.ships["3"]
        a.team = 1
        s1.team = 1
        g.toggle_chain_mode("2")  # s1 -> support
        for _ in range(4):
            g.update()
        self.assertEqual(a.chain_links, 1)
        self.assertEqual(s1.chain_linked_to, "1")
        self.assertIsNone(s1.target_id)
        # e takes only a's boosted shot: 630 * 1.2 * 0.2
        self.assertAlmostEqual(e.hp, game.SHIP_HP - 630 * 1.2 * 0.2, places=1)

    def test_chain_ray_two_supports_cap(self):
        g = make_game(["chain_ray", "chain_ray", "chain_ray", "chain_ray", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0), (-50.0, 0.0), (100.0, 0.0), (150.0, 0.0)])
        a, s1, s2, s3, e = (g.ships[str(i)] for i in range(1, 6))
        for s in (a, s1, s2, s3):
            s.team = 1
        g.toggle_chain_mode("2")
        g.toggle_chain_mode("3")
        g.toggle_chain_mode("4")
        for _ in range(4):
            g.update()
        self.assertEqual(a.chain_links, 2)
        self.assertEqual(s1.chain_linked_to, "1")
        self.assertEqual(s2.chain_linked_to, "1")
        self.assertIsNone(s3.chain_linked_to)
        # a deals 630 * 1.4 * 0.2 per beam tick
        self.assertAlmostEqual(e.hp, game.SHIP_HP - 630 * 1.4 * 0.2, places=1)

    def test_chain_ray_link_range_boundary(self):
        g = make_game(["chain_ray", "chain_ray"], positions=[(0.0, 0.0), (361.0, 0.0)])
        a, s1 = g.ships["1"], g.ships["2"]
        a.team = s1.team = 1
        g.toggle_chain_mode("2")
        for _ in range(2):
            g.update()
        self.assertEqual(a.chain_links, 0)
        self.assertIsNone(s1.chain_linked_to)

        g2 = make_game(["chain_ray", "chain_ray"], positions=[(0.0, 0.0), (360.0, 0.0)])
        a2, s2 = g2.ships["1"], g2.ships["2"]
        a2.team = s2.team = 1
        g2.toggle_chain_mode("2")
        for _ in range(2):
            g2.update()
        self.assertEqual(a2.chain_links, 1)
        self.assertEqual(s2.chain_linked_to, "1")

    def test_chain_ray_ffa_has_no_links(self):
        g = make_game(["chain_ray", "chain_ray"], positions=[(0.0, 0.0), (100.0, 0.0)])
        g.toggle_chain_mode("2")
        for _ in range(2):
            g.update()
        self.assertEqual(g.ships["1"].chain_links, 0)
        self.assertIsNone(g.ships["2"].chain_linked_to)

    def test_chain_ray_support_mode_targets_nothing(self):
        g = make_game(["chain_ray", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)])
        self.assertTrue(g.toggle_chain_mode("1"))
        self.assertEqual(g.ships["1"].chain_mode, "support")
        self.assertEqual(g._current_targets(g.ships["1"]), [])
        self.assertFalse(g.toggle_chain_mode("2"))  # non-chain-ray cannot toggle
        self.assertTrue(g.toggle_chain_mode("1"))
        self.assertEqual(g.ships["1"].chain_mode, "attack")

    def test_chain_ray_idle_intercepts_missile_with_boosted_range(self):
        g = make_game(["chain_ray", "chain_ray", "rocket_launcher"],
                      positions=[(0.0, 0.0), (100.0, 0.0), (500.0, 0.0)])
        a, s1 = g.ships["1"], g.ships["2"]
        a.team = s1.team = 1
        g.toggle_chain_mode("2")
        g.missiles.append(game.Missile(
            id=1, from_id="3", x=190.0, y=0.0, dest_x=0.0, dest_y=0.0,
            weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
            hp=1000.0, max_hp=1000.0))
        g.update()
        self.assertEqual(a.chain_links, 1)  # range boosted to 192 AU
        ms = g.missiles[0]
        self.assertAlmostEqual(ms.hp, 1000.0 - 630 * 1.2 * 0.2, places=1)
        self.assertTrue(any(ev.get("to") == "m1" for ev in g.events))

    def test_chain_ray_snapshot_fields(self):
        g = make_game(["chain_ray", "chain_ray"], positions=[(0.0, 0.0), (100.0, 0.0)])
        a, s1 = g.ships["1"], g.ships["2"]
        a.team = s1.team = 1
        g.toggle_chain_mode("2")
        g.update()
        snap = g.snapshot()
        by_id = {sh["id"]: sh for sh in snap["ships"]}
        self.assertEqual(by_id["1"]["chain_mode"], "attack")
        self.assertEqual(by_id["1"]["chain_links"], 1)
        self.assertEqual(by_id["2"]["chain_mode"], "support")
        self.assertEqual(by_id["2"]["chain_linked_to"], "1")


class BlastShieldTest(unittest.TestCase):
    def test_blast_shield_activation_duration_cd(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)],
                      shields=["blast", "none"])
        a = g.ships["1"]
        self.assertTrue(g.activate_shield("1"))
        self.assertEqual(a.shield_phase, "active")
        self.assertEqual(a.shield_hp, 20000.0)
        for _ in range(900):  # 45s duration
            g.update()
        self.assertEqual(a.shield_phase, "cooling")
        for _ in range(300):  # CD counted from activation: 60s total -> ready
            g.update()
        self.assertEqual(a.shield_phase, "ready")

    def test_blast_shield_full_and_partial_absorption(self):
        g = make_game(["rocket_launcher", "rocket_launcher", "battery"],
                      positions=[(0.0, 0.0), (300.0, 0.0), (100.0, 0.0)],
                      shields=["blast", "none", "none"])
        a, _b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        g.activate_shield("1")
        ms = game.Missile(id=1, from_id="2", x=100.0, y=0.0, dest_x=100.0, dest_y=0.0,
                          weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
                          hp=1000.0, max_hp=1000.0)
        g._explode_missile(ms)
        self.assertEqual(a.hp, 10000.0)
        self.assertEqual(c.hp, 10000.0)
        self.assertAlmostEqual(a.shield_hp, 20000.0 - 9850.0, places=1)

        # partial absorption: low shield strength runs out, leftover hits targets
        g2 = make_game(["rocket_launcher", "rocket_launcher", "battery"],
                       positions=[(0.0, 0.0), (300.0, 0.0), (100.0, 0.0)],
                       shields=["blast", "none", "none"])
        a2, _b2, c2 = g2.ships["1"], g2.ships["2"], g2.ships["3"]
        g2.activate_shield("1")
        a2.shield_hp = 5000.0
        ms2 = game.Missile(id=1, from_id="2", x=100.0, y=0.0, dest_x=100.0, dest_y=0.0,
                           weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
                           hp=1000.0, max_hp=1000.0)
        g2._explode_missile(ms2)
        self.assertAlmostEqual(c2.hp, 10000.0 - 4850.0, places=1)
        self.assertEqual(a2.shield_phase, "cooling")
        self.assertEqual(a2.shield_hp, 0.0)

    def test_blast_shield_origin_out_of_range(self):
        g = make_game(["rocket_launcher", "rocket_launcher", "battery"],
                      positions=[(0.0, 0.0), (300.0, 0.0), (200.0, 0.0)],
                      shields=["blast", "none", "none"])
        a, _b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        g.activate_shield("1")
        ms = game.Missile(id=1, from_id="2", x=200.0, y=0.0, dest_x=200.0, dest_y=0.0,
                          weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
                          hp=1000.0, max_hp=1000.0)
        g._explode_missile(ms)
        self.assertAlmostEqual(c.hp, 10000.0 - 9850.0, places=1)  # full damage
        self.assertEqual(a.shield_hp, 20000.0)  # origin 200 AU away: no reduction

    def test_blast_shield_reduces_suppression(self):
        g = make_game(["rocket_launcher", "rocket_launcher", "battery"],
                      positions=[(0.0, 0.0), (300.0, 0.0), (100.0, 0.0)],
                      shields=["blast", "none", "none"])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        g.activate_shield("1")
        ms = game.Missile(id=1, from_id="2", x=100.0, y=0.0, dest_x=100.0, dest_y=0.0,
                          weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
                          hp=1000.0, max_hp=1000.0,
                          suppression_damage=2500.0, suppression_blast=80.0)
        g._destroy_missile(ms, b)
        self.assertEqual(c.hp, 10000.0)  # fully absorbed
        self.assertAlmostEqual(a.shield_hp, 20000.0 - 2500.0, places=1)

    def test_blast_shield_reduces_pulse(self):
        g = make_game(["pulse", "battery", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)],
                      shields=["none", "blast", "none"])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        g.activate_shield("2")
        a.fire_ticks = 0
        g.update()
        self.assertAlmostEqual(b.hp, 10000.0 - 704 * 0.5, places=1)  # c's direct shot not absorbed
        self.assertEqual(c.hp, 10000.0)  # pulse fully absorbed by the blast shield
        self.assertAlmostEqual(b.shield_hp, 20000.0 - 18000.0, places=1)

    def test_blast_shield_reduces_impulse_aura(self):
        g = make_game(["battery", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0)],
                      shields=["impulse", "blast"])
        a, b = g.ships["1"], g.ships["2"]
        a.waypoints = [(200.0, 0.0)]
        g.update()  # get moving; both ships exchange one battery shot (704*0.5)
        self.assertTrue(g.activate_shield("1"))  # impulse shield while moving
        self.assertTrue(g.activate_shield("2"))  # blast shield
        g.update()  # aura tick: 2400 * 0.05 = 120, absorbed by the blast shield
        self.assertAlmostEqual(b.hp, 10000.0 - 704 * 0.5, places=1)  # direct shot not absorbed
        self.assertAlmostEqual(b.shield_hp, 20000.0 - 120.0, places=1)

    def test_blast_shield_does_not_absorb_direct_damage(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (100.0, 0.0)],
                      shields=["blast", "none"])
        a = g.ships["1"]
        g.activate_shield("1")
        for _ in range(10):
            g.update()
        self.assertLess(a.hp, 10000.0)
        self.assertEqual(a.shield_hp, 20000.0)

    def test_blast_shield_multiple_shields_weakest_first(self):
        g = make_game(["rocket_launcher", "battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (300.0, 0.0), (50.0, 0.0), (60.0, 0.0)],
                      shields=["none", "none", "blast", "blast"])
        _a, b, s1, s2 = g.ships["1"], g.ships["2"], g.ships["3"], g.ships["4"]
        g.activate_shield("3")
        g.activate_shield("4")
        s1.shield_hp = 5000.0
        s2.shield_hp = 20000.0
        ms = game.Missile(id=1, from_id="2", x=100.0, y=0.0, dest_x=100.0, dest_y=0.0,
                          weapon="rocket_launcher", speed=25.0, damage=20000.0, blast=150.0,
                          hp=1000.0, max_hp=1000.0)
        g._explode_missile(ms)
        self.assertEqual(s1.shield_hp, 0.0)
        self.assertEqual(s1.shield_phase, "cooling")
        self.assertAlmostEqual(s2.shield_hp, 20000.0 - 15000.0, places=1)
        self.assertEqual(s1.hp, 10000.0)
        self.assertEqual(s2.hp, 10000.0)

    def test_blast_shield_same_team_aoe_is_ignored(self):
        g = make_game(["rocket_launcher", "battery", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)],
                      shields=["none", "blast", "none"])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        b.team = 1  # same team as the missile owner
        g.activate_shield("2")
        ms = game.Missile(id=1, from_id="1", x=100.0, y=0.0, dest_x=100.0, dest_y=0.0,
                          weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
                          hp=1000.0, max_hp=1000.0)
        g._explode_missile(ms)
        self.assertEqual(b.shield_hp, 20000.0)  # friendly fire is disabled
        self.assertEqual(b.hp, 10000.0)
        self.assertAlmostEqual(c.hp, 10000.0 - 9850.0, places=1)
        suppressed = game.Missile(
            id=2, from_id="1", x=100.0, y=0.0,
            dest_x=100.0, dest_y=0.0, weapon="rocket_launcher",
            speed=25.0, damage=9850.0, blast=120.0, hp=1000.0,
            max_hp=1000.0, suppression_damage=2500.0,
            suppression_blast=80.0,
        )
        g._destroy_missile(suppressed, a)
        self.assertEqual(b.hp, 10000.0)

    def test_blast_shield_snapshot(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)],
                      shields=["blast", "none"])
        g.activate_shield("1")
        snap = g.snapshot()
        ship1 = next(s for s in snap["ships"] if s["id"] == "1")
        self.assertEqual(ship1["shield"], "blast")
        self.assertEqual(ship1["shield_phase"], "active")
        self.assertEqual(ship1["shield_hp"], 20000.0)
        self.assertAlmostEqual(ship1["shield_timer"], 45.0, places=1)


class AllyShieldTest(unittest.TestCase):
    def test_ally_shield_activation_duration_cd(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)],
                      shields=["ally", "none"])
        a = g.ships["1"]
        self.assertTrue(g.activate_shield("1"))
        self.assertEqual(a.shield_phase, "active")
        self.assertEqual(a.shield_hp, 20000.0)
        for _ in range(900):  # 45s duration
            g.update()
        self.assertEqual(a.shield_phase, "cooling")
        for _ in range(300):  # CD counted from activation: 60s total -> ready
            g.update()
        self.assertEqual(a.shield_phase, "ready")

    def test_ally_shield_protects_friendly_ship(self):
        g = make_game(["battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)],
                      shields=["ally", "none", "none"])
        carrier, friend, enemy = g.ships["1"], g.ships["2"], g.ships["3"]
        carrier.team = 1
        friend.team = 1
        g.activate_shield("1")
        for _ in range(10):  # one battery shot each
            g.update()
        self.assertEqual(friend.hp, 10000.0)  # absorbed by the ally shield
        self.assertAlmostEqual(carrier.shield_hp, 20000.0 - 704 * 0.5, places=1)
        self.assertAlmostEqual(enemy.hp, 10000.0 - 704 * 0.5 * 2, places=1)

    def test_ally_shield_does_not_protect_carrier(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (50.0, 0.0)],
                      shields=["ally", "none"])
        carrier, enemy = g.ships["1"], g.ships["2"]
        g.activate_shield("1")
        for _ in range(10):
            g.update()
        self.assertAlmostEqual(carrier.hp, 10000.0 - 704 * 0.5, places=1)
        self.assertEqual(carrier.shield_hp, 20000.0)

    def test_ally_shield_range_boundary(self):
        g = make_game(["battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (160.0, 0.0), (200.0, 0.0)],
                      shields=["ally", "none", "none"])
        carrier, friend, enemy = g.ships["1"], g.ships["2"], g.ships["3"]
        carrier.team = 1
        friend.team = 1
        g.activate_shield("1")
        for _ in range(10):
            g.update()
        self.assertEqual(friend.hp, 10000.0)  # 160 AU: inside the area
        self.assertAlmostEqual(carrier.shield_hp, 20000.0 - 704 * 0.5, places=1)

        g2 = make_game(["battery", "battery", "battery"],
                       positions=[(0.0, 0.0), (161.0, 0.0), (200.0, 0.0)],
                       shields=["ally", "none", "none"])
        carrier2, friend2, _enemy2 = g2.ships["1"], g2.ships["2"], g2.ships["3"]
        carrier2.team = 1
        friend2.team = 1
        g2.activate_shield("1")
        for _ in range(10):
            g2.update()
        self.assertAlmostEqual(friend2.hp, 10000.0 - 704 * 0.5, places=1)  # 161 AU: outside
        self.assertEqual(carrier2.shield_hp, 20000.0)

    def test_ally_shield_different_team_not_protected(self):
        g = make_game(["battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)],
                      shields=["ally", "none", "none"])
        carrier, friend, _enemy = g.ships["1"], g.ships["2"], g.ships["3"]
        g.activate_shield("1")  # friend keeps its own team (2) -> not covered
        for _ in range(10):
            g.update()
        # carrier and the enemy both fire at the friend (both are hostile to it)
        self.assertAlmostEqual(friend.hp, 10000.0 - 704 * 0.5 * 2, places=1)
        self.assertEqual(carrier.shield_hp, 20000.0)

    def test_ally_shield_protects_from_aoe(self):
        g = make_game(["rocket_launcher", "battery", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)],
                      shields=["ally", "none", "none"])
        carrier, friend, enemy = g.ships["1"], g.ships["2"], g.ships["3"]
        carrier.team = 1
        friend.team = 1
        g.activate_shield("1")
        ms = game.Missile(id=1, from_id="3", x=100.0, y=0.0, dest_x=100.0, dest_y=0.0,
                          weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
                          hp=1000.0, max_hp=1000.0)
        g._explode_missile(ms)
        self.assertEqual(friend.hp, 10000.0)  # absorbed by the ally shield
        self.assertAlmostEqual(carrier.shield_hp, 20000.0 - 9850.0, places=1)
        self.assertAlmostEqual(carrier.hp, 10000.0 - 9850.0, places=1)  # carrier not covered

    def test_ally_shield_applies_after_own_shield(self):
        g = make_game(["battery", "battery"],
                      positions=[(0.0, 0.0), (50.0, 0.0)],
                      shields=["ally", "omega"])
        carrier, friend = g.ships["1"], g.ships["2"]
        carrier.team = 1
        friend.team = 1
        g.activate_shield("1")
        g.activate_shield("2")
        g._apply_damage(friend, 15000.0)
        self.assertEqual(friend.hp, 10000.0)
        self.assertEqual(friend.shield_hp, 0.0)
        self.assertEqual(friend.shield_phase, "cooling")
        self.assertAlmostEqual(carrier.shield_hp, 20000.0 - 4000.0, places=1)

    def test_ally_shield_multiple_weakest_first(self):
        g = make_game(["battery", "battery", "battery", "battery"],
                      positions=[(0.0, 0.0), (60.0, 0.0), (30.0, 0.0), (100.0, 0.0)],
                      shields=["ally", "ally", "none", "none"])
        c1, c2, friend, _enemy = g.ships["1"], g.ships["2"], g.ships["3"], g.ships["4"]
        for s in (c1, c2, friend):
            s.team = 1
        g.activate_shield("1")
        g.activate_shield("2")
        c1.shield_hp = 5000.0
        c2.shield_hp = 20000.0
        g._apply_damage(friend, 12000.0)
        self.assertEqual(c1.shield_hp, 0.0)
        self.assertEqual(c1.shield_phase, "cooling")
        self.assertAlmostEqual(c2.shield_hp, 20000.0 - 7000.0, places=1)
        self.assertEqual(friend.hp, 10000.0)

    def test_ally_shield_protects_friendly_missile(self):
        g = make_game(["rocket_launcher", "battery", "battery"],
                      positions=[(600.0, 0.0), (0.0, 0.0), (180.0, 0.0)],
                      shields=["none", "ally", "none"])
        a, carrier, e = g.ships["1"], g.ships["2"], g.ships["3"]
        a.team = 1
        carrier.team = 1
        g.activate_shield("2")
        g.missiles.append(game.Missile(
            id=1, from_id="1", x=100.0, y=0.0, dest_x=500.0, dest_y=0.0,
            weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
            hp=1000.0, max_hp=1000.0))
        for _ in range(2):
            g.update()
        ms = next(m for m in g.missiles if m.id == 1)
        self.assertAlmostEqual(ms.hp, 1000.0, places=1)  # interception fully absorbed
        self.assertAlmostEqual(carrier.shield_hp, 20000.0 - 704 * 0.5, places=1)

    def test_ally_shield_missile_destroyed_when_leftover(self):
        g = make_game(["rocket_launcher", "battery", "battery"],
                      positions=[(600.0, 0.0), (0.0, 0.0), (180.0, 0.0)],
                      shields=["none", "ally", "none"])
        a, carrier, _e = g.ships["1"], g.ships["2"], g.ships["3"]
        a.team = 1
        carrier.team = 1
        g.activate_shield("2")
        carrier.shield_hp = 100.0
        g.missiles.append(game.Missile(
            id=99, from_id="1", x=100.0, y=0.0, dest_x=500.0, dest_y=0.0,
            weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
            hp=200.0, max_hp=200.0))
        g.update()
        self.assertFalse(any(m.id == 99 for m in g.missiles))  # leftover damage destroys it
        self.assertEqual(carrier.shield_phase, "cooling")
        self.assertEqual(carrier.shield_hp, 0.0)

    def test_ally_shield_protects_missile_from_impulse_aura(self):
        g = make_game(["battery", "battery", "rocket_launcher"],
                      positions=[(0.0, 0.0), (120.0, 0.0), (400.0, 0.0)],
                      shields=["impulse", "ally", "none"])
        impulse_ship, carrier, launcher = g.ships["1"], g.ships["2"], g.ships["3"]
        impulse_ship.team = 1
        launcher.team = 2  # missile is friendly to the ally carrier
        g.activate_shield("2")
        impulse_ship.waypoints = [(200.0, 0.0)]
        g.update()  # start moving; ships exchange one battery shot
        g.activate_shield("1")  # impulse shield while moving
        g.missiles.append(game.Missile(
            id=1, from_id="3", x=50.0, y=0.0, dest_x=500.0, dest_y=0.0,
            weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
            hp=1000.0, max_hp=1000.0))
        g.update()  # aura tick: 2400*0.05 = 120, absorbed by the ally shield
        ms = next(m for m in g.missiles if m.id == 1)
        self.assertAlmostEqual(ms.hp, 1000.0, places=1)
        self.assertAlmostEqual(carrier.shield_hp, 20000.0 - 120.0, places=1)
        self.assertAlmostEqual(carrier.hp, 10000.0 - 704 * 0.5, places=1)  # only the first exchange

    def test_ally_shield_snapshot(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)],
                      shields=["ally", "none"])
        g.activate_shield("1")
        snap = g.snapshot()
        ship1 = next(s for s in snap["ships"] if s["id"] == "1")
        self.assertEqual(ship1["shield"], "ally")
        self.assertEqual(ship1["shield_phase"], "active")
        self.assertEqual(ship1["shield_hp"], 20000.0)
        self.assertAlmostEqual(ship1["shield_timer"], 45.0, places=1)


class CerberusTest(unittest.TestCase):
    def test_cerberus_off_and_invalid_level(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)])
        self.assertEqual([s for s in g.ships.values() if s.cerberus_type], [])
        g2 = game.Game(
            [SimpleNamespace(id=1, name="A", weapon="battery", shield="none")],
            spawn_positions=[(0.0, 0.0)], cerberus_level="bogus")
        self.assertEqual([s for s in g2.ships.values() if s.cerberus_type], [])

    def test_cerberus_spawns_per_level(self):
        players = [
            SimpleNamespace(id=1, name="A", weapon="battery", shield="none"),
            SimpleNamespace(id=2, name="B", weapon="battery", shield="none"),
        ]
        for lvl in ("very_low", "low", "mid", "high"):
            found = False
            for seed in range(1, 25):
                g = game.Game(players, spawn_positions=[(0.0, 0.0), (300.0, 0.0)],
                              rng=random.Random(seed), cerberus_level=lvl)
                cerbs = [s for s in g.ships.values() if s.cerberus_type]
                self.assertLessEqual(len(cerbs), 100)
                for c in cerbs:
                    self.assertEqual(c.player_id, 0)
                    self.assertEqual(c.team, 0)
                    self.assertIn(c.cerberus_type,
                                  ("sentinel", "guardian", "colossus", "interceptor",
                                   "bomber", "phoenix", "storm"))
                    self.assertGreater(c.hp, 0)
                if cerbs:
                    found = True
                    break
            # very_low/mid/high always have a guaranteed spawn; low may roll zero
            if lvl != "low":
                self.assertTrue(found, f"{lvl} should always spawn cerberus")

    def test_cerberus_attacks_nearest_player(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)])
        p = g.ships["1"]
        g._add_cerberus("sentinel", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 50.0, 0.0
        for _ in range(10):  # 0.5s: one sentinel shot
            g.update()
        self.assertAlmostEqual(p.hp, 10000.0 - 200 * 0.5, places=1)
        self.assertGreater(c.hp, 0.0)

    def test_cerberus_chases_target_destination(self):
        g = make_game(["battery", "battery"], positions=[(150.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("colossus", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 0.0, 0.0
        p = g.ships["1"]
        p.waypoints = [(100.0, 0.0)]
        self.assertEqual(g._cerberus_goal(p), (100.0, 0.0))  # final destination
        for _ in range(3):
            g.update()
        self.assertTrue(c.cerberus_awake)
        self.assertEqual(c.waypoints, [(100.0, 0.0)])  # sailing to the destination
        self.assertGreater(c.x, 0.0)
        self.assertIsNone(c.parked_at)

    def test_cerberus_goal_parked_belt_and_nearest_belt(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 200.0)])
        p = g.ships["1"]
        p.parked_at = (60.0, -40.0)
        self.assertEqual(g._cerberus_goal(p), (60.0, -40.0))  # docking belt
        p.parked_at = None
        p.waypoints = [(80.0, 0.0), (120.0, 30.0)]
        self.assertEqual(g._cerberus_goal(p), (120.0, 30.0))  # final destination
        p.waypoints = []
        gx, gy = g._cerberus_goal(p)
        self.assertTrue(any(math.hypot(gx - b["x"], gy - b["y"]) < 0.01 for b in g.belts))

    def test_cerberus_dormant_until_player_in_sector(self):
        g = make_game(["battery", "battery"], positions=[(300.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("colossus", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 0.0, 0.0
        for _ in range(10):
            g.update()
        self.assertFalse(c.cerberus_awake)
        self.assertEqual((round(c.x, 3), round(c.y, 3)), (0.0, 0.0))  # did not move
        self.assertEqual(g.ships["1"].hp, 10000.0)  # no attack while dormant
        g.ships["1"].x, g.ships["1"].y = 100.0, 0.0  # enter the center sector
        for _ in range(10):
            g.update()
        self.assertTrue(c.cerberus_awake)

    def test_cerberus_stops_when_player_leaves_sector(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("sentinel", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 0.0, 0.0
        for _ in range(5):
            g.update()
        self.assertTrue(c.cerberus_awake)
        g.ships["1"].x, g.ships["1"].y = 300.0, 0.0  # leave the center sector
        for _ in range(5):
            g.update()
        self.assertFalse(c.cerberus_awake)
        self.assertEqual(c.waypoints, [])

    def test_player_weapon_targets_cerberus(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)])
        g._add_cerberus("colossus", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 50.0, 0.0
        for _ in range(10):
            g.update()
        self.assertLess(c.hp, 15000.0)

    def test_mass_battery_hits_cerberus(self):
        g = make_game(["mass_battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)])
        p = g.ships["1"]
        for i in range(2):
            g._add_cerberus("sentinel", 0.0, 0.0, 0, 0)
            s = g.ships[f"c{i + 1}"]
            s.x, s.y = (50.0, 0.0) if i == 0 else (0.0, 50.0)
        for _ in range(10):
            g.update()
        for i in range(1, 3):
            self.assertLess(g.ships[f"c{i}"].hp, 600.0)

    def test_colossus_laser_ramps(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)])
        p = g.ships["1"]
        c = game.Ship(id="c1", player_id=0, name="巨像", weapon="colossus_laser",
                      color="#FEAFCD", x=50.0, y=0.0, hp=15000.0, max_hp=15000.0)
        c.team = 0
        c.cerberus_type = "colossus"
        c.cerberus_sector = (0, 0)
        g.ships["c1"] = c
        for _ in range(60):  # 3s: stage 0 (60 dps -> 12 per tick)
            g.update()
        self.assertAlmostEqual(p.hp, 10000.0 - 15 * 60 * 0.2, delta=5.0)
        for _ in range(60):  # 3s: stage 1 (150 dps -> 30 per tick)
            g.update()
        self.assertAlmostEqual(p.hp, 10000.0 - 15 * 60 * 0.2 - 15 * 150 * 0.2, delta=8.0)
        for _ in range(60):  # 3s: stage 2 (500 dps -> 100 per tick)
            g.update()
        self.assertAlmostEqual(p.hp, 10000.0 - 15 * 60 * 0.2 - 15 * 150 * 0.2 - 15 * 500 * 0.2, delta=15.0)

    def test_interceptor_multi_target(self):
        g = make_game(["battery", "battery", "battery"], positions=[(0.0, 0.0), (50.0, 0.0), (0.0, 50.0)])
        c = game.Ship(id="c1", player_id=0, name="拦截者", weapon="interceptor_mbattery",
                      color="#FEAFCD", x=0.0, y=0.0, hp=4500.0, max_hp=4500.0)
        c.team = 0
        c.cerberus_type = "interceptor"
        c.cerberus_sector = (0, 0)
        g.ships["c1"] = c
        for _ in range(10):
            g.update()
        self.assertEqual(len(g._current_targets(c)), 3)
        shots = {ev["to"] for ev in g.events if ev["kind"] == "shot" and ev["from"] == "c1"}
        self.assertEqual(shots, {"1", "2", "3"})

    def test_cerberus_not_counted_in_remaining_and_end(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 0.0)])
        g._add_cerberus("sentinel", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 200.0, 0.0
        g.ships["2"].hp = -1.0
        for _ in range(2):
            g.update()
        self.assertTrue(g.over)
        self.assertEqual(g.snapshot()["remaining"], 1)
        self.assertFalse(any(r["player_id"] == 0 for r in g.ranking))

    def test_cerberus_killed_by_circle(self):
        g = make_game(["battery"], positions=[(0.0, 0.0)])
        g._add_cerberus("sentinel", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 99999.0, 0.0
        g._apply_circle()
        self.assertEqual(c.hp, 0.0)

    def test_cerberus_snapshot(self):
        g = make_game(["battery"], positions=[(0.0, 0.0)])
        g._add_cerberus("sentinel", 0.0, 0.0, 0, 0)
        snap = g.snapshot()
        cerb = next(s for s in snap["ships"] if s["id"] == "c1")
        self.assertEqual(cerb["player_id"], 0)
        self.assertEqual(cerb["cerberus_type"], "sentinel")

    def test_cerberus_waits_before_continuing_chase(self):
        g = make_game(["battery", "battery"], positions=[(150.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("colossus", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 0.0, 0.0
        p = g.ships["1"]
        p.parked_at = (150.0, 0.0)
        p.x, p.y = 150.0, -35.0
        for _ in range(80):  # cerberus is en route to the first goal
            g.update()
        self.assertTrue(c.waypoints)  # sailing is not interrupted
        # target moves to another belt inside the same sector before arrival
        p.parked_at = (-150.0, 0.0)
        p.x, p.y = -150.0, -35.0
        for _ in range(400):  # finish the sail, arrive, then start the pause
            g.update()
            if not c.waypoints and c.cerberus_pause_ticks > 0:
                break
        self.assertTrue(c.cerberus_awake)
        self.assertEqual(c.waypoints, [])
        self.assertGreater(c.cerberus_pause_ticks, 0)  # random wait before re-chasing
        wps = list(c.waypoints)
        for _ in range(10):
            g.update()
        self.assertEqual(c.waypoints, wps)  # still waiting

    def test_cerberus_never_leaves_home_sector(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("colossus", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 0.0, 0.0
        p = g.ships["1"]
        p.waypoints = [(400.0, 0.0)]  # destination far outside the center sector
        for _ in range(400):
            g.update()
            if not c.alive:
                break
        rad = game.HEX_EDGE * math.sqrt(3.0) / 2.0
        self.assertLessEqual(math.hypot(c.x, c.y), rad + 1.0)  # stayed in its sector
        self.assertGreater(c.x, 100.0)  # it did chase toward the target

    def test_interceptor_patrols_map(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("interceptor", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 0.0, 0.0
        g.update()
        self.assertTrue(c.cerberus_awake)
        self.assertTrue(c.waypoints)  # picked a patrol target
        wx, wy = c.waypoints[0]
        self.assertTrue(any(math.hypot(wx - b["x"], wy - b["y"]) < 0.01 for b in g.belts))
        for _ in range(60):  # no player in its home sector, but it still patrols
            g.update()
        self.assertGreater(math.hypot(c.x, c.y), 0.0)  # sailed somewhere

    def test_cerberus_finishes_sail_after_player_leaves(self):
        g = make_game(["battery", "battery"], positions=[(150.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("colossus", 0.0, 0.0, 0, 0)
        c = g.ships["c1"]
        c.x, c.y = 0.0, 0.0
        p = g.ships["1"]
        p.parked_at = (150.0, 0.0)
        p.x, p.y = 150.0, -35.0
        for _ in range(20):  # cerberus is sailing toward the parked belt
            g.update()
        self.assertTrue(c.waypoints)
        # the player leaves the cerberus's home sector mid-sail
        p.x, p.y = 300.0, 0.0
        p.parked_at = None
        wps = list(c.waypoints)
        for _ in range(5):
            g.update()
        self.assertEqual(c.waypoints, wps)  # the sail is not interrupted
        for _ in range(300):  # let the sail finish
            g.update()
            if not c.waypoints:
                break
        self.assertFalse(c.cerberus_awake)
        self.assertEqual(c.waypoints, [])
        self.assertGreater(c.x, 100.0)  # it reached the goal area, then stood by

    def test_no_interceptor_in_player_spawn_sector(self):
        players = [SimpleNamespace(id=1, name="A", weapon="battery", shield="none")]
        for seed in range(1, 12):
            g = game.Game(players, spawn_positions=[(300.0, 0.0)],
                          rng=random.Random(seed), cerberus_level="mid")
            ps = g._sector_of(300.0, 0.0)
            cerbs = [s for s in g.ships.values() if s.cerberus_type and s.cerberus_sector == ps]
            self.assertTrue(all(c.cerberus_type != "interceptor" for c in cerbs),
                            f"seed {seed}: interceptor in player spawn sector")


    def test_bomber_fires_rocket(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (600.0, 600.0)])
        g._add_cerberus("bomber", 0.0, 0.0, 0, 0)
        b = g.ships["c1"]
        b.x, b.y = 0.0, 0.0
        g.update()  # player in the center sector and in the bomber's 400 AU range
        self.assertTrue(b.cerberus_awake)
        self.assertEqual(len(g.missiles), 1)
        ms = g.missiles[0]
        self.assertEqual(ms.weapon, "bomber_launcher")
        self.assertEqual(ms.damage, 2000.0)
        self.assertEqual(ms.hp, 900.0)
        self.assertEqual(ms.blast, 120.0)

    def test_storm_fires_dart_barrage(self):
        g = make_game(["battery", "battery", "battery"], positions=[(80.0, 0.0), (100.0, 0.0), (0.0, 100.0)])
        g._add_cerberus("storm", 0.0, 0.0, 0, 0)
        st = g.ships["c1"]
        st.x, st.y = 0.0, 0.0
        g.update()
        self.assertEqual(len(g.missiles), 3)  # one dart per player in range
        for ms in g.missiles:
            self.assertEqual(ms.weapon, "storm_darts")
            self.assertEqual(ms.damage, 1200.0)
            self.assertEqual(ms.hp, 250.0)

    def test_bomber_fires_at_all_players_in_area(self):
        g = make_game(["battery", "battery", "battery"],
                      positions=[(100.0, 0.0), (300.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("bomber", 0.0, 0.0, 0, 0)
        b = g.ships["c1"]
        b.x, b.y = 0.0, 0.0
        g.update()  # p1 in the bomber's own sector; p2/p3 in adjacent sectors
        self.assertTrue(b.cerberus_awake)
        self.assertEqual(len(g.missiles), 3)  # one missile per player in the area
        for ms in g.missiles:
            self.assertEqual(ms.weapon, "bomber_launcher")

    def test_bomber_missile_suppression(self):
        g = make_game(["rocket_launcher", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("bomber", 0.0, 0.0, 0, 0)
        b = g.ships["c1"]
        b.x, b.y = 0.0, 0.0
        p = g.ships["1"]
        g.update()
        ms = next(m for m in g.missiles if m.weapon == "bomber_launcher")
        ms.x, ms.y = 50.0, 0.0  # destroy it near the player: suppression damage
        g._destroy_missile(ms, p)
        self.assertAlmostEqual(p.hp, 10000.0 - 500.0, places=1)

    def test_bomber_flees_to_far_belt(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("bomber", 0.0, 0.0, 0, 0)
        b = g.ships["c1"]
        b.x, b.y = 0.0, 0.0
        p = g.ships["1"]
        g.update()
        self.assertTrue(b.cerberus_awake)
        belts = [bl for bl in g.belts if not bl.get("hidden")
                 and g._sector_of(bl["x"], bl["y"]) == (0, 0)]
        far = max(belts, key=lambda bl: game._dist(p.x, p.y, bl["x"], bl["y"]))
        self.assertEqual(b.waypoints[0], g._clamp_to_home(b, (far["x"], far["y"])))

    def test_storm_spawns_on_orbit_ring(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("storm", 0.0, 0.0, 0, 0)
        st = g.ships["c1"]
        self.assertAlmostEqual(math.hypot(st.x, st.y), 140.0, places=1)

    def test_storm_orbits_circle(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("storm", 140.0, 0.0, 0, 0, exact=True)
        st = g.ships["c1"]
        for _ in range(100):
            g.update()
        d = math.hypot(st.x, st.y)
        self.assertAlmostEqual(d, 140.0, delta=5.0)  # orbits the 140 AU circle
        self.assertGreater(math.hypot(st.x - 140.0, st.y), 1.0)  # actually moving

    def test_phoenix_ally_shield_protects_cerberus(self):
        g = make_game(["battery", "battery"], positions=[(100.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("phoenix", 0.0, 0.0, 0, 0, exact=True)
        g._add_cerberus("sentinel", 50.0, 0.0, 0, 0, exact=True)
        ph = g.ships["c1"]
        se = g.ships["c2"]
        self.assertEqual(ph.shield, "ally")
        self.assertEqual(ph.shield_phase, "active")
        self.assertEqual(ph.shield_hp, 20000.0)
        for _ in range(10):
            g.update()
        self.assertEqual(se.hp, 600.0)  # sentinel damage fully absorbed by the phoenix
        self.assertAlmostEqual(ph.shield_hp, 20000.0 - 704 * 0.5, places=1)  # player battery shot

    def test_phoenix_shield_permanent(self):
        g = make_game(["battery", "battery"], positions=[(300.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("phoenix", 0.0, 0.0, 0, 0)
        ph = g.ships["c1"]
        for _ in range(2000):  # ~100s, far beyond a normal shield duration
            g.update()
        self.assertEqual(ph.shield_phase, "active")
        self.assertEqual(ph.shield_hp, 20000.0)

    def test_phoenix_spawns_sentinels_on_death(self):
        g = make_game(["battery", "battery"], positions=[(0.0, 0.0), (300.0, 200.0)])
        g._add_cerberus("phoenix", 0.0, 0.0, 0, 0)
        ph = g.ships["c1"]
        ph.hp = -1.0
        g.update()
        self.assertFalse(ph.alive)
        sentinels = [s for s in g.ships.values()
                     if s.cerberus_type == "sentinel" and s.id != "c1"]
        self.assertEqual(len(sentinels), 3)


class CombatModuleTest(unittest.TestCase):
    def make_module_game(self, weapons, positions, modules):
        players = [
            SimpleNamespace(id=i + 1, name=f"P{i + 1}", weapon=weapons[i], shield="none",
                            combat_modules=list(modules[i]))
            for i in range(len(weapons))
        ]
        return game.Game(players, spawn_positions=positions)

    def test_combat_module_equip_and_activate(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 0.0)],
                                  [["emp", "fortify", "solitude", "teleport"], []])
        a = g.ships["1"]
        self.assertEqual(a.combat_modules, ["emp", "fortify", "solitude", "teleport"])
        self.assertTrue(g.activate_module("1", "emp"))
        self.assertFalse(g.activate_module("1", "solitude"))  # passive: cannot activate
        self.assertFalse(g.activate_module("2", "emp"))  # not equipped

    def test_emp_disables_enemies(self):
        g = self.make_module_game(["battery", "battery", "battery"],
                                  [(0.0, 0.0), (100.0, 0.0), (300.0, 200.0)],
                                  [["emp"], [], []])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        g.activate_module("1", "emp")
        self.assertEqual(b.emp_ticks, round(12.5 / game.TICK_DT))
        self.assertEqual(c.emp_ticks, 0)  # outside the 120 AU radius
        b.waypoints = [(200.0, 0.0)]
        for _ in range(10):
            g.update()
        self.assertEqual(b.emp_ticks, round(12.5 / game.TICK_DT) - 10)
        self.assertAlmostEqual(b.x, 100.0, places=1)  # cannot move
        self.assertEqual(a.hp, 10000.0)  # b cannot fire

    def test_emp_cd_from_activation(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["emp"], []])
        g.activate_module("1", "emp")
        self.assertFalse(g.activate_module("1", "emp"))  # cooling down
        for _ in range(round(60.0 / game.TICK_DT) + 2):
            g.update()
        self.assertTrue(g.activate_module("1", "emp"))

    def test_emp_freezes_missiles(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["emp"], []])
        a = g.ships["1"]
        g.missiles.append(game.Missile(
            id=1, from_id="2", x=50.0, y=0.0, dest_x=200.0, dest_y=0.0,
            weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
            hp=1000.0, max_hp=1000.0))
        g.activate_module("1", "emp")
        for _ in range(10):
            g.update()
        ms = g.missiles[0]
        self.assertEqual(ms.emp_ticks, round(12.5 / game.TICK_DT) - 10)
        self.assertAlmostEqual(ms.x, 50.0, places=1)  # frozen in place

    def test_solitude_condition(self):
        g = self.make_module_game(["battery", "battery", "battery"],
                                  [(0.0, 0.0), (100.0, 0.0), (300.0, 200.0)],
                                  [["solitude"], [], []])
        a = g.ships["1"]
        g.update()
        self.assertAlmostEqual(a.damage_mult, 2.03)  # exactly one enemy in the sector
        g.ships["3"].x, g.ships["3"].y = 120.0, 0.0  # second enemy enters the sector
        g.update()
        self.assertAlmostEqual(a.damage_mult, 1.0)
        g.ships["2"].x, g.ships["2"].y = 400.0, 0.0
        g.ships["3"].x, g.ships["3"].y = 400.0, 200.0  # no enemies left in the sector
        g.update()
        self.assertAlmostEqual(a.damage_mult, 1.0)

    def test_fortify_immobilizes_and_boosts(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["fortify"], []])
        a = g.ships["1"]
        g.activate_module("1", "fortify")
        self.assertEqual(a.fortify_ticks, round(12.0 / game.TICK_DT))
        self.assertEqual(a.fortify_cd_ticks, round(60.0 / game.TICK_DT))
        a.waypoints = [(200.0, 0.0)]
        for _ in range(10):
            g.update()
        self.assertAlmostEqual(a.damage_mult, 1.6)
        self.assertAlmostEqual(a.x, 0.0, places=1)  # immobilized
        for _ in range(round(12.0 / game.TICK_DT) + 5):
            g.update()
        self.assertAlmostEqual(a.damage_mult, 1.0)
        self.assertGreater(a.fortify_cd_ticks, 0)  # still cooling down

    def test_fortify_taunts_cerberus(self):
        g = self.make_module_game(["battery", "battery", "battery"],
                                  [(0.0, 0.0), (80.0, 0.0), (120.0, 0.0)],
                                  [[], ["fortify"], []])
        g._add_cerberus("colossus", 0.0, 0.0, 0, 0, exact=True)
        col = g.ships["c1"]
        col.x, col.y = 0.0, 0.0
        g.activate_module("2", "fortify")
        for _ in range(10):
            g.update()
        self.assertEqual(col.target_id, "2")  # switches to the fortified ship

    def test_teleport_to_belt(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["teleport"], []])
        a = g.ships["1"]
        self.assertTrue(g.activate_module("1", "teleport"))
        self.assertEqual(a.teleport_phase, "picking")  # no cooldown while picking
        self.assertEqual(a.teleport_cd_ticks, 0)
        self.assertFalse(g.set_teleport_target("1", 2000.0, 0.0))  # beyond radius
        self.assertTrue(g.set_teleport_target("1", 500.0, 0.0))
        self.assertEqual(a.teleport_phase, "prep")  # prep + cooldown start at confirm
        self.assertEqual(a.teleport_cd_ticks, round(30.0 / game.TICK_DT))
        for _ in range(round(5.0 / game.TICK_DT) + 2):
            g.update()
        self.assertEqual(a.teleport_phase, "cooldown")
        self.assertAlmostEqual(a.x, 500.0, places=1)
        self.assertIsNotNone(a.parked_at)
        # once the cooldown expires the module returns to ready
        for _ in range(round(30.0 / game.TICK_DT) + 2):
            g.update()
        self.assertEqual(a.teleport_phase, "ready")

    def test_teleport_prep_immobilizes_and_cancels_route(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["teleport"], []])
        a = g.ships["1"]
        a.waypoints = [(200.0, 0.0)]
        g.activate_module("1", "teleport")
        self.assertEqual(a.teleport_phase, "picking")
        self.assertEqual(a.waypoints, [(200.0, 0.0)])  # route kept while picking
        g.set_teleport_target("1", 100.0, 0.0)
        self.assertEqual(a.teleport_phase, "prep")
        self.assertEqual(a.waypoints, [])  # the old route becomes invalid at prep
        a.waypoints = [(100.0, 0.0)]
        for _ in range(10):
            g.update()
        self.assertAlmostEqual(a.x, 0.0, places=1)  # completely stationary during prep

    def test_teleport_prep_faces_45(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["teleport"], []])
        a = g.ships["1"]
        a.heading = 1.0
        g.activate_module("1", "teleport")
        g.set_teleport_target("1", 100.0, 0.0)
        g.update()
        self.assertAlmostEqual(a.heading, math.pi / 4.0, places=3)  # rest orientation

    def test_teleport_cancel_returns_to_ready(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["teleport"], []])
        a = g.ships["1"]
        g.activate_module("1", "teleport")
        self.assertEqual(a.teleport_phase, "picking")
        self.assertTrue(g.cancel_teleport("1"))
        self.assertEqual(a.teleport_phase, "ready")
        self.assertEqual(a.teleport_cd_ticks, 0)  # no cooldown consumed
        self.assertTrue(g.activate_module("1", "teleport"))  # can re-activate immediately
        g.set_teleport_target("1", 100.0, 0.0)
        self.assertEqual(a.teleport_phase, "prep")
        self.assertTrue(g.cancel_teleport("1"))  # cancel during prep also frees it
        self.assertEqual(a.teleport_phase, "ready")
        self.assertEqual(a.teleport_cd_ticks, 0)
        self.assertAlmostEqual(a.x, 0.0, places=1)

    def test_fortify_boosts_missile_damage(self):
        g = self.make_module_game(["rocket_launcher", "battery"], [(0.0, 0.0), (200.0, 0.0)],
                                  [["fortify"], []])
        a = g.ships["1"]
        g.activate_module("1", "fortify")
        g.update()
        ms = next(m for m in g.missiles if m.weapon == "rocket_launcher")
        self.assertAlmostEqual(ms.damage, 9850.0 * 1.6, places=1)

    def test_combat_module_snapshot(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["emp"], []])
        g.activate_module("1", "emp")
        snap = g.snapshot()
        ship1 = next(s for s in snap["ships"] if s["id"] == "1")
        self.assertEqual(ship1["combat_modules"], ["emp"])
        self.assertGreater(ship1["emp_cd"], 0)


class AdvancedCombatModuleTest(unittest.TestCase):
    def make_module_game(self, weapons, positions, modules):
        players = [
            SimpleNamespace(id=i + 1, name=f"P{i + 1}", weapon=weapons[i], shield="none",
                            combat_modules=list(modules[i]))
            for i in range(len(weapons))
        ]
        return game.Game(players, spawn_positions=positions)

    def test_amplifier_boosts_ships_in_range(self):
        g = self.make_module_game(["battery", "battery", "battery"],
                                  [(0.0, 0.0), (125.0, 0.0), (300.0, 200.0)],
                                  [["amplifier"], [], []])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        g.activate_module("1", "amplifier")
        g.update()
        self.assertAlmostEqual(a.damage_mult, 4.0)  # covers the carrier too
        self.assertAlmostEqual(b.damage_mult, 4.0)  # enemy in range boosted
        self.assertAlmostEqual(c.damage_mult, 1.0)  # outside the radius
        for _ in range(round(30.0 / game.TICK_DT) + 2):
            g.update()
        self.assertAlmostEqual(b.damage_mult, 1.0)  # effect expired

    def test_destiny_blast_and_jump(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["destiny"], []])
        a, b = g.ships["1"], g.ships["2"]
        self.assertTrue(g.activate_module("1", "destiny"))
        self.assertEqual(a.destiny_phase, "prep")
        for _ in range(round(3.0 / game.TICK_DT) + 2):
            g.update()
        self.assertEqual(a.destiny_phase, "cooldown")
        self.assertLessEqual(b.hp, 10000.0 - 15200.0 + 0.01)  # took the blast
        self.assertIsNotNone(a.parked_at)
        bx, by = a.parked_at
        self.assertIn(g._sector_of(bx, by), g._adjacent_sectors(0, 0))

    def test_destiny_requires_enemy_and_belts(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (400.0, 0.0)],
                                  [["destiny"], []])
        a = g.ships["1"]
        self.assertFalse(g.activate_module("1", "destiny"))  # no enemy in the sector
        g.ships["2"].x, g.ships["2"].y = 100.0, 0.0  # enemy enters the sector
        for bl in g.belts:
            if g._sector_of(bl["x"], bl["y"]) in g._adjacent_sectors(0, 0):
                bl["hidden"] = True
        self.assertFalse(g.activate_module("1", "destiny"))  # no belts in neighbors
        for bl in g.belts:
            if g._sector_of(bl["x"], bl["y"]) in g._adjacent_sectors(0, 0):
                bl["hidden"] = False
                break
        self.assertTrue(g.activate_module("1", "destiny"))

    def test_barrier_immobilizes_and_freezes_missiles(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["barrier"], []])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "barrier")
        b.waypoints = [(200.0, 0.0)]
        g.missiles.append(game.Missile(
            id=1, from_id="2", x=50.0, y=0.0, dest_x=300.0, dest_y=0.0,
            weapon="rocket_launcher", speed=25.0, damage=9850.0, blast=120.0,
            hp=1000.0, max_hp=1000.0))
        for _ in range(10):
            g.update()
        self.assertAlmostEqual(b.x, 100.0, places=1)  # cannot move inside the barrier
        self.assertLess(a.hp, 10000.0)  # but it can still fire
        self.assertAlmostEqual(g.missiles[0].x, 50.0, places=1)  # missile frozen

    def test_barrier_teleport_damage(self):
        g = self.make_module_game(["battery", "battery", "battery"],
                                  [(0.0, 0.0), (300.0, 200.0), (100.0, 0.0)],
                                  [["barrier"], [], []])
        a, c = g.ships["1"], g.ships["3"]
        g.activate_module("1", "barrier")
        g._land_at(c, 50.0, 0.0)  # enemy lands inside the barrier
        self.assertAlmostEqual(c.hp, 10000.0 - 14000.0, places=1)

    def test_vengeance_only_for_equipped_ships(self):
        g = self.make_module_game(["battery", "battery", "battery"],
                                  [(0.0, 0.0), (100.0, 0.0), (200.0, 0.0)],
                                  [["vengeance"], [], []])
        a, b, c = g.ships["1"], g.ships["2"], g.ships["3"]
        a.hp = 1500.0  # equipped and low HP -> triggers
        b.hp = 1500.0  # low HP but no vengeance equipped
        c.hp = 1500.0  # low HP but no vengeance equipped
        g.update()
        self.assertEqual(a.vengeance_phase, "prep")  # equipped ship triggers
        self.assertEqual(b.vengeance_phase, "idle")  # others do not
        self.assertEqual(c.vengeance_phase, "idle")

    def test_vengeance_auto_trigger(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (200.0, 0.0)],
                                  [["vengeance"], []])
        a, b = g.ships["1"], g.ships["2"]
        a.hp = 1500.0
        g.update()
        self.assertEqual(a.vengeance_phase, "prep")
        for _ in range(round(10.0 / game.TICK_DT) + 2):
            g.update()
        self.assertEqual(a.vengeance_phase, "cooldown")
        self.assertLessEqual(b.hp, 10000.0 - 18988.0 + 0.01)  # blast killed b

    def test_vengeance_cancelled_on_jump(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["vengeance", "teleport"], []])
        a = g.ships["1"]
        a.hp = 1500.0
        g.update()
        self.assertEqual(a.vengeance_phase, "prep")
        g._land_at(a, 100.0, 0.0)  # jump
        self.assertEqual(a.vengeance_phase, "idle")
        self.assertEqual(a.vengeance_ticks, 0)

    def test_advanced_module_snapshot(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["amplifier", "destiny", "barrier", "vengeance"], []])
        a = g.ships["1"]
        g.activate_module("1", "amplifier")
        g.activate_module("1", "barrier")
        g.activate_module("1", "destiny")
        snap = g.snapshot()
        ship1 = next(s for s in snap["ships"] if s["id"] == "1")
        self.assertGreater(ship1["amplifier_ticks"], 0)
        self.assertGreater(ship1["barrier_ticks"], 0)
        self.assertEqual(ship1["destiny_phase"], "prep")
        self.assertEqual(ship1["vengeance_phase"], "idle")


class LatestCombatModuleTest(unittest.TestCase):
    def make_module_game(self, weapons, positions, modules):
        players = [
            SimpleNamespace(id=i + 1, name=f"P{i + 1}", weapon=weapons[i], shield="none",
                            combat_modules=list(modules[i]))
            for i in range(len(weapons))
        ]
        return game.Game(players, spawn_positions=positions)

    def test_bond_drags_enemy(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["bond"], []])
        a, b = g.ships["1"], g.ships["2"]
        self.assertTrue(g.activate_module("1", "bond"))
        self.assertEqual(a.bond_phase, "picking")
        self.assertTrue(g.set_bond_target("1", "2"))
        self.assertEqual(a.bond_phase, "active")
        b.waypoints = [(300.0, 0.0)]
        a.waypoints = [(50.0, 0.0)]
        for _ in range(100):
            g.update()
        self.assertGreater(a.x, 0.0)  # the owner moved
        self.assertAlmostEqual(b.x - a.x, 100.0, delta=2.0)  # offset preserved
        self.assertAlmostEqual(b.y - a.y, 0.0, delta=2.0)

    def test_bond_breaks_on_jump(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["bond"], ["teleport"]])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "bond")
        g.set_bond_target("1", "2")
        g.activate_module("2", "teleport")
        g.set_teleport_target("2", 500.0, 0.0)
        self.assertEqual(a.bond_phase, "cooldown")  # breaks when prep starts
        self.assertIsNone(a.bond_target_id)
        for _ in range(round(5.0 / game.TICK_DT) + 2):
            g.update()
        self.assertEqual(a.bond_phase, "cooldown")
        self.assertIsNone(a.bond_target_id)

    def test_bond_cannot_target_teleport_prep(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["bond"], ["teleport"]])
        a, b = g.ships["1"], g.ships["2"]
        self.assertTrue(g.activate_module("1", "bond"))
        self.assertTrue(g.activate_module("2", "teleport"))
        self.assertTrue(g.set_teleport_target("2", 500.0, 0.0))
        self.assertEqual(b.teleport_phase, "prep")
        self.assertFalse(g.set_bond_target("1", "2"))
        self.assertEqual(a.bond_phase, "picking")  # can choose another target
        self.assertIsNone(a.bond_target_id)
        self.assertEqual(a.bond_cd_ticks, 0)

    def test_teleport_picking_can_be_bonded_until_prep(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["bond"], ["teleport"]])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "bond")
        g.activate_module("2", "teleport")
        self.assertEqual(b.teleport_phase, "picking")
        self.assertTrue(g.set_bond_target("1", "2"))
        self.assertEqual(a.bond_phase, "active")

    def test_destiny_prep_breaks_existing_bond(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["bond"], ["destiny"]])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "bond")
        self.assertTrue(g.set_bond_target("1", "2"))
        self.assertTrue(g.activate_module("2", "destiny"))
        self.assertEqual(b.destiny_phase, "prep")
        self.assertEqual(a.bond_phase, "cooldown")
        self.assertIsNone(a.bond_target_id)

    def test_bond_cannot_target_destiny_prep(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["bond"], ["destiny"]])
        a, b = g.ships["1"], g.ships["2"]
        self.assertTrue(g.activate_module("1", "bond"))
        self.assertTrue(g.activate_module("2", "destiny"))
        self.assertEqual(b.destiny_phase, "prep")
        self.assertFalse(g.set_bond_target("1", "2"))
        self.assertEqual(a.bond_phase, "picking")
        self.assertEqual(a.bond_cd_ticks, 0)

    def test_delta_rocket_launch_and_blast(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 0.0)],
                                  [["delta_rocket"], []])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "delta_rocket")
        self.assertEqual(a.rocket_phase, "aiming")
        self.assertTrue(g.set_rocket_target("1", 300.0, 0.0))
        ms = g.missiles[0]
        self.assertEqual(ms.weapon, "delta_rocket")
        self.assertEqual(ms.damage, 10000.0)
        self.assertEqual(ms.hp, 320.0)
        self.assertEqual(ms.speed, 35.0)
        ms.x, ms.y = 300.0, 0.0
        g._explode_missile(ms)
        self.assertLessEqual(b.hp, 10000.0 - 10000.0 + 0.01)

    def test_omega_rocket_range_and_suppression(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (200.0, 0.0)],
                                  [["omega_rocket"], []])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "omega_rocket")
        self.assertFalse(g.set_rocket_target("1", 2000.0, 0.0))  # beyond 1000 AU
        self.assertTrue(g.set_rocket_target("1", 200.0, 0.0))
        ms = g.missiles[0]
        self.assertEqual(ms.weapon, "omega_rocket")
        self.assertEqual(ms.damage, 22000.0)
        self.assertEqual(ms.hp, 2900.0)
        ms.x, ms.y = 150.0, 0.0  # destroyed near b: suppression 6000 within 60 AU
        g._destroy_missile(ms, a)
        self.assertLessEqual(b.hp, 10000.0 - 6000.0 + 0.01)

    def test_suspend_slows_and_reduces_damage(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["suspend"], []])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "suspend")
        g.update()
        self.assertAlmostEqual(g._suspend_slow(b), 0.38)
        self.assertAlmostEqual(b.damage_mult, 0.32)
        b.x = 300.0  # out of range
        g.update()
        self.assertAlmostEqual(b.damage_mult, 1.0)

    def test_remote_bomb_triggers_and_explodes(self):
        g = self.make_module_game(["rocket_launcher", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                  [["remote_bomb"], []])
        a, b = g.ships["1"], g.ships["2"]
        a.shield = "alpha"
        g.activate_shield("1")  # keep the owner alive; the launcher cannot hit b at 100 AU
        g.activate_module("1", "remote_bomb")
        self.assertEqual(len(g.missiles), 1)
        ms = g.missiles[0]
        self.assertTrue(ms.is_bomb)
        self.assertEqual(ms.hp, 7100.0)
        self.assertEqual(ms.damage, 34000.0)
        for _ in range(round(15.0 / game.TICK_DT) + 2):
            g.update()
            if not g.missiles:
                break
        self.assertEqual(len(g.missiles), 0)
        self.assertLessEqual(b.hp, 10000.0 - 34000.0 + 0.01)

    def test_remote_bomb_destroyed_small_blast(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (60.0, 0.0)],
                                  [["remote_bomb"], []])
        a, b = g.ships["1"], g.ships["2"]
        g.activate_module("1", "remote_bomb")
        ms = g.missiles[0]
        g._destroy_missile(ms, a)
        self.assertLessEqual(b.hp, 10000.0 - 7500.0 + 0.01)

    def test_latest_module_snapshot(self):
        g = self.make_module_game(["battery", "battery"], [(0.0, 0.0), (300.0, 200.0)],
                                  [["bond", "omega_rocket", "suspend", "remote_bomb"], []])
        a = g.ships["1"]
        g.activate_module("1", "suspend")
        g.activate_module("1", "remote_bomb")
        snap = g.snapshot()
        ship1 = next(s for s in snap["ships"] if s["id"] == "1")
        self.assertEqual(ship1["bond_phase"], "ready")
        self.assertGreater(ship1["suspend_ticks"], 0)
        self.assertGreater(ship1["bomb_cd"], 0)
        self.assertTrue(any(m["is_bomb"] for m in snap["missiles"]))


if __name__ == "__main__":
    unittest.main()


class DroneModuleTest(unittest.TestCase):
    def make_drone_game(self, weapons, positions, drones, drone_variants=None):
        players = [
            SimpleNamespace(id=i + 1, name=f"P{i + 1}", weapon=weapons[i], shield="none",
                            combat_modules=[], drone_modules=list(drones[i]),
                            drone_module_variants=list(
                                drone_variants[i] if drone_variants
                                else ["none"] * len(drones[i])))
            for i in range(len(weapons))
        ]
        return game.Game(players, spawn_positions=positions, rng=random.Random(3),
                         enable_center_damage=False)

    def test_equip_2_slots_spawn_and_cd(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                 [["repair", "rocket"], []])
        a = g.ships["1"]
        self.assertEqual(a.drone_modules, ["repair", "rocket"])
        self.assertTrue(g.activate_drone("1", "repair", 200.0, 0.0))
        self.assertFalse(g.activate_drone("1", "repair", 200.0, 0.0))  # cd
        self.assertEqual(a.drone_cds.get("repair", 0), round(60.0 / game.TICK_DT))
        d = g.ships.get("d1")
        self.assertIsNotNone(d)
        self.assertEqual(d.drone_type, "repair")
        self.assertEqual(d.hp, 1000.0)
        self.assertEqual(d.drone_lifetime_ticks, round(40.0 / game.TICK_DT))
        self.assertEqual(d.team, 1)

    def test_activate_drone_out_of_range_fails(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                 [["rocket"], []])
        self.assertFalse(g.activate_drone("1", "rocket", 700.0, 0.0))  # 600 AU range
        self.assertNotIn("d1", g.ships)

    def test_rocket_drone_fires_missiles_with_wiki_stats(self):
        g = self.make_drone_game(["battery", "pulse"], [(0.0, 0.0), (800.0, 0.0)],
                                 [["rocket"], []])
        g.activate_drone("1", "rocket", 500.0, 0.0)
        for _ in range(round(12.5 / game.TICK_DT) + 20):
            g.update()
        self.assertTrue(any(ms.weapon == "drone_rocket" for ms in g.missiles))
        ms = next(ms for ms in g.missiles if ms.weapon == "drone_rocket")
        self.assertEqual(ms.speed, 100.0)
        self.assertEqual(ms.hp, 500.0)
        self.assertEqual(ms.damage, 5100.0)
        self.assertEqual(ms.blast, 100.0)
        self.assertEqual(ms.dest_x, g.ships["2"].x)
        # the enemy ship takes damage when the rocket arrives
        for _ in range(round(10.0 / game.TICK_DT) + 20):
            g.update()
        self.assertLess(g.ships["2"].hp, 10000.0)

    def test_rocket_drone_min_range_not_locked(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (100.0, 0.0)],
                                 [["rocket"], []])
        g.activate_drone("1", "rocket", 30.0, 0.0)
        for _ in range(round(14.0 / game.TICK_DT) + 10):
            g.update()
        self.assertFalse(any(ms.weapon == "drone_rocket" for ms in g.missiles))

    def test_light_rocket_drone_boosts_all_owner_rockets(self):
        g = self.make_drone_game(
            ["rocket_launcher", "battery"], [(0.0, 0.0), (300.0, 0.0)],
            [["rocket"], []], drone_variants=[["light"], []])
        g.ships["2"].emp_ticks = 9999
        g.update()
        owner_rocket = next(ms for ms in g.missiles if ms.weapon == "rocket_launcher")
        self.assertEqual(owner_rocket.hp, 3000.0)  # 1000 + 200%
        self.assertEqual(owner_rocket.max_hp, 3000.0)
        missile_snap = next(m for m in g.snapshot()["missiles"]
                            if m["weapon"] == "rocket_launcher")
        self.assertEqual(missile_snap["max_hp"], 3000.0)

        g.ships["1"].weapon = "battery"
        g.ships["2"].max_hp = g.ships["2"].hp = 1_000_000.0
        g.activate_drone("1", "rocket", 100.0, 0.0)
        for _ in range(round(12.5 / game.TICK_DT)):
            g.update()
        drone_rocket = next(ms for ms in g.missiles if ms.weapon == "drone_rocket")
        self.assertEqual(drone_rocket.hp, 1500.0)  # 500 + 200%
        self.assertEqual(drone_rocket.max_hp, 1500.0)

    def test_light_rocket_drone_boosts_combat_rockets(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="battery", shield="none",
                            combat_modules=["delta_rocket"],
                            combat_module_variants=["none"],
                            drone_modules=["rocket"], drone_module_variants=["light"]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (300.0, 0.0)],
                      enable_center_damage=False)
        g.activate_module("1", "delta_rocket")
        g.set_rocket_target("1", 200.0, 0.0)
        rocket = next(ms for ms in g.missiles if ms.weapon == "delta_rocket")
        self.assertEqual(rocket.hp, 960.0)  # 320 + 200%

    def test_dark_rocket_drone_disables_only_hit_target_shield(self):
        g = self.make_drone_game(
            ["battery", "battery", "battery"],
            [(0.0, 0.0), (300.0, 0.0), (320.0, 0.0)],
            [["rocket"], [], []], drone_variants=[["dark"], [], []])
        g.activate_drone("1", "rocket", 100.0, 0.0)
        drone = g.ships["d1"]
        target = g.ships["2"]
        other = g.ships["3"]
        target.shield = "alpha"
        target.shield_phase = "active"
        other.shield = "alpha"
        other.shield_phase = "active"
        ms = game.Missile(
            id=999, from_id=drone.id, x=target.x, y=target.y,
            dest_x=target.x, dest_y=target.y, weapon="drone_rocket",
            speed=100.0, damage=0.0, blast=100.0, hp=1500.0, max_hp=1500.0,
            target_id=target.id,
            shield_disable_ticks=g._drone_rocket_shield_disable_ticks(drone),
        )
        g._explode_missile(ms)
        self.assertEqual(ms.shield_disable_ticks, 500)
        self.assertEqual(target.shield_disabled_ticks, 500)
        self.assertEqual(other.shield_disabled_ticks, 0)
        self.assertTrue(any(ev["kind"] == "shield_disabled" for ev in g.events))
        ship_snap = next(s for s in g.snapshot()["ships"] if s["id"] == target.id)
        self.assertEqual(ship_snap["shield_disabled_ticks"], 25.0)
        self.assertGreater(target.hp, 0.0)  # impact damage was still shielded
        hp_before = target.hp
        g._apply_damage(target, 1000.0)
        self.assertAlmostEqual(target.hp, hp_before - 1000.0)
        self.assertFalse(g.activate_shield("2"))  # cannot activate while suppressed
        for _ in range(500):
            g._update_shields(game.TICK_DT)
        self.assertEqual(target.shield_disabled_ticks, 0)
        hp_before = target.hp
        g._apply_damage(target, 1000.0)
        self.assertEqual(target.hp, hp_before)  # Alpha shield is active again

    def test_dark_rocket_drone_does_not_affect_owner_weapon_rockets(self):
        g = self.make_drone_game(
            ["rocket_launcher", "battery"], [(0.0, 0.0), (300.0, 0.0)],
            [["rocket"], []], drone_variants=[["dark"], []])
        g.ships["2"].emp_ticks = 9999
        g.update()
        rocket = next(ms for ms in g.missiles if ms.weapon == "rocket_launcher")
        self.assertEqual(rocket.shield_disable_ticks, 0)

    def test_destroyed_dark_drone_rocket_does_not_disable_shield(self):
        g = self.make_drone_game(
            ["battery", "battery"], [(0.0, 0.0), (300.0, 0.0)],
            [["rocket"], []], drone_variants=[["dark"], []])
        g.activate_drone("1", "rocket", 100.0, 0.0)
        drone = g.ships["d1"]
        ms = game.Missile(
            id=999, from_id=drone.id, x=0.0, y=0.0,
            dest_x=0.0, dest_y=0.0, weapon="drone_rocket", speed=0.0,
            damage=0.0, blast=100.0, hp=1.0, max_hp=1500.0,
            target_id="2", shield_disable_ticks=500,
        )
        g._destroy_missile(ms, g.ships["2"])
        self.assertEqual(g.ships["2"].shield_disabled_ticks, 0)

    def test_chain_ray_drone_beam_damage(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (800.0, 0.0)],
                                 [["chain_ray_turret"], []])
        g.ships["2"].emp_ticks = 9999  # can't retaliate
        g.activate_drone("1", "chain_ray_turret", 640.0, 0.0)
        hp0 = g.ships["2"].hp
        for _ in range(round(40.0 / game.TICK_DT) + 10):
            g.update()
        dmg = hp0 - g.ships["2"].hp
        self.assertGreater(dmg, 2500.0)  # 800 DPS after the ~32s flight
        self.assertLess(dmg, 800.0 * 40.5)

    def test_laser_turret_setup_then_ramps(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (800.0, 0.0)],
                                 [["laser_turret"], []])
        g.ships["2"].emp_ticks = 9999  # can't retaliate
        g.activate_drone("1", "laser_turret", 500.0, 0.0)
        g.ships["d1"].x, g.ships["d1"].y = 680.0, 0.0  # 120 AU from the enemy
        hp0 = g.ships["2"].hp
        for _ in range(round(4.0 / game.TICK_DT) + 5):
            g.update()
        self.assertEqual(g.ships["2"].hp, hp0)  # setup 5s: no fire yet
        for _ in range(round(6.0 / game.TICK_DT) + 10):
            g.update()
        dmg = hp0 - g.ships["2"].hp
        self.assertGreater(dmg, 2000.0)  # ramps past the 200 DPS stage

    def test_squad_spawns_six_drones(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                 [["drone_squad"], []])
        g.activate_drone("1", "drone_squad", 300.0, 0.0)
        drones = [s for s in g.ships.values() if s.drone_type == "drone_squad"]
        self.assertEqual(len(drones), 6)
        self.assertTrue(all(d.hp == 500.0 for d in drones))
        self.assertTrue(all(len(d.waypoints) == 1 for d in drones))
        self.assertTrue(all(d.max_speed == 20.0 for d in drones))
        self.assertEqual({tuple(d.waypoints[0]) for d in drones}, {(300.0, 0.0)})

    def test_delta_drones_teleport_after_prep(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                 [["delta_drones"], []])
        g.activate_drone("1", "delta_drones", 400.0, 0.0)
        drones = [s for s in g.ships.values() if s.drone_type == "delta_drones"]
        self.assertEqual(len(drones), 2)
        for _ in range(round(4.0 / game.TICK_DT) + 5):
            g.update()
        self.assertNotAlmostEqual(drones[0].x, 400.0, places=0)  # still by the owner
        for _ in range(round(2.0 / game.TICK_DT) + 10):
            g.update()
        self.assertAlmostEqual(drones[0].x, 400.0, delta=40.0)  # parked beside the drop
        self.assertAlmostEqual(drones[1].x, 400.0, delta=40.0)

    def test_decoy_taunts_idle_weapons(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (800.0, 0.0)],
                                 [["decoy"], []])
        g.activate_drone("1", "decoy", 100.0, 0.0)
        d = g.ships["d1"]
        d.x, d.y = 700.0, 0.0  # decoy at 100 from the enemy
        d.waypoints = []
        g.ships["1"].x, g.ships["1"].y = 710.0, 0.0  # owner closer (90) but taunt wins
        for _ in range(round(1.0 / game.TICK_DT) + 3):
            g.update()
        self.assertEqual(g.ships["2"].target_id, d.id)  # taunt wins over the owner

    def test_repair_drone_heals_on_expiry(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                 [["repair"], []])
        g.ships["2"].team = 1  # same team: friendly ship to heal
        g.ships["2"].x, g.ships["2"].y = 40.0, 0.0
        g.ships["2"].hp = 9000.0
        g.activate_drone("1", "repair", 0.0, 0.0)
        for _ in range(round(40.0 / game.TICK_DT) + 5):
            g.update()
        self.assertNotIn("d1", g.ships)  # expired and removed
        self.assertGreater(g.ships["2"].hp, 9000.0)  # healed by up to 1750

    def test_repair_drone_heals_more_when_destroyed(self):
        g = self.make_drone_game(["battery", "battery", "battery"],
                                 [(0.0, 0.0), (620.0, 0.0), (800.0, 0.0)],
                                 [["repair"], [], []])
        g.ships["2"].team = 1  # ally near the drone
        g.ships["2"].hp = 2000.0
        g.activate_drone("1", "repair", 680.0, 0.0)
        for _ in range(round(38.0 / game.TICK_DT) + 20):  # enemy battery kills it early
            g.update()
            if "d1" not in g.ships:
                break
        self.assertNotIn("d1", g.ships)
        self.assertGreater(g.ships["2"].hp, 2000.0)  # 7000 combat heal

    def test_cerb_drone_hostile_to_everyone(self):
        g = self.make_drone_game(["battery", "battery"], [(440.0, 0.0), (1000.0, 0.0)],
                                 [["cerb_drone"], []])
        g.activate_drone("1", "cerb_drone", 500.0, 0.0)
        d = g.ships["d1"]
        self.assertEqual(d.team, 0)
        for _ in range(round(4.0 / game.TICK_DT) + 10):
            g.update()
        # the launcher's battery can attack its own cerberus drone
        self.assertLess(d.hp, 20000.0)
        # and the drone attacks the launcher (nearest player)
        self.assertLess(g.ships["1"].hp, 10000.0)

    def test_own_weapon_ignores_own_drone(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (0.0, 100.0)],
                                 [["repair"], []])
        g.activate_drone("1", "repair", 0.0, 0.0)
        for _ in range(round(1.5 / game.TICK_DT) + 5):
            g.update()
        d = g.ships["d1"]
        self.assertEqual(d.hp, 1000.0)  # own battery never fired at it
        self.assertEqual(g.ships["1"].target_id, "2")  # targets the enemy instead

    def test_ally_shield_protects_drone(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="battery", shield="ally",
                            combat_modules=[], drone_modules=["drone_squad"]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(350.0, 30.0), (460.0, 0.0)], rng=random.Random(3))
        g.ships["1"].team = 1
        g.ships["2"].team = 2
        g.activate_drone("1", "drone_squad", 350.0, 0.0)
        d = g.ships["d1"]
        d.x, d.y = 350.0, 0.0
        d.waypoints = []
        g.activate_shield("1")  # ally shield covering the drone
        hp0 = d.hp
        for _ in range(round(2.0 / game.TICK_DT) + 5):
            g.update()
        self.assertGreaterEqual(d.hp, hp0)  # ally shield absorbs the enemy fire

    def test_amplifier_boosts_drone_damage(self):
        g = self.make_drone_game(["battery", "battery"], [(350.0, 0.0), (500.0, 0.0)],
                                 [["drone_squad"], []])
        g.ships["1"].combat_modules = ["amplifier"]
        g.activate_drone("1", "drone_squad", 350.0, 0.0)
        g.ships["d1"].x, g.ships["d1"].y = 350.0, 0.0
        g.activate_module("1", "amplifier")
        for _ in range(2):
            g.update()
        self.assertAlmostEqual(g.ships["d1"].damage_mult, 4.0)

    def test_drones_destroyed_outside_circle(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                 [["repair"], []])
        g.activate_drone("1", "repair", 500.0, 0.0)
        g.ships["d1"].x, g.ships["d1"].y = 500.0, 0.0
        g.circle_radius = 100.0
        g.circle_next_radius = 60.0
        g.circle_next_shrink_at = g.elapsed
        for _ in range(2):
            g.update()
        self.assertNotIn("d1", g.ships)

    def test_battery_relocks_ship_after_drone_destroyed(self):
        g = self.make_drone_game(["battery", "battery"], [(880.0, 0.0), (1000.0, 0.0)],
                                 [["rocket"], []])
        g.activate_drone("1", "rocket", 900.0, 0.0)
        d = g.ships["d1"]
        d.x, d.y = 920.0, 0.0  # nearest foe for the enemy battery (80 AU)
        d.waypoints = []
        for _ in range(round(3.0 / game.TICK_DT) + 10):
            g.update()
            if "d1" not in g.ships:
                break
        self.assertNotIn("d1", g.ships)
        for _ in range(3):  # let the target validation clear the removed drone
            g.update()
        s2 = g.ships["2"]
        self.assertIsNone(s2.target_id)
        self.assertGreater(s2.switch_ticks, 0)
        # after the 2s switch delay the battery re-locks and fires at the battleship
        locked_at = None
        for i in range(round(4.0 / game.TICK_DT) + 10):
            g.update()
            if s2.target_id == "1":
                locked_at = i
                break
        self.assertIsNotNone(locked_at)
        self.assertLessEqual(locked_at / game.TICK_RATE, 2.5)
        self.assertLess(g.ships["1"].hp, 10000.0)

    def test_drone_parks_horizontally_next_to_ship(self):
        g = self.make_drone_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                 [["repair"], []])
        ship = g.ships["1"]
        g._park_ship(ship, 100.0, 0.0)  # ship: slot 0, parked below (100, -35)
        g.activate_drone("1", "repair", 100.0, 0.0)
        d = g.ships["d1"]
        for _ in range(round(3.0 / game.TICK_DT) + 10):
            g.update()
            if d.parked_at is not None:
                break
        self.assertIsNotNone(d.parked_at)
        self.assertEqual(d.parked_slot, 1)
        self.assertAlmostEqual(d.y, 0.0, places=1)   # horizontal, not below
        self.assertAlmostEqual(d.x, 100.0 - 35.0, delta=1.0)  # left side of the belt


class DeltaVariantTest(unittest.TestCase):
    def make_delta_game(self, variant, weapon="battery", extra_modules=None):
        modules = ["delta_rocket", *(extra_modules or [])]
        variants = [variant, *(["none"] * len(extra_modules or []))]
        players = [
            SimpleNamespace(id=1, name="P1", weapon=weapon, shield="none",
                            combat_modules=modules,
                            combat_module_variants=variants,
                            drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], combat_module_variants=[],
                            drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (200.0, 0.0)],
                      enable_center_damage=False)
        g.ships["2"].emp_ticks = 1000
        return g

    def launch_delta(self, g, first=(100.0, 0.0)):
        self.assertTrue(g.activate_module("1", "delta_rocket"))
        self.assertTrue(g.set_rocket_target("1", *first))
        return next(ms for ms in g.missiles if ms.weapon == "delta_rocket")

    def advance_to_first_waypoint(self, g, missile):
        for _ in range(round(110.0 / missile.speed / game.TICK_DT) + 3):
            g.update()
            if missile not in g.missiles or missile.delta_leg == 1:
                break

    def test_base_delta_second_waypoint_and_snapshot(self):
        g = self.make_delta_game("none")
        missile = self.launch_delta(g)
        self.assertEqual((missile.speed, missile.damage, missile.delta_leg), (35.0, 10000.0, 0))
        snap = next(m for m in g.snapshot()["missiles"] if m["id"] == missile.id)
        self.assertTrue(snap["can_set_delta_waypoint"])
        self.assertEqual((snap["speed"], snap["damage"]), (35.0, 10000.0))
        self.assertTrue(g.set_delta_waypoint("1", missile.id, 200.0, 0.0))
        self.assertEqual(missile.additional_waypoint, (200.0, 0.0))
        self.assertFalse(g.set_delta_waypoint("1", missile.id, 300.0, 0.0))
        self.advance_to_first_waypoint(g, missile)
        self.assertIn(missile, g.missiles)
        self.assertEqual(missile.delta_leg, 1)
        self.assertAlmostEqual(missile.x, 100.0, places=3)
        self.assertEqual((missile.dest_x, missile.dest_y), (200.0, 0.0))
        self.assertEqual((missile.speed, missile.damage), (35.0, 10000.0))
        for _ in range(round(110.0 / missile.speed / game.TICK_DT) + 3):
            g.update()
            if missile not in g.missiles:
                break
        self.assertNotIn(missile, g.missiles)
        self.assertFalse(g.set_delta_waypoint("1", missile.id, 300.0, 0.0))

    def test_dark_delta_second_leg_gets_speed_and_damage_boost(self):
        g = self.make_delta_game("dark")
        missile = self.launch_delta(g)
        self.assertTrue(g.set_delta_waypoint("1", missile.id, 200.0, 0.0))
        self.advance_to_first_waypoint(g, missile)
        self.assertIn(missile, g.missiles)
        self.assertEqual(missile.delta_leg, 1)
        self.assertEqual((missile.speed, missile.damage), (280.0, 55000.0))
        snap = next(m for m in g.snapshot()["missiles"] if m["id"] == missile.id)
        self.assertEqual((snap["delta_leg"], snap["speed"], snap["damage"]), (1, 280.0, 55000.0))
        self.assertFalse(snap["can_set_delta_waypoint"])

    def test_delta_without_second_waypoint_explodes_at_first(self):
        g = self.make_delta_game("dark")
        missile = self.launch_delta(g)
        self.advance_to_first_waypoint(g, missile)
        self.assertNotIn(missile, g.missiles)

    def test_light_delta_triples_speed_without_changing_damage(self):
        g = self.make_delta_game("light")
        missile = self.launch_delta(g)
        self.assertEqual((missile.speed, missile.damage), (105.0, 10000.0))
        self.assertTrue(g.set_delta_waypoint("1", missile.id, 200.0, 0.0))
        self.advance_to_first_waypoint(g, missile)
        self.assertEqual((missile.speed, missile.damage), (105.0, 10000.0))

    def test_light_delta_boosts_omega_and_weapon_missiles(self):
        omega_game = self.make_delta_game("light", extra_modules=["omega_rocket"])
        self.assertTrue(omega_game.activate_module("1", "omega_rocket"))
        self.assertTrue(omega_game.set_rocket_target("1", 200.0, 0.0))
        omega = next(ms for ms in omega_game.missiles if ms.weapon == "omega_rocket")
        self.assertEqual(omega.speed, 45.0)

        dart_game = self.make_delta_game("light", weapon="dart_launcher")
        dart_game.update()
        dart = next(ms for ms in dart_game.missiles if ms.weapon == "dart_launcher")
        self.assertEqual(dart.speed, 75.0)

        rocket_game = self.make_delta_game("light", weapon="rocket_launcher")
        rocket_game.update()
        rocket = next(ms for ms in rocket_game.missiles if ms.weapon == "rocket_launcher")
        self.assertEqual(rocket.speed, 75.0)


class LeapModuleTest(unittest.TestCase):
    def make_leap_game(self, weapons, positions, modules, drones=None):
        players = [
            SimpleNamespace(id=i + 1, name=f"P{i + 1}", weapon=weapons[i], shield="none",
                            combat_modules=list(modules[i]),
                            drone_modules=list(drones[i]) if drones else [])
            for i in range(len(weapons))
        ]
        return game.Game(players, spawn_positions=positions, rng=random.Random(3),
                         enable_center_damage=False)

    def test_leap_requires_engaged_friendly_unit(self):
        g = self.make_leap_game(["battery", "battery"], [(0.0, 0.0), (1000.0, 0.0)],
                                [["leap"], []])
        self.assertFalse(g.activate_module("1", "leap"))  # no friendly unit in combat

    def test_leap_to_engaged_friendly_drone(self):
        g = self.make_leap_game(["battery", "battery"], [(0.0, 0.0), (800.0, 0.0)],
                                [["leap"], []], drones=[["rocket"], []])
        g.activate_drone("1", "rocket", 500.0, 0.0)
        # let the rocket drone start firing at the enemy
        for _ in range(round(32.0 / game.TICK_DT) + 5):
            g.update()
        self.assertTrue(g.activate_module("1", "leap"))
        a = g.ships["1"]
        self.assertEqual(a.leap_phase, "prep")
        self.assertEqual(a.leap_ticks, round(10.0 / game.TICK_DT))
        self.assertEqual(a.leap_cd_ticks, round(60.0 / game.TICK_DT))
        self.assertIsNotNone(a.leap_target)
        bx, by = a.leap_target
        # park the enemy at the landing belt so the AoE hits it
        g.ships["2"].x, g.ships["2"].y = bx, by
        for _ in range(round(10.0 / game.TICK_DT) + 5):
            g.update()
        self.assertEqual(a.leap_phase, "cooldown")
        self.assertAlmostEqual(a.x, bx, places=0)
        self.assertAlmostEqual(a.y, by - game.PARK_OFFSET_AU, delta=1.0)  # parked below the belt
        self.assertLessEqual(g.ships["2"].hp, 0.0)  # took the full 25000

    def test_leap_uses_friendly_destination_belt(self):
        g = self.make_leap_game(["battery", "battery"], [(0.0, 0.0), (900.0, 0.0)],
                                [["leap"], []], drones=[["rocket"], []])
        g.activate_drone("1", "rocket", 500.0, 0.0)
        for _ in range(round(32.0 / game.TICK_DT) + 5):
            g.update()
        d = g.ships["d1"]
        belts = [b for b in g.belts if not b.get("hidden")]
        target_belt = min(belts, key=lambda b: math.hypot(b["x"] - d.x, b["y"] - d.y))
        d.waypoints = [(target_belt["x"], target_belt["y"])]
        self.assertTrue(g.activate_module("1", "leap"))
        self.assertEqual(g.ships["1"].leap_target, (target_belt["x"], target_belt["y"]))

    def test_leap_cancel_no_cd(self):
        g = self.make_leap_game(["battery", "battery"], [(0.0, 0.0), (800.0, 0.0)],
                                [["leap"], []], drones=[["rocket"], []])
        g.activate_drone("1", "rocket", 500.0, 0.0)
        for _ in range(round(32.0 / game.TICK_DT) + 5):
            g.update()
        self.assertTrue(g.activate_module("1", "leap"))
        g.cancel_leap("1")
        a = g.ships["1"]
        self.assertEqual(a.leap_phase, "ready")
        self.assertEqual(a.leap_cd_ticks, 0)

    def test_leap_breaks_bond(self):
        g = self.make_leap_game(["battery", "battery"], [(0.0, 0.0), (800.0, 0.0)],
                                [["leap", "bond"], []], drones=[["rocket"], []])
        g.activate_drone("1", "rocket", 500.0, 0.0)
        for _ in range(round(32.0 / game.TICK_DT) + 5):
            g.update()
        g.ships["1"].bond_phase = "active"
        g.ships["1"].bond_target_id = "2"
        self.assertTrue(g.activate_module("1", "leap"))
        self.assertEqual(g.ships["1"].bond_phase, "active")  # leap prep does not break
        for _ in range(round(10.0 / game.TICK_DT) + 5):
            g.update()
        self.assertNotEqual(g.ships["1"].bond_phase, "active")

    def test_bond_can_target_ship_during_leap_prep(self):
        g = self.make_leap_game(["battery", "battery"], [(0.0, 0.0), (800.0, 0.0)],
                                [["leap"], ["bond"]], drones=[["rocket"], []])
        g.activate_drone("1", "rocket", 500.0, 0.0)
        for _ in range(round(32.0 / game.TICK_DT) + 5):
            g.update()
        self.assertTrue(g.activate_module("1", "leap"))
        g.ships["2"].x, g.ships["2"].y = 100.0, 0.0
        self.assertTrue(g.activate_module("2", "bond"))
        self.assertTrue(g.set_bond_target("2", "1"))
        self.assertEqual(g.ships["2"].bond_phase, "active")


class VariantModuleTest(unittest.TestCase):
    def test_variant_normalization(self):
        self.assertEqual(game.normalize_variant("weapon", "laser", "light"), "light")
        self.assertEqual(game.normalize_variant("weapon", "laser", "dark"), "dark")
        self.assertEqual(game.normalize_variant("weapon", "laser", "none"), "none")
        self.assertEqual(game.normalize_variant("weapon", "laser", "bogus"), "none")
        self.assertEqual(game.normalize_variant("weapon", "rocket_launcher", "light"), "light")
        self.assertEqual(game.normalize_variant("shield", "omega", "dark"), "dark")
        self.assertEqual(game.normalize_variant("combat", "fortify", "light"), "light")
        self.assertEqual(game.normalize_variant("combat", "delta_rocket", "dark"), "dark")
        self.assertEqual(game.normalize_variant("drone", "rocket", "light"), "light")
        self.assertEqual(game.normalize_variant("drone", "cerb_drone", "dark"), "dark")
        self.assertEqual(game.normalize_variant("combat", "emp", "light"), "none")

    def test_laser_variant_keeps_base_stats_and_snapshot(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="laser", weapon_variant="light",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (500.0, 0.0)])
        ship = g.ships["1"]
        self.assertEqual(ship.weapon, "laser")
        self.assertEqual(ship.weapon_variant, "light")
        ship.laser_ramp = 6.0
        self.assertEqual(g._laser_dps(ship), game.WEAPONS["laser"]["ramp"][-1][1])
        snap = next(s for s in g.snapshot()["ships"] if s["id"] == "1")
        self.assertEqual(snap["weapon"], "laser")
        self.assertEqual(snap["weapon_variant"], "light")
        self.assertEqual(snap["weapon_effect_phase"], "ready")
        self.assertEqual(snap["weapon_effect_ticks"], 0.0)
        self.assertEqual(snap["weapon_effect_cd"], 0.0)
        self.assertIn("combat_module_variants", snap)
        self.assertIn("drone_module_variants", snap)

    def test_variant_effects_compose_additively(self):
        key = ("weapon", "laser", "light")
        previous = game.VARIANT_EFFECTS.get(key)
        game.VARIANT_EFFECTS[key] = {"statAdd": {"range": 10.0}}
        try:
            base = dict(game.WEAPONS["laser"])
            composed = game.compose_module_stats(base, "weapon", "laser", "light")
            self.assertEqual(base["range"], 120.0)
            self.assertEqual(composed["range"], 130.0)
            self.assertEqual(composed["interval"], base["interval"])
        finally:
            if previous is None:
                game.VARIANT_EFFECTS.pop(key, None)
            else:
                game.VARIANT_EFFECTS[key] = previous

    def test_laser_variants_activate_with_wiki_values(self):
        players = [
            SimpleNamespace(id=1, name="Dark", weapon="laser", weapon_variant="dark",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="Light", weapon="laser", weapon_variant="light",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=3, name="Base", weapon="laser", weapon_variant="none",
                            shield="none", combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[
            (0.0, 0.0), (1000.0, 0.0), (-1000.0, 0.0)])
        self.assertTrue(g.activate_weapon("1"))
        self.assertTrue(g.activate_weapon("2"))
        self.assertFalse(g.activate_weapon("3"))
        self.assertEqual(g.ships["1"].weapon_effect_ticks, round(32.0 / game.TICK_DT))
        self.assertEqual(g.ships["1"].weapon_effect_cd_ticks, round(60.0 / game.TICK_DT))
        self.assertEqual(g.ships["2"].weapon_effect_ticks, round(40.0 / game.TICK_DT))
        self.assertEqual(g.ships["2"].weapon_effect_cd_ticks, round(60.0 / game.TICK_DT))
        snaps = {s["id"]: s for s in g.snapshot()["ships"]}
        self.assertEqual(snaps["1"]["weapon_effect_phase"], "active")
        self.assertEqual(snaps["1"]["weapon_effect_ticks"], 32.0)
        self.assertEqual(snaps["2"]["weapon_effect_ticks"], 40.0)

    def test_dark_laser_active_triples_laser_damage(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="laser", weapon_variant="dark",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (100.0, 0.0)])
        self.assertTrue(g.activate_weapon("1"))
        target = g.ships["2"]
        for _ in range(4):
            g.update()
        self.assertAlmostEqual(
            game.SHIP_HP - target.hp,
            game.WEAPONS["laser"]["ramp"][0][1] * 0.2 * 3.0,
            delta=1.0,
        )
        self.assertAlmostEqual(g.ships["1"].laser_ramp, 0.2, places=2)

    def test_light_laser_heals_actual_damage_after_damage_multiplier(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="laser", weapon_variant="light",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (100.0, 0.0)])
        attacker, target = g.ships["1"], g.ships["2"]
        attacker.hp = 5000.0
        attacker.damage_mult = 1.5
        self.assertTrue(g.activate_weapon("1"))
        g._combat(attacker, game.TICK_DT)
        dealt = game.WEAPONS["laser"]["ramp"][0][1] * 0.2 * 1.5
        self.assertAlmostEqual(game.SHIP_HP - target.hp, dealt, places=3)
        self.assertAlmostEqual(attacker.hp, 5000.0 + dealt * 2.0, places=3)

    def test_light_laser_heals_only_actual_hp_loss(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="laser", weapon_variant="light",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (100.0, 0.0)])
        attacker, target = g.ships["1"], g.ships["2"]
        attacker.hp = 5000.0
        target.hp = 1.0
        self.assertTrue(g.activate_weapon("1"))
        g._combat(attacker, game.TICK_DT)
        self.assertAlmostEqual(attacker.hp, 5002.0, places=3)

    def test_light_laser_does_not_heal_through_shield_or_from_missiles(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="laser", weapon_variant="light",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (100.0, 0.0)])
        attacker, target = g.ships["1"], g.ships["2"]
        attacker.hp = 5000.0
        target.shield = "regen"
        target.shield_phase = "active"
        target.shield_hp = 1000.0
        self.assertTrue(g.activate_weapon("1"))
        g._combat(attacker, game.TICK_DT)
        self.assertEqual(attacker.hp, 5000.0)

        attacker.hp = 4000.0
        attacker.target_id = None
        target.x = 500.0
        attacker.fire_ticks = 0
        missile = game.Missile(
            id=99, from_id="2", x=50.0, y=0.0, dest_x=0.0, dest_y=0.0,
            weapon="dart_launcher", speed=0.0, damage=1.0, blast=0.0,
            hp=1000.0, max_hp=1000.0,
        )
        g.missiles.append(missile)
        g._combat(attacker, game.TICK_DT)
        self.assertLess(missile.hp, missile.max_hp)
        self.assertEqual(attacker.hp, 4000.0)

    def test_weapon_effect_duration_and_cooldown_start_at_activation(self):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="laser", weapon_variant="dark",
                            shield="none", combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        g = game.Game(players, spawn_positions=[(0.0, 0.0), (500.0, 0.0)])
        self.assertTrue(g.activate_weapon("1"))
        ship = g.ships["1"]
        for _ in range(round(32.0 / game.TICK_DT)):
            g.update()
        self.assertEqual(ship.weapon_effect_phase, "cooldown")
        self.assertEqual(ship.weapon_effect_ticks, 0)
        self.assertGreater(ship.weapon_effect_cd_ticks, 0)
        for _ in range(round(28.0 / game.TICK_DT)):
            g.update()
        self.assertEqual(ship.weapon_effect_phase, "ready")
        self.assertEqual(ship.weapon_effect_cd_ticks, 0)


class RocketVariantTest(unittest.TestCase):
    def make_rocket_game(self, variant, third_player=False):
        players = [
            SimpleNamespace(id=1, name="P1", weapon="rocket_launcher",
                            weapon_variant=variant, shield="none",
                            combat_modules=[], drone_modules=[]),
            SimpleNamespace(id=2, name="P2", weapon="battery", shield="none",
                            combat_modules=[], drone_modules=[]),
        ]
        positions = [(0.0, 0.0), (200.0, 0.0)]
        if third_player:
            players.append(SimpleNamespace(
                id=3, name="P3", weapon="battery", shield="none",
                combat_modules=[], drone_modules=[]))
            positions.append((220.0, 0.0))
        return game.Game(
            players, spawn_positions=positions, enable_center_damage=False)

    def test_dark_rocket_launches_three_parallel_identical_missiles(self):
        g = self.make_rocket_game("dark")
        g.update()
        missiles = sorted(
            (ms for ms in g.missiles if ms.weapon == "rocket_launcher"),
            key=lambda ms: ms.y,
        )
        self.assertEqual(len(missiles), 3)
        self.assertEqual(len({ms.id for ms in missiles}), 3)
        self.assertEqual([round(ms.y, 1) for ms in missiles], [-10.0, 0.0, 10.0])
        self.assertEqual([round(ms.dest_y, 1) for ms in missiles], [-10.0, 0.0, 10.0])
        for ms in missiles:
            self.assertEqual(ms.variant, "dark")
            self.assertAlmostEqual(ms.damage, game.WEAPONS["rocket_launcher"]["missile"]["damage"])
            self.assertEqual(ms.hp, game.WEAPONS["rocket_launcher"]["missile"]["hp"])
            self.assertEqual(ms.speed, game.WEAPONS["rocket_launcher"]["missile"]["speed"])
            self.assertEqual(ms.blast, game.WEAPONS["rocket_launcher"]["missile"]["blast"])
            self.assertEqual(ms.suppression_damage, 2500.0)
        snap = g.snapshot()["missiles"]
        self.assertEqual({m["variant"] for m in snap}, {"dark"})

    def test_normal_and_light_rocket_launch_one_missile(self):
        for variant in ("none", "light"):
            with self.subTest(variant=variant):
                g = self.make_rocket_game(variant)
                g.update()
                missiles = [ms for ms in g.missiles if ms.weapon == "rocket_launcher"]
                self.assertEqual(len(missiles), 1)
                self.assertEqual(missiles[0].variant, variant)
                self.assertEqual(
                    missiles[0].area_heal_total,
                    2000.0 if variant == "light" else 0.0,
                )
                snap = next(
                    m for m in g.snapshot()["missiles"]
                    if m["weapon"] == "rocket_launcher"
                )
                self.assertEqual(snap["variant"], variant)
                self.assertEqual(
                    snap["area_heal_total"],
                    2000.0 if variant == "light" else 0.0,
                )

    def test_light_rocket_heals_all_wounded_friendlies_and_redistributes(self):
        g = self.make_rocket_game("light", third_player=True)
        g.ships["1"].team = 1
        g.ships["2"].team = 2
        g.ships["3"].team = 1
        g.ships["2"].emp_ticks = 1000
        friendly = g.ships["3"]
        friendly.hp = 9900.0
        drone = game.Ship(
            id="d-test", player_id=0, name="维修无人机",
            weapon="", color="#80D8FB", x=210.0, y=0.0,
            hp=100.0, max_hp=5000.0,
        )
        drone.team = 1
        drone.drone_type = "repair"
        drone.drone_owner = "1"
        drone.drone_lifetime_ticks = 1000
        g.ships[drone.id] = drone
        g.update()
        missile = next(ms for ms in g.missiles if ms.weapon == "rocket_launcher")
        g.ships["2"].x = 1000.0  # successful explosion with no enemy in range
        g._explode_missile(missile)
        self.assertEqual(friendly.hp, friendly.max_hp)
        self.assertAlmostEqual(drone.hp, 2000.0, places=3)
        repairs = [e for e in g.events if e.get("source") == "light_rocket"]
        self.assertEqual(len(repairs), 2)
        self.assertAlmostEqual(sum(e["amount"] for e in repairs), 2000.0, places=1)

    def test_destroyed_light_rocket_does_not_heal(self):
        g = self.make_rocket_game("light", third_player=True)
        g.ships["1"].team = 1
        g.ships["2"].team = 2
        g.ships["3"].team = 1
        g.ships["2"].emp_ticks = 1000
        g.ships["3"].hp = 5000.0
        g.ships["3"].emp_ticks = 1000
        g.update()
        missile = next(ms for ms in g.missiles if ms.weapon == "rocket_launcher")
        g._destroy_missile(missile, g.ships["1"])
        self.assertEqual(g.ships["3"].hp, 5000.0)
