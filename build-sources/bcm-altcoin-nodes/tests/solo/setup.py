"""Exercise the dashboard setup endpoint in an isolated node image."""

import json
import os
from pathlib import Path
import stat
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app import CHAIN, PROFILE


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


def setup(origin=base, **changes):
    payload = {"address": address, "password": app_password, "miner_password": miner_password, **changes}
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
        assert json.loads(status())["solo_configured"] is False
        break
    except URLError:
        time.sleep(.25)
else:
    raise AssertionError("Dashboard did not start")

assert setup(origin="http://invalid.example") == 403
assert setup(password="wrong") == 403
assert setup(address="invalid") == 400
assert setup(miner_password=app_password) == 400
assert not config.exists()
assert setup() == 200
assert stat.S_IMODE(config.stat().st_mode) == 0o600
assert json.loads(config.read_text()) == {"address": address, "miner_password": miner_password}
response = status()
assert json.loads(response)["solo_configured"] is True
assert json.loads(response)["miner_address"] == address
assert app_password.encode() not in response and miner_password.encode() not in response
print(f"{CHAIN.upper()} setup verified same-origin and password checks, private file permissions and redacted status")
