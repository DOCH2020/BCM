"""Exercise the dashboard setup endpoint in an isolated node image."""

import json
import os
from pathlib import Path
import stat
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app import CHAIN, PROFILE, node_command


if CHAIN == "chc":
    from chipcoin.crypto.addresses import public_key_to_pq_address
    from chipcoin.crypto.pq.schemes import SIG_SCHEME_ML_DSA_44

    address = public_key_to_pq_address(bytes(1312), scheme_id=SIG_SCHEME_ML_DSA_44)
elif CHAIN == "xmr":
    address = "47v4BWeUPFrM9YkYRYk2pkS9CubAPEc7BJjNjg4FvF66Y2oVrTAaBjDZhmFzAXgqCNRvBH2gupQ2gNag2FkP983ZMptvUWG"
else:
    address = "RSJZNSvzt3PJdGVKahSczRrhinc24KA6wU"

base = f"http://127.0.0.1:{PROFILE['port']}"
settings = Path("/settings")
config = settings / "solo-config.json"
app_password = os.environ["BCM_SETUP_PASSWORD"]
miner_password = "isolated-miner-password-00000000"
default_storage = "full" if CHAIN == "chc" else "pruned"


def setup(origin=base, **changes):
    payload = {
        "address": address, "password": app_password, "storage": "full",
        "confirm_storage": True, **changes,
    }
    request = Request(base + "/solo/setup", data=json.dumps(payload).encode(),
                      headers={"Origin": origin, "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=4) as response:
            return response.status
    except HTTPError as exc:
        return exc.code


def status():
    with urlopen(base + "/status", timeout=4) as response:
        return response.read()


for _ in range(30):
    try:
        initial = json.loads(status())
        assert initial["solo_configured"] is False and initial["started"] is False
        assert initial["storage_mode"] == default_storage
        break
    except URLError:
        time.sleep(.25)
else:
    raise AssertionError("Dashboard did not start")

assert setup(origin="http://invalid.example") == 403
assert setup(password="wrong") == 403
assert setup(address="invalid") == 400
assert setup(confirm_storage=False) == 400
assert setup(storage="invalid") == 400
if CHAIN == "chc":
    assert setup(storage="pruned") == 400
assert not config.exists()
assert setup() == 200
assert stat.S_IMODE(config.stat().st_mode) == 0o600
saved = json.loads(config.read_text())
assert saved == {"address": address, "miner_password": "x", "storage": "full"}
if CHAIN == "rvn":
    assert "-prune=0" in node_command(saved) and "-prune=10240" in node_command(None)
if CHAIN == "xmr":
    assert "--prune-blockchain" not in node_command(saved)
    assert "--prune-blockchain" in node_command(None)
if CHAIN != "chc":
    assert setup(storage="pruned") == 409
response = status()
state = json.loads(response)
assert state["solo_configured"] is True and state["started"] is True
assert state["miner_address"] == address and state["miner_uses_default"] is True
assert "miner_password" not in state and app_password.encode() not in response

# An upgrade keeps the prior mode and private miner credential when editing the payout.
config.write_text(json.dumps({"address": address, "miner_password": miner_password}))
(settings / "started").touch()
assert json.loads(status())["storage_mode"] == default_storage
assert setup(storage=default_storage) == 200
assert json.loads(config.read_text())["miner_password"] == miner_password
assert miner_password.encode() not in status()
print(f"{CHAIN.upper()} first-run setup, storage choices, and existing miner configuration verified")
