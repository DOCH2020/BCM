"""Chipcoin SOLO development server using the documented CHC miner dialect."""

import asyncio
from collections import deque
from hmac import compare_digest
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from chipcoin.config import get_network_config
from chipcoin.consensus.pow import bits_to_target
from chipcoin.crypto.addresses import parse_address
from chipcoin.crypto.pq.schemes import SIG_SCHEME_ML_DSA_44

from chipcoin_solo import ChipcoinJob
from solo_status import SoloStatus


BASE = "http://127.0.0.1:8080"
OPENER = build_opener(ProxyHandler({}))
DIFF_ONE = 0xffff << 208
MAX_WORKERS = 16
PORT = 3393
HEX4 = re.compile(r"[0-9a-fA-F]{8}")
WORKER = re.compile(r"[A-Za-z0-9_-]{1,32}")
VERSION_ROLLING_MASK = 0x1fffe000
# A 17 MH/s CPU averages ~253 seconds between difficulty-one submissions.
WORKER_IDLE_SECONDS = 1800


class WorkerSession:
    """Current connection only. Bound accepted-work samples to one per second."""

    def __init__(self, worker, difficulty):
        self.worker = worker
        self.difficulty = difficulty
        self.started = time.monotonic()
        self.accepted = self.rejected = 0
        self.reason = None
        self.samples = deque(maxlen=901)

    def record(self, work=0, reason=None):
        if reason:
            self.rejected += 1
            self.reason = reason
            return
        self.accepted += 1
        second = int(time.monotonic())
        if self.samples and self.samples[-1][0] == second:
            self.samples[-1][1] += work
        else:
            self.samples.append([second, work])

    def snapshot(self):
        now = time.monotonic()
        while self.samples and self.samples[0][0] <= int(now) - 900:
            self.samples.popleft()
        seconds = min(900, max(1, now - self.started))
        return dict(worker=self.worker, difficulty=self.difficulty, seconds=int(seconds),
                    accepted=self.accepted, rejected=self.rejected, reason=self.reason,
                    hashrate=sum(sample[1] for sample in self.samples) / seconds)


def core(path, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    request = Request(BASE + path, data=body, headers={"Content-Type": "application/json"})
    with OPENER.open(request, timeout=4) as response:
        limit = 17_000_000
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Core response exceeds the pool limit")
        return json.loads(data)


class Pool:
    def __init__(self, address, password, network, difficulty, history=None):
        info = parse_address(address)
        if network == "mainnet" and (info.kind != "pq" or info.scheme_id != SIG_SCHEME_ML_DSA_44):
            raise ValueError("Mainnet SOLO requires a public CHCQ ML-DSA-44 address")
        if (password != "x" and len(password) < 16) or not 1 <= difficulty <= 1_000_000:
            raise ValueError("Invalid SOLO miner password or share difficulty")
        self.address = address
        self.password = password.encode()
        self.network = network
        self.difficulty = difficulty
        config = get_network_config(network)
        self.chain = config.chain_id
        self.genesis = config.canonical_genesis_hash
        self.share_target = DIFF_ONE // difficulty
        self.rolling_difficulty = max(4096, difficulty) if network == "mainnet" else difficulty
        self.clients = {}
        self.jobs = {}
        self.parent = None
        self.last_job = 0.0
        self.stats = SoloStatus(address, PORT, "Chipcoin Stratum V1 · SHA-256d big-endian · use --algo chc",
                                (1 << 256) // (self.share_target + 1), history)
        self.dispatch = asyncio.Lock()

    def send(self, writer, message):
        writer.write(json.dumps(message, separators=(",", ":")).encode() + b"\n")

    def notice(self, writer, method, params):
        self.send(writer, {"id": None, "method": method, "params": params})

    async def refresh(self):
        status = await asyncio.to_thread(core, "/v1/status")
        if status["network"] != self.network or status["chain_id"] != self.chain:
            raise ValueError("Unexpected node identity")
        if self.network == "mainnet":
            sync = status["sync"]
            if (status["genesis_hash"] != self.genesis or sync["phase"] != "synced"
                    or status["operational_peer_count"] < 1 or type(status["height"]) is not int
                    or type(sync["remote_height"]) is not int or sync["remote_height"] > status["height"]):
                self.jobs.clear()
                return
        tip = await asyncio.to_thread(core, "/v1/tip")
        parent = tip["block_hash"]
        now = time.monotonic()
        clean = not self.jobs or parent != self.parent
        if not clean and now - self.last_job < 10:
            return
        tpl = await asyncio.to_thread(core, "/mining/get-block-template", {
            "payout_address": self.address, "miner_id": "bcm-chc", "template_mode": "full_block",
        })
        job = ChipcoinJob.from_template(tpl, self.address, chain_id=self.chain)
        if job.previous.hex() != parent or job.height != tip["height"] + 1:
            self.jobs.clear()
            return
        if clean:
            self.jobs.clear()
        if len(self.jobs) == 4:
            del self.jobs[next(iter(self.jobs))]
        job_id = secrets.token_hex(8)
        self.jobs[job_id] = (job, set())
        self.parent = job.previous.hex()
        self.last_job = now
        for writer, client in tuple(self.clients.items()):
            if not client.get("worker"):
                continue
            if writer.transport.get_write_buffer_size() > 8192:
                writer.close()
                continue
            self.notice(writer, "mining.notify", job.notification(job_id, clean))

    async def jobs_loop(self, status_file):
        next_check = 0
        while True:
            try:
                await self.refresh()
            except (OSError, KeyError, TypeError, ValueError):
                self.jobs.clear()
            now = time.monotonic()
            if self.jobs and now >= next_check:
                for height, digest, old in self.stats.candidates_to_check():
                    try:
                        candidate = await asyncio.to_thread(core, "/v1/block?hash=" + digest)
                        active = candidate.get("on_active_chain")
                        if type(active) is bool and active != old:
                            self.stats.candidate(height, digest, active)
                    except (OSError, ValueError):
                        continue
                next_check = now + 30
            if status_file is not None:
                self.write_status(status_file)
            await asyncio.sleep(1)

    def write_status(self, path):
        latest = next(reversed(self.jobs.values()), None)
        target = bits_to_target(latest[0].bits) if latest else None
        sessions = [client["session"].snapshot() for client in self.clients.values() if client.get("worker")]
        self.stats.write(path, ready=bool(self.jobs), workers=[row["worker"] for row in sessions], sessions=sessions,
                         network_work=(1 << 256) // (target + 1) if target else None)

    async def request(self, writer, client, method, params):
        if method == "mining.configure":
            if (len(params) != 2 or not isinstance(params[0], list) or not isinstance(params[1], dict)
                    or not all(isinstance(name, str) and 0 < len(name) <= 64 for name in params[0])):
                raise ValueError("Invalid Stratum extension request")
            result = dict.fromkeys(params[0], False)
            if "version-rolling" in result and not client["subscribed"]:
                requested = params[1].get("version-rolling.mask", "ffffffff")
                minimum = params[1].get("version-rolling.min-bit-count", 2)
                if (not isinstance(requested, str) or not HEX4.fullmatch(requested)
                        or type(minimum) is not int or not 0 <= minimum <= 32):
                    raise ValueError("Invalid version-rolling parameters")
                allowed = int(requested, 16) & VERSION_ROLLING_MASK
                accepted = bool(allowed) and allowed.bit_count() >= minimum
                client["version_mask"] = allowed if accepted else 0
                if accepted:
                    result["version-rolling"] = True
                    result["version-rolling.mask"] = f"{allowed:08x}"
            return result
        if method == "mining.subscribe":
            if client["subscribed"]:
                raise ValueError("Already subscribed")
            client["subscribed"] = True
            extra = client["extra"].hex()
            return [[['mining.set_difficulty', extra], ['mining.notify', extra]], extra, 2]
        if method == "mining.authorize":
            if not client["subscribed"] or client.get("worker") or len(params) != 2:
                raise ValueError("Subscribe before authorizing")
            user, password = params
            if not isinstance(user, str) or not isinstance(password, str):
                raise ValueError("Invalid miner credentials")
            address, _, worker = user.partition(".")
            if address != self.address or (worker and not WORKER.fullmatch(worker)):
                raise ValueError("Username must use the configured payout address")
            if not compare_digest(password.encode(), self.password):
                raise ValueError("Invalid miner credentials")
            client["worker"] = worker or "default"
            client["session"] = WorkerSession(client["worker"], self.rolling_difficulty
                                              if client.get("version_mask") else self.difficulty)
            client["username"] = user
            return True
        if method == "mining.submit" and client.get("worker"):
            return await self.submit(client, params)
        raise ValueError("Unsupported request")

    async def submit(self, client, params):
        mask = client.get("version_mask", 0)
        if len(params) != (6 if mask else 5) or not all(isinstance(value, str) for value in params):
            raise ValueError("Invalid share fields")
        user, job_id, extranonce, timestamp, nonce = params[:5]
        if user != client["username"] or job_id not in self.jobs:
            raise ValueError("Stale job or mismatched worker")
        if not re.fullmatch(r"[0-9a-fA-F]{4}", extranonce) or not HEX4.fullmatch(timestamp) or not HEX4.fullmatch(nonce):
            raise ValueError("Invalid share fields")
        stamp = int(timestamp, 16)
        if stamp > int(time.time()) + 30:
            raise ValueError("Share timestamp is in the future")
        job, seen = self.jobs[job_id]
        version = None
        if mask:
            if not HEX4.fullmatch(params[5]) or int(params[5], 16) & ~mask:
                raise ValueError("Share version bits outside the negotiated mask")
            version = (job.version & ~mask) | int(params[5], 16)
        candidate = job.candidate(client["extra"] + bytes.fromhex(extranonce), stamp, int(nonce, 16),
                                  version=version)
        digest = candidate.hash
        if digest in seen:
            raise ValueError("Duplicate share")
        value = int.from_bytes(digest, "big")
        network_hit = value <= bits_to_target(job.bits)
        share_target = DIFF_ONE // self.rolling_difficulty if mask else self.share_target
        if value > share_target and not network_hit:
            if mask and int.from_bytes(digest, "little") <= share_target:
                raise ValueError("Bitcoin-order share; Chipcoin requires native proof of work")
            raise ValueError("Low difficulty share")
        if len(seen) >= 10_000:
            raise ValueError("Job share limit reached")
        seen.add(digest)
        assigned = (1 << 256) // (share_target + 1)
        client["session"].record(assigned)
        self.stats.share(client["worker"], True, (1 << 256) // (value + 1), assigned_work=assigned)
        if network_hit:
            async with self.dispatch:
                await self.submit_block(job, candidate)
        return True

    async def submit_block(self, job, candidate):
        digest = candidate.hash.hex()
        active = None
        try:
            response = await asyncio.to_thread(core, "/mining/submit-block", {"serialized_block": candidate.serialize().hex()})
            if response.get("block_hash") == digest:
                active = response.get("on_active_chain") is True
        except (OSError, KeyError, TypeError, ValueError):
            try:
                active = (await asyncio.to_thread(core, "/v1/block?hash=" + digest)).get("on_active_chain") is True
            except (HTTPError, OSError, ValueError):
                pass
        self.stats.candidate(job.height, digest, active)

    async def handle(self, reader, writer):
        if len(self.clients) >= MAX_WORKERS:
            writer.close()
            return
        used = {client["extra"] for client in self.clients.values()}
        extra = secrets.token_bytes(2)
        while extra in used:
            extra = secrets.token_bytes(2)
        client = {"extra": extra, "subscribed": False}
        self.clients[writer] = client
        try:
            while True:
                timeout = WORKER_IDLE_SECONDS if client.get("worker") else 90
                line = await asyncio.wait_for(reader.readline(), timeout)
                if not line:
                    break
                request = json.loads(line)
                if not isinstance(request, dict) or not isinstance(request.get("params", []), list):
                    break
                method = request.get("method")
                request_id = request.get("id")
                try:
                    result = await self.request(writer, client, method, request.get("params", []))
                except ValueError as error:
                    if method == "mining.submit" and client.get("worker"):
                        reason = str(error)[:96] or "Invalid share"
                        client["session"].record(reason=reason)
                        self.stats.share(client["worker"], False, reason=reason)
                    self.send(writer, {"id": request_id, "result": None, "error": [20, str(error), None]})
                    if method == "mining.authorize":
                        await writer.drain()
                        break
                else:
                    self.send(writer, {"id": request_id, "result": result, "error": None})
                    if method == "mining.authorize":
                        difficulty = self.rolling_difficulty if client.get("version_mask") else self.difficulty
                        self.notice(writer, "mining.set_difficulty", [difficulty])
                        if self.jobs:
                            job_id = next(reversed(self.jobs))
                            self.notice(writer, "mining.notify", self.jobs[job_id][0].notification(job_id, True))
                await asyncio.wait_for(writer.drain(), 3)
        except (OSError, ValueError, TimeoutError):
            pass
        finally:
            self.clients.pop(writer, None)
            writer.close()


async def main():
    network = os.environ.get("BCM_SOLO_NETWORK", "devnet")
    mainnet = os.environ.get("BCM_SOLO_MAINNET") == "1" and network == "mainnet"
    if network != "devnet" and not mainnet:
        raise SystemExit("Explicit mainnet setup is required for the Chipcoin listener")
    if mainnet:
        config = json.loads(Path(os.environ["BCM_SOLO_CONFIG_FILE"]).read_text(encoding="utf-8"))
        address, password = config["address"], config["miner_password"]
    else:
        address = os.environ["BCM_SOLO_ADDRESS"]
        password = Path(os.environ["BCM_SOLO_PASSWORD_FILE"]).read_text(encoding="utf-8").strip()
    status = os.environ.get("BCM_SOLO_STATUS_FILE")
    history = Path(status).with_name("solo-history.sqlite") if status else None
    pool = Pool(address, password, network, int(os.environ.get("BCM_SOLO_DIFFICULTY", "1")), history)
    server = await asyncio.start_server(pool.handle, "0.0.0.0" if mainnet else "127.0.0.1", PORT, limit=2048, backlog=16)
    async with server:
        await asyncio.gather(pool.jobs_loop(Path(status) if status else None), server.serve_forever())


if __name__ == "__main__":
    asyncio.run(main())
