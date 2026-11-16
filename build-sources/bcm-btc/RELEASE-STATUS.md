# Private Linux candidate verified

BCM Babel Tower Ascend has a compiled Linux AMD64 OCI image. It is not published,
not installed, and not yet validated through the native Umbrel lifecycle.

The exact audited image also passed private validation inside the existing
Portainer environment on the owner's Umbrel: 36 tests, two-node regtest,
authenticated setup, 10 GiB pruning, no-peer mining gate and a full test-container
restart retaining its dedicated volumes. Test containers and volumes were removed;
no ports were published and existing containers retained their start times.
This is hardware validation, not a native App Store installation.

Verified inside the image:

- 36 Python tests passed under UID/GID 1000:1000, including actual ZMQ delivery,
  setup authentication, 10 GiB pruning, automatic game records, address isolation,
  candidate serialization and synchronization gates.
- Two wallet-disabled Bitcoin Core 30.2 regtest nodes accepted a generated SHA256d
  block with external networking disabled. Direct 100% miner coinbase, Stratum,
  extranonce, BIP310, duplicate/stale rejection and candidate persistence passed.
  No mainnet test shares or blocks were submitted.
- OCI audit verified layer digests and 45 source/test files, license notices and
  absence of per-install cookies, payout settings, shares and application ledgers.
- Browser QA passed for the automatic knight/dragon game, desktop/mobile, EN/ES,
  both themes, share activity, checkpoints, chronicle and reorganization.
  Screenshots use fixtures, not live mining measurements.

The isolated builder used 50% CPU, 1536 MiB RAM and 128 MiB swap limits. Eight
protected services retained their process IDs, restart counts and active states.
Builder processes exited. Existing Umbrel apps were untouched.

Manifest digest:
`sha256:cd7a70a249c9135f83288aec7900bea934bb0375e076f940945b751c31bb1d33`

OCI archive SHA256:
`bdd159c7d897e3cfe436945db806b9d17b9a3cab462f9348863f4fafe65a3297`

Pending: hosted immutable image/icon, native Umbrel installation and lifecycle,
current port check, persistent volume ownership and owner setup. This build does
not measure real internet/miner latency. The embedded source lock records build
inputs; the separate image audit records the completed artifact.
