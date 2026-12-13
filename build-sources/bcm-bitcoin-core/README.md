# BCM Bitcoin SOLO

Bitcoin Core 32.1 and BCM's wallet-free, zero-fee SOLO pool for Linux AMD64.
The app opens directly to the technical mining dashboard with the original BCM
artwork and the 3D crystal coin in Bitcoin orange. It includes miner lookup, worker stats, share history,
Block Smasher, candidate blocks, ASIC connection instructions and node status.

- Dashboard port is 8099. The ASIC and high-difficulty Stratum ports are 3339
  and 4339. Keep miner access on your local network.
- Use **Set up mining** to choose storage and save a Bitcoin mainnet receiving
  address. The default pruning target is 10 GiB of retained block files.
  Chainstate and app data require extra space. Initial sync still downloads
  and validates historical blocks. Choose archival mode before pruning starts.
- Mining requires the correct chain, complete synchronization and a fresh
  template. RPC stays on loopback in the shared container network namespace.
  The winning miner receives the full miner coinbase output.

## Run locally

From this directory, set `APP_DATA_DIR` to this directory and `APP_PASSWORD` to a
local setup secret of at least 32 characters. Umbrel supplies its own app password
when installed. Start the app with:

```sh
docker compose -f docker-compose.yml -f compose.local.yml up --build -d
```

Open [localhost:8099](http://127.0.0.1:8099). The local override binds the
dashboard and Stratum ports to workstation loopback and uses separate volumes.
Use the following command to stop the app and keep those volumes:

```sh
docker compose -f docker-compose.yml -f compose.local.yml down
```

## Umbrel release status

This development package has its own app ID and storage. It shares BCM's Bitcoin
mining runtime and dashboard source. Its build contains the technical mining
dashboard and owner setup pages.

Before listing it in the BCM store, publish and pin the image and verify
dashboard authentication, storage, restart and upgrade on a test Umbrel.
The build verifies the binary with the checksum from
[Bitcoin Core 32.1](https://bitcoincore.org/bin/bitcoin-core-32.1/) and includes
the [upstream license](NODE-COPYING).

The release workflow builds either the BTC SOLO candidate or the separate
BTC1 artwork candidate. It runs on demand, defaults to a build-only check,
and reports the image digest when publishing is selected. Use that digest
in the Umbrel package before any native testing.

The offline BTC check exercised first-run setup, rejected cross-origin
requests, verified the Bitcoin mainnet genesis, and confirmed that pruning
and the payout address persisted through container recreation. Stratum
stayed closed during initial synchronization. The build also passed the
two-node Bitcoin regtest. The BTC1 candidate matches the published runtime
files and includes the replacement white-gold icon.
