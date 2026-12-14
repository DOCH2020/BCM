"""Apply the standalone package's ports and dashboard artwork."""

import json
from pathlib import Path
import re


source = Path("/opt/bcm/src")
config_path = source / "runtime/app-config.json"
config = json.loads(config_path.read_text())
if (config["id"], config["parent"], tuple(config["nodes"]), config["dashboard_port"], config["ports"]) != (
    "bcm-ltc-merged", "ltc", ("ltc", "doge", "soq"), 8093, {"low": 3400, "high": 4400}
):
    raise ValueError("The base image no longer has the expected three-chain configuration")

config.update(id="bcm-ltc-doge-soq", dashboard_port=8100, ports={"low": 3403, "high": 4403})
config_path.write_text(json.dumps(config, indent=2) + "\n")

for name, counts in (("app.js", (1, 0)), ("index.html", (2, 3))):
    path = source / "dashboard" / name
    original = path.read_bytes()
    updated, low_count = re.subn(rb"\b3400\b", b"3403", original)
    updated, high_count = re.subn(rb"\b4400\b", b"4403", updated)
    if (low_count, high_count) != counts:
        raise ValueError(f"Unexpected Stratum port references in {name}")
    path.write_bytes(updated)

dashboard_server = source / "runtime/web.py"
original = dashboard_server.read_bytes()
old_icon = b"('-coin.svg' if coin=='soq' else '-coin.png')"
if original.count(old_icon) != 1:
    raise ValueError("Unexpected Soqucoin icon reference in the base image")
dashboard_server.write_bytes(original.replace(old_icon, b"'-coin.png'"))
