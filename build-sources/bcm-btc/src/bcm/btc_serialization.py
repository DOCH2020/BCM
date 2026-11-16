"""Bitcoin transaction, coinbase and Merkle serialization primitives."""
import hashlib,struct

def h(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()

def compact(n):
    if n < 253: return bytes([n])
    if n <= 0xffff: return b'\xfd'+struct.pack('<H', n)
    if n <= 0xffffffff: return b'\xfe'+struct.pack('<I', n)
    return b'\xff'+struct.pack('<Q', n)

def field(data):
    return compact(len(data))+data

def height_script(height):
    if type(height) is not int or not 0 < height < 0x80000000:
        raise ValueError('invalid height')
    raw = height.to_bytes((height.bit_length()+7)//8, 'little')
    if raw[-1] & 128: raw += b'\0'
    return field(raw)

def merkle(leaves):
    leaves = list(leaves)
    if not leaves: raise ValueError('empty merkle')
    while len(leaves) > 1:
        if any(leaves[i] == leaves[i+1] for i in range(0, len(leaves)-1, 2)):
            raise ValueError('mutated merkle')
        if len(leaves) & 1: leaves.append(leaves[-1])
        leaves = [h(leaves[i]+leaves[i+1]) for i in range(0, len(leaves), 2)]
    return leaves[0]

def branch_zero(leaves):
    leaves, branch = list(leaves), []
    while len(leaves) > 1:
        if len(leaves) & 1: leaves.append(leaves[-1])
        branch.append(leaves[1])
        leaves = [h(leaves[i]+leaves[i+1]) for i in range(0, len(leaves), 2)]
    return tuple(branch)

def target(bits):
    exponent, mantissa = bits >> 24, bits & 0x7fffff
    if bits & 0x800000 or not mantissa: raise ValueError('invalid target')
    value = mantissa << (8*(exponent-3)) if exponent >= 3 else mantissa >> (8*(3-exponent))
    if not 0 < value < 2**256: raise ValueError('target out of range')
    return value

def base_transaction(height, total, miner, fee, extra=b'', witness=None):
    if type(total) is not int or not 100 <= total < 2**63:
        raise ValueError('invalid coinbasevalue')
    if any(not 1 <= len(script) <= 80 for script in (miner, fee)):
        raise ValueError('invalid output script')
    amount = 0  # Umbrel app: no mandatory fee output
    script = height_script(height)+extra+field(b'BCM Sniper')
    if not 2 <= len(script) <= 100: raise ValueError('coinbase script length')
    vin = b'\x01'+bytes(32)+b'\xff'*4+field(script)+b'\xff'*4
    outputs = [(total, miner)]
    if witness is not None: outputs.append((0, witness))
    vout = compact(len(outputs))+b''.join(struct.pack('<Q', value)+field(dest) for value,dest in outputs)
    stripped = struct.pack('<I', 2)+vin+vout+bytes(4)
    full = (struct.pack('<I', 2)+b'\x00\x01'+vin+vout+b'\x01\x20'+bytes(32)+bytes(4)
            if witness is not None else stripped)
    return stripped, full, total-amount, amount

def hashfield(value):
    if not isinstance(value, str) or len(value) != 64:
        raise ValueError('invalid hash')
    return bytes.fromhex(value)[::-1]

def transaction(height, total, miner, fee, extra=b'', witness=None):
    stripped, full, miner_amount, fee_amount = base_transaction(height,total,miner,fee,extra,witness)
    if 1 <= height <= 16:
        # CScript << height uses OP_1..OP_16, not a nonminimal single-byte push.
        size = stripped[41]
        stripped = stripped[:41]+bytes([size-1,0x50+height])+stripped[44:]
        full = (stripped[:4]+b'\x00\x01'+stripped[4:-4]+b'\x01\x20'+bytes(32)+stripped[-4:]
                if witness is not None else stripped)
    return stripped, full, miner_amount, fee_amount

def parse_transaction(raw):
    """Bounded canonical Bitcoin-family serialization, returning stripped bytes."""
    pos = 0
    def take(n):
        nonlocal pos
        if n < 0 or pos + n > len(raw):
            raise ValueError('truncated transaction')
        result = raw[pos:pos+n]; pos += n
        return result
    def varint():
        first = take(1)[0]
        if first < 253:
            return first
        n = {253: 2, 254: 4, 255: 8}[first]
        value = int.from_bytes(take(n), 'little')
        if value < {253: 253, 254: 65536, 255: 4294967296}[first]:
            raise ValueError('noncanonical compact size')
        return value
    version = take(4)
    witness = raw[pos:pos+2] == b'\x00\x01'
    if witness: take(2)
    start = pos; inputs = varint()
    if not 1 <= inputs <= 100000: raise ValueError('invalid input count')
    for _ in range(inputs):
        take(36); take(varint()); take(4)
    outputs = []
    count = varint()
    if not 1 <= count <= 100000: raise ValueError('invalid output count')
    for _ in range(count):
        value = int.from_bytes(take(8), 'little'); script = take(varint())
        outputs.append((value, script))
    end = pos
    if witness:
        for _ in range(inputs):
            for _ in range(varint()): take(varint())
    lock = take(4)
    if pos != len(raw): raise ValueError('transaction trailing data')
    return version + raw[start:end] + lock, outputs, witness
