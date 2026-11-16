# Bitcoin-only scope

This app contains only Bitcoin SOLO work generation, its bounded Stratum transport,
Bitcoin transaction primitives, the automatic knight/dragon game and owner setup.
Unused merged-mining engines and all donation UI/assets have been removed.
Miner telemetry implements the owner-requested latency measurements; it reads
supported ASIC APIs and does not send messages, funds or data to third parties.
Unknown latency remains unavailable. Each miner device is configured by the owner.
The helper extraction preserves serialization and payout policy, covered by
unit tests and a real two-node Bitcoin regtest. Updated Linux validation runs
in the publication workflow before the image is pushed.
