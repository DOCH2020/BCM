# BCM Monero and Ravencoin nodes

The Monero and Ravencoin Linux AMD64 Umbrel packages share a BCM sync dashboard, a container build, and a first-run setup flow. Each app has its own chain data and crystal coin artwork. [Chipcoin development builds](bcm-chc/README.md) reuse the dashboard and setup flow with a separate Core image and full chain validation.

| App | Upstream daemon | Storage configuration | Dashboard port |
| --- | --- | --- | --- |
| `bcm-xmr` | Monero 0.18.5.5 | Pruned sync. Budget at least 150 GiB for chain data and headroom. | 8111 |
| `bcm-rvn` | Ravencoin Core 4.8.0 | 10 GiB block-file target. Chainstate and initial validation need additional space. | 8112 |

Both apps use outbound peers and have a two-CPU and 3 GiB memory limit for the node. Initial sync still uses disk, CPU, and bandwidth. On a shared Umbrel, check available disk before starting sync. Running one initial sync at a time is a way to limit contention with existing nodes. These packages run the nodes and report sync status. Mining software and pool services are outside these packages.

## Build

From this directory, using Docker with Linux AMD64 support:

```sh
docker build --platform linux/amd64 --build-context bcm-theme=../bcm-btc/src/dashboard --target monero --tag bcm-xmr:dev .
docker build --platform linux/amd64 --build-context bcm-theme=../bcm-btc/src/dashboard --target ravencoin --tag bcm-rvn:dev .
```

The build verifies each downloaded daemon archive against its upstream SHA-256. The package folders hold the Umbrel manifest and Compose configuration, which expect the corresponding development image on the host. Umbrel supplies the authenticated app proxy and a deterministic app password. Open the dashboard through Umbrel and use that app password to start sync. This choice persists across restarts. RPC is bound to loopback inside the network namespace shared by the node and dashboard.

For local Compose development, stop the app and bring it up again to restart it. A simultaneous `docker compose restart node dashboard` can race while Docker replaces the shared network namespace. Umbrel's app restart flow stops the app before starting it again. [Umbrel app lifecycle source](https://github.com/getumbrel/umbrel/blob/master/packages/umbreld/source/modules/apps/app.ts)

The development icons are built into the dashboards. The app manifests reference the intended raw GitHub icon URLs for a future store release. A store release requires published images referenced by digest, accessible store icons, and an install test on umbrelOS.

## Local verification

Both AMD64 images built and passed an isolated Docker Compose smoke test with fresh temporary volumes. The tests covered the manifests, dashboard PNGs, setup request guards, daemon RPC, absence of public port bindings, and persisted setup after a full stop and start. Ravencoin also reported pruning enabled via RPC.

| App | Idle node memory | Idle dashboard memory | Median loopback status response |
| --- | ---: | ---: | ---: |
| Monero | 165 MiB | 14 MiB | 0.52 ms |
| Ravencoin | 40 MiB | 14 MiB | 0.50 ms |

These are Docker Desktop startup measurements on empty chain data. Native Umbrel installation, mainnet sync throughput, disk use, and memory use under sync remain unverified.

Upstream references include the [Monero signed digest list](https://www.getmonero.org/downloads/hashes.txt), the [Monero storage reference](https://docs.getmonero.org/running-node/monerod-systemd/), and the [Ravencoin Core release](https://github.com/RavenProject/Ravencoin/releases/tag/v4.8.0).
