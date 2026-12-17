"""Private node APIs and first-run controls for BCM node apps."""

import base64
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import Request, ProxyHandler, build_opener


NODE = Path("/node")
SETTINGS = Path("/settings")
START = SETTINGS / "started"
ASSETS = Path(__file__).parent
PROFILES = {
    "xmr": {
        "name": "Monero", "algorithm": "RandomX CPU mining",
        "pruning": "Monero stores a pruned copy of the blockchain. Allow at least 150 GiB for chain data and growth.",
        "port": 8111, "rpc_port": 18081, "method": "get_info",
        "command": [
            "monerod", "--config-file=/dev/null", "--data-dir=/node", "--non-interactive",
            "--rpc-bind-ip=127.0.0.1", "--rpc-bind-port=18081", "--restricted-rpc",
            "--no-zmq", "--prune-blockchain", "--sync-pruned-blocks", "--hide-my-port",
            "--out-peers=8", "--in-peers=0", "--max-concurrency=2",
            "--log-file=/node/monerod.log", "--max-log-file-size=5000000", "--max-log-files=2",
        ],
    },
    "rvn": {
        "name": "Ravencoin", "algorithm": "KAWPOW GPU mining",
        "pruning": "Ravencoin keeps a 10 GiB block-file target. Allow additional space for chainstate and initial validation.",
        "port": 8112, "rpc_port": 8766, "method": "getblockchaininfo",
        "command": [
            "ravend", "-conf=/dev/null", "-datadir=/node", "-server=1", "-disablewallet=1",
            "-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1", "-rpcport=8766",
            "-listen=0", "-upnp=0", "-prune=10240", "-txindex=0", "-assetindex=0",
            "-maxconnections=16", "-dbcache=256", "-par=2", "-printtoconsole=1",
        ],
    },
    "chc": {
        "name": "Chipcoin", "algorithm": "CHC · Mainnet",
        "pruning": "Full validation from genesis. The chain database grows as the network adds blocks.",
        "port": 8113, "rpc_port": 8080,
        "command": [sys.executable, str(ASSETS / "chipcoin_node.py")],
    },
}
CHAIN = os.environ["BCM_CHAIN"]
PROFILE = PROFILES[CHAIN]
OPENER = build_opener(ProxyHandler({}))
PASSWORD = ""
snapshot = {}


def poll_node():
    if CHAIN == "chc":
        url = f"http://127.0.0.1:{PROFILE['rpc_port']}/v1/status"
        with OPENER.open(url, timeout=3) as response:
            result = json.loads(response.read(256 * 1024))
        if result["network"] != "mainnet" or result["chain_id"] != "chipcoin-mainnet-1":
            return {"wrong_network": True}
        height = result["height"]
        peers = result["operational_peer_count"]
        sync = result["sync"]
        target = max(height, sync["remote_height"] or 0, sync["best_header_height"] or 0)
        synced = peers > 0 and sync["phase"] == "synced" and height == target
        network_height = target if synced or target > height else None
        return {
            "height": height, "network_height": network_height, "peers": peers,
            "progress": height / network_height if network_height else None,
            "synced": synced, "waiting_for_peers": peers == 0,
            "phase": sync["mode"], "chain_id": result["chain_id"],
        }
    headers = {"Content-Type": "application/json"}
    if CHAIN == "rvn":
        auth = base64.b64encode((NODE / ".cookie").read_bytes().strip()).decode()
        headers["Authorization"] = "Basic " + auth
    result = call_rpc(PROFILE["method"], headers)
    if not isinstance(result, dict):
        return {}
    if CHAIN == "xmr":
        height = result["height"]
        peers = result["incoming_connections_count"] + result["outgoing_connections_count"]
        synced = result["synchronized"] is True and result["offline"] is False and peers > 0
        network_height = max(height, result["target_height"]) if synced or result["target_height"] > height else None
        return {
            "height": height, "network_height": network_height,
            "progress": height / network_height if network_height else None,
            "synced": synced, "peers": peers, "chain_id": result.get("nettype"),
            "waiting_for_peers": peers == 0,
        }
    try:
        peers = call_rpc("getconnectioncount", headers)
    except (OSError, ValueError):
        peers = None
    return {
        "height": result["blocks"], "network_height": result["headers"],
        "progress": result["verificationprogress"],
        # Ravencoin does not report an IBD flag. Require a recent tip and matching headers.
        "synced": peers != 0 and result["mediantime"] >= time.time() - 24 * 60 * 60 and result["blocks"] == result["headers"],
        "peers": peers, "waiting_for_peers": peers == 0, "chain_id": result.get("chain"),
        "pruned": result["pruned"],
    }


def call_rpc(method, headers):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": []}).encode()
    path = "/json_rpc" if CHAIN == "xmr" else "/"
    request = Request(f"http://127.0.0.1:{PROFILE['rpc_port']}{path}", data=data, headers=headers)
    with OPENER.open(request, timeout=3) as response:
        payload = json.loads(response.read(256 * 1024))
    return None if payload.get("error") else payload.get("result")


def poll_forever():
    global snapshot
    while True:
        try:
            snapshot = poll_node() if START.is_file() else {}
        except (OSError, ValueError, KeyError, TypeError):
            snapshot = {}
        time.sleep(10)


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        if code != 200 or self.path != "/status":
            super().log_request(code, size)

    def respond(self, code, data, content_type="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'self'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = urlsplit(self.path).path
        assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css"), "/bcm.css": ("bcm.css", "text/css"),
                  "/bcm-logo.webp": ("bcm-logo.webp", "image/webp"), "/coin.png": ("coin.png", "image/png")}
        if route in assets:
            name, content_type = assets[route]
            self.respond(200, (ASSETS / name).read_bytes(), content_type)
        elif route == "/status":
            status = {
                "name": PROFILE["name"], "ticker": CHAIN.upper(), "algorithm": PROFILE["algorithm"],
                "pruning": PROFILE["pruning"], "started": START.is_file(),
                "disk_free": shutil.disk_usage(NODE).free, "node": snapshot,
            }
            if CHAIN == "chc":
                size = 0
                for name in ("chain.sqlite3", "chain.sqlite3-wal", "chain.sqlite3-shm"):
                    try:
                        size += (NODE / name).stat().st_size
                    except FileNotFoundError:
                        continue
                status["database_bytes"] = size
            self.respond(200, status)
        else:
            self.respond(404, {"error": "Page not found"})

    def do_POST(self):
        if urlsplit(self.path).path != "/start":
            self.respond(404, {"error": "Page not found"})
            return
        origin = self.headers.get("Origin", "")
        host = self.headers.get("Host", "")
        if not host or origin not in {f"http://{host}", f"https://{host}"}:
            self.respond(403, {"error": "Open setup through Umbrel."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 1024 or self.headers.get("Transfer-Encoding"):
                raise ValueError
            if self.headers.get_content_type() != "application/json":
                raise ValueError
            password = json.loads(self.rfile.read(length)).get("password")
        except (ValueError, AttributeError):
            self.respond(400, {"error": "Invalid setup request."})
            return
        if not isinstance(password, str) or not compare_digest(password.encode(), PASSWORD.encode()):
            self.respond(403, {"error": "Incorrect Umbrel app password."})
            return
        try:
            with tempfile.NamedTemporaryFile(dir=SETTINGS) as pending:
                os.link(pending.name, START)
        except FileExistsError:
            pass
        except OSError:
            self.respond(503, {"error": "Could not save node setup."})
            return
        self.respond(200, {"started": True})


def initialize():
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    for directory in (NODE, SETTINGS):
        descriptor = os.open(directory, flags)
        try:
            info = os.fstat(descriptor)
            if (info.st_uid, info.st_gid) != (1000, 1000):
                os.fchown(descriptor, 1000, 1000)
            os.fchmod(descriptor, 0o700)
        finally:
            os.close(descriptor)


if __name__ == "__main__":
    role = sys.argv[1]
    if role == "init":
        initialize()
    elif role == "node":
        while not START.is_file():
            time.sleep(2)
        os.execvp(PROFILE["command"][0], PROFILE["command"])
    elif role == "dashboard":
        PASSWORD = os.environ["BCM_SETUP_PASSWORD"]
        if len(PASSWORD) < 32:
            raise ValueError("Umbrel app password is required")
        threading.Thread(target=poll_forever, daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0", PROFILE["port"]), Handler).serve_forever()
    else:
        raise ValueError("Unknown service role")
