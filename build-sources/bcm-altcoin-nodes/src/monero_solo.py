"""Prepare a private monerod job for direct-coinbase XMR SOLO mining."""

from dataclasses import dataclass


def header_nonce_offset(blob):
    """Skip the major version, minor version, timestamp, and parent hash."""
    offset = 0
    for _ in range(3):
        for length in range(10):
            if offset >= len(blob):
                raise ValueError("Truncated Monero header")
            byte = blob[offset]
            offset += 1
            if byte < 128:
                break
        else:
            raise ValueError("Invalid Monero header integer")
    offset += 32
    if offset + 4 > len(blob):
        raise ValueError("Monero header does not contain a nonce")
    return offset


@dataclass(frozen=True)
class MoneroJob:
    block: bytes
    work: bytes
    height: int
    parent: str
    seed: str
    difficulty: int
    nonce_offset: int

    @classmethod
    def from_template(cls, template):
        if template["status"] != "OK" or template.get("untrusted"):
            raise ValueError("Monero mining template is untrusted or unavailable")
        block = bytes.fromhex(template["blocktemplate_blob"])
        work = bytes.fromhex(template["blockhashing_blob"])
        offset = header_nonce_offset(block)
        if work[:offset + 4] != block[:offset + 4]:
            raise ValueError("Monero mining work does not share its candidate header")
        parent = template["prev_hash"]
        seed = template["seed_hash"]
        if bytes.fromhex(parent) != block[offset - 32:offset] or len(bytes.fromhex(seed)) != 32:
            raise ValueError("Monero mining template has invalid parent or seed")
        if block[0] < 12 or offset != 39:
            raise ValueError("Expected a current RandomX job with an XMRig-compatible nonce offset")
        difficulty = int(template["wide_difficulty"], 16)
        if difficulty <= 0:
            raise ValueError("Invalid Monero network difficulty")
        return cls(block, work, template["height"], parent, seed, difficulty, offset)

    def work_fields(self, job_id, share_difficulty):
        target = share_target(share_difficulty)
        return {"job_id": job_id, "blob": self.work.hex(), "height": self.height, "seed_hash": self.seed,
                "algo": "rx/0", "target": target.to_bytes(8, "little").hex()}

    def candidate(self, nonce):
        if len(nonce) != 4:
            raise ValueError("A Monero miner nonce must be four bytes")
        index = self.nonce_offset
        return self.block[:index] + nonce + self.block[index + 4:]

    def meets_network_target(self, pow_hash):
        if len(pow_hash) != 32:
            raise ValueError("Monero proof hash must be 32 bytes")
        return int.from_bytes(pow_hash, "little") * self.difficulty < (1 << 256)


def share_target(difficulty):
    if type(difficulty) is not int or not 1 <= difficulty <= 0xffffffffffffffff:
        raise ValueError("Invalid RandomX share difficulty")
    return 0xffffffffffffffff // difficulty
