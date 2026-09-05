"""中立回放录制：把一局对局写成 gzip JSONL 回放文件。

文件首行是元数据（地图/玩家/seed 等），随后是带 tick 的流式行：
  {"type": "cmd",   "tick": N, "ship_id": "1", "msg": {...}}   玩家/服务器指令
  {"type": "frame", "tick": N, "state": {...}}                 10Hz 全量快照
  {"type": "end",   "tick": N, "ranking": [...]}               对局结束
帧按偶数 tick（20Hz 取 10Hz）记录；配合 meta.seed 可用 seed+cmd 精确重建整局。
录制失败只警告，绝不影响对局本身。
"""
from __future__ import annotations

import gzip
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPLAY_VERSION = 1
FRAME_EVERY_TICKS = 2  # 服务端 20Hz -> 帧 10Hz
_EXT = ".harena.jsonl.gz"


def replay_dir() -> Path:
    """回放目录：默认 ./replays（相对当前工作目录），可用 HS_REPLAY_DIR 覆盖。"""
    return Path(os.environ.get("HS_REPLAY_DIR", "replays")).expanduser()


def replay_keep() -> int:
    """保留最近 N 个回放文件（默认 20），可用 HS_REPLAY_KEEP 覆盖。"""
    try:
        return max(1, int(os.environ.get("HS_REPLAY_KEEP", "20")))
    except (TypeError, ValueError):
        return 20


def _prune(directory: Path, keep: int) -> None:
    """按修改时间从旧到新删除超出 keep 数量的 .harena.jsonl.gz 文件。"""
    try:
        files = sorted(directory.glob("*" + _EXT), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for stale in files[keep:]:
        try:
            stale.unlink()
        except OSError:
            pass


class ReplayRecorder:
    """流式写 gzip JSONL 的回放录制器。非线程安全，仅对局主协程使用。"""

    def __init__(self, path: Path, meta: Dict[str, Any]) -> None:
        self.path = path
        self._fh = gzip.open(path, "wt", encoding="utf-8", newline="\n")
        self.closed = False
        self._write({"type": "meta", "version": REPLAY_VERSION, **meta})

    # ----------------------------------------------------------------
    @classmethod
    def open(cls, match_id: str, meta: Dict[str, Any]) -> "ReplayRecorder":
        directory = replay_dir()
        directory.mkdir(parents=True, exist_ok=True)
        started = time.strftime("%Y%m%d-%H%M%S")
        path = directory / f"{started}-{match_id}{_EXT}"
        return cls(path, meta)

    def log_cmd(self, tick: int, ship_id: Optional[str], msg: Dict[str, Any]) -> None:
        """记录一条已应用的对局指令（队列内原样保留，供离线重建/分析）。"""
        if self.closed:
            return
        self._write({
            "type": "cmd",
            "tick": tick,
            "ship_id": ship_id,
            "msg": {k: v for k, v in msg.items() if k != "type"},
            "cmd_type": msg.get("type"),
        })

    def log_frame(self, tick: int, snapshot: Dict[str, Any]) -> None:
        """每 FRAME_EVERY_TICKS tick 记一帧；快照即广播前那份权威快照。"""
        if self.closed or tick % FRAME_EVERY_TICKS != 0:
            return
        self._write({"type": "frame", "tick": tick, "state": snapshot})

    def close(self, ranking: Optional[List[Dict[str, Any]]] = None,
              final_tick: Optional[int] = None) -> None:
        """收尾：写 end 行后关闭文件并做保留数量清理。"""
        if self.closed:
            return
        self.closed = True
        try:
            self._write({"type": "end", "tick": final_tick, "ranking": ranking or []})
        finally:
            self._fh.close()
            _prune(self.path.parent, replay_keep())

    def _write(self, obj: Dict[str, Any]) -> None:
        self._fh.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
