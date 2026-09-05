"""抓包结果速览：汇总 captures/ 下各会话的请求，帮助定位回放接口。

用法：python tools/analyze_captures.py [captures 目录]
输出：按会话列出 host+path、方法、状态码、请求/响应体大小，并标记
     疑似回放（响应体较大的 JSON/二进制）请求，方便后续格式分析。
"""
from __future__ import annotations

import argparse
import base64
import collections
import json
import sys
from pathlib import Path


def _guess_kind(b64: str, headers) -> str:
    if not b64:
        return "-"
    data = base64.b64decode(b64)
    ctype = ""
    for k, v in headers:
        if k.lower() == "content-type":
            ctype = v
    if "json" in ctype or (data[:1] in (b"{", b"[")):
        return "json"
    if "gzip" in ctype or data[:2] == b"\x1f\x8b":
        return "gzip"
    if data[:2] == b"PK":
        return "zip"
    if b"<" in data[:200]:
        return "html/xml"
    try:
        data.decode("utf-8")
        return "text"
    except UnicodeDecodeError:
        return "binary"


def analyze(root: Path) -> int:
    if not root.is_dir():
        print(f"找不到目录 {root}", file=sys.stderr)
        return 1
    sessions = sorted(root.glob("*/flows.jsonl"))
    if not sessions:
        print(f"{root} 下没有 <会话>/flows.jsonl；先跑 tools/replay_proxy.py --mode record 录制。")
        return 0
    for path in sessions:
        print(f"\n===== {path.parent.name} =====")
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                flow = json.loads(line)
            except json.JSONDecodeError:
                continue
            req = flow.get("request_body_b64") or ""
            res = flow.get("response_body_b64") or ""
            rows.append((
                flow.get("host", ""),
                flow.get("path", ""),
                flow.get("method", ""),
                flow.get("status", "-"),
                len(base64.b64decode(req)) if req else 0,
                len(base64.b64decode(res)) if res else 0,
                _guess_kind(res, flow.get("response_headers") or []),
            ))
        counts = collections.Counter((h, p, m) for h, p, m, *_ in rows)
        print(f"{'host':<34}{'path':<48}{'m':<7}{'#':<5}{'reqB':<8}{'resB':<10}kind")
        for (h, p, m), n in sorted(counts.items(), key=lambda kv: -kv[1]):
            sizes = [(r[4], r[5], r[6]) for r in rows if r[0] == h and r[1] == p and r[2] == m]
            rb = sum(s[0] for s in sizes)
            sb = sum(s[1] for s in sizes)
            kind = max({s[2] for s in sizes}, key=lambda k: sum(1 for s in sizes if s[2] == k))
            print(f"{h:<34}{p[:48]:<48}{m:<7}{n:<5}{rb:<8}{sb:<10}{kind}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="查看 Hades 回放抓包汇总")
    ap.add_argument("dir", nargs="?", default="captures")
    args = ap.parse_args()
    raise SystemExit(analyze(Path(args.dir)))
