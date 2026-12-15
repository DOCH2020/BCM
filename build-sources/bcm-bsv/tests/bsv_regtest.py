"""Build real legacy BSV work, submit it through Stratum and verify the payout."""

import asyncio
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from bcm.btc_transport import PROFILES, Payout, RPC

sys.path.insert(0, "/opt/bcm/bsv")
from bsv_builder import assemble, prepare
from bsv_pool import Runtime


ADDRESS = "mipcBbFg9gMiCh81Kj8tqqdgoZub1ZJRfn"
SCRIPT = "76a914243f1394f44554f4ce3fd68649c19adc483ce92488ac"


def node_config(directory, rpc_port):
    directory.mkdir()
    return {"url": f"http://127.0.0.1:{rpc_port}", "cookie": str(directory / "regtest/.cookie")}


def wait_for_node(client):
    for _ in range(100):
        try:
            if client("bsv", "getblockchaininfo")["chain"] == "regtest":
                return
        except (OSError, ValueError):
            time.sleep(.1)
    raise RuntimeError("SV Node did not start")


async def share_test(config, primary, verifier):
    prepare(primary("bsv", "getblocktemplate", [{}]), Payout("bsv", ADDRESS, SCRIPT, ADDRESS, SCRIPT))
    runtime = Runtime(config, primary)
    await runtime.initialize()
    assert runtime.ready, runtime.reason
    PROFILES["low"] = {"start": 1e-10, "minimum": 1e-12, "maximum": 1}
    server = await asyncio.start_server(lambda r, w: runtime.handle(r, w, "low"), "127.0.0.1", 0)
    reader, writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1])

    async def read():
        return json.loads(await asyncio.wait_for(reader.readline(), 10))

    async def ask(identifier, method, params):
        writer.write((json.dumps({"id": identifier, "method": method, "params": params}) + "\n").encode())
        await writer.drain()
        while True:
            response = await read()
            if response.get("id") == identifier:
                return response

    try:
        subscription = (await ask(1, "mining.subscribe", ["BCM regression fixture"]))["result"]
        user = ADDRESS + ".fixture"
        assert (await ask(2, "mining.authorize", [user, "x"]))["result"] is True
        assert (await read())["method"] == "mining.set_difficulty"
        notify = await read()
        assert notify["method"] == "mining.notify"
        job_id = notify["params"][0]
        job = next(iter(runtime.clients.values()))["jobs"][job_id][0]
        for nonce in range(10_000):
            block, proof = assemble(job, bytes.fromhex(subscription[1]), bytes(8), job.parent_time, nonce)
            if proof["candidate"]:
                break
        else:
            raise AssertionError("No regtest PoW obtained")
        params = [user, job_id, "00" * 8, f"{job.parent_time:08x}", f"{nonce:08x}"]
        result = await ask(3, "mining.submit", params)
        assert result["result"] is True, result
        assert (await ask(4, "mining.submit", params))["error"][:2] == [22, "duplicate"]
        assert primary("bsv", "getblockhash", [1]) == proof["hash"]
        assert verifier("bsv", "submitblock", [block.hex()]) is None
        assert verifier("bsv", "getblockhash", [1]) == proof["hash"]
        reward = verifier("bsv", "getblockheader", [proof["hash"]])
        assert reward["confirmations"] == 1
        assert job.payouts == (5_000_000_000, 0)
        # The wire coinbase must have a single legacy output to the miner.
        from bcm.btc_serialization import parse_transaction
        coinbase = job.cb1 + bytes.fromhex(subscription[1]) + bytes(8) + job.cb2
        assert parse_transaction(coinbase)[1:] == ([(5_000_000_000, bytes.fromhex(SCRIPT))], False)
        assert runtime.db.execute("SELECT coin, result FROM candidates").fetchall() == [("bsv", "null")]
        print("Two real SV Nodes accepted the pruned-regtest Stratum block and verified its single full-value payout.")
    finally:
        writer.close()
        await writer.wait_closed()
        server.close()
        await server.wait_closed()
        for _ in range(100):
            if not runtime.clients:
                break
            await asyncio.sleep(.01)
        if runtime.metrics_task:
            await runtime.metrics_task
        runtime.db.close()


with TemporaryDirectory(prefix="bcm-bsv-regtest-") as work:
    root = Path(work)
    processes = []
    try:
        nodes = []
        for index in (0, 1):
            directory = root / str(index)
            rpc_port = 18475 + index
            node = node_config(directory, rpc_port)
            log = (directory / "stdout.log").open("w")
            with log:
                processes.append(subprocess.Popen([
                    "/opt/svnode/bitcoind", "-conf=/dev/null", f"-datadir={directory}", "-regtest",
                    "-standalone", "-maxtipage=2147483647", "-server=1", "-disablewallet=1", "-listen=0", "-dnsseed=0",
                    "-connect=0", "-rpcbind=127.0.0.1", "-rpcallowip=127.0.0.1",
                    f"-rpcport={rpc_port}", "-excessiveblocksize=0", "-maxstackmemoryusageconsensus=0",
                    "-minminingtxfee=0.00000001", "-prune=2048", "-dbcache=32", "-coinsdbcache=64",
                    "-par=1", "-printtoconsole=1",
                ], stdout=log, stderr=subprocess.STDOUT))
            config = {"coin": "bsv", "nodes": {"bsv": node}}
            client = RPC(config)
            wait_for_node(client)
            assert client("bsv", "getblockchaininfo")["pruned"]
            nodes.append((config, client))
        config, primary = nodes[0]
        config.update(network="regtest", state_dir=str(root / "pool"), ports={"low": 0},
                      fees={"bsv": {"address": ADDRESS, "script": SCRIPT}})
        asyncio.run(share_test(config, primary, nodes[1][1]))
    except Exception:
        for node_log in root.glob("*/stdout.log"):
            print(node_log.read_text()[-1400:], file=sys.stderr)
        raise
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
