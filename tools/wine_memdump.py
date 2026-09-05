"""无断点抓游戏进程内存（ptrace attach → 读 /proc/PID/mem → detach）。

适用：gdb 断点会让 Wine/IL2CPP 客户端崩溃时，改用“对局/回放打开中拍内存”取证。
不修改目标代码，attach 期间目标短暂暂停，dump 完自动恢复。

用法：
  python tools/wine_memdump.py --pid <游戏PID> --out captures/replay/mem-<标签>
  # 之后用 tools/analyze_memdump.py 扫描解密后的回放数据

说明：
  - 需要游戏进程允许 tracer（用 wine_capture.py 启动即可，hook 已设 PR_SET_PTRACER_ANY）。
  - 默认只抓匿名可写堆区（回放数据/托管堆所在），跳过文件映射与代码。
  - 输出 <out>.bin（各区数据）+ <out>.meta.json（区段索引）。
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import os
import struct
import sys
from pathlib import Path

PTRACE_ATTACH = 16
PTRACE_DETACH = 17


def _libc():
    name = ctypes.util.find_library("c")
    lib = ctypes.CDLL(name or "libc.so.6", use_errno=True)
    lib.ptrace.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    lib.ptrace.restype = ctypes.c_long
    return lib


def find_game_pid(dll_name: str = "GameAssembly.dll") -> list[tuple[int, str]]:
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            maps = (entry / "maps").read_text(errors="ignore")
        except OSError:
            continue
        if dll_name not in maps:
            continue
        try:
            cmd = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore").strip()
        except OSError:
            cmd = ""
        found.append((int(entry.name), cmd))
    return found


def heap_regions(pid: int, min_size: int = 256 * 1024) -> list[dict]:
    regions = []
    try:
        lines = (Path("/proc") / str(pid) / "maps").read_text(errors="ignore").splitlines()
    except OSError as exc:
        print(f"读取 maps 失败：{exc}", file=sys.stderr)
        return regions
    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            continue
        addr, perms = parts[0], parts[1]
        # 匿名、可读、可写、不可执行 -> 堆/托管堆/栈相关数据区
        if len(perms) < 3 or perms[0] != "r" or perms[1] != "w" or perms[2] == "x":
            continue
        path = parts[-1] if len(parts) > 5 and parts[5] != "0" else ""
        if path and not path.startswith("["):
            continue  # 只抓匿名区
        lo, hi = (int(x, 16) for x in addr.split("-"))
        if hi - lo < min_size:
            continue
        regions.append({"start": lo, "end": hi, "len": hi - lo, "path": path})
    return regions


def main() -> int:
    ap = argparse.ArgumentParser(description="无断点抓游戏进程内存")
    ap.add_argument("--pid", type=int, default=None)
    ap.add_argument("--out", default="captures/replay/mem")
    ap.add_argument("--max-mb", type=int, default=1600,
                    help="最多抓取的总字节(MB)，防止磁盘占满（默认 1600）")
    args = ap.parse_args()

    pid = args.pid
    if pid is None:
        cands = find_game_pid()
        if not cands:
            print("没找到加载 GameAssembly.dll 的进程（先用 wine_capture 启动游戏）。",
                  file=sys.stderr)
            return 1
        if len(cands) > 1:
            for p, cmd in cands:
                print(f"候选 PID {p}: {cmd}")
            print("用 --pid 指定。")
            return 1
        pid, _ = cands[0]

    regions = heap_regions(pid)
    if not regions:
        print("没找到可抓的匿名堆区。", file=sys.stderr)
        return 1
    total = sum(r["len"] for r in regions)
    cap = args.max_mb * 1024 * 1024
    if total > cap:
        # 优先抓大区段（回放/托管堆一般是大块），从大到小裁到 cap
        regions.sort(key=lambda r: -r["len"])
        picked = []
        used = 0
        for r in regions:
            if used + r["len"] <= cap:
                picked.append(r)
                used += r["len"]
        regions = picked
        total = used
    print(f"PID {pid}：匿名堆区 {len(regions)} 块，抓取约 {total / 1024 / 1024:.0f} MB", flush=True)

    lib = _libc()
    if lib.ptrace(PTRACE_ATTACH, pid, None, None) != 0:
        err = ctypes.get_errno()
        print(f"ptrace attach 失败 errno={err}（游戏须经 wine_capture 启动）", file=sys.stderr)
        return 1
    try:
        os.waitpid(pid, os.WUNTRACED)
    except ChildProcessError:
        print("目标进程已退出。", file=sys.stderr)
        return 1
    out = Path(args.out)
    meta_path = out.with_suffix(".meta.json")
    out_bin = Path(str(out) + ".bin")
    try:
        with open(f"/proc/{pid}/mem", "rb") as mem:
            blobs = []
            with open(out_bin, "wb") as fh:
                for r in regions:
                    start_off = fh.tell()
                    try:
                        mem.seek(r["start"])
                        data = mem.read(r["len"])
                    except OSError:
                        continue
                    if not data:
                        continue
                    fh.write(data)
                    blobs.append({"start": r["start"], "end": r["end"],
                                  "file_off": start_off, "len": len(data)})
            meta = {"pid": pid, "regions": blobs, "total": sum(b["len"] for b in blobs)}
            meta_path.write_text(json.dumps(meta), encoding="utf-8")
        print(f"已保存 {out_bin}（{meta['total'] / 1024 / 1024:.0f} MB） + {meta_path}")
        return 0
    finally:
        lib.ptrace(PTRACE_DETACH, pid, None, None)
        print("已 detach，游戏继续运行")


if __name__ == "__main__":
    raise SystemExit(main())
