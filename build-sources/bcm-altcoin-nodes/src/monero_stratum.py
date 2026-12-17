"""Bounded XMRig SOLO development listener using a private monerod oracle."""

import asyncio
from hmac import compare_digest
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.request import ProxyHandler, Request, build_opener

from monero_solo import MoneroJob, share_target
from solo_status import SoloStatus


RPC = build_opener(ProxyHandler({}))
PORT = 3395
WORKER = re.compile(r"[A-Za-z0-9_-]{1,32}")


def monerod(method, params):
    data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    port = 18089 if os.environ.get("BCM_SOLO_MAINNET") == "1" else 18081
    request = Request(f"http://127.0.0.1:{port}/json_rpc", data=data, headers={"Content-Type": "application/json"})
    with RPC.open(request, timeout=20) as response:
        payload = json.loads(response.read(2_000_000))
    if payload.get("error"):
        raise ValueError("Private Monero RPC refused the request")
    return payload["result"]


class MoneroSolo:
    def __init__(self, address, password, difficulty, *, regtest=False, history=None):
        if not re.fullmatch(r"4[1-9A-HJ-NP-Za-km-z]{94}", address) or len(password) < 16:
            raise ValueError("Use a primary Monero payout address and a separate miner password")
        self.address = address
        self.password = password.encode()
        self.difficulty = difficulty
        self.target = share_target(difficulty)
        self.regtest = regtest
        self.clients = 0
        self.oracle = asyncio.Lock()
        self.workers = {}
        self.network_work = None
        self.stats = SoloStatus(address, PORT, "XMRig Stratum · RandomX", difficulty, history)

    async def new_job(self):
        if not self.regtest and not await self.node_ready():
            raise ValueError("Monero is waiting for a synced mainnet node")
        template = await asyncio.to_thread(monerod, "get_block_template", {
            "wallet_address": self.address, "extra_nonce": secrets.token_hex(16),
        })
        job = MoneroJob.from_template(template)
        self.network_work = job.difficulty
        return secrets.token_hex(8), job

    async def node_ready(self):
        state = await asyncio.to_thread(monerod, "get_info", {})
        peers = state["incoming_connections_count"] + state["outgoing_connections_count"]
        return state.get("nettype") == "mainnet" and state.get("synchronized") is True and not state.get("offline") and peers > 0

    async def share(self, job, seen, params, worker):
        nonce = params.get("nonce", "")
        result = params.get("result", "")
        if not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-fA-F]{8}", nonce):
            raise ValueError("Invalid RandomX nonce")
        if not isinstance(result, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", result):
            raise ValueError("Invalid RandomX result")
        supplied = bytes.fromhex(result)
        raw_nonce = bytes.fromhex(nonce)
        if raw_nonce in seen or len(seen) >= 256:
            raise ValueError("Duplicate share or exhausted job")
        if int.from_bytes(supplied[24:], "little") >= self.target and not job.meets_network_target(supplied):
            raise ValueError("Low difficulty share")
        if self.oracle.locked():
            raise ValueError("Verification busy")
        candidate = job.candidate(raw_nonce)
        async with self.oracle:
            seen.add(raw_nonce)
            result = await asyncio.to_thread(monerod, "calc_pow", {
                "major_version": candidate[0], "height": job.height, "block_blob": candidate.hex(), "seed_hash": job.seed,
            })
            verified = bytes.fromhex(result)
            if not compare_digest(verified, supplied):
                raise ValueError("RandomX result mismatch")
            self.stats.share(worker, True, (1 << 256) // (int.from_bytes(verified, "little") + 1))
            if job.meets_network_target(verified):
                try:
                    submitted = await asyncio.to_thread(monerod, "submit_block", [candidate.hex()])
                except (OSError, ValueError):
                    self.stats.candidate(job.height, "—", None)
                    return
                block_id = submitted.get("block_id") if submitted.get("status") == "OK" else None
                if isinstance(block_id, str) and re.fullmatch(r"[0-9a-f]{64}", block_id):
                    self.stats.candidate(job.height, block_id, True)

    async def status_loop(self, path):
        ready = self.regtest
        next_check = 0
        while True:
            now = time.monotonic()
            if now >= next_check:
                try:
                    ready = self.regtest or await self.node_ready()
                except (OSError, KeyError, ValueError):
                    ready = False
                if ready:
                    for height, digest, old in self.stats.candidates_to_check():
                        try:
                            header = (await asyncio.to_thread(monerod, "get_block_header_by_hash", {"hash": digest}))["block_header"]
                            orphan = header.get("orphan_status")
                            if type(orphan) is bool and (not orphan) != old:
                                self.stats.candidate(height, digest, not orphan)
                        except (OSError, KeyError, ValueError):
                            continue
                next_check = now + 15
            self.stats.write(path, ready=ready, workers=self.workers.values(), network_work=self.network_work)
            await asyncio.sleep(2)

    async def handle(self, reader, writer):
        if self.clients >= 8:
            writer.close()
            return
        self.clients += 1
        session = secrets.token_hex(16)
        job = job_id = None
        seen = set()
        deadline = 0

        async def send(message):
            writer.write(json.dumps(message, separators=(",", ":")).encode() + b"\n")
            await asyncio.wait_for(writer.drain(), 3)

        try:
            while True:
                if job is not None and time.monotonic() >= deadline:
                    job_id, job = await self.new_job()
                    seen.clear()
                    deadline = time.monotonic() + 15
                    await send({"jsonrpc": "2.0", "method": "job", "params": job.work_fields(job_id, self.difficulty)})
                try:
                    line = await asyncio.wait_for(reader.readline(), 2 if job else 12)
                except TimeoutError:
                    if job is None:
                        break
                    continue
                if not line:
                    break
                request = json.loads(line)
                if not isinstance(request, dict) or not isinstance(request.get("params"), dict):
                    break
                method, params = request.get("method"), request["params"]
                response = {"jsonrpc": "2.0", "id": request.get("id")}
                try:
                    if method == "login" and job is None:
                        login, password = params.get("login"), params.get("pass")
                        if not isinstance(login, str) or not isinstance(password, str):
                            raise ValueError("Invalid miner login")
                        address, _, worker = login.partition(".")
                        if (address != self.address or (worker and not WORKER.fullmatch(worker))
                                or not compare_digest(password.encode(), self.password)):
                            raise ValueError("Invalid miner login")
                        job_id, job = await self.new_job()
                        deadline = time.monotonic() + 15
                        self.workers[session] = worker or "default"
                        response["result"] = {"id": session, "job": job.work_fields(job_id, self.difficulty), "status": "OK"}
                    elif method == "submit" and job is not None:
                        if params.get("id") != session or params.get("job_id") != job_id:
                            raise ValueError("Stale mining job")
                        await self.share(job, seen, params, self.workers[session])
                        response["result"] = {"status": "OK"}
                    elif method == "keepalived" and job is not None and params.get("id") == session:
                        response["result"] = {"status": "KEEPALIVED"}
                    else:
                        raise ValueError("Unsupported Monero mining request")
                except (OSError, KeyError, TypeError, ValueError) as error:
                    if method == "submit" and session in self.workers:
                        self.stats.share(self.workers[session], False)
                    response["error"] = {"code": -1, "message": str(error) if isinstance(error, ValueError) else "Mining work unavailable"}
                    await send(response)
                    if method == "login":
                        break
                else:
                    await send(response)
        except (OSError, KeyError, ValueError, TimeoutError):
            pass
        finally:
            self.clients -= 1
            self.workers.pop(session, None)
            writer.close()


async def main():
    regtest = os.environ.get("BCM_SOLO_REGTEST") == "1"
    mainnet = os.environ.get("BCM_SOLO_MAINNET") == "1"
    if regtest == mainnet:
        raise SystemExit("Choose one explicit Monero SOLO network")
    if mainnet:
        config = json.loads(Path(os.environ["BCM_SOLO_CONFIG_FILE"]).read_text(encoding="utf-8"))
        address, password = config["address"], config["miner_password"]
    else:
        address = os.environ["BCM_SOLO_ADDRESS"]
        password = Path(os.environ["BCM_SOLO_PASSWORD_FILE"]).read_text(encoding="utf-8").strip()
    status = os.environ.get("BCM_SOLO_STATUS_FILE")
    history = Path(status).with_name("solo-history.sqlite") if status else None
    difficulty = 10000 if mainnet else 1
    pool = MoneroSolo(address, password, int(os.environ.get("BCM_SOLO_DIFFICULTY", difficulty)),
                      regtest=regtest, history=history)
    server = await asyncio.start_server(pool.handle, "0.0.0.0" if mainnet else "127.0.0.1", PORT, limit=2048, backlog=8)
    async with server:
        if status:
            await asyncio.gather(pool.status_loop(Path(status)), server.serve_forever())
        else:
            await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
