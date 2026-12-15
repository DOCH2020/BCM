"""Bitcoin SHA256d zero-fee SOLO builder; preserves template witness bytes."""
from dataclasses import dataclass
import secrets,struct,time
from bcm.btc_serialization import transaction,parse_transaction,h,compact,field,merkle,branch_zero,target,hashfield

@dataclass(frozen=True)
class Job:
    cb1:bytes
    cb2:bytes
    branch:tuple
    parent_version:int
    parent_previous:bytes
    parent_bits:int
    parent_time:int
    parent_mintime:int
    parent_transactions:tuple
    payouts:tuple
    extranonce2_size:int


def prepare(parent,authorization,extranonce2_size=8):
    if type(extranonce2_size) is not int or not 4<=extranonce2_size<=8:raise ValueError('invalid extranonce2 size')
    # Preserve Core-selected transactions and required version bits.
    # Preserve those bytes/bits; validate the coinbase output we create here.
    allowed={'csv','segwit','taproot','testdummy'}
    if {r.lstrip('!') for r in parent.get('rules',[])}-allowed:raise ValueError('unsupported template rules')
    if type(parent.get('version')) is not int or not 0<=parent['version']<=0xffffffff:raise ValueError('invalid block version')
    if parent['version']&int(parent.get('vbrequired',0))!=int(parent.get('vbrequired',0)):raise ValueError('required version bits missing')
    if parent.get('coinbasetxn'):raise ValueError('prebuilt coinbase requires review')
    if not isinstance(parent.get('transactions'),list) or int(parent['target'],16)!=target(int(parent['bits'],16)):raise ValueError('invalid template')
    if authorization.coin!='btc' or authorization.fee_basis_points!=0:raise ValueError('invalid payout policy')
    txs = []; txids = []; wtxids = []; weight = 0
    for tx in parent['transactions']:
        raw = bytes.fromhex(tx['data']); stripped, _, _ = parse_transaction(raw)
        if h(stripped) != hashfield(tx['txid']) or h(raw) != hashfield(tx['hash']):
            raise ValueError('parent transaction hash mismatch')
        actual_weight = len(stripped)*3 + len(raw)
        if tx.get('weight') != actual_weight: raise ValueError('transaction weight mismatch')
        weight += actual_weight; txs.append(raw); txids.append(h(stripped)); wtxids.append(h(raw))
    witness = b'\x6a\x24\xaa\x21\xa9\xed' + h(merkle([bytes(32)] + wtxids) + bytes(32))
    if witness.hex() != parent.get('default_witness_commitment'): raise ValueError('witness commitment mismatch')
    if parent.get('default_oracle_commitment') is not None:raise ValueError('unsupported commitment')
    marker=secrets.token_bytes(4+extranonce2_size)
    flags=b''.join(bytes.fromhex(v) for v in (parent.get('coinbaseaux') or {}).values())
    ps,_,pm,pf=transaction(parent['height'],parent['coinbasevalue'],bytes.fromhex(authorization.miner_script),bytes.fromhex(authorization.fee_script),flags+field(marker),witness)
    if ps.count(marker)!=1:raise ValueError('ambiguous coinbase marker')
    limit=parent.get('weightlimit')
    if type(limit) is not int or not 1<=limit<=4000000:raise ValueError('invalid weight limit')
    if weight+len(ps)*3+len(ps)+36+(80+len(compact(len(txs)+1)))*4>limit:raise ValueError('block weight exceeds limit')
    pos=ps.index(marker)
    return Job(ps[:pos],ps[pos+4+extranonce2_size:],branch_zero([h(ps)]+txids),parent['version'],hashfield(parent['previousblockhash']),int(parent['bits'],16),parent['curtime'],parent['mintime'],tuple(txs),(pm,pf),extranonce2_size)


def assemble(job,extranonce1,extranonce2,ntime,nonce,now=None,candidate_only=False,*,witness=True):
    if len(extranonce1)!=4 or len(extranonce2)!=job.extranonce2_size:raise ValueError('extranonce length')
    if type(ntime) is not int or not job.parent_mintime<=ntime<=(time.time() if now is None else now)+120 or ntime>job.parent_time+30:raise ValueError('invalid time')
    if type(nonce) is not int or not 0<=nonce<=0xffffffff:raise ValueError('invalid nonce')
    stripped=job.cb1+extranonce1+extranonce2+job.cb2
    root=h(stripped)
    for sibling in job.branch:root=h(root+sibling)
    header=struct.pack('<I',job.parent_version)+job.parent_previous+root+struct.pack('<III',ntime,job.parent_bits,nonce)
    value=int.from_bytes(h(header),'little')
    candidate=value<=target(job.parent_bits)
    block=b''
    if candidate or not candidate_only:
        full=(stripped[:4]+b'\x00\x01'+stripped[4:-4]+b'\x01\x20'+bytes(32)+stripped[-4:]) if witness else stripped
        block=header+compact(1+len(job.parent_transactions))+full+b''.join(job.parent_transactions)
    return block,{'hash':h(header)[::-1].hex(),'value':value,'candidate':candidate}
