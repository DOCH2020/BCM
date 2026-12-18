# BCM SOLO mining development

Use the installed BCM BCH dashboard as the reference. The first-run page asks for the Umbrel app password, a public payout address, and storage confirmation. Ravencoin and Monero offer pruned or full storage for a new sync. Chipcoin validates and stores the full chain. An existing installation keeps its storage mode.

Saving first-run setup opens the miner dashboard and starts node sync. Mining waits for a synchronized, eligible node. The dashboard shows a miner summary, Block Smasher, workers, recent shares with a share-work chart, connection details, a block-time estimate, and candidates. Each ticker keeps its crystal artwork and colors.

New setups use the standard Stratum password `x`. Existing miner passwords remain valid, including after a payout edit. The setup password stays in Umbrel. SOLO payouts are created by the chain's coinbase and go to the configured public address.

## Chipcoin

`src/chipcoin_solo.py` constructs the CHC job and block bytes using the pinned Core serializer. The older handbook calls the template target hex, while v0.1.4.2 returns a decimal string. The adapter checks the decoded value against compact `bits`, validates the payout output, and preserves the Core's node-reward outputs and ordered transactions.

`src/chipcoin_stratum.py` implements subscribe, authorization, job announcements, share verification, duplicate detection, and full-block submission. Its public wire fixture matched byte for byte. An isolated miner delivered an accepted Devnet block, and the BCM dashboard reported the connected worker, accepted share and active-chain inclusion. The optional mainnet service requires matching chain identity, a validated tip, and a synchronized node with at least one operational peer.

Reference the pinned [Core pool integration handbook](https://github.com/chipcoin-protocol/chipcoin/tree/mainnet-v0.1.4.2/docs/mining-pools) and [supported miner](https://github.com/gacanga/crypto-connection-miner#chipcoin-chc).

## Monero

`src/monero_solo.py` derives personalized RandomX work from the daemon-supplied hashing blob and keeps the exact block template for submission. `src/monero_stratum.py` uses the local daemon's `calc_pow` to verify submitted work, with one proof verification in flight. It pays to a configured primary XMR address. The mainnet overlay gives the verifier an unrestricted loopback RPC port and leaves the dashboard on its separate restricted loopback port.

Tests with the pinned daemon verified personalized work, rejection of a forged share, and a valid Stratum share that advanced the regtest chain. Throughput under concurrent miners and performance impact on a syncing node have yet to be measured. The app's existing restricted node API remains private. [Monero RPC](https://docs.getmonero.org/rpc-library/monerod-rpc/) · [XMRig SOLO guide](https://docs.getmonero.org/interacting/mining/guides/solo/xmrig-solo/)

## Ravencoin

`ravencoin-direct-coinbase.patch` applies to NRG Digital's Apache-2.0 Ravencoin backend at commit `13d87d3777d61b42abb0c61b84eb33cec2d7641f`. It adds an explicit direct-coinbase mode, with one miner reward output and the required zero-value witness commitment. The default behavior of the upstream program is preserved when that mode is absent.

Build the patched backend in a separate checkout. Keep the original LICENSE and NOTICE with any distribution. Its native KawPoW and patch test suite passed all 114 tests. The official Ravencoin v4.8.0 daemon accepted a Stratum block with the direct miner payout on isolated regtest. Stock Core puts regtest KawPoW activation in the future and requires peers for templates, so the test uses an isolated mock clock and Core's regtest-only template override. The release code keeps its readiness and tip checks. [Upstream backend and attribution](https://github.com/NRGdigital/gpupool-rvn-solo/tree/13d87d3777d61b42abb0c61b84eb33cec2d7641f)

## Local development packages

Each source package has an opt-in `compose.solo.yml` for use alongside its `docker-compose.yml` in a development Umbrel project. The base files rely on Umbrel to provide `app_proxy`. Standalone syntax checks can use `docker compose config --no-consistency`; a standalone runtime needs its own proxy configuration. Build the node images using the commands in the project README and the Chipcoin README. In the pinned Ravencoin backend checkout, apply `ravencoin-direct-coinbase.patch` and build its default runtime image as `bcm-rvn-solo-direct:review`. Copy that checkout's `LICENSE` and `NOTICE` here as `rvn-upstream.LICENSE` and `rvn-upstream.NOTICE`. Then build the local wrapper from this folder with `docker build --platform linux/amd64 -f Dockerfile.ravencoin-solo -t bcm-rvn-solo:dev .`.

| Chain | Stratum port | Miner | Public payout address |
| --- | --- | --- | --- |
| CHC | 3393 | Chipcoin-compatible SHA-256d | CHCQ ML-DSA-44 |
| RVN | 3394 | KAWPOW GPU | Ravencoin mainnet P2PKH |
| XMR | 3395 | XMRig RandomX CPU | Primary Monero mainnet address |

The node containers publish Stratum on host loopback. The Ravencoin and Monero store packages add a relay that binds only to the private IPv4 address of Umbrel's default interface and only accepts miners on its subnet. With no supported private address, the relay stays disabled. Set `BCM_LAN_HOST` and `BCM_LAN_SUBNET` on the `lan` service to select a different private interface, or disable automatic binding with `BCM_LAN_AUTO=0`. Stratum uses plaintext and the standard password is public, so keep the listener on a trusted network. The relay shares its endpoint with the dashboard through a separate directory. Payouts and miner credentials stay in the application's private settings directory.

CHC and XMR store recent shares and candidate history locally in SQLite and periodically recheck recent candidates. RVN uses the upstream accounting database and reconciliation. Its BCM live share and candidate list starts fresh whenever the backend restarts.

## Release status

The BCM community store ships these as development releases. The published packages pin the container digests. The build tags above are for local development. This setup flow is tested with isolated chain data. Mainnet payouts and load measurements on representative Umbrel hardware remain pending.

The isolated checks are in `tests/solo/`. Run the Python clients with `PYTHONPATH=/opt/bcm` in the matching node's container namespace. Run the Ravencoin client inside the patched backend container in the isolated Ravencoin daemon's namespace. The clients assume the loopback ports defined in each script, temporary chain storage, and disabled external networking. The Chipcoin test reads the public fixture from the pinned Core checkout and checks the dashboard in the same namespace. The setup test uses an empty temporary `/settings` with the SOLO flag enabled and a throwaway app password.
