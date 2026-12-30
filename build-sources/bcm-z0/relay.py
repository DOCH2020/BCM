"""One bounded forward batch per poll. Z0's anchor is the durable cursor."""
from hashlib import sha256

def double(data):
    return sha256(sha256(data).digest()).digest()

def anchor(rpc):
    state = rpc('getanchorstate')
    for chain in state['chains']:
        if (state['enabled'] and chain['id']==1 and chain['ticker']=='DGB'
                and chain['active'] and chain['implemented'] and chain['parent']):
            return chain
    raise ValueError('Inactive DigiByte anchor')

def relay(rpc, height):
    base = anchor(rpc)
    first = int(base['tip_height'])
    last = min(height,first+min(64,int(base.get('max_headers_per_block',64))))
    if first>height or rpc('getblockhash',[first],True)!=base['tip_hash']:
        return 'Anchor mismatch'
    if first==height:
        return 'Anchor current'
    if last<=first:
        return 'Relay paused'
    # Walk back from a single confirmed endpoint, then send oldest first.
    end = previous = rpc('getblockhash',[last],True)
    batch = []
    for _ in range(last-first):
        raw = bytes.fromhex(rpc('getblockheader',[previous,False],True))
        if len(raw)!=80 or double(raw)[::-1].hex()!=previous:
            raise ValueError('Unexpected parent header')
        batch.append(raw.hex())
        previous=raw[4:36][::-1].hex()
    if previous!=base['tip_hash'] or rpc('getblockhash',[last],True)!=end:
        return 'Parent changed'
    if anchor(rpc)['tip_hash']!=base['tip_hash']:
        return 'Anchor changed'
    result=rpc('submitparentheaders',{'chain':1,'headers_hex':batch[::-1]})
    if result['refused'] or result['accepted']!=len(batch):
        return 'Batch refused'
    return f'{len(batch)} headers admitted through {last:,}'

