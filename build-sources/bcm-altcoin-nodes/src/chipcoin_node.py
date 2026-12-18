"""Start the pinned Chipcoin CLI with BCM's private mainnet configuration."""

import logging
from pathlib import Path
import re
import tempfile
import time

from chipcoin.interfaces.seed_client import SeedClient, SeedClientError
from chipcoin.interfaces.cli import main


class SessionMetrics(logging.Handler):
    """Export only Core's periodic handshaken-session count to the read-only dashboard mount."""
    def __init__(self, path):
        super().__init__(logging.INFO)
        self.path = path

    def emit(self, record):
        if not str(record.msg).startswith("runtime memory metrics "):
            return
        match = re.search(r"\bsessions_handshaken=(\d+)\b", record.getMessage())
        if not match:
            return
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, mode="w", delete=False) as out:
                out.write(f"{int(time.time())} {match[1]}")
            Path(out.name).replace(self.path)
        except OSError:
            # A telemetry write failure must never stop the node.
            return


if __name__ == "__main__":
    command = [
        "chipcoin", "--network", "mainnet", "--data", "/node/chain.sqlite3", "run",
        "--listen-host", "127.0.0.1", "--listen-port", "8333",
        "--http-host", "127.0.0.1", "--http-port", "8080",
        "--connect-interval-seconds", "5", "--max-outbound-sessions", "8",
        "--snapshot-trust-mode", "enforce",
    ]
    try:
        seed = SeedClient("https://mainnet-bootstrap.chipcoinprotocol.com")
        peers = seed.list_peers("mainnet")[:4]
    except (SeedClientError, OSError, ValueError):
        print("Chipcoin seed unavailable. Starting with the persisted peerbook.", flush=True)
        peers = []
    if peers:
        command.extend(["--peer-source", "seed"])
        for peer in peers:
            command.extend(["--peer", f"{peer.host}:{peer.port}"])
    path = Path("/node/bcm-sessions")
    path.unlink(missing_ok=True)
    logging.getLogger("chipcoin.node.runtime").addHandler(SessionMetrics(path))
    raise SystemExit(main(command[1:]))
