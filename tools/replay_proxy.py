"""原版 Hades' Star 回放录制/注入代理启动器（Steam PC 首发）。

依赖：pip install -r tools/requirements-replay.txt（提供 mitmdump）。

用法：
  # 录制：打开 Steam 原版并播放一次真实蓝星回放，流量会落到 captures/<会话>/
  python tools/replay_proxy.py --mode record --port 8899

  # 注入：用本地生成的回放文件替换命中的回放请求（host+path 含 MATCH）
  python tools/replay_proxy.py --mode inject --port 8899 \
      --match "bluestar/replay" --replay replays/my_replay.bin

首次启动后需要把证书目录里的 mitmproxy-ca-cert 安装到系统信任根，
并把系统/Steam 的 HTTP(S) 代理指向 http://127.0.0.1:<port>。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ADDON = TOOLS / "replay_addon.py"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Hades' Star 回放 MITM 录制/注入代理")
    p.add_argument("--mode", default="record", choices=["record", "inject"],
                   help="record=录制原版回放链路；inject=注入本地回放")
    p.add_argument("--port", type=int, default=8899, help="代理监听端口（默认 8899）")
    p.add_argument("--listen-host", default="127.0.0.1", help="代理监听地址（默认仅本机）")
    p.add_argument("--cert-dir", default=str(Path.home() / ".hades-proxy"),
                   help="mitmproxy CA 目录（默认 ~/.hades-proxy）")
    p.add_argument("--out", default="captures", help="录制输出目录（record 模式）")
    p.add_argument("--hosts", default="",
                   help="只录制 host 含这些子串的请求，逗号分隔（默认全部）")
    p.add_argument("--session", default=None, help="录制会话子目录名（默认 UTC 时间戳）")
    p.add_argument("--match", default="", help="inject 命中串：host+path 包含即替换")
    p.add_argument("--replay", default="", help="inject 时回放的本地文件路径")
    return p.parse_args()


def _instructions(args: argparse.Namespace) -> None:
    print("=" * 70)
    print(f"模式: {args.mode}")
    print(f"代理地址: http://{args.listen_host}:{args.port}")
    print(f"证书目录: {args.cert_dir}  （首次运行后自动生成 mitmproxy-ca-cert.*）")
    if args.mode == "inject":
        print(f"命中串: {args.match or '(未设置，不会注入)'}")
        print(f"注入文件: {args.replay or '(未设置)'}")
    print()
    print("步骤（Windows / Steam PC）：")
    print("  1) 启动本代理后，打开证书目录，双击 mitmproxy-ca-cert.p12 安装：")
    print("     存储位置选「本地计算机」→ 下一步 → 证书存储选「受信任的根证书颁发机构」。")
    print("  2) Windows「设置 → 网络和 Internet → 代理」开启手动代理：")
    print(f"     地址 127.0.0.1，端口 {args.port}（若 Steam 不走系统代理，本工具可能抓不到，见下）。")
    print("  3) " + ("在原版游戏打开一次真实蓝星回放，流量将录制到 captures/ 目录。"
                     if args.mode == "record"
                     else "在原版游戏打开蓝星回放，命中请求会被替换成你的回放文件。"))
    print()
    print("排错：若录制目录为空/无流量，说明客户端未走本代理，需改用 hosts 重定向")
    print("或透明代理（如 WinDivert），把抓到的域名/端点告诉我们即可切换实现。")
    print("=" * 70)


def _check_deps() -> bool:
    """mitmproxy 仅在子进程里使用，启动前给友好提示。"""
    import importlib.util
    if importlib.util.find_spec("mitmproxy") is None:
        print("缺少 mitmproxy，请先安装：", file=sys.stderr)
        print("  pip install -r tools/requirements-replay.txt", file=sys.stderr)
        return False
    return True


def main() -> int:
    if not _check_deps():
        return 3
    args = parse_args()
    if args.mode == "inject" and (not args.match or not args.replay):
        print("inject 模式必须提供 --match 与 --replay", file=sys.stderr)
        return 2
    cert_dir = str(Path(args.cert_dir).expanduser())
    env = dict(os.environ,
               HADES_RP_MODE=args.mode,
               HADES_RP_OUT=args.out,
               HADES_RP_SESSION=args.session or "",
               HADES_RP_HOSTS=args.hosts,
               HADES_RP_MATCH=args.match,
               HADES_RP_REPLAY=args.replay)
    _instructions(args)
    cmd = [
        sys.executable, "-m", "mitmproxy.tools.main", "dump",
        "--listen-host", args.listen_host,
        "--listen-port", str(args.port),
        "--set", f"confdir={cert_dir}",
        "-s", str(ADDON),
    ]
    try:
        return subprocess.call(cmd, env=env)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
