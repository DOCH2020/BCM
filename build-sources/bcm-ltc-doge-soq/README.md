# BCM LTC + DOGE + SOQ

Litecoin is the Scrypt parent chain. Dogecoin and Soqucoin are auxiliary chains. The wallet-free SOLO pool pays the full miner coinbase reward on each chain whose difficulty the proof meets. Each chain uses its own receiving address.

| Setting | Value |
| --- | --- |
| Umbrel app ID | `bcm-ltc-doge-soq` |
| Dashboard | `8100` |
| ASIC port | `3403` |
| High-difficulty port | `4403` |
| Default retained block files | LTC 2,048 MiB, DOGE 3,072 MiB, SOQ 3,072 MiB |

Use the Umbrel app password to save storage settings and start the three nodes. Set a transparent Litecoin receiving address, a Dogecoin receiving address, and a spendable Soqucoin witness-v1 Dilithium receiving address. The pool waits for all three chains to synchronize. Set your ASIC to Scrypt, use `LTC_ADDRESS.worker` with the saved Litecoin address, and use password `x`. Miners supplying their own three destinations can use `LTC_ADDRESS+DOGE_ADDRESS+SOQ_ADDRESS.worker`.

This app has its own settings, chain directories and pool history. Running it alongside another merged app with DOGE and SOQ downloads and stores separate copies of those chains. Pruning limits retained old block files. Initial sync still downloads and validates the chains, and disk usage also includes chainstate. The application containers have about 5.4 GiB in combined memory limits.

## Build and validate

From the BCM repository root on a Linux AMD64 Docker engine:

```sh
docker build --network=none --build-context artwork=. --tag bcm-ltc-doge-soq:dev build-sources/bcm-ltc-doge-soq
docker run --rm --network none --read-only --tmpfs /tmp \
  --env PYTHONDONTWRITEBYTECODE=1 --env PYTHONPATH=/opt/bcm/src:/opt/bcm/src/runtime \
  --entrypoint python3 bcm-ltc-doge-soq:dev -m unittest discover -s /opt/bcm/tests -v
```

The image derives from BCM's digest-pinned three-chain beta.2 and changes its app identity, ports, dashboard connection instructions and mount initialization. The node binaries, chain identities, payout code and pruning defaults are inherited. All 13 embedded tests passed. An isolated Compose run verified dashboard startup, storage confirmation, RPC startup for all three nodes and closed Stratum listeners during first-run setup.

For an Umbrel test catalog, copy the manifest and Compose file into an app directory named `bcm-ltc-doge-soq` and replace the local image tag in the Compose file with the published Linux AMD64 image and its digest. Umbrel supplies the authenticated app proxy and per-install password. Native Umbrel installation, mainnet sync and live ASIC acceptance remain to be verified.
