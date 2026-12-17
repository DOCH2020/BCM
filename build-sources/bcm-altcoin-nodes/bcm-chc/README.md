# BCM Chipcoin Node for Umbrel

This Linux AMD64 development app runs Chipcoin Core v0.1.4.2 on `chipcoin-mainnet-1`. The dashboard shows validated height, the best known network height, operational peers, sync progress, and free disk space. Unlock **Start node sync** with the Umbrel app password. The start setting and chain database persist across stops and upgrades.

## Build

Run from `build-sources/bcm-altcoin-nodes` on a Linux AMD64 Docker host. Use a fresh, separate checkout for the upstream source.

```sh
set -eu
git clone --depth 1 --branch mainnet-v0.1.4.2 \
  https://github.com/chipcoin-protocol/chipcoin.git chipcoin-core
revision=$(git -C chipcoin-core rev-parse HEAD)
test "$revision" = bcb971927806da13e44410f371c3fed21b23e068
docker build --platform linux/amd64 \
  --label "org.opencontainers.image.revision=$revision" \
  --tag bcm-chipcoin-core:dev chipcoin-core
docker build --platform linux/amd64 --build-context bcm-theme=../bcm-btc/src/dashboard \
  --file Dockerfile.chipcoin --tag bcm-chc:dev .
```

Core's Dockerfile pins its base images, checks the hashes of Python dependencies, and includes the upstream license notices. The development manifest and Compose file live in `bcm-chc/` and expect the `bcm-chc:dev` image on the target Docker engine. Umbrel supplies `app_proxy`, the app data directory, and the deterministic app password. The BCM store build uses the checksum-verified upstream AMD64 image as its base and keeps its license notices intact. [Core release](https://github.com/chipcoin-protocol/chipcoin/releases/tag/mainnet-v0.1.4.2) · [Upstream license scope](https://github.com/chipcoin-protocol/chipcoin#licensing) · [Corresponding sources and notices](https://github.com/DOCH2020/BCM/releases/tag/bcm-chc-dev.1-sources)

## Resources and network

- The node container is capped at two CPU cores and 2 GiB of memory. The dashboard is capped at 128 MiB.
- Chipcoin validates from genesis and stores its SQLite database in `data/chain`. Budget additional disk space as the chain grows. Full sync storage and peak memory remain unmeasured.
- The dashboard listens on `8113` for Umbrel's authenticated proxy. Core HTTP `8080` and the P2P listener `8333` are loopback-only inside the shared namespace. Outbound peers support sync without reserving a Bitcoin P2P port on the host.
- The app covers node operation and sync monitoring. Mining, wallets, and reward-node registration are separate from this development package.

## Local verification

On Docker Desktop's Linux AMD64 engine, the app passed first-run password checks, API isolation from the app bridge, and a full stop and start with the same temporary volumes. The offline node stayed at genesis and displayed **Waiting for peers**. It used roughly 37 MiB of memory while idle.

In a separate outbound-only mainnet smoke test, the dashboard reported three operational peers and validated height 16 after approximately 30 seconds. The node used about 38 MiB of memory at the sample, and median loopback dashboard status latency was 0.51 ms over 30 requests. This was an initial-sync sample. Full mainnet sync and installation through umbrelOS remain untested. The package is a local development build.
