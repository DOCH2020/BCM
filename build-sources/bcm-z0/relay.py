"""One bounded forward batch per poll. Z0's anchor is the durable cursor."""
from hashlib import sha256
from dataclasses import dataclass
from time import monotonic

@dataclass
class Pending:
    """Ephemeral receipt for one confirmed anchor, never a consensus cursor."""
    base: tuple = ()
    height: int = 0
    tip: str = ''
    expires: float = 0

    def clear(self):
        self.base=()
        self.height=0
        self.tip=''
        self.expires=0

def double(data):
    return sha256(sha256(data).digest()).digest()

def anchor(rpc):
    state = rpc('getanchorstate')
    for chain in state['chains']:
        if (state['enabled'] and chain['id']==1 and chain['ticker']=='DGB'
                and chain['active'] and chain['implemented'] and chain['parent']):
            return chain
    raise ValueError('Inactive DigiByte anchor')

def relay(rpc, height, pending=None, clock=monotonic):
    base = anchor(rpc)
    first = int(base['tip_height'])
    start = first
    parent = base['tip_hash']
    identity = (first,parent)
    if first>height or rpc('getblockhash',[first],True)!=base['tip_hash']:
        if pending: pending.clear()
        return 'Anchor mismatch'
    if pending and pending.base:
        if (pending.base!=identity or clock()>=pending.expires or pending.height>height
                or int(base.get('pooled_headers',0))<pending.height-first):
            pending.clear()
        elif rpc('getblockhash',[pending.height],True)!=pending.tip:
            pending.clear()
            return 'Parent changed'
        else:
            start,parent=pending.height,pending.tip
    if first==height:
        return 'Anchor current'
    limit=min(64,int(base.get('max_headers_per_block',64)))
    if limit<=0:
        return 'Relay paused'
    last=min(height,start+limit,first+120)
    if last<=start:
        return f'Queued through {start:,} · Awaiting Z0 confirmation'
    # Walk back from a single confirmed endpoint, then send oldest first.
    end = previous = rpc('getblockhash',[last],True)
    batch = []
    for _ in range(last-start):
        raw = bytes.fromhex(rpc('getblockheader',[previous,False],True))
        if len(raw)!=80 or double(raw)[::-1].hex()!=previous:
            raise ValueError('Unexpected parent header')
        batch.append(raw.hex())
        previous=raw[4:36][::-1].hex()
    if previous!=parent or rpc('getblockhash',[last],True)!=end:
        if pending: pending.clear()
        return 'Parent changed'
    check=anchor(rpc)
    if (int(check['tip_height']),check['tip_hash'])!=identity:
        if pending: pending.clear()
        return 'Anchor changed'
    if start>first and int(check.get('pooled_headers',0))<start-first:
        pending.clear()
        return 'Queue changed'
    result=rpc('submitparentheaders',{'chain':1,'headers_hex':batch[::-1]})
    if result['refused'] or result['accepted']!=len(batch):
        if pending: pending.clear()
        return 'Batch refused'
    if pending:
        if not pending.base:
            pending.expires=clock()+120
        pending.base,pending.height,pending.tip=identity,last,end
    return f'{len(batch)} headers admitted through {last:,}'
