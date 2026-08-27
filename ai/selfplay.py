"""自对弈训练：启动本地服务器 + N 个 AI 玩家，收集轨迹做 PPO 更新。

用法（项目根目录，conda 环境 hades-ai）：
  python -m ai.selfplay --num-players 4 --episodes 20 --match-seconds 60
"""
from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_MAIN = ROOT / "server" / "main.py"

from .actions import N_MODULE, N_MOVE
from .client import AIClient
from .loadout import load_loadout
from .policy import ActorCritic
from .ppo import ppo_update
from .state import OBS_DIM


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Hades Arena 强化学习自对弈")
    p.add_argument("--num-players", type=int, default=4, help="每局 AI 玩家数（2-8）")
    p.add_argument("--port", type=int, default=8777, help="本地服务器端口")
    p.add_argument("--episodes", type=int, default=20, help="每个 AI 玩的局数")
    p.add_argument("--match-seconds", type=float, default=60.0,
                   help="对局时长（通过 HS_MATCH_SECONDS 传给服务器，训练用短局）")
    p.add_argument("--rings", type=int, default=3, choices=[0, 1, 2, 3],
                   help="地图大小（星区圈数 0-3，通过 HS_MAP_RINGS 传给服务器）")
    p.add_argument("--update-every", type=int, default=1, help="每几局做一次 PPO 更新")
    p.add_argument("--checkpoint", default="ai/checkpoints/policy", help="权重保存路径")
    p.add_argument("--output", default=None,
                   help="训练结束时最终模型保存路径（默认取 --checkpoint，不带 .weights.h5 后缀）")
    p.add_argument("--format", default="weights", choices=["weights", "savedmodel"],
                   help="最终模型格式：weights=仅权重(.weights.h5)；savedmodel=完整模型(.keras 或目录)")
    p.add_argument("--loadout", default=None, help="模组配置文件（默认 ai/loadout.json，全部 AI 共用）")
    p.add_argument("--load", default=None, help="从已有权重继续训练")
    p.add_argument("--lr", type=float, default=3e-4)
    p.add_argument("--gamma", type=float, default=0.99)
    p.add_argument("--lam", type=float, default=0.95)
    p.add_argument("--ent-coef", type=float, default=0.01)
    p.add_argument("--seed", type=int, default=0)
    return p.parse_args()


async def main() -> None:
    args = parse_args()
    env = dict(os.environ, PORT=str(args.port),
              HS_MATCH_SECONDS=str(args.match_seconds),
              HS_MAP_RINGS=str(args.rings))
    print(f"启动本地服务器 {SERVER_MAIN} port={args.port} 对局={args.match_seconds}s "
          f"地图圈数={args.rings}")
    proc = subprocess.Popen([sys.executable, str(SERVER_MAIN)], env=env)
    try:
        await asyncio.sleep(1.5)
        policy = ActorCritic(OBS_DIM, N_MOVE, N_MODULE, seed=args.seed)
        if args.load:
            policy.load(args.load)
            print(f"已加载权重 {args.load}")

        url = f"ws://127.0.0.1:{args.port}"
        loadout = load_loadout(args.loadout)
        print(f"AI 模组配置（全部玩家共用）: {loadout}")
        rollouts: list = []  # 待训练的轨迹（list of rollout lists）
        clients: list = []
        for i in range(args.num_players):
            c = AIClient(
                url, f"AI-{i + 1}", policy, loadout=loadout,
                is_host=(i == 0), target_count=args.num_players,
                cerberus_choices=("very_low", "low", "mid", "high"),  # 房主每局随机冥犬难度（不含关）
                max_episodes=args.episodes,
                on_episode=lambda _c, rl: rollouts.append(rl),
                verbose=True,
                seed=args.seed + i,
            )
            clients.append(c)

        updates = 0

        async def trainer() -> None:
            nonlocal updates
            threshold = args.num_players * args.update_every
            while True:
                await asyncio.sleep(0.3)
                all_done = all(c.episodes_done >= args.episodes or c._aborted
                               for c in clients)
                if rollouts and (len(rollouts) >= threshold or all_done):
                    batch = rollouts[:]
                    rollouts.clear()
                    obs, mv, md, lp, rw, vl, dn = [], [], [], [], [], [], []
                    for rl in batch:
                        for (o, a1, a2, lp2, v, r, d) in rl:
                            obs.append(o); mv.append(a1); md.append(a2)
                            lp.append(lp2); rw.append(r); vl.append(v); dn.append(d)
                    loss = await asyncio.to_thread(
                        ppo_update, policy, obs, mv, md, lp, rw, vl, dn,
                        lr=args.lr, gamma=args.gamma, lam=args.lam,
                        ent_coef=args.ent_coef)
                    updates += 1
                    policy.save(args.checkpoint)
                    print(f"[trainer] 更新 #{updates} loss={loss:.3f} 轨迹={len(batch)} "
                          f"样本={len(obs)} 已保存 {args.checkpoint}")
                elif all_done and not rollouts:
                    break

        tasks = [asyncio.create_task(c.run()) for c in clients]
        tasks.append(asyncio.create_task(trainer()))
        # 单个客户端连接断开不应中断整个训练（连接异常已在 client 内优雅收尾）
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for c, res in zip(clients, results):
            if isinstance(res, Exception) and not c._aborted:
                print(f"[{c.name}] 异常退出：{res}")
        output = args.output or args.checkpoint
        if args.format == "weights":
            saved = output if output.endswith(".weights.h5") else output + ".weights.h5"
        else:
            saved = output if output.endswith((".keras", ".h5")) else output + ".keras"
        policy.save(output, fmt=args.format)
        print(f"训练完成：{updates} 次 PPO 更新，最终模型已保存于 {saved}"
              f"（格式 {args.format}，增量权重仍保存于 {args.checkpoint}）")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(main())
