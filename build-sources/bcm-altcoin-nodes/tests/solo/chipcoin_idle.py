"""Run without a live Core node. Exercise the authenticated read deadlines."""
import asyncio
import json
import logging
import sqlite3
import tempfile
from pathlib import Path
import sys
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
deps = {name: MagicMock() for name in (
    "chipcoin.config", "chipcoin.consensus.pow", "chipcoin.crypto.addresses",
    "chipcoin.crypto.pq.schemes", "chipcoin_solo", "fcntl", "app",
    "chipcoin.interfaces.cli", "chipcoin.interfaces.seed_client")}
deps["app"].PROFILE = {"miner_port": 3393}
with patch.dict(sys.modules, deps):
    import chipcoin_stratum as chc
    import miner_lan as lan
    import chipcoin_node


def test_dashboard():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "snapshot"
        metric = chipcoin_node.SessionMetrics(path)
        metric.emit(logging.LogRecord("runtime", logging.INFO, "", 1,
                    "runtime memory metrics sessions_total=%s sessions_handshaken=%s", (4, 2), None))
        assert path.read_text().split()[1] == "2"
        history = Path(directory) / "history.sqlite"
        with sqlite3.connect(history) as db:
            db.execute("CREATE TABLE shares(id INTEGER PRIMARY KEY, timestamp REAL, worker TEXT, accepted INTEGER, work TEXT, assigned TEXT)")
            db.execute("INSERT INTO shares VALUES (1, ?, 'old', 0, '0', '0')", (chc.time.time(),))
        db.close()
        stats = chc.SoloStatus("demo", 3393, "CHC", 4000, history)
        with patch.object(chc.time, "monotonic", return_value=100):
            session = chc.WorkerSession("gpu", 1)
            session.record(4000)
            session.record(4000)
            session.record(reason="Duplicate share")
        stats.share("gpu", True, 6000)
        stats.share("gpu", True, 8000)
        stats.share("gpu", False, reason="Duplicate share")
        with patch.object(chc.time, "monotonic", return_value=200):
            stats.write(path, ready=True, workers=["gpu"], network_work=10000, sessions=[session.snapshot()])
        state = json.loads(path.read_text())
        assert state["hashrate"] == 80 and state["rejected"] == 2
        assert state["sessions"][0]["rejected"] == 1 and state["sessions"][0]["accepted"] == 2
        assert ["old", "Reason unavailable", 1] in state["rejects"]
        assert ["gpu", "Duplicate share", 1] in state["rejects"]
        with patch.object(chc.time, "monotonic", return_value=1001):
            assert session.snapshot()["hashrate"] == 0
        stats.db.close()


async def main():
    deadlines = []

    async def record(coro, timeout):
        deadlines.append(timeout)
        return await coro

    pool = chc.Pool("test", "x", "devnet", 1)
    reader, writer = AsyncMock(), MagicMock()
    writer.drain = AsyncMock()
    reader.readline.side_effect = [
        b'{"method":"mining.subscribe","params":[]}',
        b'{"method":"mining.authorize","params":["test.cpu","x"]}', b""]
    with patch.object(asyncio, "wait_for", record):
        await pool.handle(reader, writer)
        assert deadlines == [90, 3, 90, 3, 1800], deadlines
        assert not pool.clients

        writer.get_extra_info.return_value = ("192.168.1.2", 12345)
        relay = lan.MinerRelay(lan.IPv4Network("192.168.1.0/24"))
        for port, expected in [(3393, 1830), (3333, 120)]:
            deadlines.clear()
            upstream = AsyncMock()
            upstream.read.return_value = reader.read.return_value = b""
            with patch.object(lan, "PORT", port), patch.object(
                    asyncio, "open_connection", return_value=(upstream, MagicMock())):
                await relay.handle(reader, writer)
            assert deadlines == [4, expected, 120], deadlines
            assert relay.connections == 0
    print("CHC idle timeout tests passed")


if __name__ == "__main__":
    test_dashboard()
    asyncio.run(main())
