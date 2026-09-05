"""Wine hook 日志汇总：看每类对端的收发量、单条最大报文与时间线热点。

用法：python tools/analyze_wine_capture.py captures/wine/xxx.jsonl
"""
from __future__ import annotations

import argparse
import base64
import collections
import json
import sys
from pathlib import Path


def analyze(path: Path) -> int:
    if not path.is_file():
        print(f"找不到日志 {path}", file=sys.stderr)
        return 1
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    flows = [r for r in rows if r.get("dir")]
    if not flows:
        print("没有网络事件（确认 LD_PRELOAD 生效、并打开了回放）。")
        print(f"日志共 {len(rows)} 行，可查看原文：{path}")
        return 0

    first = flows[0].get("t")
    last = flows[-1].get("t")
    print(f"事件数：{len(flows)}，跨度：{float(first or 0):.3f} ~ {float(last or 0):.3f}")

    by = collections.defaultdict(lambda: {"send": [0, 0], "recv": [0, 0]})
    for e in flows:
        d = by[e.get("peer", "?")]
        cat = "send" if e["dir"].startswith("send") else "recv"
        d[cat][0] += 1
        d[cat][1] += int(e.get("len", 0))

    print("\n按对端统计（发送/接收条数与字节）：")
    print(f"{'peer':<28}{'send#':<8}{'sendB':<12}{'recv#':<8}{'recvB':<12}")
    for peer, d in sorted(by.items(), key=lambda kv: -kv[1]["recv"][1]):
        print(f"{str(peer)[:27]:<28}{d['send'][0]:<8}{d['send'][1]:<12}"
              f"{d['recv'][0]:<8}{d['recv'][1]:<12}")

    big = sorted(flows, key=lambda e: -int(e.get("len", 0)))[:10]
    print("\n单条最大的 10 条收/发（回放下放通常是一条大 recv）：")
    for e in big:
        print(f"t={float(e['t']):.3f} {e['dir']:<9} peer={e.get('peer','?'):<28} "
              f"len={e.get('len')} truncated={e.get('truncated')}")

    print("\n时间热点（每 10s 分组，收发字节）：")
    buckets = collections.defaultdict(lambda: [0, 0])
    for e in flows:
        b = int(float(e["t"])) // 10
        idx = 0 if e["dir"].startswith("send") else 1
        buckets[b][idx] += int(e.get("len", 0))
    for b in sorted(buckets):
        print(f"  +{b * 10 - int(float(first or 0)) // 10 * 10:>6}s  "
              f"send={buckets[b][0]:<10} recv={buckets[b][1]:<10}")

    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Wine hook 日志汇总")
    ap.add_argument("log", help="wine_capture 生成的 jsonl 路径")
    args = ap.parse_args()
    raise SystemExit(analyze(Path(args.log)))
