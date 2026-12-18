"""Translate a pinned Chipcoin Core template into a CHIP Stratum job."""

from dataclasses import dataclass
from struct import pack

from chipcoin.consensus.hashes import double_sha256
from chipcoin.consensus.models import Transaction, TxOutput
from chipcoin.consensus.pow import bits_to_target
from chipcoin.consensus.serialization import deserialize_transaction, serialize_transaction


def compact_size(value):
    if value < 253:
        return bytes((value,))
    if value <= 0xffff:
        return b"\xfd" + pack("<H", value)
    return b"\xfe" + pack("<I", value)


def coinbase_branch(txids):
    """Return the right siblings for the first transaction's Merkle path."""
    level = [b""] + txids
    branch = []
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        branch.append(level[1])
        level = [b""] + [double_sha256(level[i] + level[i + 1]) for i in range(2, len(level), 2)]
    return tuple(branch)


@dataclass(frozen=True)
class ChipcoinJob:
    height: int
    previous: bytes
    version: int
    bits: int
    timestamp: int
    coinbase_prefix: bytes
    coinbase_suffix: bytes
    transactions: tuple[bytes, ...]
    branches: tuple[bytes, ...]

    @classmethod
    def from_template(cls, template, payout, *, chain_id="chipcoin-mainnet-1"):
        if template["chain_id"] != chain_id or template["payout_address"] != payout:
            raise ValueError("Unexpected template chain or payout address")
        # Core v0.1.4.2 returns a decimal string despite older handbook text.
        if int(template["target"], 10) != bits_to_target(template["bits"]):
            raise ValueError("Template bits and target disagree")
        previous = bytes.fromhex(template["previous_block_hash"])
        if len(previous) != 32:
            raise ValueError("Invalid template ancestor")
        recipe = template["coinbase_tx"]
        outputs = tuple(TxOutput(value=row["amount_chipbits"], recipient=row["recipient"])
                        for row in recipe["outputs"])
        if not outputs or outputs[0].recipient != payout or outputs[0].value != template["miner_reward_chipbits"]:
            raise ValueError("Unexpected miner coinbase output")
        args = dict(version=recipe["version"], inputs=(), outputs=outputs, metadata=recipe["metadata"])
        zero = serialize_transaction(Transaction(locktime=0, **args))
        marker = serialize_transaction(Transaction(locktime=0xffffffff, **args))
        position = next(i for i, (a, b) in enumerate(zip(zero, marker)) if a != b)
        if zero[position:position + 4] != bytes(4) or zero[position + 4:] != marker[position + 4:]:
            raise ValueError("Unexpected Core coinbase serializer")
        transactions = []
        txids = []
        for row in template["transactions"]:
            raw = bytes.fromhex(row["raw_hex"])
            tx, consumed = deserialize_transaction(raw)
            if consumed != len(raw) or tx.txid() != row["txid"] or serialize_transaction(tx) != raw:
                raise ValueError("Core template transaction is inconsistent")
            transactions.append(raw)
            txids.append(bytes.fromhex(row["txid"]))
        return cls(template["height"], previous, template["version"], template["bits"], template["curtime"],
                   zero[:position], zero[position + 4:], tuple(transactions), coinbase_branch(txids))

    def notification(self, job_id, clean):
        previous = b"".join(self.previous[i:i + 4][::-1] for i in range(0, 32, 4))
        return [job_id, previous.hex(), self.coinbase_prefix.hex(), self.coinbase_suffix.hex(),
                [item.hex() for item in self.branches], f"{self.version:08x}", f"{self.bits:08x}",
                f"{self.timestamp:08x}", clean]

    def candidate(self, extra, timestamp, nonce, *, version=None):
        if len(extra) != 4 or timestamp < self.timestamp:
            raise ValueError("Invalid Chipcoin mining fields")
        coinbase = self.coinbase_prefix + extra + self.coinbase_suffix
        merkle = double_sha256(coinbase)
        for branch in self.branches:
            merkle = double_sha256(merkle + branch)
        header = pack("<I", self.version if version is None else version)
        header += self.previous + merkle + pack("<III", timestamp, self.bits, nonce)
        return ChipcoinCandidate(header, coinbase, self.transactions)


@dataclass(frozen=True)
class ChipcoinCandidate:
    header: bytes
    coinbase: bytes
    transactions: tuple[bytes, ...]

    @property
    def hash(self):
        return double_sha256(self.header)

    def serialize(self):
        return self.header + compact_size(1 + len(self.transactions)) + self.coinbase + b"".join(self.transactions)
