"""SV Node templates preserve daemon transaction order and use legacy coinbases."""

from functools import lru_cache
import secrets

from bcm.btc_serialization import branch_zero, compact, field, h, hashfield, target, transaction
from bcm.btc_solo_builder import Job, assemble as assemble_block

MAX_BLOCK_BYTES = 4_000_000


@lru_cache(maxsize=2)
def prepare_transactions(entries, limit):
    """Share validated transaction bytes between jobs for the same template."""
    transactions = []
    transaction_hashes = []
    seen = set()
    size = 0
    for data, expected_txid, expected_hash in entries:
        size += len(data) // 2
        if size > limit:
            raise ValueError("BSV template exceeds the local block size limit")
        raw = bytes.fromhex(data)
        txid = h(raw)
        if txid in seen or txid != hashfield(expected_txid) or txid != hashfield(expected_hash):
            raise ValueError("Invalid BSV transaction hash")
        seen.add(txid)
        transactions.append(raw)
        transaction_hashes.append(txid)
    return tuple(transactions), tuple(transaction_hashes), size


def prepare(template, payout, extranonce2_size=8):
    if payout.coin != "bsv" or payout.fee_basis_points != 0:
        raise ValueError("Invalid BSV payout policy")
    if type(extranonce2_size) is not int or not 4 <= extranonce2_size <= 8:
        raise ValueError("Invalid extranonce size")
    if any(template.get(field) for field in ("rules", "default_witness_commitment", "coinbasetxn")):
        raise ValueError("Unsupported BSV template fields")
    version = template["version"]
    required = template.get("vbrequired", 0)
    if type(version) is not int or not 0 <= version <= 0xffffffff or version & required != required:
        raise ValueError("Invalid BSV block version")
    bits = int(template["bits"], 16)
    if target(bits) != int(template["target"], 16) or not isinstance(template["transactions"], list):
        raise ValueError("Invalid BSV template")

    limit = min(template["sizelimit"], MAX_BLOCK_BYTES)
    entries = tuple((entry["data"], entry["txid"], entry["hash"]) for entry in template["transactions"])
    transactions, transaction_hashes, size = prepare_transactions(entries, limit)

    marker = secrets.token_bytes(4 + extranonce2_size)
    flags = b"".join(bytes.fromhex(value) for value in template.get("coinbaseaux", {}).values())
    coinbase, _, miner, fee = transaction(
        template["height"], template["coinbasevalue"], bytes.fromhex(payout.miner_script),
        bytes.fromhex(payout.fee_script), flags + field(marker) + field(bytes(12)),
    )
    if coinbase.count(marker) != 1 or 80 + len(compact(len(transactions) + 1)) + len(coinbase) + size > limit:
        raise ValueError("Invalid BSV coinbase or block size")
    position = coinbase.index(marker)
    return Job(coinbase[:position], coinbase[position + len(marker):],
               branch_zero([h(coinbase), *transaction_hashes]), version,
               hashfield(template["previousblockhash"]), bits, template["curtime"],
               template["mintime"], transactions, (miner, fee), extranonce2_size)


def assemble(job, extranonce1, extranonce2, ntime, nonce, now=None, candidate_only=False):
    return assemble_block(job, extranonce1, extranonce2, ntime, nonce, now,
                          candidate_only=candidate_only, witness=False)
