# BCM Babel Tower Ascend (Beta)

A Bitcoin-only Umbrel node and zero-fee SOLO pool with an automatic knight and
dragon game. Configure your ASIC once and let its actual accepted work drive the
ascent. Checkpoints are not a countdown or a guarantee of finding a block.

- Default retained block-file target: 10 GiB (10240 MiB). Chainstate and app data
  require additional space. Initial synchronization downloads and validates history.
- ASIC: stratum+tcp://umbrel.local:3338. High-difficulty port: 4338.
- Username: YOUR_BTC_ADDRESS.worker. Password: x or supported difficulty options.
- Dashboard: Umbrel app launcher, port 8098. Setup uses the app password shown by
  Umbrel. Each owner supplies a Bitcoin mainnet receiving address; no private key.
- 0% pool fee, direct full miner coinbase, wallet disabled. Mining stays gated until
  owner setup, correct chain, complete synchronization and a fresh template.
- New independent data directories. No other BCM app or existing ledger is changed.
- Linux AMD64 beta. 36 Linux tests and two-node regtest passed. Native lifecycle and
  real ASIC results are tracked separately; a running process is not proof of mining.
- No donation component, external analytics or cross-coin mining engine. Optional
  owner-configured ASIC API readings provide measured latency, not invented ping.

The image is pinned by digest. Do not reinstall or remove app data for normal
updates. No router forwarding is configured. Keep RPC private.
