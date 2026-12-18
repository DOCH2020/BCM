"""Forward the Chipcoin mining port from one explicitly allowed LAN."""

import asyncio
from ipaddress import IPv4Address, IPv4Network
import os
from socket import AF_INET


PORT = 3393
PRIVATE_NETWORKS = tuple(IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def lan_settings(host, subnet):
    address, network = IPv4Address(host), IPv4Network(subnet)
    if address not in network or not any(network.subnet_of(private) for private in PRIVATE_NETWORKS):
        raise ValueError("Chipcoin requires a private bind address inside the allowed LAN subnet.")
    return str(address), network


async def copy_stream(reader, writer):
    while data := await asyncio.wait_for(reader.read(8192), timeout=120):
        writer.write(data)
        await asyncio.wait_for(writer.drain(), timeout=10)


class MinerRelay:
    def __init__(self, network):
        self.network = network
        self.connections = 0

    async def handle(self, reader, writer):
        upstream = None
        peer = writer.get_extra_info("peername")
        if not peer or IPv4Address(peer[0]) not in self.network or self.connections >= 16:
            writer.close()
            return
        self.connections += 1
        try:
            upstream_reader, upstream = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", PORT), 4)
            pumps = [
                asyncio.create_task(copy_stream(reader, upstream)),
                asyncio.create_task(copy_stream(upstream_reader, writer)),
            ]
            try:
                await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in pumps:
                    task.cancel()
                await asyncio.gather(*pumps, return_exceptions=True)
        except (OSError, TimeoutError):
            pass
        finally:
            self.connections -= 1
            if upstream:
                upstream.close()
            writer.close()


async def main():
    host, subnet = os.getenv("BCM_LAN_HOST"), os.getenv("BCM_LAN_SUBNET")
    if not host and not subnet:
        print("Chipcoin LAN mining is disabled.", flush=True)
        await asyncio.Event().wait()
        return
    address, network = lan_settings(host, subnet)
    relay = MinerRelay(network)
    server = await asyncio.start_server(relay.handle, address, PORT, family=AF_INET, backlog=16)
    print("Chipcoin LAN mining listener is active.", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
