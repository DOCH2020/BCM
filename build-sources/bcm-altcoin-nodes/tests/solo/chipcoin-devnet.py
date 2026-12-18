import json
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError
import time
from chipcoin.consensus.pow import bits_to_target
from chipcoin_solo import ChipcoinJob

def fetch(path, data=None):
    body=None if data is None else json.dumps(data).encode()
    with urlopen(Request("http://127.0.0.1:8080"+path, data=body, headers={"Content-Type":"application/json"}),timeout=10) as response:
        return json.load(response)

for i in range(30):
    try:
        status=fetch("/v1/status")
        break
    except URLError:
        time.sleep(.25)
else:
    raise AssertionError("Devnet Core did not start")
assert status["network"]=="devnet"
vector=json.loads(Path("/fixtures/v1.json").read_text())
payout=vector["isolated_devnet_example"]["miner_address"]
template=fetch("/mining/get-block-template",dict(payout_address=payout,miner_id="bcm-devnet-test",template_mode="full_block"))
job=ChipcoinJob.from_template(template,payout,chain_id=status["chain_id"])
target=bits_to_target(job.bits)
for nonce in range(2000000):
    candidate=job.candidate(bytes.fromhex("abcd1234"),job.timestamp,nonce)
    if int.from_bytes(candidate.hash,"big")<=target:
        break
else:
    raise AssertionError("No solved Devnet block within test budget")
result=fetch("/mining/submit-block",{"serialized_block":candidate.serialize().hex()})
assert result["accepted"] is True and result["on_active_chain"] is True, result
found=fetch("/v1/block?hash="+candidate.hash.hex())
assert found["on_active_chain"], found
retry=fetch("/mining/submit-block",{"serialized_block":candidate.serialize().hex()})
assert retry["reason"]=="already_accepted", retry
print("BCM-generated Chipcoin block accepted at Devnet height",job.height)

import os
import socket
from struct import pack
import subprocess
import sys
from chipcoin.consensus.hashes import double_sha256
secret="x"
Path("/tmp/miner-password").write_text(secret,encoding="utf-8")
env={**os.environ,"BCM_SOLO_PASSWORD_FILE":"/tmp/miner-password","BCM_SOLO_ADDRESS":payout,
     "BCM_SOLO_STATUS_FILE":"/settings/solo-status.json"}
process=subprocess.Popen([sys.executable,"-m","chipcoin_stratum"],env=env)
try:
    for _ in range(30):
        try:
            wire=socket.create_connection(("127.0.0.1",3393),timeout=8)
            break
        except OSError:
            time.sleep(.25)
    else:
        raise AssertionError("Stratum server did not listen")
    stream=wire.makefile("rwb")
    def send(i,method,params):
        stream.write(json.dumps(dict(id=i,method=method,params=params)).encode()+b"\n")
        stream.flush()
    def recv():
        return json.loads(stream.readline())
    send(0,"mining.configure",[["version-rolling","subscribe-extranonce"],
                              {"version-rolling.mask":"1fffe000","version-rolling.min-bit-count":16}])
    assert recv() == {"id":0,"result":{"version-rolling":True,"version-rolling.mask":"1fffe000",
                                     "subscribe-extranonce":False},"error":None}
    send(1,"mining.subscribe",[])
    subscription=recv()
    assert subscription["result"][2]==2
    extra1=subscription["result"][1]
    username=payout+".devnet"
    send(2,"mining.authorize",[username,secret])
    assert recv()["result"] is True
    assert recv()["method"]=="mining.set_difficulty"
    notice=recv()
    assert notice["method"]=="mining.notify", notice
    job_id, swp, prefix, suffix, merkle_path, vers, bits, ntime, clean=notice["params"]
    prev=bytes.fromhex(swp)
    prev=b"".join(prev[i:i+4][::-1] for i in range(0,32,4))
    extra2="0001"
    merkle=double_sha256(bytes.fromhex(prefix+extra1+extra2+suffix))
    for branch in merkle_path:
        merkle=double_sha256(merkle+bytes.fromhex(branch))
    rolled_version=(int(vers,16)&~0x1fffe000)|0x2000
    head=pack("<I",rolled_version)+prev+merkle+pack("<II",int(ntime,16),int(bits,16))
    target=bits_to_target(int(bits,16))
    for nonce in range(2_000_000):
        digest=double_sha256(head+pack("<I",nonce))
        if int.from_bytes(digest,"big")<=target:
            break
    else:
        raise AssertionError("No proof within Devnet nonce budget")
    send(9,"mining.submit",[username,job_id,extra2,ntime,f"{nonce:08x}","00000001"])
    outside=recv()
    assert outside["id"]==9 and outside["error"][1]=="Share version bits outside the negotiated mask", outside
    send(3,"mining.submit",[username,job_id,extra2,ntime,f"{nonce:08x}","00002000"])
    reply=recv()
    assert reply["id"]==3 and reply["result"] is True, reply
    found=fetch("/v1/block?hash="+digest.hex())
    assert found["on_active_chain"] is True
    send(4,"mining.submit",[username,job_id,extra2,ntime,f"{nonce:08x}","00002000"])
    reply=recv()
    assert reply["id"]==4 and reply["result"] is None, reply
    for _ in range(12):
        with urlopen("http://127.0.0.1:8113/status",timeout=4) as response:
            stats=json.load(response).get("solo",{})
        if stats.get("accepted") and stats.get("candidates"):
            break
        time.sleep(.5)
    else:
        raise AssertionError("Dashboard did not report live mining telemetry")
    assert stats["payout"]==payout and stats["workers"]==["devnet"]
    assert stats["candidates"][-1][1:]==[digest.hex(),True]
    with urlopen("http://127.0.0.1:8113/",timeout=4) as response:
        html=response.read()
    for label in (b"Miner dashboard",b"Block Smasher",b"Workers",b"Recent Share History",b"Work per accepted share",
                  b"Connect your miner",b"Block estimate",b"Candidates and blocks"):
        assert label in html
    print("CHC Devnet accepted a block with negotiated version bits and rejected bits outside the mask")
finally:
    process.terminate()
    process.wait(timeout=8)
