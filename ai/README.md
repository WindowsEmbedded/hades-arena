# Hades Arena AI 客户端

独立于主项目的 Python AI 玩家：连接**现有服务器**，作为普通玩家行动（可被 Electron 客户端观战/对战），
内置 TensorFlow（Keras）策略网络与 **PPO 强化学习自对弈**训练。

## 环境

```bash
# 使用 conda 创建 Python 3.12 环境（TensorFlow 兼容）
conda create -y -n hades-ai python=3.12
conda activate hades-ai
pip install -r ai/requirements.txt
```

## 实战（作为玩家连接现有服务器）

```bash
python -m ai.run_ai --server ws://localhost:8765 --name AI-01
python -m ai.run_ai --server ws://localhost:8765 --name AI-02 --random   # 随机策略冒烟
python -m ai.run_ai --load ai/checkpoints/policy --name AI-03            # 用训练好的权重
```

AI 加入大厅后等待房主开局（或你从 Electron 客户端开局），随后它会自己移动/开火/开护盾/传送/EMP/放维修无人机。
**观战**：服务器满员开局后，用 Electron 客户端点「观战」即可观看 AI 对局。

## 强化学习自对弈

```bash
python -m ai.selfplay --num-players 4 --episodes 20 --match-seconds 60 --checkpoint ai/checkpoints/policy
```

- 自动以子进程启动本地服务器（端口 8777，可用 `--port` 改），接入 N 个 AI 玩家（房主自动开局）。
- **自动重新开局**：每局结束服务器回到大厅，房主自动开始下一局（错过 lobby_state 时 1.5s 兜底重开）。
- **随机冥犬难度**：房主每局从 very_low/low/mid/high 中随机选择（不会选「关」），增加训练多样性。
- 每局结束收集轨迹 → 每 `--update-every` 局做一次 PPO 更新 → 保存权重。
- `HS_MATCH_SECONDS` 让服务器支持短局，加快训练；参数（lr/gamma/lam/ent-coef）见 `python -m ai.selfplay --help`。

## 观测与动作

- 观测：固定 237 维归一化向量 = 自身 30 + 敌人 7×6 + 无人机 8×6 + 导弹 8×5 + 最近 24 个小行星带×3 + 毒圈 5（见 `ai/state.py`）。
- 动作：**移动头 17**（最近 16 带 + 原地等待，空闲时生效，服务端自动吸附到带）+ **模组头 6**（无/护盾/传送/EMP/维修无人机/放缓时间）。
- 武器为服务端自动索敌，AI 只负责移动与模组。
- 奖励：自身血量变化 + 对敌伤害 + 毒圈危险惩罚 + 存活奖励 + 终局名次奖励。
- 动作惩罚（`ai/client.py::_action_penalty`）：乱跑（目的地远离敌人 / 驶入下次缩圈区 / 频繁更换目的地）与浪费模组（高血量或附近无敌人时开盾、空放传送/EMP/放缓、满血放维修无人机）。

## 目录

```
ai/
  client.py     WebSocket 客户端（决策循环、奖励、轨迹收集）
  state.py      快照 -> 观测向量
  actions.py    动作空间与协议消息生成
  policy.py     Actor-Critic 网络（TensorFlow）
  ppo.py        PPO 训练器（GAE + 裁剪目标）
  selfplay.py   自对弈训练编排（启动本地服务器 + N 个 AI）
  run_ai.py     连接现有服务器实战入口
  requirements.txt
