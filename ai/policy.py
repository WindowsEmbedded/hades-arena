"""TensorFlow 策略网络：Actor-Critic（两个离散动作头 + 价值头）。"""
from __future__ import annotations

import os
import threading
from typing import Optional, Tuple

import numpy as np
import tensorflow as tf
from tensorflow import keras
from tensorflow.keras import layers

from .actions import MODULE_OBS_INDEX, N_MODULE

# 训练与本地服务器同机运行：限制 TF 线程数，避免占满 CPU 导致服务器回 pong 超时断连
tf.config.threading.set_intra_op_parallelism_threads(4)
tf.config.threading.set_inter_op_parallelism_threads(2)


@tf.keras.utils.register_keras_serializable()
class _ModuleMask(layers.Layer):
    """按观测中的装备标志掩蔽不可用模组动作（自定义层，可序列化保存/加载）。"""

    def call(self, inputs):
        obs, logits = inputs
        parts = []
        for i, flag_idx in enumerate(MODULE_OBS_INDEX):
            if flag_idx is None:
                parts.append(tf.ones_like(logits[:, i:i + 1]))
            else:
                parts.append(tf.cast(obs[:, flag_idx:flag_idx + 1] > 1e-3, tf.float32))
        mask = tf.concat(parts, axis=1)
        return tf.where(mask > 0.5, logits, -1e9 * tf.ones_like(logits))

    def compute_output_shape(self, input_shapes):
        return input_shapes[1]


class ActorCritic:
    """共享策略：obs -> (移动头 logits, 模组头 logits, value)。

    线程安全：act/log_probs/训练更新都经过 self.lock 串行化。
    """

    def __init__(self, obs_dim: int, n_move: int, n_module: int,
                 hidden: int = 256, seed: Optional[int] = None) -> None:
        if seed is not None:
            tf.random.set_seed(seed)
        inp = keras.Input((obs_dim,))
        x = layers.Dense(hidden, activation="relu")(inp)
        x = layers.Dense(hidden, activation="relu")(x)
        move_logits = layers.Dense(n_move, name="move")(x)
        mod_logits = layers.Dense(n_module, name="module")(x)
        if n_module == len(MODULE_OBS_INDEX):
            # 按观测中的装备标志掩蔽不可用的模组动作（act 与 log_probs 共用同一掩码）
            mod_logits = _ModuleMask()([inp, mod_logits])
        value = layers.Dense(1, name="value")(x)
        self.model = keras.Model(inp, [move_logits, mod_logits, value])
        self.obs_dim = obs_dim
        self.n_move = n_move
        self.n_module = n_module
        self.lock = threading.Lock()

    # ------------------------------------------------------------------
    def act(self, obs: np.ndarray, greedy: bool = False
            ) -> Tuple[int, int, Tuple[float, float], float]:
        """采样一个动作，返回 (move, module, (logp_move, logp_module), value)。"""
        x = np.asarray(obs, dtype=np.float32)[None, :]
        with self.lock:
            move_l, mod_l, v = self.model(x, training=False)
        move_l = move_l.numpy()[0]
        mod_l = mod_l.numpy()[0]
        value = float(v.numpy()[0, 0])
        if greedy:
            move = int(np.argmax(move_l))
            mod = int(np.argmax(mod_l))
            pm = np.exp(move_l - move_l.max()); pm /= pm.sum()
            pmod = np.exp(mod_l - mod_l.max()); pmod /= pmod.sum()
            logp = (float(np.log(pm[move] + 1e-12)), float(np.log(pmod[mod] + 1e-12)))
            return move, mod, logp, value
        pm = np.exp(move_l - move_l.max()); pm /= pm.sum()
        pmod = np.exp(mod_l - mod_l.max()); pmod /= pmod.sum()
        move = int(np.random.choice(self.n_move, p=pm))
        mod = int(np.random.choice(self.n_module, p=pmod))
        logp = (float(np.log(pm[move] + 1e-12)), float(np.log(pmod[mod] + 1e-12)))
        return move, mod, logp, value

    def log_probs(self, obs: tf.Tensor, move: tf.Tensor, mod: tf.Tensor
                  ) -> Tuple[tf.Tensor, tf.Tensor, tf.Tensor]:
        """(logp_move, logp_module, value)，用于 PPO 更新（在 tf.GradientTape 内）。"""
        with self.lock:
            move_l, mod_l, v = self.model(obs, training=True)
        lpm = -tf.nn.sparse_softmax_cross_entropy_with_logits(labels=move, logits=move_l)
        lpmd = -tf.nn.sparse_softmax_cross_entropy_with_logits(labels=mod, logits=mod_l)
        return lpm, lpmd, v

    # ------------------------------------------------------------------
    def save(self, path: str, fmt: str = "weights") -> None:
        """保存模型：fmt="weights" 存 .weights.h5；fmt="savedmodel" 存完整模型(.keras 或目录)。"""
        with self.lock:
            if fmt == "savedmodel":
                if not (path.endswith(".keras") or path.endswith(".h5")):
                    path = path + ".keras"
                parent = os.path.dirname(path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                self.model.save(path)
                return
            if not path.endswith(".weights.h5"):
                path = path + ".weights.h5"
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)  # 自动创建权重目录
            self.model.save_weights(path)

    def load(self, path: str) -> None:
        """加载模型：自动识别完整模型（目录/.keras）或权重文件(.weights.h5)。"""
        with self.lock:
            if os.path.isdir(path) or path.endswith(".keras"):
                # 模型内含自定义掩码层，加载自己的训练产物时关闭 safe_mode
                self.model = keras.models.load_model(path, safe_mode=False)
                return
            if not path.endswith(".weights.h5"):
                path = path + ".weights.h5"
            self.model.load_weights(path)


class RandomPolicy:
    """随机基线策略（用于冒烟/对比），接口与 ActorCritic 一致。"""

    def __init__(self, n_move: int = 17, n_module: int = 6) -> None:
        self.n_move = n_move
        self.n_module = n_module
        self.lock = threading.Lock()

    def act(self, obs: np.ndarray, greedy: bool = False):
        move = int(np.random.randint(self.n_move))
        mod = int(np.random.randint(self.n_module))
        logp = (float(np.log(1.0 / self.n_move)), float(np.log(1.0 / self.n_module)))
        return move, mod, logp, 0.0
