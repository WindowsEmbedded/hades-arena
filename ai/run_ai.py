"""连接现有服务器，作为普通玩家运行 AI（可被 Electron 客户端观战/对战）。

用法（项目根目录）：
  python -m ai.run_ai --server ws://localhost:8765 --name AI-01 [--load 权重路径] [--random]
"""
from __future__ import annotations

import argparse
import asyncio

from .actions import N_MODULE, N_MOVE
from .client import AIClient
from .loadout import load_loadout
from .policy import ActorCritic, RandomPolicy
from .state import OBS_DIM


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="连接现有服务器扮演一个 AI 玩家")
    p.add_argument("--server", default="ws://localhost:8765")
    p.add_argument("--name", default="AI-01")
    p.add_argument("--load", default=None, help="训练好的权重路径")
    p.add_argument("--random", action="store_true", help="使用随机策略")
    p.add_argument("--loadout", default=None, help="模组配置文件路径（默认 ai/loadout.json）")
    p.add_argument("--weapon", default=None, help="覆盖武器")
    p.add_argument("--shield", default=None, help="覆盖护盾")
    p.add_argument("--modules", default=None, help="覆盖战斗模组（逗号分隔，最多4）")
    p.add_argument("--drones", default=None, help="覆盖无人机（逗号分隔，最多2）")
    p.add_argument("--players", type=int, default=5,
                   help="若 AI 成为房主，等待该人数后自动开局（默认 5；有人类房主时忽略）")
    return p.parse_args()


async def main() -> None:
    args = parse_args()
    loadout = load_loadout(args.loadout)
    if args.weapon:
        loadout["weapon"] = args.weapon
    if args.shield:
        loadout["shield"] = args.shield
    if args.modules:
        loadout["combat_modules"] = list(args.modules.split(","))
    if args.drones:
        loadout["drone_modules"] = list(args.drones.split(","))
    print(f"[{args.name}] 模组配置: {loadout}")
    policy: object
    if args.random:
        policy = RandomPolicy()
    else:
        policy = ActorCritic(OBS_DIM, N_MOVE, N_MODULE)
        if args.load:
            policy.load(args.load)
            print(f"已加载权重 {args.load}")
    client = AIClient(args.server, args.name, policy, loadout=loadout,
                      target_count=args.players, max_episodes=1, verbose=True)
    await client.run()
    print(f"[{args.name}] 对局结束")


if __name__ == "__main__":
    asyncio.run(main())
