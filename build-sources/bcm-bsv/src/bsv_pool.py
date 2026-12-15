"""BSV-specific identity and readiness for the BCM SHA-256 SOLO pool."""

from bcm.btc_solo_runtime import Runtime as Sha256Runtime

import bsv_builder


GENESIS = "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
# Mainnet defaultAssumeValid from the signed upstream v1.2.3 source.
BSV_CHECKPOINT = "000000000000000000e45ad2fbcc5ff3e85f0868dd8f00ad4e92dffabe28f8d2"


class Runtime(Sha256Runtime):
    coin = "bsv"
    builder = bsv_builder
    template_request = {}
    refresh_interval = 2
    retained_jobs = 8

    async def verify_chain(self):
        info = await self.call(self.coin, "getblockchaininfo")
        network = self.config.get("network", "main")
        if info["chain"] != network or info["headers"] != info["blocks"]:
            raise ValueError("BSV node is still synchronizing")
        if network == "main":
            if await self.call(self.coin, "getblockhash", [0]) != GENESIS:
                raise ValueError("Wrong BSV genesis")
            checkpoint = await self.call(self.coin, "getblockheader", [BSV_CHECKPOINT])
            if checkpoint["confirmations"] < 1:
                raise ValueError("BSV checkpoint is outside the active chain")
        # SV Node does not expose initialblockdownload. It rejects getblocktemplate
        # while in initial download, and the base runtime gates on template success.
