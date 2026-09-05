"""在内存转储中找“解密后回放数据”的候选（压缩/文件魔数 + 文本标记）。

用法：
  python tools/wine_memdump.py --pid <PID> --out captures/replay/mem
  python tools/analyze_memdump.py captures/replay/mem.bin captures/replay/mem.meta.json

说明：CompressedReplayData 是解密后的 byte[]，很可能就是 gzip/zstd/zlib
一类的压缩回放；内存里找到魔数即可用对应解压工具还原。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MAGICS = [
    ("zip-local", b"PK\x03\x04"),
    ("zip-central", b"PK\x01\x02"),
    ("zip-eocd", b"PK\x05\x06"),
    ("gzip", b"\x1f\x8b\x08"),
    ("zlib", b"\x78\x9c"),
    ("zlib-best", b"\x78\xda"),
    ("zstd", b"\x28\xb5\x2f\xfd"),
    ("brotli", b"\x0b\x02\x80"),
    ("lz4", b"\x04\x22\x4d\x18"),
]
TEXT_RE = re.compile(rb"[ -~]{12,}")


def scan(path_bin: Path, meta_path: Path, top: int = 40) -> int:
    if not path_bin.is_file():
        print(f"找不到 {path_bin}", file=sys.stderr)
        return 1
    meta = {"regions": []}
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    data = path_bin.read_bytes()
    print(f"扫描 {len(data) / 1024 / 1024:.0f} MB...")

    def loc(file_off: int) -> str:
        lo, hi = 0, len(meta["regions"])
        while lo < hi:
            mid = (lo + hi) // 2
            r = meta["regions"][mid]
            if r["file_off"] <= file_off < r["file_off"] + r["len"]:
                return f"addr=0x{r['start'] + file_off - r['file_off']:x}"
            if r["file_off"] > file_off:
                hi = mid
            else:
                lo = mid + 1
        return "addr=?"

    hits_by_magic = {}
    for name, magic in MAGICS:
        if not magic:
            continue
        found = []
        start = 0
        while len(found) < 12:
            i = data.find(magic, start)
            if i < 0:
                break
            found.append(i)
            start = i + 1
        if found:
            hits_by_magic[name] = found
    total_hits = sum(len(v) for v in hits_by_magic.values())
    print(f"魔数命中：{total_hits} 处（每种最多显示 12 条）")
    for name, offsets in hits_by_magic.items():
        for i in offsets[:12]:
            extra = ""
            if name == "gzip" and i + 10 < len(data):
                gz_len = _gzip_size(data, i)
                if gz_len:
                    extra += f" gz块≈{gz_len / 1024:.0f}KB"
                j = data.find(b"\x00\x00\x00\x00", i + 12, min(len(data), i + 12 + 64 * 1024))
                if j != -1 and j + 4 <= len(data):
                    isize = int.from_bytes(data[j + 1:j + 5], "little")
                    extra += f" isize≈{isize / 1024:.0f}KB"
            print(f"  {name:<10} @ {loc(i)} file_off={i:#x}{extra}")

    # 文本标记（如字符串里有 replay/url 等线索）
    markers = [b"replay", b"Replay", b"bluestar", b"BlueStar", b"blue_star", b"20032"]
    print("\n文本标记：")
    for mk in markers:
        count = data.count(mk)
        if count:
            i = data.find(mk)
            print(f"  {mk!r}: {count} 次，首个在 {loc(i)}")
    return 0


def _gzip_size(data: bytes, start: int) -> int | None:
    """估算从 start 起单个 gzip 成员长度（扫描到下一成员魔数/结尾，粗查 64MB）。"""
    end = data.find(b"\x1f\x8b\x08", start + 3, min(len(data), start + 64 * 1024 * 1024))
    if end == -1:
        # 尝试用 trailer 特征：最后 8 字节 CRC32+ISIZE 且前置字节大多非零（粗）
        return None
    return end - start


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="扫描内存转储中的压缩回放")
    ap.add_argument("bin")
    ap.add_argument("meta", nargs="?", default=None)
    args = ap.parse_args()
    pbin = Path(args.bin)
    pmeta = Path(args.meta) if args.meta else pbin.with_suffix("").with_suffix(".meta.json")
    raise SystemExit(scan(pbin, pmeta))
