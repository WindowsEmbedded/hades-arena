"""真实回放模板编辑：为“最小可播放回放”做减法实验。

思路（路径3）：不动初始 FlatBuffer 与命令流，只改外层头的 EndSubtick，
让原版回放播放到“玩家舰已入场、战斗动作尚未大量发生”的短窗口就结束。
生成多个 EndSubtick 档位供后续在官方客户端里对比。

用法：python tools/replay_edit.py <原版回放.bin> --out-dir out --end-ticks 60,120,240
"""
from __future__ import annotations

import argparse
import struct
from pathlib import Path


def edit(path: Path, end_tick: int, out: Path) -> None:
    data = bytearray(path.read_bytes())
    old = struct.unpack_from("<I", data, 12)[0]
    struct.pack_into("<I", data, 12, end_tick)
    out.write_bytes(data)
    print(f"{out.name}: EndSubtick {old} -> {end_tick} ({len(data)} B)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("replay", type=Path)
    ap.add_argument("--out-dir", type=Path, default=Path("captures/replay/variants"))
    ap.add_argument("--end-ticks", default="60,120,240,480",
                    help="逗号分隔要试的 EndSubtick 档位")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for s in args.end_ticks.split(","):
        edit(args.replay, int(s), args.out_dir / f"endtick-{s}.bin")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
