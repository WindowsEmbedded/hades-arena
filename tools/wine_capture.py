"""Wine 通用网络 hook 启动器（LD_PRELOAD）。

原理：把 tools/winehook/libhades_hook.so 预加载进 wine 进程树（含 wineserver），
拦截 send/recv/sendmsg/recvmsg 等套接字调用，把每条 IP 网络收发的
时间/方向/对端/长度/内容(base64+可打印预览) 写入 JSONL。

用法：
  # 先编译 hook（首次或改过 C 后）：
  python tools/wine_capture.py --build

  # 直接启动游戏（普通 Windows 可执行文件）：
  python tools/wine_capture.py -- wine "/path/to/HadesStar.exe" --some-arg

  # 经由 Wine 里的 Steam 启动（整棵进程树都会被 hook）：
  python tools/wine_capture.py -- wine "/path/to/Steam.exe"

  # 只看某个对端（例如 223.5.5.5）避免噪音：
  python tools/wine_capture.py --peers 223.5.5.5 -- wine ...

注意：
  - 游戏若自研加密，这里记到的是“密文/线格式”的收发全景（时间、大小、方向），
    用于定位回放下发的连接与报文边界；明文需要更高层 hook。
  - Wine 默认把整棵进程树都注入（含 wineserver 实际网络收发），已自动滤掉
    AF_UNIX 内部 RPC，只留 IP 流量。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

HOOK_DIR = Path(__file__).resolve().parent / "winehook"
HOOK_SRC = HOOK_DIR / "net_hook.c"
HOOK_SO = HOOK_DIR / "libhades_hook.so"


def _build_hook(cc: str = "gcc") -> bool:
    HOOK_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [cc, "-shared", "-fPIC", "-O2", "-o", str(HOOK_SO), str(HOOK_SRC)]
    print("编译 hook：", " ".join(cmd))
    try:
        subprocess.run(cmd, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"编译失败：{exc}", file=sys.stderr)
        return False
    print(f"已生成 {HOOK_SO}")
    return True


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Wine 通用网络 hook 启动器")
    p.add_argument("--build", action="store_true", help="只编译 hook，不启动程序")
    p.add_argument("--rebuild", action="store_true", help="强制重新编译 hook")
    p.add_argument("--log", default="",
                   help="日志路径（默认 captures/wine/<时间戳>.jsonl）")
    p.add_argument("--max", type=int, default=65536,
                   help="单条最多记录字节（默认 65536，超出截断但保留全长）")
    p.add_argument("--peers", default="",
                   help="只记录 peer 含这些子串的条目，逗号分隔（默认全部 IP）")
    p.add_argument("--all", action="store_true",
                   help="连 Wine 内部 AF_UNIX RPC 也记录（默认滤掉）")
    p.add_argument("--cc", default="gcc", help="编译 hook 用的 C 编译器（默认 gcc）")
    p.add_argument("--dry-run", action="store_true", help="只打印将执行的环境与命令")
    p.add_argument("command", nargs=argparse.REMAINDER,
                   help="要运行的程序（例如：-- wine game.exe）")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if args.rebuild or not HOOK_SO.exists():
        if not _build_hook(args.cc):
            return 3
    if args.build:
        return 0

    if not args.command:
        print("缺少要运行的程序（用法：python tools/wine_capture.py -- wine ...）",
              file=sys.stderr)
        return 2

    log_path = args.log or f"captures/wine/{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    Path(log_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ,
               LD_PRELOAD=str(HOOK_SO),
               HADES_HOOK_LOG=os.path.abspath(log_path),
               HADES_HOOK_MAX=str(args.max),
               HADES_HOOK_PEERS=args.peers)
    if args.all:
        env["HADES_HOOK_ALL"] = "1"

    cmd = args.command
    # argparse REMAINDER 会把 "--" 分隔符留在参数里，剥掉避免执行名为 '--' 的程序
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        print("缺少要运行的程序（用法：python tools/wine_capture.py -- wine ...）",
              file=sys.stderr)
        return 2
    print("=" * 70)
    print("Wine 网络 hook 已启用")
    print(f"日志：{os.path.abspath(log_path)}")
    print(f"LD_PRELOAD：{HOOK_SO}")
    if args.peers:
        print(f"对端过滤：{args.peers}")
    print(f"命令：{' '.join(cmd)}")
    print("开始后在游戏里打开一次真实蓝星回放，结束后 Ctrl+C 或等进程退出。")
    print("用 python tools/analyze_wine_capture.py <日志> 看汇总。")
    print("=" * 70)
    if args.dry_run:
        return 0
    try:
        return subprocess.call(cmd, env=env)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
