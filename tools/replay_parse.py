"""真实 Blue Star 回放二进制初步解析（逆向进展保存为可执行工具）。

当前已确认的外层格式（两份样本一致）：
  文件 = [24B 头] + [FlatBuffers 初始星图] + [指令/校验区]
  24B 头：
    0   Q  SolarSystemId
    8   I  ReplayVersion (=36)
    12  I  EndSubtick（对局结束 sub-tick）
    16  I  NumSecondsForInitialFastforward (=0)
    20  I  SolarSystemInitialStatus.Length
  24+len(初始) FlatBuffers 根：root uoffset=0x8C、file_identifier="HSSV"
  其余 = Commands / ReplayChecksums / TickChecksums（待下一轮解析）

用法：python tools/replay_parse.py <replay.bin> [--dump-fb]
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

IDENT = b"HSSV"


def parse(path: Path, dump_fb: bool) -> int:
    data = path.read_bytes()
    if len(data) < 24:
        print("文件太短", file=sys.stderr)
        return 1
    ssid, version, end_subtick, ff, ini_len = struct.unpack_from("<Q4I", data, 0)
    ini_start = 24
    ini_end = ini_start + ini_len
    print(f"file        : {path} ({len(data)} B)")
    print(f"SolarSystemId: {ssid:#x}")
    print(f"ReplayVersion: {version}")
    print(f"EndSubtick   : {end_subtick}")
    print(f"FastForwardS : {ff}")
    print(f"InitialStatus: len={ini_len} @ [{ini_start:#x}..{ini_end:#x})")
    if ini_end > len(data):
        print("头长度越界", file=sys.stderr)
        return 1
    print(f"Commands区  : {len(data) - ini_end} B @ [{ini_end:#x}..{len(data):#x})")
    ini = data[ini_start:ini_end]
    root_off = struct.unpack_from("<I", ini, 0)[0]
    ident = ini[4:8]
    print(f"FB root     : {root_off:#x} identifier={ident!r}")
    if ident != IDENT:
        print(f"  警告：identifier 不是 {IDENT!r}")
    if not dump_fb:
        return 0
    table = root_off  # FlatBuffers C#: root table at buffer start + root uoffset
    if table + 4 > len(ini):
        print("root 越界", file=sys.stderr)
        return 1
    soff = struct.unpack_from("<i", ini, table)[0]
    vt = table - soff
    if vt < 0 or vt + 4 > len(ini):
        print(f"vtable 非法 soff={soff} vt={vt}", file=sys.stderr)
        return 0
    vtlen, objlen = struct.unpack_from("<HH", ini, vt)
    n = (vtlen - 4) // 2
    print(f"FB table    : @{table:#x} vtable@{vt:#x} vlen={vtlen} objlen={objlen} slots={n}")
    for j in range(n):
        off = struct.unpack_from("<H", ini, vt + 4 + 2 * j)[0]
        if not off:
            continue
        pos = table + off
        if pos + 4 > len(ini):
            print(f"  slot[{j:2}] rel={off:3} pos={pos:#x} 越界")
            continue
        val = struct.unpack_from("<I", ini, pos)[0]
        raw = ini[pos:pos + min(8, len(ini) - pos)]
        note = ""
        # 尝试解释成 uoffset（指向当前 buffer 内的表/串）
        if val + pos + 4 <= len(ini):
            tgt = pos + val
            # 是否像 table（其后有回指 vtable 的 u32）
            if tgt + 4 <= len(ini):
                tsoff = struct.unpack_from("<i", ini, tgt)[0]
                if 0 < tsoff <= tgt and (tgt - tsoff) >= 0:
                    note += f" uoff->table@{tgt:#x}"
            # 是否像 string（u32 长度 + 可打印）
            if val <= 4096 and pos + 8 <= len(ini):
                slen = struct.unpack_from("<I", ini, pos + 4)[0] if False else 0
        print(f"  slot[{j:2}] rel={off:3} pos={pos:#x} u32={val:<10} "
              f"i32={struct.unpack_from('<i', ini, pos)[0]:<12} hex={raw[:8].hex()}{note}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("replay")
    ap.add_argument("--dump-fb", action="store_true", help="打印 FlatBuffers 根表字段")
    args = ap.parse_args()
    raise SystemExit(parse(Path(args.replay), args.dump_fb))
