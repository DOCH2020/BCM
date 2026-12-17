"""Run the explicitly enabled pool with the operator's current setup."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import time


SETTINGS = Path("/settings")
CONFIG = SETTINGS / "solo-config.json"
STATUS = SETTINGS / "solo-status.json"


def main():
    script = {"chc": "chipcoin_stratum.py", "xmr": "monero_stratum.py"}[os.environ["BCM_CHAIN"]]
    entry = Path(__file__).with_name(script)
    child = None
    active = None
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    def stop_child():
        nonlocal child
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        child = None
        STATUS.unlink(missing_ok=True)

    env = {**os.environ, "BCM_SOLO_CONFIG_FILE": str(CONFIG), "BCM_SOLO_STATUS_FILE": str(STATUS),
           "BCM_SOLO_MAINNET": "1", "BCM_SOLO_NETWORK": "mainnet"}
    try:
        while not stopping:
            try:
                stamp = CONFIG.stat()
                revision = stamp.st_ino, stamp.st_mtime_ns
            except FileNotFoundError:
                revision = None
            if revision != active or (child is not None and child.poll() is not None):
                stop_child()
                active = revision
                if revision is not None and not stopping:
                    child = subprocess.Popen([sys.executable, str(entry)], env=env)
            time.sleep(2)
    finally:
        stop_child()


if __name__ == "__main__":
    main()
