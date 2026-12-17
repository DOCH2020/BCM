"""Start the pinned Chipcoin CLI with BCM's private mainnet configuration."""

import os

from chipcoin.interfaces.seed_client import SeedClient, SeedClientError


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
    os.execvp(command[0], command)
