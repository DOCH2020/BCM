"""Private node APIs and first-run controls for BCM node apps."""

import base64
import hashlib
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import shutil
import re
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import Request, ProxyHandler, build_opener


NODE = Path("/node")
SETTINGS = Path("/settings")
LAN = Path("/relay")
START = SETTINGS / "started"
SOLO_CONFIG = SETTINGS / "solo-config.json"
ASSETS = Path(__file__).parent
PROFILES = {
    "xmr": {
        "name": "Monero", "algorithm": "RandomX CPU mining",
        "miner_port": 3395, "miner_protocol": "XMRig Stratum · RandomX",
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
        "miner_port": 3394, "miner_protocol": "KawPoW Stratum · RVN",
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
        "miner_port": 3393, "miner_protocol": "Chipcoin Stratum V1 · SHA-256d big-endian · use --algo chc",
        "pruning": "Full validation from genesis. The chain database grows as the network adds blocks.",
        "port": 8113, "rpc_port": 8080,
        "command": [sys.executable, str(ASSETS / "chipcoin_node.py")],
    },
}
CHAIN = os.environ["BCM_CHAIN"]
PROFILE = PROFILES[CHAIN]
OPENER = build_opener(ProxyHandler({}))
PASSWORD = ""
SOLO_ENABLED = os.environ.get("BCM_SOLO_ENABLED") == "1"
snapshot = {}
setup_lock = threading.Lock()


def read_solo_config():
    try:
        with SOLO_CONFIG.open("rb") as data:
            config = json.loads(data.read(1024))
        if isinstance(config.get("address"), str) and 0 < len(config["address"]) <= 100:
            return config
    except (OSError, ValueError, AttributeError):
        pass
    return None


def storage_mode(config):
    if CHAIN == "chc":
        return "full"
    return "full" if config and config.get("storage") == "full" else "pruned"


def node_started(config):
    return START.is_file() or bool(config and config.get("storage") in ("pruned", "full"))


def node_command(config):
    command = PROFILE["command"].copy()
    if CHAIN == "rvn" and storage_mode(config) == "full":
        command[command.index("-prune=10240")] = "-prune=0"
    if CHAIN == "xmr":
        if storage_mode(config) == "full":
            command.remove("--prune-blockchain")
            command.remove("--sync-pruned-blocks")
        if SOLO_ENABLED:
            command.remove("--restricted-rpc")
            command.remove("--rpc-bind-port=18081")
            command.extend(["--rpc-bind-port=18089", "--rpc-restricted-bind-ip=127.0.0.1",
                            "--rpc-restricted-bind-port=18081"])
    return command


def solo_address_valid(address):
    if not isinstance(address, str) or len(address) > 100:
        return False
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    if CHAIN == "chc":
        from chipcoin.crypto.addresses import address_to_pq_commitment
        from chipcoin.crypto.pq.schemes import SIG_SCHEME_ML_DSA_44
        try:
            scheme, _ = address_to_pq_commitment(address)
        except ValueError:
            return False
        return scheme == SIG_SCHEME_ML_DSA_44
    if CHAIN == "xmr":
        return len(address) == 95 and address.startswith("4") and all(char in alphabet for char in address)
    if not re.fullmatch(r"R[1-9A-HJ-NP-Za-km-z]{25,35}", address):
        return False
    value = 0
    for char in address:
        value = value * 58 + alphabet.index(char)
    decoded = value.to_bytes((value.bit_length() + 7) // 8, "big")
    checksum = hashlib.sha256(hashlib.sha256(decoded[:-4]).digest()).digest()[:4]
    return len(decoded) == 25 and decoded[0] == 60 and compare_digest(decoded[-4:], checksum)


def poll_node():
    if CHAIN == "chc":
        from chipcoin.config import get_network_config

        mainnet = get_network_config("mainnet")
        url = f"http://127.0.0.1:{PROFILE['rpc_port']}/v1/status"
        with OPENER.open(url, timeout=3) as response:
            result = json.loads(response.read(256 * 1024))
        if (result["network"] != mainnet.name or result["chain_id"] != mainnet.chain_id
                or result["genesis_hash"] != mainnet.canonical_genesis_hash):
            return {"wrong_network": True}
        height = result["height"]
        peers = result["operational_peer_count"]
        connections = None
        try:
            with (NODE / "bcm-sessions").open("r", encoding="ascii") as metrics:
                updated, active = map(int, metrics.read(64).split())
            if 0 <= time.time() - updated <= 95 and active >= 0:
                connections = active
        except (OSError, ValueError):
            pass
        sync = result["sync"]
        target = max(height or 0, sync["remote_height"] or 0, sync["best_header_height"] or 0)
        synced = height is not None and peers > 0 and sync["phase"] == "synced" and height == target
        network_height = target if synced or target > (height or 0) else None
        mining = {}
        if synced and SOLO_ENABLED:
            from chipcoin.consensus.params import target_block_time_seconds_for_height
            from chipcoin.consensus.pow import bits_to_target

            next_height = height + 1
            next_target = bits_to_target(result["expected_next_bits"])
            expected_work = (1 << 256) // (next_target + 1)
            spacing = target_block_time_seconds_for_height(next_height, mainnet.params)
            mining = {"network_work": expected_work, "network_hashrate": expected_work / spacing}
        return {
            "height": height, "network_height": network_height, "peers": connections,
            "operational_peers": peers,
            "progress": height / network_height if height is not None and network_height else None,
            "synced": synced, "waiting_for_peers": peers == 0,
            "phase": sync["mode"], "chain_id": result["chain_id"],
            **mining,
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
            snapshot = poll_node() if node_started(read_solo_config()) else {}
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
            config = read_solo_config() if SOLO_ENABLED else None
            started = node_started(config)
            mode = storage_mode(config)
            status = {
                "name": PROFILE["name"], "ticker": CHAIN.upper(), "algorithm": PROFILE["algorithm"],
                "pruning": PROFILE["pruning"] if CHAIN == "chc" or mode == "pruned"
                else "Full blockchain storage. Disk usage grows as the network adds blocks.",
                "started": started,
                "disk_free": shutil.disk_usage(NODE).free, "node": snapshot,
            }
            if SOLO_ENABLED:
                status["solo_configured"] = config is not None and started
                status["storage_mode"] = mode
                status["storage_locked"] = started or CHAIN == "chc"
                status["miner_host"] = os.environ.get("BCM_MINER_HOST_IP", "127.0.0.1")
                if status["miner_host"] == "127.0.0.1":
                    try:
                        with (LAN / "endpoint").open("r", encoding="ascii") as endpoint:
                            status["miner_host"] = str(IPv4Address(endpoint.read(16)))
                    except (OSError, ValueError):
                        pass
                status["miner_port"] = PROFILE["miner_port"]
                status["miner_protocol"] = PROFILE["miner_protocol"]
                if config:
                    status["miner_address"] = config["address"]
                    status["miner_uses_default"] = config.get("miner_password") == "x"
                try:
                    with (SETTINGS / "solo-status.json").open("rb") as data:
                        mining = json.loads(data.read(65_536))
                    if 0 <= time.time() - mining["updated"] < 15:
                        status["solo"] = mining
                except (OSError, ValueError, KeyError, TypeError):
                    pass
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
        path = urlsplit(self.path).path
        solo = SOLO_ENABLED and path == "/solo/setup"
        if not solo and (path != "/start" or SOLO_ENABLED):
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
            payload = json.loads(self.rfile.read(length))
            password = payload.get("password")
        except (ValueError, AttributeError):
            self.respond(400, {"error": "Invalid setup request."})
            return
        if not isinstance(password, str) or not compare_digest(password.encode(), PASSWORD.encode()):
            self.respond(403, {"error": "Incorrect Umbrel app password."})
            return
        if solo:
            self.configure_solo(payload)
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

    def configure_solo(self, payload):
        address = payload.get("address")
        if not solo_address_valid(address):
            self.respond(400, {"error": "Enter a public mainnet payout address for this coin."})
            return
        try:
            with setup_lock:
                existing = read_solo_config()
                mode = storage_mode(existing)
                requested = payload.get("storage", mode)
                if requested not in ("pruned", "full") or (CHAIN == "chc" and requested != "full"):
                    self.respond(400, {"error": "Select a storage mode supported by this node."})
                    return
                if requested != mode and node_started(existing):
                    self.respond(409, {"error": "Keep the storage mode of the existing chain data."})
                    return
                if payload.get("confirm_storage") is not True:
                    self.respond(400, {"error": "Confirm the node storage mode."})
                    return
                miner_password = existing.get("miner_password", "x") if existing else "x"
                config = {"address": address, "miner_password": miner_password, "storage": requested}
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=SETTINGS, delete=False) as pending:
                    path = Path(pending.name)
                    try:
                        json.dump(config, pending)
                        pending.close()
                        os.replace(path, SOLO_CONFIG)
                    finally:
                        path.unlink(missing_ok=True)
        except OSError:
            self.respond(503, {"error": "Unable to save SOLO setup."})
            return
        self.respond(200, {"configured": True})


def initialize():
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directories = (NODE, SETTINGS, LAN) if LAN.is_dir() else (NODE, SETTINGS)
    for directory in directories:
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
        config = read_solo_config()
        while not node_started(config):
            time.sleep(2)
            config = read_solo_config()
        command = node_command(config)
        os.execvp(command[0], command)
    elif role == "dashboard":
        PASSWORD = os.environ["BCM_SETUP_PASSWORD"]
        if len(PASSWORD) < 32:
            raise ValueError("Umbrel app password is required")
        threading.Thread(target=poll_forever, daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0", PROFILE["port"]), Handler).serve_forever()
    else:
        raise ValueError("Unknown service role")
