# BCM Bitcoin SOLO for Umbrel

Independent Bitcoin Core 30.2 node and BCM SHA256d SOLO pool. The default pruning
target is **10 GiB (10240 MiB)** of retained block files. Chainstate and application
data need additional disk space. Initial synchronization still downloads and
validates blockchain history. No wallet, private keys or custodial payouts.

Babel Tower Ascend is the automatic game home. Configure an ASIC and let it run:
the miner climbs twelve proof checkpoints and changes equipment automatically.
Progress persists in the observer even when the browser is closed. The summit
requires a real active-chain block; checkpoints never imply a block countdown.
Game art uses local SVG and event-driven updates without a continuous render loop.
EN/ES, both themes and the separate technical mining dashboard are included.

- 0% pool fee; the full coinbase reward goes to the winning miner's validated address.
- Local ASIC endpoint: `stratum+tcp://umbrel.local:3338`; high difficulty: `:4338`.
- Username: `YOUR_BTC_ADDRESS.worker`; password: `x` (or supported difficulty options).
- Dashboard internal port: 8098. RPC 18478 and ZMQ 28338 stay inside the app.
- Separate chain, settings, share history and telemetry from every other BCM app.
- Mining remains gated until mainnet identity, synchronization and templates pass.
- Do not expose mining or RPC through router port forwarding for local mining.

## Latency and performance

TCP_NODELAY, immediate writes, bounded write buffers, separate node/pool/dashboard
processes, and higher pool CPU scheduling weight keep share traffic responsive.
Local ZMQ block notifications wake template refresh immediately; a 500 ms polling
fallback covers missed messages. Ordinary shares hash the header and coinbase
Merkle branch without copying the entire block. Full block serialization and
durable candidate journaling remain mandatory for block candidates.

No configuration can eliminate miner, LAN, ISP or peer propagation delays. A wired
miner on the same LAN avoids routing shares over the internet. Dashboard device
latency is shown only when actually reported by a configured miner API. Test
fixture values and loopback timings are never treated as internet measurements.

## Development build

The private Linux AMD64 image passed 36 tests, actual ZMQ delivery and two-node Bitcoin regtest. Native Umbrel lifecycle validation remains pending; see `RELEASE-STATUS.md`.

This is a development package, not a published store release. From this directory,
`docker build -t bcm-btc:0.1.0-dev .` creates the Linux AMD64 image and runs its tests.
The node archive is pinned to the official release SHA256 in `source-lock.json`.
`docker-compose.yml` contains local image references for isolated validation;
replace all three image references with the same published immutable digest and
remove `node.build` before publishing a store entry. Add a verified hosted icon.
Do not copy a published flag, digest or installation claim from another coin.

First launch requires the Umbrel app password, storage confirmation (10 GiB default),
and the owner's Bitcoin receiving address. No existing app data is migrated.
Native Umbrel installation is a separate release step after image and regtest QA.
