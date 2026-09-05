"""原版 Hades' Star 回放录制/注入代理启动器（Steam PC 首发）。

依赖：pip install -r tools/requirements-replay.txt
      （提供 cryptography 用于生成 CA，mitmproxy 用于代理/解密）。

用法：
  # 只生成并安装 CA（证书会在 --cert-dir 目录立即生成）
  python tools/replay_proxy.py --init-ca

  # 录制：打开 Steam 原版并播放一次真实蓝星回放，流量落到 captures/<会话>/
  python tools/replay_proxy.py --mode record --port 8899

  # 注入：用本地生成的回放文件替换命中的回放请求（host+path 含 MATCH）
  python tools/replay_proxy.py --mode inject --port 8899 \
      --match "bluestar/replay" --replay replays/my_replay.bin

CA 生成不再依赖 mitmproxy 首次启动：脚本直接用 cryptography 生成
mitmproxy-ca.pem / mitmproxy-ca-cert.pem / .cer / .p12 等文件，
mitmproxy 会复用这些文件；把 mitmproxy-ca-cert.p12 装进 Windows
「受信任的根证书颁发机构」后即可解密 HTTPS。
"""
from __future__ import annotations

import argparse
import datetime
import os
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ADDON = TOOLS / "replay_addon.py"
DEFAULT_CERT_DIR = str(Path.home() / ".hades-proxy")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Hades' Star 回放 MITM 录制/注入代理")
    p.add_argument("--mode", default="record", choices=["record", "inject"],
                   help="record=录制原版回放链路；inject=注入本地回放")
    p.add_argument("--init-ca", action="store_true",
                   help="只生成 CA 证书后退出（不启动代理）")
    p.add_argument("--force-ca", action="store_true",
                   help="即使证书目录已有 CA 也重新生成")
    p.add_argument("--port", type=int, default=8899, help="代理监听端口（默认 8899）")
    p.add_argument("--listen-host", default="127.0.0.1", help="代理监听地址（默认仅本机）")
    p.add_argument("--cert-dir", default=DEFAULT_CERT_DIR,
                   help="CA 证书目录（默认 ~/.hades-proxy）")
    p.add_argument("--out", default="captures", help="录制输出目录（record 模式）")
    p.add_argument("--hosts", default="",
                   help="只录制 host 含这些子串的请求，逗号分隔（默认全部）")
    p.add_argument("--session", default=None, help="录制会话子目录名（默认 UTC 时间戳）")
    p.add_argument("--match", default="", help="inject 命中串：host+path 包含即替换")
    p.add_argument("--replay", default="", help="inject 时回放的本地文件路径")
    return p.parse_args()


# ---------------------------------------------------------------------------
# CA 生成：输出文件名与 mitmproxy CertStore.create_store 完全一致
# ---------------------------------------------------------------------------
def _ca_paths(cert_dir: str) -> dict[str, Path]:
    d = Path(cert_dir).expanduser()
    return {
        "ca_pem": d / "mitmproxy-ca.pem",
        "ca_cert_pem": d / "mitmproxy-ca-cert.pem",
        "ca_cert_cer": d / "mitmproxy-ca-cert.cer",
        "ca_p12": d / "mitmproxy-ca.p12",
        "ca_cert_p12": d / "mitmproxy-ca-cert.p12",
        "dhparam": d / "mitmproxy-dhparam.pem",
    }


def _ensure_ca(cert_dir: str, force: bool = False) -> bool:
    """用 cryptography 生成/复用 CA；缺失依赖时给出安装提示。"""
    paths = _ca_paths(cert_dir)
    if not force and paths["ca_pem"].exists():
        print(f"CA 已存在：{paths['ca_pem']}（如需重建加 --force-ca）")
        return True
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import pkcs12
        from cryptography.x509 import NameOID
    except ImportError:
        print("缺少 cryptography，请先安装依赖：", file=sys.stderr)
        print("  python -m pip install -r tools/requirements-replay.txt", file=sys.stderr)
        return False

    d = Path(cert_dir).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.datetime.now(datetime.timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Hades Arena"),
                      x509.NameAttribute(NameOID.COMMON_NAME, "Hades Arena Replay Proxy CA")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=2))
        .not_valid_after(now + datetime.timedelta(days=10 * 365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False, key_encipherment=True,
            data_encipherment=False, key_agreement=False, key_cert_sign=True,
            crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                       critical=False)
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    p12_blob = pkcs12.serialize_key_and_certificates(
        name=b"hades-replay-proxy", key=key, cert=cert, cas=None,
        encryption_algorithm=serialization.NoEncryption(),
    )
    p12_cert_blob = pkcs12.serialize_key_and_certificates(
        name=b"hades-replay-proxy", key=None, cert=cert, cas=None,
        encryption_algorithm=serialization.NoEncryption(),
    )
    # mitmproxy 只检查 mitmproxy-ca.pem（私钥+证书）来决定是否复用
    paths["ca_pem"].write_bytes(key_pem + cert_pem)
    paths["ca_cert_pem"].write_bytes(cert_pem)
    paths["ca_cert_cer"].write_bytes(cert_pem)          # 与 mitmproxy 一致：PEM 内容、.cer 扩展名
    paths["ca_p12"].write_bytes(p12_blob)
    paths["ca_cert_p12"].write_bytes(p12_cert_blob)
    paths["dhparam"].write_text(_DH_DEFAULT_TEXT, encoding="ascii")
    print(f"CA 已生成：{d}")
    for f in ("mitmproxy-ca-cert.pem", "mitmproxy-ca-cert.p12", "mitmproxy-ca-cert.cer"):
        print(f"  {d / f}")
    return True


# mitmproxy 内置的固定 DH 参数（生成成本高，直接复用其内置值）
_DH_DEFAULT_TEXT = """-----BEGIN DH PARAMETERS-----
MIICCAKCAgEAyT6LzpwVFS3gryIo29J5icvgxCnCebcdSe/NHMkD8dKJf8suFCg3
O2+dguLakSVif/t6dhImxInJk230HmfC8q93hdcg/j8rLGJYDKu3ik6H//BAHKIv
j5O9yjU3rXCfmVJQic2Nne39sg3CreAepEts2TvYHhVv3TEAzEqCtOuTjgDv0ntJ
Gwpj+BJBRQGG9NvprX1YGJ7WOFBP/hWU7d6tgvE6Xa7T/u9QIKpYHMIkcN/l3ZFB
chZEqVlyrcngtSXCROTPcDOQ6Q8QzhaBJS+Z6rcsd7X+haiQqvoFcmaJ08Ks6LQC
ZIL2EtYJw8V8z7C0igVEBIADZBI6OTbuuhDwRw//zU1uq52Oc48CIZlGxTYG/Evq
o9EWAXUYVzWkDSTeBH1r4z/qLPE2cnhtMxbFxuvK53jGB0emy2y1Ei6IhKshJ5qX
IB/aE7SSHyQ3MDHHkCmQJCsOd4Mo26YX61NZ+n501XjqpCBQ2+DfZCBh8Va2wDyv
A2Ryg9SUz8j0AXViRNMJgJrr446yro/FuJZwnQcO3WQnXeqSBnURqKjmqkeFP+d8
6mk2tqJaM507lRNqtGlLnj7f5RNoBFJDCLBNurVgfvq9TCVWKDIFD4vZRjCrnl6I
rD693XKIHUCWOjMh1if6omGXKHH40QuME2gNa50+YPn1iYDl88uDbbMCAQI=
-----END DH PARAMETERS-----
"""


def _check_deps() -> bool:
    """mitmproxy 仅在代理运行阶段使用；缺依赖时给出与安装命令一致的提示。"""
    import importlib.util
    if importlib.util.find_spec("mitmproxy") is None:
        print("缺少 mitmproxy，请用启动本脚本的同一个 python 安装：", file=sys.stderr)
        print(f"  {sys.executable} -m pip install -r {TOOLS / 'requirements-replay.txt'}",
              file=sys.stderr)
        return False
    return True


def _instructions(args: argparse.Namespace, cert_dir: str) -> None:
    d = Path(cert_dir)
    print("=" * 70)
    print(f"模式: {args.mode}")
    print(f"代理地址: http://{args.listen_host}:{args.port}")
    print(f"证书目录: {d}")
    if args.mode == "inject":
        print(f"命中串: {args.match or '(未设置，不会注入)'}")
        print(f"注入文件: {args.replay or '(未设置)'}")
    print()
    print("证书安装（Windows / Steam PC）：")
    print(f"  双击 {d / 'mitmproxy-ca-cert.p12'}，存储位置选「本地计算机」，")
    print("  证书存储选「受信任的根证书颁发机构」；若 p12 打不开，")
    print(f"  可用管理员 PowerShell 执行：")
    print(f"    Import-Certificate -FilePath '{d / 'mitmproxy-ca-cert.cer'}' "
          "-CertStoreLocation Cert:\\LocalMachine\\Root")
    print()
    print("代理设置：")
    print("  Windows「设置 → 网络和 Internet → 代理」开启手动代理：")
    print(f"  地址 127.0.0.1，端口 {args.port}（若 Steam 不走系统代理，见下方排错）。")
    print("  " + ("安装完证书并设好代理后，在原版游戏打开一次真实蓝星回放，"
                  "流量将录制到 captures/ 目录。"
                  if args.mode == "record"
                  else "安装完证书并设好代理后，在原版游戏打开蓝星回放，"
                       "命中请求会被替换成你的回放文件。"))
    print()
    print("排错：证书装好后若浏览器访问 https 仍报错，重启一次 Steam/游戏；")
    print("若录制目录为空/无流量，说明客户端未走本代理，需改用 hosts 重定向")
    print("或透明代理（如 WinDivert），把抓到的域名/端点告诉我们即可切换实现。")
    print("=" * 70)


def main() -> int:
    args = parse_args()
    cert_dir = str(Path(args.cert_dir).expanduser())

    if args.init_ca:
        return 0 if _ensure_ca(cert_dir, force=args.force_ca) else 3

    if not _check_deps():
        return 3
    if args.mode == "inject" and (not args.match or not args.replay):
        print("inject 模式必须提供 --match 与 --replay", file=sys.stderr)
        return 2
    if not _ensure_ca(cert_dir, force=args.force_ca):
        return 3

    env = dict(os.environ,
               HADES_RP_MODE=args.mode,
               HADES_RP_OUT=args.out,
               HADES_RP_SESSION=args.session or "",
               HADES_RP_HOSTS=args.hosts,
               HADES_RP_MATCH=args.match,
               HADES_RP_REPLAY=args.replay)
    _instructions(args, cert_dir)
    # 注意：python -m mitmproxy.tools.main dump 在 mitmproxy 10+ 会启动即退出，
    # 必须直接调用 mitmdump 函数入口（等价于命令行 mitmdump）。
    code = "from mitmproxy.tools.main import mitmdump; import sys; sys.exit(mitmdump(sys.argv[1:]))"
    cmd = [
        sys.executable, "-c", code,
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
