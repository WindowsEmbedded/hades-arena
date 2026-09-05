"""Wine 下抓“解密后回放分片”的 gdb 辅助工具（针对 Hades' Star / Dark Nebula IL2CPP x86 客户端）。

原理：回放以 LogicMessagePartialReplayResponse 分片到达，客户端解密后在
client_lib.LogicMessageReplayResponseHandler.HandleMessage(LogicMessage m) 拼装；
该 handler 入口（解密后）字段：m+0x0C = byte[] CompressedReplayData，m+0x10 =
bool IsFinalChunk；byte[] 对象 +0x08=长度、+0x0C=数据。我们断在入口直接落盘。

RVA（GameAssembly.dll 三份哈希一致）：HandleMessage 0x246B10；
SetEncryptionKey 0x24A540（默认不打断，仅备用，--with-key 才启用）。

稳定建议：
  - Wine/gdb 下软件断点(int3)偶尔干扰游戏异常处理；先用 --hardware 硬件断点。
  - 若仍崩溃，请把 gdb 的 SIGSEGV 完整输出发回定位。

用法：
  1) python tools/wine_capture.py -- wine "/path/to/Hades' Star.exe"
  2) python tools/wine_replay_hook.py --hardware
     gdb -q -p <PID> -x captures/replay/hook.py
     (gdb) continue
  3) 打开一次真实蓝星回放 → 回 gdb Ctrl+C → quit
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

DLL_BASENAME = "GameAssembly.dll"
HANDLE_REPLAY_RVA = 0x246B10
SET_KEY_RVA = 0x24A540

INNER = r"""import gdb
import json
import os
import struct
import time

OUT = __OUT__
ADDR_HANDLE = __HANDLE__ + 3   # 跳过 push ebp / mov ebp,esp
ADDR_KEY = __KEY__ + 3
BREAK_CMD = __BREAK__
WITH_KEY = __WITH_KEY__
inf = gdb.selected_inferior()
seq = [0]
keyseq = [0]

def rd32(a):
    return struct.unpack("<I", bytes(inf.read_memory(a, 4)))[0]

def rd8(a):
    return struct.unpack("<B", bytes(inf.read_memory(a, 1)))[0]

def read_array(obj):
    if not obj:
        return b""
    try:
        ln = rd32(obj + 8)
        data = rd32(obj + 0xC)
    except Exception:
        return b""
    if ln <= 0 or ln > 256 * 1024 * 1024:
        return b""
    try:
        return bytes(inf.read_memory(data, ln))
    except Exception:
        return b""

def log(msg):
    print("[replay-hook] " + msg, flush=True)

def write_event(ev):
    with open(os.path.join(OUT, "events.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")

class ReplayBP(gdb.Breakpoint):
    def __init__(self, spec, btype):
        super().__init__(spec, type=btype)
        self.silent = True

    def stop(self):
        try:
            ebp = int(gdb.parse_and_eval("$ebp"))
            this = rd32(ebp + 8)
            msg = rd32(ebp + 0xC)
            chunk = read_array(rd32(msg + 0xC)) if msg else b""
            final = bool(rd8(msg + 0x10)) if msg else False
            if not chunk:
                log("handler hit but empty chunk this=%#x msg=%#x" % (this, msg))
                return False
            seq[0] += 1
            n = seq[0]
            p = os.path.join(OUT, "partial_%03d.bin" % n)
            with open(p, "wb") as fh:
                fh.write(chunk)
            write_event({"event": "partial", "seq": n, "t": time.time(),
                         "len": len(chunk), "final": final,
                         "this": this, "msg": msg,
                         "file": os.path.basename(p)})
            log("partial#%d len=%d final=%s -> %s" % (n, len(chunk), final, os.path.basename(p)))
        except Exception as exc:
            log("hook error: %s" % exc)
        return False

class KeyBP(gdb.Breakpoint):
    def __init__(self, spec, btype):
        super().__init__(spec, type=btype)
        self.silent = True

    def stop(self):
        try:
            ebp = int(gdb.parse_and_eval("$ebp"))
            this = rd32(ebp + 8)
            key = read_array(rd32(ebp + 0xC))
            iv = read_array(rd32(ebp + 0x10))
            keyseq[0] += 1
            n = keyseq[0]
            with open(os.path.join(OUT, "key_%d.bin" % n), "wb") as fh:
                fh.write(key)
            with open(os.path.join(OUT, "iv_%d.bin" % n), "wb") as fh:
                fh.write(iv)
            write_event({"event": "set_key", "seq": n, "t": time.time(),
                         "this": this, "key_len": len(key), "iv_len": len(iv)})
            log("SetEncryptionKey#%d key_len=%d iv_len=%d" % (n, len(key), len(iv)))
        except Exception as exc:
            log("key hook error: %s" % exc)
        return False

gdb.execute("set pagination off")
gdb.execute("set confirm off")
# Wine 内部信号：停止会打断游戏，一律透传
for sig in ("SIGUSR1", "SIGUSR2", "SIGPIPE", "SIGCHLD", "SIG32"):
    try:
        gdb.execute("handle %s nostop noprint pass" % sig)
    except Exception:
        pass
bp_type = gdb.BP_HARDWARE_BREAKPOINT if BREAK_CMD == "hbreak" else gdb.BP_BREAKPOINT
ReplayBP("*%#x" % ADDR_HANDLE, bp_type)
if WITH_KEY:
    KeyBP("*%#x" % ADDR_KEY, bp_type)
log("breakpoints ready: handle=%#x key=%#x break=%s with_key=%s out=%s"
    % (ADDR_HANDLE, ADDR_KEY, BREAK_CMD, WITH_KEY, OUT))
"""


def make_gdb_script(out_dir: Path, base: int, hardware: bool = False,
                    with_key: bool = False) -> Path:
    inner = (INNER
             .replace("__OUT__", repr(str(out_dir.resolve())))
             .replace("__HANDLE__", str(base + HANDLE_REPLAY_RVA))
             .replace("__KEY__", str(base + SET_KEY_RVA))
             .replace("__BREAK__", repr("hbreak" if hardware else "break"))
             .replace("__WITH_KEY__", repr(with_key)))
    script = out_dir / "hook.py"
    script.write_text(inner, encoding="utf-8")
    return script


def find_pids() -> list[tuple[int, str]]:
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        maps = entry / "maps"
        try:
            text = maps.read_text(errors="ignore")
        except OSError:
            continue
        if DLL_BASENAME not in text:
            continue
        try:
            cmd = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore").strip()
        except OSError:
            cmd = ""
        found.append((int(entry.name), cmd))
    return found


def module_base(pid: int) -> int | None:
    try:
        maps = (Path("/proc") / str(pid) / "maps").read_text(errors="ignore")
    except OSError:
        return None
    for line in maps.splitlines():
        if DLL_BASENAME not in line:
            continue
        try:
            addr, perms = line.split()[0], line.split()[1]
        except IndexError:
            continue
        if perms[0] != "r":
            continue
        return int(addr.split("-")[0], 16)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="抓解密后蓝星回放分片的 gdb 辅助工具")
    ap.add_argument("--pid", type=int, default=None)
    ap.add_argument("--out", default="captures/replay")
    ap.add_argument("--hardware", action="store_true",
                    help="用硬件断点（hbreak），不改代码，Wine 下更稳")
    ap.add_argument("--with-key", action="store_true",
                    help="同时打断 SetEncryptionKey 抓 key/IV（默认关，减少干扰）")
    ap.add_argument("--run", action="store_true", help="直接启动 gdb 附加（需交互终端）")
    args = ap.parse_args()

    pid = args.pid
    if pid is None:
        cands = find_pids()
        if not cands:
            print("没找到加载 GameAssembly.dll 的进程：请先用 wine_capture 启动游戏。",
                  file=sys.stderr)
            return 1
        if len(cands) > 1:
            print("找到多个候选进程：")
            for p, cmd in cands:
                print(f"  PID {p}: {cmd}")
            print("请用 --pid 指定（游戏进程通常 cmdline 含游戏 exe）。")
            return 1
        pid, _cmd = cands[0]
    base = module_base(pid)
    if base is None:
        print(f"进程 {pid} 未加载 {DLL_BASENAME}", file=sys.stderr)
        return 1
    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    script = make_gdb_script(out_dir, base, hardware=args.hardware, with_key=args.with_key)
    print("=" * 70)
    print(f"PID    : {pid}")
    print(f"模块基址: {base:#x}")
    print(f"断点   : Handler {base + HANDLE_REPLAY_RVA:#x}"
          + (f"  SetKey {base + SET_KEY_RVA:#x}" if args.with_key else "")
          + ("（硬件断点）" if args.hardware else ""))
    print(f"输出目录: {out_dir.resolve()}")
    print()
    if args.run:
        print("正在附加 gdb… 输入 continue；回放结束 Ctrl+C，再输入 quit。")
        try:
            return subprocess.call(["gdb", "-q", "-p", str(pid), "-x", str(script)])
        except KeyboardInterrupt:
            return 0
    print("下一步：")
    print(f"  gdb -q -p {pid} -x {script}")
    print("  (gdb) continue")
    print("若 gdb 停在 SIGUSR1 提示，先：handle SIGUSR1 nostop noprint pass")
    print("回放分片会写到 partial_*.bin / events.jsonl。")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
