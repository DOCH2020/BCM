"""One bounded forward batch per poll. Z0's anchor is the durable cursor."""
import json
from dataclasses import replace
from parent_block import BlockTemplate, double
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

def anchor(rpc):
    return dgb_anchor(rpc('getanchorstate'))

def dgb_anchor(state):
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

def included_parent(a,p,relay_hex):
    """Require a contiguous DGB path from the relayed tip to the job parent."""
    data=memoryview(bytes.fromhex(relay_hex))
    def take(size):
        nonlocal data
        if len(data)<size: raise ValueError('Truncated relay')
        result=bytes(data[:size])
        data=data[size:]
        return result
    def integer(size):
        return int.from_bytes(take(size),'little')
    height=a['tip_height']
    current=a['tip_hash']
    for _ in range(integer(1)):
        chain=integer(1)
        for _ in range(integer(2)):
            h=take(integer(4))
            if chain==1:
                if len(h)!=80 or h[4:36][::-1].hex()!=current:
                    raise ValueError('Divergent parent path')
                current=double(h)[::-1].hex()
                height+=1
    if data or height+1!=p['height'] or current!=p['previousblockhash']:
        raise ValueError('Wait for matching anchor')

def parent_share(state,chain,height):
    """DigiByte only. The Z0 daemon supplies the share for this exact Z0 template."""
    split=state.get('parent_split')
    ppm=chain.get('miner_share_ppm')
    if (type(height) is not int or height<1 or type(state.get('next_height')) is not int
            or state['next_height']!=height or not isinstance(split,dict)
            or split.get('height')!=72000 or split.get('active') is not (height>=72000)
            or type(ppm) is not int or not 0<=ppm<=1000000
            or (height<72000 and ppm!=0) or (72000<=height<247200 and ppm!=50000)
            or (247200<=height<3153601 and not 0<ppm<1000000)
            or (height>=3153601 and ppm!=1000000)):
        raise ValueError('Inconsistent parent reward policy')
    return ppm

def verify_anchor(rpc,block,info,*,diagnostic=False):
    """Read the canonical DGB path again, even if our own DGB block won first."""
    hdr=bytes.fromhex(block.zheader)
    height=int.from_bytes(hdr[69:77],'little')
    if (info['network']!='z0-main' or info['tip']!=block.ztip or hdr[5:69].hex()!=block.ztip
            or height!=info['height']+1):
        return 'Tip changed'
    state=rpc('getanchorstate',{},False)
    anchor=dgb_anchor(state)
    base=anchor['tip_height']
    end=block.parent_height-1
    if type(base) is not int or not 0<=base<=end:return 'Anchor changed'
    if (anchor['treasury_script_hex']!=block.treasury.hex()
            or anchor['treasury_share_ppm']!=1000000):
        return 'Treasury changed'
    ppm=parent_share(state,anchor,height)
    # Monitor proposals allocate the whole hypothetical reward to the treasury.
    if block.miner_ppm!=(0 if diagnostic else ppm):return 'Policy mismatch'
    included_parent(anchor,dict(height=end+1,previousblockhash=block.previous),block.relay.hex())
    chain=rpc('getblockchaininfo',[],True)
    if chain['chain']!='main' or chain['initialblockdownload'] is not False or chain['blocks']<end:
        return 'Parent unavailable'
    if rpc('getblockhash',[base],True)!=anchor['tip_hash']:return 'Anchor orphaned'
    if rpc('getblockhash',[end],True)!=block.previous:return 'Parent orphaned'
    if rpc('getinfo',{},False)['tip']!=block.ztip:return 'Tip changed'
    return None

def reconstruct_notice(block,extra1,extra2,nonce):
    """Decode a local Stratum notification independently of the server header builder."""
    wire=json.dumps(dict(id=None,method='mining.notify',params=block.notify()))
    uid,prev,left,right,path,version,bits,stamp,clean=json.loads(wire)['params']
    if uid!=block.uid or clean is not True or len(prev)!=64 or any(len(v)!=8 for v in (version,bits,stamp)):
        raise ValueError('Unexpected Stratum fields')
    cb=bytes.fromhex(left+extra1.hex()+extra2.hex()+right)
    root=double(cb)
    for sibling in path:
        root=double(root+bytes.fromhex(sibling))
    previous=b''.join(bytes.fromhex(prev[i:i+8])[::-1] for i in range(0,64,8))
    header=(bytes.fromhex(version)[::-1]+previous+root+bytes.fromhex(stamp)[::-1]+
            bytes.fromhex(bits)[::-1]+nonce.to_bytes(4,'little'))
    return header,cb

def check_proposal(rpc,block):
    """Locally validate the miner's view of the job, including a SHA version change."""
    extra1,extra2=bytes.fromhex('01020304'),bytes.fromhex('05060708')
    nonce=0x12345678
    header,cb=reconstruct_notice(block,extra1,extra2,nonce)
    if (header,cb)!=block.pieces(extra1,extra2,block.stamp,nonce):
        return 'Stratum mismatch'
    headers=[header]
    if block.algo=='sha256d':
        rolled=replace(block,version=block.version^0x2000)
        if rolled.version>>16==0x7a30:return 'Reserved version'
        changed=(int.from_bytes(header[:4],'little')^0x2000).to_bytes(4,'little')+header[4:]
        if (changed,cb)!=rolled.pieces(extra1,extra2,block.stamp,nonce):
            return 'Stratum mismatch'
        headers.append(changed)
    for candidate in headers:
        data=block.serialize(candidate,cb)
        reply=rpc('getblocktemplate',[dict(mode='proposal',data=data)],True)
        if reply=='inconclusive-not-best-prevblk':return 'Tip changed'
        if reply is not None:return 'Proposal rejected'
    return None

def check_templates(rpc,algo,recipient,*,proposal=False):
    """Read both templates locally. Never return a template or dispatch work."""
    tag={'sha256d':0,'scrypt':2}[algo]
    info=rpc('getinfo')
    state=rpc('getanchorstate')
    chain=dgb_anchor(state)
    registry=rpc('getregistry')['anchor_chains']
    if not any(c['id']==1 and c['treasury_script']==chain['treasury_script_hex'] for c in registry):
        return 'Registry mismatch'
    p=rpc('getblocktemplate',[{'rules':['segwit']},algo],True)
    if (p['pow_algo']!=algo or p['coinbaseaux'] or p.get('coinbase_required_outputs')
            or p['version']>>16==0x7a30 or p['coinbasevalue']<=0 or int(p['target'],16)<=0):
        return 'Unsupported parent'
    anchors=[dict(kind='parent',chain=1)]
    z=rpc('getblocktemplate',dict(family=algo,payout=recipient,anchors=anchors))
    h=bytes.fromhex(z['header_hex'])
    if (rpc('getinfo')['tip']!=info['tip'] or rpc('getbestblockhash',[],True)!=p['previousblockhash']):
        return 'Tip changed'
    if (z['anchors']!=anchors or z['skipped'] or len(h)!=181 or h[:5]!=bytes([2,0,0,0,tag])
            or h[5:69].hex()!=info['tip'] or z['height']!=info['height']+1
            or int.from_bytes(h[69:77],'little')!=z['height'] or not z['body_hex']
            or double(h).hex()!=z['commitment_hex'] or h[149:][::-1].hex()!=z['target_hex']
            or int(z['target_hex'],16)<=0):
        return 'Z0 mismatch'
    try:
        parent_share(state,chain,z['height'])
    except ValueError:
        return 'Policy mismatch'
    try:
        included_parent(chain,p,z['relay_hex'])
    except ValueError:
        return 'Anchor pending'
    if proposal:
        # No miner destination is used for this diagnostic. The treasury receives
        # the full hypothetical amount, which meets the floor at any split.
        block=BlockTemplate.build(algo,'',info['tip'],p,z,bytes.fromhex(chain['treasury_script_hex']))
        error=check_proposal(rpc,block)
        if error:return error
        error=verify_anchor(rpc,block,info,diagnostic=True)
        if error:return error
        if rpc('getbestblockhash',[],True)!=block.previous:
            return 'Tip changed'
        return f"Matched Z0 {z['height']} DGB {p['height']} · Stratum + anchor valid"
    return f"Matched Z0 {z['height']} DGB {p['height']}"
