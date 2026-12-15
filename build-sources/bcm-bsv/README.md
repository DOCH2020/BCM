# BCM Bitcoin SV SOLO development app

BCM Bitcoin SV SOLO uses SV Node 1.2.3 for a pruned BSV mainnet node and a wallet-free, 0% fee SHA-256 SOLO pool. The app has its own Umbrel ID, `bcm-bsv`, and separate storage for the chain, setup and pool history.

## Hardware

These are upstream SV Node sizing figures. Allow for umbrelOS and other apps running on the host.

| Resource | Pruned production baseline | Pruned mining recommendation |
| --- | --- | --- |
| CPU | 8 cores / 16 threads | 10 cores / 20 threads |
| Memory | 64 GB RAM and 64 GB swap | 64 GB RAM and 64 GB swap |
| Storage | 500 GB SSD | 1 TB SSD |
| Symmetric connection | 100 Mbit/s | 1 Gbit/s |

See [SV Node installation and hardware requirements](https://bsvblockchain.com/docs/nodes/sv-node/installation/#check-the-system-requirements). The manifest and first-run screen show the upstream mining recommendation. The first-run screen requests acknowledgment before enabling mainnet sync. The default target is 100,000 MiB of block files. Initial sync still downloads and validates blocks, and chainstate and required recent blocks can take disk use past the target. See [SV Node storage and pruning options](https://bsvblockchain.com/docs/nodes/sv-node/configuration/#set-limits-and-storage).

## Setup and security

- Dashboard port `8110`, standard Stratum TCP port `3410` and high-difficulty port `4410`.
- Choose storage and enter your own BSV receiving address using the per-app password from Umbrel. Miner usernames use `BSV_ADDRESS.worker`, with password `x`.
- The pool waits for a synchronized BSV chain, the active post-fork checkpoint pinned from SV Node 1.2.3, and a current template. The pool pays the entire miner coinbase output to the authorized miner's address for accepted blocks.
- The official digest-pinned SV Node image runs with an explicit configuration. Its wallet is disabled and JSON-RPC uses a generated cookie and loopback inside the app network. The installer does not publish RPC or change router forwarding.
- The prototype limits generated block templates to about 4 MB to bound JSON-RPC processing and per-job memory. SV Node can still validate larger network blocks. The application shares decoded transaction bytes between Stratum jobs and bounds the number of jobs held per connection.

## Build and validate

From the BCM repository's `build-sources` directory, using Linux AMD64 Docker:

```sh
docker build --network none -f bcm-bsv/Dockerfile -t bcm-bsv:dev .
docker build --network none --target regtest -f bcm-bsv/Dockerfile -t bcm-bsv:regtest .
docker run --rm --network none --read-only --tmpfs /tmp:rw,exec,size=512m \
  --entrypoint python3 bcm-bsv:regtest /opt/bcm/bsv/tests/bsv_regtest.py
```

The default image contains the BCM dashboard and pool. Compose pulls the separately pinned official BSV executable image. The local test target copies the BSV daemon to run two wallet-disabled, pruned nodes with networking isolated from mainnet. Both nodes accepted the Stratum-submitted test block. The test checked the single full-value BSV payout, the candidate journal, and duplicate share rejection. The 38 existing Bitcoin checks and Bitcoin's two-node regtest also passed with the shared Stratum changes.

An isolated Compose smoke test verified the hardware information, authenticated storage setup, the running pruned SV daemon and closed Stratum listeners while synchronized work was unavailable. On the Linux AMD64 Docker host, decoding and hashing a synthetic 3.9 MB template for 32 jobs took a median 197 ms with the cache cleared per job and 6.3 ms when decoded transactions were reused. This measures template parsing only.

Before release, validate mainnet initial sync and resource use on suitable hardware, native Umbrel installation and upgrades, and live ASIC acceptance. No mainnet sync or mining was performed in the tests. The development Compose file uses the local BCM image tag and is outside the store catalog.
