"""mitmproxy addon：原版 Hades' Star 回放录制 / 注入。

配置全部经环境变量传入（由 tools/replay_proxy.py 启动时设置）：
  HADES_RP_MODE    record | inject（默认 record）
  HADES_RP_OUT     录制输出目录（默认 captures）
  HADES_RP_SESSION 会话子目录名（默认 UTC 时间戳）
  HADES_RP_HOSTS   只录制 host 含这些子串的请求（逗号分隔，默认全部）
  HADES_RP_MATCH   inject 匹配串：host+path 中包含即命中
  HADES_RP_REPLAY  inject 时响应的本地回放文件（原样字节返回）
"""
from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path
from typing import Optional

from mitmproxy import http

MODE = os.environ.get("HADES_RP_MODE", "record")
OUT_DIR = Path(os.environ.get("HADES_RP_OUT", "captures")).expanduser()
SESSION = os.environ.get("HADES_RP_SESSION") or time.strftime("session-%Y%m%d-%H%M%S")
HOST_FILTERS = [s.strip().lower() for s in os.environ.get("HADES_RP_HOSTS", "").split(",") if s.strip()]
MATCH = os.environ.get("HADES_RP_MATCH", "").lower()
REPLAY_FILE = os.environ.get("HADES_RP_REPLAY", "")


def _host_allowed(host: str) -> bool:
    h = (host or "").lower()
    return not HOST_FILTERS or any(f in h for f in HOST_FILTERS)


def _text_preview(data: Optional[bytes], limit: int = 800) -> Optional[str]:
    if not data:
        return None
    sample = data[:limit]
    try:
        return sample.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return sample.decode("latin-1")
        except Exception:
            return None


def _dump_flow(flow: http.HTTPFlow) -> None:
    if not _host_allowed(flow.request.pretty_host):
        return
    dirpath = OUT_DIR / SESSION
    dirpath.mkdir(parents=True, exist_ok=True)
    entry = {
        "t": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        "client": str(flow.client_conn.address) if flow.client_conn else None,
        "method": flow.request.method,
        "scheme": flow.request.scheme,
        "host": flow.request.pretty_host,
        "port": flow.request.port,
        "path": flow.request.path,
        "request_headers": [[k, v] for k, v in flow.request.headers.items()],
        "request_body_b64": base64.b64encode(flow.request.raw_content or b"").decode("ascii")
        if flow.request.raw_content else None,
        "request_text": _text_preview(flow.request.raw_content),
    }
    if flow.response is not None:
        entry.update({
            "status": flow.response.status_code,
            "response_headers": [[k, v] for k, v in flow.response.headers.items()],
            "response_body_b64": base64.b64encode(flow.response.raw_content or b"").decode("ascii")
            if flow.response.raw_content else None,
            "response_text": _text_preview(flow.response.raw_content),
        })
    with open(dirpath / "flows.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n")


class ReplayAddon:
    """record：完整记录回放打开链路；inject：替换命中的回放请求响应。"""

    def __init__(self) -> None:
        self._inject_body: Optional[bytes] = None

    def _load_inject(self) -> Optional[bytes]:
        if self._inject_body is not None:
            return self._inject_body
        if not REPLAY_FILE:
            print("[replay] inject 模式缺少 HADES_RP_REPLAY 文件", flush=True)
            return None
        try:
            self._inject_body = Path(REPLAY_FILE).expanduser().read_bytes()
            print(f"[replay] 已加载注入文件 {REPLAY_FILE}（{len(self._inject_body)} 字节）", flush=True)
        except OSError as exc:
            print(f"[replay] 读取注入文件失败：{exc}", flush=True)
            return None
        return self._inject_body

    def request(self, flow: http.HTTPFlow) -> None:
        if MODE != "inject" or not MATCH:
            return
        target = f"{flow.request.pretty_host}{flow.request.path}".lower()
        if MATCH not in target:
            return
        body = self._load_inject()
        if body is None:
            return
        flow.response = http.Response.make(
            200,
            body,
            {"Content-Type": "application/octet-stream",
             "Cache-Control": "no-store",
             "X-Hades-Arena-Injected": "replay"},
        )
        print(f"[replay] 注入 {flow.request.method} {flow.request.pretty_host}{flow.request.path} "
              f"<- {REPLAY_FILE}", flush=True)

    def response(self, flow: http.HTTPFlow) -> None:
        if MODE == "inject":
            # 注入命中的响应也落盘，便于核对原版请求体/后续字段
            if MATCH and MATCH in f"{flow.request.pretty_host}{flow.request.path}".lower():
                _dump_flow(flow)
            return
        _dump_flow(flow)


addons = [ReplayAddon()]
