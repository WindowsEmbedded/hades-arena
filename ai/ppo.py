"""PPO 训练器：GAE 优势估计 + 裁剪目标（双动作头）。"""
from __future__ import annotations

from typing import Sequence

import numpy as np
import tensorflow as tf

from .policy import ActorCritic


def gae(rewards, values, dones, gamma=0.99, lam=0.95):
    """GAE(lambda)：返回 (returns, advantages)。"""
    rewards = np.asarray(rewards, dtype=np.float32)
    values = np.asarray(values, dtype=np.float32)
    dones = np.asarray(dones, dtype=np.float32)
    t = len(rewards)
    adv = np.zeros(t, dtype=np.float32)
    last_adv = 0.0
    last_val = 0.0
    for i in reversed(range(t)):
        delta = rewards[i] + gamma * last_val * (1.0 - dones[i]) - values[i]
        last_adv = delta + gamma * lam * (1.0 - dones[i]) * last_adv
        adv[i] = last_adv
        last_val = values[i]
    return adv + values, adv


def ppo_update(policy: ActorCritic, obs, move, mod, logp_old, rewards, values, dones,
               epochs: int = 4, batch_size: int = 256, lr: float = 3e-4,
               clip: float = 0.2, gamma: float = 0.99, lam: float = 0.95,
               ent_coef: float = 0.01, vf_coef: float = 0.5) -> float:
    """对一批轨迹做若干次 PPO 更新，返回最后一个 minibatch 的 total loss。"""
    obs = np.asarray(obs, dtype=np.float32)
    move = np.asarray(move, dtype=np.int64)
    mod = np.asarray(mod, dtype=np.int64)
    logp_old = np.asarray(logp_old, dtype=np.float32)
    rewards = np.asarray(rewards, dtype=np.float32)
    values = np.asarray(values, dtype=np.float32)
    dones = np.asarray(dones, dtype=np.float32)

    returns, adv = gae(rewards, values, dones, gamma, lam)
    adv = (adv - adv.mean()) / (adv.std() + 1e-8)

    n = len(obs)
    idx = np.arange(n)
    optimizer = tf.keras.optimizers.Adam(learning_rate=lr)
    last_loss = 0.0
    for _ in range(epochs):
        np.random.shuffle(idx)
        for start in range(0, n, batch_size):
            mb = idx[start:start + batch_size]
            ob = tf.constant(obs[mb])
            mv = tf.constant(move[mb])
            md = tf.constant(mod[mb])
            lp_old = tf.constant(logp_old[mb])
            ret = tf.constant(returns[mb])
            ad = tf.constant(adv[mb])
            with tf.GradientTape() as tape:
                lpm, lpmd, v = policy.log_probs(ob, mv, md)
                r1 = tf.exp(lpm - lp_old[:, 0])
                r2 = tf.exp(lpmd - lp_old[:, 1])
                # 移动头裁剪
                s1 = r1 * ad
                s2 = tf.clip_by_value(r1, 1.0 - clip, 1.0 + clip) * ad
                loss_move = -tf.reduce_mean(tf.minimum(s1, s2))
                # 模组头裁剪
                s1b = r2 * ad
                s2b = tf.clip_by_value(r2, 1.0 - clip, 1.0 + clip) * ad
                loss_mod = -tf.reduce_mean(tf.minimum(s1b, s2b))
                # 熵奖励
                pm = tf.nn.softmax(lpm)
                pmd = tf.nn.softmax(lpmd)
                ent = -tf.reduce_mean(tf.reduce_sum(pm * tf.math.log(pm + 1e-12), axis=-1))
                ent += -tf.reduce_mean(tf.reduce_sum(pmd * tf.math.log(pmd + 1e-12), axis=-1))
                vloss = tf.reduce_mean(tf.square(tf.squeeze(v) - ret))
                total = loss_move + loss_mod - ent_coef * ent + vf_coef * vloss
            grads = tape.gradient(total, policy.model.trainable_variables)
            optimizer.apply_gradients(zip(grads, policy.model.trainable_variables))
            last_loss = float(total.numpy())
    return last_loss
