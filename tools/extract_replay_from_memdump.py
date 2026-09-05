"""从内存转储中自动切出并解压“真实回放 ZIP”（单条 entry、无文件名、几十 KB 以内）。

用法：
  python tools/extract_replay_from_memdump.py captures/replay/mem-open.bin \
      --meta captures/replay/mem-open.meta.json --out captures/replay/real_replay_sample

说明：回放 ZIP 由 Compression/Decompress(ZipInputStream) 解压，entry 无文件名；
脚本扫描 PK\\x03\\x04 后尝试 zipfile，成功且 entry 大小在 1KB~8MB 即保存其内容。
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("bin")
    ap.add_argument("--meta", default=None)
    ap.add_argument("--out", default="captures/replay/real_replay_sample")
    ap.add_argument("--min-entry", type=int, default=1024)
    ap.add_argument("--max-entry", type=int, default=8 * 1024 * 1024)
    args = ap.parse_args()

    data = Path(args.bin).read_bytes()
    meta = {}
    if args.meta:
        meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))

    def loc(off):
        for r in meta.get("regions", []):
            if r["file_off"] <= off < r["file_off"] + r["len"]:
                return f"0x{r['start'] + off - r['file_off']:x}"
        return "?"

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    found = 0
    pos = 0
    while True:
        i = data.find(b"PK\x03\x04", pos)
        if i < 0:
            break
        # 向后多读一段（最大 16MB）尝试解析
        for end in (0x8000, 0x10000, 0x40000, 0x1000000):
            blob = data[i:i + end]
            try:
                z = zipfile.ZipFile(io.BytesIO(blob))
            except (zipfile.BadZipFile, OSError):
                continue
            infos = z.infolist()
            if len(infos) == 1 and args.min_entry <= infos[0].file_size <= args.max_entry:
                raw = z.read(infos[0])
                n = 1
                target = Path(f"{out}.{found + 1}.bin")
                target.write_bytes(raw)
                print(f"保存 {target}  zip@{loc(i)} file_off={i:#x} "
                      f"entry={infos[0].file_size}B csize={infos[0].compress_size}B")
                found += 1
                pos = i + len(blob)
                break
        else:
            pos = i + 1
        if found >= 20:
            break
    print(f"共提取 {found} 份候选（相同副本只算各自出现）。")
    return 0 if found else 1


if __name__ == "__main__":
    raise SystemExit(main())
