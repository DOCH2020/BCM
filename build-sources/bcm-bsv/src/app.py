"""Owner setup, sync status and wallet-free SOLO process for the BSV package."""

import asyncio
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from hmac import compare_digest
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.parse import urlsplit

from bcm.btc_transport import RPC
from bsv_builder import MAX_BLOCK_BYTES
from bsv_pool import Runtime


SETTINGS = Path("/settings")
POOL = Path("/pool")
ASSETS = Path(__file__).parent
PORTS = {"low": 3410, "high": 4410}
NODE = {
    "url": "http://127.0.0.1:18475",
    "cookie": "/node/.cookie",
    "response_limit": 32 * 1024 * 1024,
}
RPC_CONFIG = {"coin": "bsv", "nodes": {"bsv": NODE}}
rpc = RPC(RPC_CONFIG)


def write_once(name, content):
    with tempfile.NamedTemporaryFile(mode="w", dir=SETTINGS, delete=False) as pending:
        temporary = Path(pending.name)
        try:
            pending.write(content)
            pending.flush()
            os.fsync(pending.fileno())
            os.link(temporary, SETTINGS / name)
        finally:
            temporary.unlink()


def configure_storage(prune_mib):
    if type(prune_mib) is not int or not 551 <= prune_mib <= 16_777_216:
        raise ValueError("Enter a pruning target between 551 and 16,777,216 MiB.")
    write_once("bsv.conf", f"""server=1
disablewallet=1
listen=0
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcport=18475
zmqpubhashblock=tcp://127.0.0.1:28338
prune={prune_mib}
txindex=0
excessiveblocksize=0
maxstackmemoryusageconsensus=0
minminingtxfee=0.00000001
blockmaxsize={MAX_BLOCK_BYTES - 1024}
printtoconsole=1
""")


def validate_address(address):
    if not isinstance(address, str) or not re.fullmatch(r"[123mn][1-9A-HJ-NP-Za-km-z]{24,34}", address):
        raise ValueError("Enter a valid Bitcoin SV receiving address.")
    result = rpc("bsv", "validateaddress", [address])
    if result.get("isvalid") is not True or not re.fullmatch("[0-9a-f]{2,160}", result.get("scriptPubKey", "")):
        raise ValueError("Enter a valid Bitcoin SV receiving address.")
    return result["scriptPubKey"]


class Handler(BaseHTTPRequestHandler):
    password = ""

    def send_content(self, code, body, content_type="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'self'")
        self.end_headers()
        self.wfile.write(body)

    def send_data(self, code, data):
        self.send_content(code, json.dumps(data).encode())

    def do_GET(self):
        path = urlsplit(self.path).path
        assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css")}
        if path in assets:
            name, content_type = assets[path]
            self.send_content(HTTPStatus.OK, (ASSETS / name).read_bytes(), content_type + "; charset=utf-8")
            return
        if path != "/status":
            self.send_data(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
            return
        try:
            node = rpc("bsv", "getblockchaininfo")
        except (OSError, ValueError):
            node = {}
        try:
            pool = json.loads((POOL / "status.json").read_text())
        except (OSError, ValueError):
            pool = {}
        ready = bool(pool.get("gate_ready") and time.time() - pool["source_at"] <= 15 and node)
        self.send_data(HTTPStatus.OK, {
            "storage_saved": (SETTINGS / "bsv.conf").is_file(),
            "address_saved": (SETTINGS / "payout").is_file(),
            "blocks": node.get("blocks"), "headers": node.get("headers"),
            "verification": node.get("verificationprogress"), "pruned": node.get("pruned"),
            "ready": ready, "shares": pool.get("counters", {}) if ready else {},
            "workers": len(pool.get("workers", [])) if ready else 0,
        })

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in {"/storage", "/payout"}:
            self.send_data(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
            return
        origin = urlsplit(self.headers.get("Origin", ""))
        if origin.scheme not in {"http", "https"} or origin.netloc != self.headers.get("Host"):
            self.send_data(HTTPStatus.FORBIDDEN, {"error": "Open setup through Umbrel."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 2048 or self.headers.get("Transfer-Encoding"):
                raise ValueError("Invalid request size.")
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Expected JSON.")
            payload = json.loads(self.rfile.read(size))
            supplied = payload.get("password")
            if not isinstance(supplied, str) or not compare_digest(supplied.encode(), self.password.encode()):
                self.send_data(HTTPStatus.FORBIDDEN, {"error": "Incorrect app password."})
                return
            if path == "/storage":
                if payload.get("confirmed") is not True:
                    raise ValueError("Review and confirm the mainnet hardware requirements.")
                configure_storage(payload.get("prune_mib"))
            else:
                address = payload.get("address")
                validate_address(address)
                write_once("payout", address + "\n")
        except FileExistsError:
            self.send_data(HTTPStatus.CONFLICT, {"error": "This setting is already saved."})
        except (ValueError, AttributeError, TypeError) as error:
            message = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else "Invalid setup request."
            self.send_data(HTTPStatus.BAD_REQUEST, {"error": message})
        except OSError:
            self.send_data(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Wait for the BSV node to start and try again."})
        else:
            self.send_data(HTTPStatus.OK, {"saved": True})


async def pool_service():
    while True:
        try:
            address = (SETTINGS / "payout").read_text().strip()
            script = await asyncio.to_thread(validate_address, address)
            runtime = Runtime({**RPC_CONFIG, "network": "main", "state_dir": str(POOL),
                               "bind": "0.0.0.0", "ports": PORTS,
                               "fees": {"bsv": {"address": address, "script": script}}})
            try:
                await runtime.serve()
                return
            finally:
                runtime.db.close()
        except (OSError, ValueError, RuntimeError):
            await asyncio.sleep(15)


if __name__ == "__main__":
    if sys.argv[1:] == ["pool"]:
        asyncio.run(pool_service())
    else:
        Handler.password = os.environ["BCM_SETUP_PASSWORD"]
        if len(Handler.password) < 32:
            raise ValueError("An Umbrel app password is required.")
        ThreadingHTTPServer(("0.0.0.0", 8110), Handler).serve_forever()
