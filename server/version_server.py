"""
极简「版本服务器 / 静态资源服务器」。

它做三件事：
  1. 记录并回应客户端的版本检查请求，返回 version.inf；
  2. 返回 fsj_serverlist.txt（World 服务器列表）；
  3. 托管一个 APK（可选，用于研究 AndroidCode 下发）。

重要：客户端首次版本检查的 *base URL* 是内置默认值（本地配置里没有）。
本服务会打印所有请求路径，便于你发现客户端实际请求的路径/域名。
把域名解析到本机（hosts / DNS）或改包内置 URL，即可接上。

用法：
    python -m server.version_server --port 18080 --world-host 10.0.2.2 --world-port 15062
"""
from __future__ import annotations
import argparse
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .logging_setup import setup_logging

log = logging.getLogger("version")

ARGS: argparse.Namespace

# 客户端会从本服拉取 data 资源（Lua 等）：/data/<rel> → <workspace>/V3-1.3.3/Lua/<rel>
LUA_ROOT = Path(__file__).resolve().parent.parent.parent.parent / "Lua"


def version_inf() -> str:
    base = f"http://{ARGS.public_host}:{ARGS.port}"
    world = f"http://{ARGS.public_host}:{ARGS.port}/fsj_serverlist.txt"
    # 本地已有 1.3.3.4.7，这里故意写成较低版本，避免触发 APK 更新。
    return (
        "[Media]\n"
        f"Code = {ARGS.media_code}\n"
        "[Silent]\n"
        "Size = 0\n"
        "[UpdateInfo]\n"
        f"URL = {base}/version.inf\n"
        "[Stat]\n"
        f"ActiveUrl = {base}/stat/saveActiveData.php\n"
        "[ServerList]\n"
        f"URL = {world}\n"
        "[Data]\n"
        f"Version = {ARGS.data_version}\n"
        f"URL = {base}/data/\n"
        "[ChannelShare]\n"
        "URL =\n"
        "[AndroidCode]\n"
        "Version = 1.3.2.4\n"      # <= 本地版本，不触发更新
        "Size = 0\n"
        "Md5 = \n"
        "URL = \n"
        "[AndroidCoreCode_armeabi-v7a]\n"
        "Version = 1.3.2.4\n"
        "Size = 0\n"
        "Md5 = \n"
        "URL = \n"
    )


def server_list() -> str:
    # 表头 + 一行（Open != 0）
    return (
        "ID\tIP\tPort\tOpen\tDesc\n"
        f"9\t{ARGS.world_host}\t{ARGS.world_port}\t1\tRe0 dedicated server\n"
    )


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):  # 覆盖默认，走 logging
        log.info("%s - %s", self.address_string(), fmt % a)

    def _send(self, data: bytes, ctype="text/plain; charset=utf-8", status=200):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        lower = path.lower()
        log.info("GET %s", self.path)
        if "serverlist" in lower or lower.endswith("fsj_serverlist.txt"):
            return self._send(server_list().encode("utf-8"))
        if "version" in lower or "updateinfo" in lower or lower.endswith(".inf"):
            return self._send(version_inf().encode("utf-8"))
        if ARGS.apk and lower.endswith(".apk"):
            p = Path(ARGS.apk)
            if p.is_file():
                return self._send(p.read_bytes(), "application/vnd.android.package-archive")
        # 下发 data 资源（尤其是打过补丁的 Lua）
        if lower.startswith("/data/"):
            p = LUA_ROOT / path[len("/data/"):]
            try:
                ok = p.is_file() and p.resolve().is_relative_to(LUA_ROOT.resolve())
            except (OSError, ValueError):
                ok = False
            if ok:
                return self._send(p.read_bytes(), "text/plain; charset=utf-8")
            return self._send(b"not found\n", status=404)
        return self._send(b"not found\n", status=404)


def main():
    global ARGS
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--public-host", default="10.0.2.2",
                    help="模拟器访问本机的地址（MuMu 常见 10.0.2.2，或局域网 IP）")
    ap.add_argument("--world-host", default="10.0.2.2")
    ap.add_argument("--world-port", type=int, default=15062)
    ap.add_argument("--media-code", default="snda")
    ap.add_argument("--data-version", default="1.3.3.4.7",
                    help="对应 assets/filelist_<版本>.r，必须与包内一致")
    ap.add_argument("--apk", default="", help="可选：要下发的 APK 路径")
    ap.add_argument("--log", default="INFO")
    ap.add_argument("--log-file", default="", help="日志文件路径（默认 logs/version/version_yyyyMMdd_HHmmss.log）")
    ap.add_argument("--log-dir", default="", help="日志目录（仍用默认文件名）")
    ARGS = ap.parse_args()
    log_path = setup_logging("version", ARGS.log, ARGS.log_file, ARGS.log_dir)
    log.info("日志文件: %s", log_path)
    srv = ThreadingHTTPServer((ARGS.host, ARGS.port), Handler)
    log.info("version server listening on %s:%d (public %s)", ARGS.host, ARGS.port, ARGS.public_host)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
