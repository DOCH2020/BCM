"""Shared DigiByte template serialization. No sockets, work search or block submission."""
from dataclasses import dataclass
from hashlib import sha256
from secrets import token_hex

def words(raw):
    return b''.join(raw[i:i+4][::-1] for i in range(0,len(raw),4))

def double(data):
    return sha256(sha256(data).digest()).digest()

TAGS={'sha256d':0,'scrypt':2}
DGB=[{'kind':'parent','chain':1}]
MARK=bytes.fromhex('fabe6d6d')

def le(n,size=4):
    return n.to_bytes(size,'little')

def count(n):
    if n<253: return bytes([n])
    if n<65536: return b'\xfd'+le(n,2)
    return b'\xfe'+le(n)

def blob(b):
    return count(len(b))+b

def branch(txids):
    layer=[None]+[bytes.fromhex(t)[::-1] for t in txids]
    path=[]
    while len(layer)>1:
        if len(layer)%2: layer.append(layer[-1])
        path.append(layer[1])
        layer=[None]+[double(layer[i]+layer[i+1]) for i in range(2,len(layer),2)]
    return tuple(path)

def parent_outputs(total,treasury,ppm,miner):
    # The no-payout ASIC simulator uses a zero-value OP_RETURN.
    if type(total) is int and total==0 and treasury==b'\x6a' and ppm==0 and miner is None:
        return [bytes(8)+blob(treasury)]
    if (type(total) is not int or not 0<total<2**63
            or type(ppm) is not int or not 0<=ppm<=1000000 or not treasury):
        raise ValueError('Invalid parent reward')
    # DGB has no additional subsidy floor. Round down the miner amount in atoms.
    share=total*ppm//1000000
    if share and (not isinstance(miner,bytes) or not miner or miner==treasury):
        raise ValueError('Expected a separate DigiByte recipient')
    outputs=[]
    if total>share: outputs.append(le(total-share,8)+blob(treasury))
    if share: outputs.append(le(share,8)+blob(miner))
    return outputs

@dataclass(frozen=True)
class BlockTemplate:
    uid:str
    algo:str
    recipient:str
    ztip:str
    previous:str
    version:int
    stamp:int
    bits:int
    target:int
    prefix:bytes
    suffix:bytes
    path:tuple
    transactions:tuple
    zheader:str
    body:str
    relay:bytes
    ztarget:int
    witness:bool
    parent_height:int
    treasury:bytes
    miner_ppm:int

    @classmethod
    def build(cls,algo,address,tip,p,z,script,*,ppm=0,miner=None):
        if z['anchors']!=DGB:
            raise ValueError('Inconsistent templates')
        return cls._assemble(algo,address,tip,p,z,script,ppm=ppm,miner=miner)

    @classmethod
    def _assemble(cls,algo,address,tip,p,z,script,*,ppm=0,miner=None):
        hdr=bytes.fromhex(z['header_hex'])
        if (algo not in TAGS or p['pow_algo']!=algo or not script or z['skipped']
                or len(hdr)!=181 or hdr[:5]!=le(2)+bytes([TAGS[algo]])
                or double(hdr).hex()!=z['commitment_hex']
                or hdr[149:][::-1].hex()!=z['target_hex'] or not int(z['target_hex'],16)):
            raise ValueError('Inconsistent templates')
        if p['coinbaseaux'] or p.get('coinbase_required_outputs') or p['version']>>16==0x7a30:
            raise ValueError('Unsupported parent template')
        height=p['height']
        encoded=le(height,(height.bit_length()+8)//8)
        start=blob(encoded)+MARK+double(hdr)[::-1]+le(1)+le(0)
        # Two four-byte extranonces are the only variable coinbase fields.
        prefix=le(2)+b'\x01'+bytes(32)+le(0xffffffff)+count(len(start)+8)+start
        outputs=parent_outputs(p['coinbasevalue'],script,ppm,miner)
        witness=bool(p.get('default_witness_commitment'))
        if witness:
            outputs.append(bytes(8)+blob(bytes.fromhex(p['default_witness_commitment'])))
        suffix=le(0xffffffff)+count(len(outputs))+b''.join(outputs)+le(0)
        txs=p['transactions']
        return cls(token_hex(12),algo,address,tip,p['previousblockhash'],p['version'],p['curtime'],
                   int(p['bits'],16),int(p['target'],16),prefix,suffix,branch([t['txid'] for t in txs]),
                   tuple(bytes.fromhex(t['data']) for t in txs),z['header_hex'],z['body_hex'],
                   bytes.fromhex(z['relay_hex']),int(z['target_hex'],16),witness,height,script,ppm)

    def notify(self):
        return [self.uid,words(bytes.fromhex(self.previous)[::-1]).hex(),self.prefix.hex(),
                self.suffix.hex(),[v.hex() for v in self.path],f'{self.version:08x}',
                f'{self.bits:08x}',f'{self.stamp:08x}',True]

    def pieces(self,extra1,extra2,stamp,nonce):
        if len(extra1)!=4 or len(extra2)!=4 or stamp!=self.stamp:
            raise ValueError('Unexpected extranonce or time')
        cb=self.prefix+extra1+extra2+self.suffix
        if cb.count(MARK)!=1: raise ValueError('Ambiguous commitment')
        root=double(cb)
        for sibling in self.path: root=double(root+sibling)
        header=le(self.version)+bytes.fromhex(self.previous)[::-1]+root+le(stamp)+le(self.bits)+le(nonce)
        return header,cb

    def serialize(self,header,cb):
        if self.witness:
            cb=cb[:4]+b'\x00\x01'+cb[4:-4]+b'\x01\x20'+bytes(32)+cb[-4:]
        return (header+count(1+len(self.transactions))+cb+b''.join(self.transactions)).hex()
