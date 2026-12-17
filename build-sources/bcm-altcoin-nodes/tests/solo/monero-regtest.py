import asyncio,json,os,secrets,time
from monero_stratum import MoneroSolo, monerod
address="47v4BWeUPFrM9YkYRYk2pkS9CubAPEc7BJjNjg4FvF66Y2oVrTAaBjDZhmFzAXgqCNRvBH2gupQ2gNag2FkP983ZMptvUWG"
password=secrets.token_hex(16)
class ObservedSolo(MoneroSolo):
    issued=None
    async def new_job(self):
        self.issued=await super().new_job()
        return self.issued
async def main():
    for _ in range(40):
        try:
            start=await asyncio.to_thread(monerod,"get_block_count",{})
            break
        except OSError: await asyncio.sleep(.25)
    else: raise AssertionError("monerod never became ready")
    pool=ObservedSolo(address,password,1,regtest=True)
    server=await asyncio.start_server(pool.handle,"127.0.0.1",0,limit=2048)
    async with server:
        port=server.sockets[0].getsockname()[1]
        reader,writer=await asyncio.open_connection("127.0.0.1",port)
        async def rpc(i,method,params):
            writer.write(json.dumps(dict(id=i,method=method,params=params)).encode()+b"\n")
            await writer.drain()
            result=json.loads(await asyncio.wait_for(reader.readline(),25))
            assert result["id"]==i,result
            return result
        login=await rpc(1,"login",dict(login=address+".test",**{"pass":password}))
        wire=login["result"]["job"]
        job_id,job=pool.issued
        assert wire["job_id"]==job_id and job.height==start["count"]
        nonce=bytes.fromhex("01000000")
        candidate=job.candidate(nonce)
        pow_hash=await asyncio.to_thread(monerod,"calc_pow",dict(major_version=candidate[0],
            height=job.height,block_blob=candidate.hex(),seed_hash=job.seed))
        accepted=await rpc(2,"submit",dict(id=login["result"]["id"],job_id=job_id,nonce=nonce.hex(),result=pow_hash))
        assert accepted.get("result",{}).get("status")=="OK",accepted
        count=await asyncio.to_thread(monerod,"get_block_count",{})
        assert count["count"]==start["count"]+1,count
        print("XMRig Stratum share verified and submitted; monerod advanced one regtest block")
        writer.close()
        await writer.wait_closed()
asyncio.run(main())
