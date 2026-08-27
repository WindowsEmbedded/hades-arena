"""AI 客户端单元测试：观测维度/标志、动作可用性与消息、策略掩蔽、配置解析。

在 hades-ai 环境运行：
  conda activate hades-ai && python -m unittest discover -s ai/tests -v
"""
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai import actions as A
from ai import loadout as L
from ai import state as S
from ai.policy import ActorCritic


def make_state(combat=("teleport", "emp", "suspend", ""), drones=("repair", ""),
               weapon="battery", shield="alpha"):
    st = S.GameState({
        "min_x": -900, "max_x": 900, "min_y": -900, "max_y": 900,
        "belts": [{"id": 1, "x": 300, "y": 0}, {"id": 2, "x": -300, "y": 0}],
    }, "me")
    st.ships = {
        "me": {"id": "me", "player_id": 1, "x": 0, "y": 0, "hp": 9000, "max_hp": 10000,
               "heading": 0.7, "alive": True, "weapon": weapon, "waypoints": [],
               "combat_modules": list(combat), "drone_modules": list(drones),
               "shield": shield, "shield_phase": "ready", "shield_hp": 0,
               "emp_cd": 0, "fortify_cd": 0, "teleport_cd": 0, "teleport_phase": "ready",
               "amplifier_cd": 0, "barrier_cd": 0, "bond_cd": 0, "delta_cd": 0,
               "omega_cd": 0, "suspend_cd": 0, "bomb_cd": 0, "destiny_cd": 0,
               "leap_cd": 0, "leap_phase": "ready", "drone_cds": {"repair": 0},
               "laser_ramp": 0, "damage_mult": 1, "emp_ticks": 0,
               "teleport_target": None, "pending_dest": None},
        "e1": {"id": "e1", "player_id": 2, "x": 600, "y": 0, "hp": 8000, "max_hp": 10000,
               "heading": 0, "alive": True, "weapon": "battery"},
    }
    st.circle = {"radius": 1200, "next_radius": 1160, "next_shrink_at": 20}
    st.hidden = set()
    return st


class StateTest(unittest.TestCase):
    def test_obs_dim_259_and_flags(self):
        st = make_state(combat=["teleport", "emp", "suspend", ""], drones=["repair", ""])
        o = st.obs()
        self.assertEqual(o.shape, (S.OBS_DIM,))
        self.assertEqual(S.OBS_DIM, 259)
        for i, key in enumerate(S.COMBAT_MODULE_ORDER):
            expected = 1.0 if key in ("teleport", "emp", "suspend") else 0.0
            self.assertEqual(o[S.OBS_COMBAT_FLAG0 + i], expected, key)
        for i, key in enumerate(S.DRONE_MODULE_ORDER):
            expected = 1.0 if key == "repair" else 0.0
            self.assertEqual(o[S.OBS_DRONE_FLAG0 + i], expected, key)


class ActionTest(unittest.TestCase):
    def test_module_available(self):
        st = make_state(combat=["teleport", "emp", "", ""], drones=["repair", ""])
        self.assertTrue(A.module_available(st, A.MOD_TELEPORT))
        self.assertTrue(A.module_available(st, A.MOD_EMP))
        self.assertFalse(A.module_available(st, A.MOD_BARRIER))
        self.assertTrue(A.module_available(st, A.DRONE_REPAIR))
        self.assertFalse(A.module_available(st, A.DRONE_ROCKET))
        self.assertTrue(A.module_available(st, A.MOD_SHIELD))

    def test_plan_messages(self):
        st = make_state(combat=["teleport", "emp", "delta_rocket", "suspend"],
                        drones=["repair", "rocket"])
        # 原地等待时只发模组消息
        self.assertEqual(A.plan_messages(st, A.MOVE_HOLD, A.MOD_EMP),
                         [{"type": "activate_module", "module": "emp"}])
        # rocket 无人机已装备 -> 会在原地部署
        self.assertTrue(any(m.get("type") == "activate_drone" and m.get("module") == "rocket"
                            for m in A.plan_messages(st, A.MOVE_HOLD, A.DRONE_ROCKET)))
        # 选带 0（300,0）：移动 + 在该带部署维修无人机
        msgs = A.plan_messages(st, 0, A.DRONE_REPAIR)
        self.assertTrue(any(m.get("type") == "activate_drone" and m.get("module") == "repair"
                            and m.get("x") == 300.0 for m in msgs))
        self.assertEqual(A.plan_messages(st, A.MOVE_HOLD, A.MOD_BARRIER), [])  # 未装备屏障

    def test_bond_targets_nearest_enemy(self):
        st = make_state(combat=["bond", "", "", ""], drones=["", ""])
        msgs = A.plan_messages(st, A.MOVE_HOLD, A.MOD_BOND)
        self.assertTrue(any(m.get("type") == "set_bond_target" and m.get("target_id") == "e1"
                            for m in msgs))


class MaskingTest(unittest.TestCase):
    def test_unavailable_modules_never_sampled(self):
        st = make_state(combat=["teleport", "emp", "", ""], drones=["", ""], shield="none")
        policy = ActorCritic(S.OBS_DIM, A.N_MOVE, A.N_MODULE)
        cnt = Counter()
        for _ in range(1200):
            _m, mod, _lp, _v = policy.act(st.obs())
            cnt[mod] += 1
        self.assertEqual(set(cnt), {A.MOD_NONE, A.MOD_TELEPORT, A.MOD_EMP})


class LoadoutTest(unittest.TestCase):
    def test_validate(self):
        out = L.validate_loadout({
            "weapon": "laser", "shield": "none",
            "combat_modules": ["emp", "emp", "bogus"],
            "drone_modules": ["repair", "decoy", "rocket"],
        })
        self.assertEqual(out["weapon"], "laser")
        self.assertEqual(out["shield"], "alpha")  # none 非法 -> 默认
        self.assertEqual(out["combat_modules"], ["emp", "", "", ""])
        self.assertEqual(out["drone_modules"], ["repair", "decoy"])

    def test_missing_file_falls_back(self):
        self.assertEqual(L.load_loadout("/nonexistent/path.json"), L.DEFAULT_LOADOUT)


if __name__ == "__main__":
    unittest.main()
