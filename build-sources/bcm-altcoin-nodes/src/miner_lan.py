"""Forward a mining port from the configured private LAN."""

import asyncio
import fcntl
from ipaddress import IPv4Address, IPv4Network
import os
from pathlib import Path
import signal
from socket import AF_INET, SOCK_DGRAM, inet_ntoa, socket
from struct import pack
import tempfile

from app import PROFILE


PORT = PROFILE["miner_port"]
PRIVATE_NETWORKS = tuple(IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def lan_settings(host, subnet):
    address, network = IPv4Address(host), IPv4Network(subnet)
    if address not in network or not any(network.subnet_of(private) for private in PRIVATE_NETWORKS):
        raise ValueError("LAN mining requires a private bind address inside the allowed subnet.")
    return str(address), network


def default_lan():
    routes = (line.split() for line in Path("/proc/net/route").read_text().splitlines()[1:])
    defaults = [row for row in routes if len(row) >= 8 and row[1] == row[7] == "00000000" and int(row[3], 16) & 1]
    if not defaults:
        raise ValueError("No IPv4 default route.")
    interface = min(defaults, key=lambda row: int(row[6]))[0].encode()
    request = pack("256s", interface)
    with socket(AF_INET, SOCK_DGRAM) as control:
        host = inet_ntoa(fcntl.ioctl(control, 0x8915, request)[20:24])
        netmask = inet_ntoa(fcntl.ioctl(control, 0x891b, request)[20:24])
    return lan_settings(host, str(IPv4Network((host, netmask), strict=False)))


def record_endpoint(path, address):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="ascii", delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(address)
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


async def copy_stream(reader, writer, idle=120):
    while data := await asyncio.wait_for(reader.read(8192), timeout=idle):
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
                # Allow the CHC server to enforce its authenticated CPU timeout.
                asyncio.create_task(copy_stream(reader, upstream, 1830 if PORT == 3393 else 120)),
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
    endpoint = os.getenv("BCM_LAN_STATUS_FILE")
    status = Path(endpoint) if endpoint else None
    if status:
        status.unlink(missing_ok=True)
    if host or subnet:
        address, network = lan_settings(host, subnet)
    elif os.getenv("BCM_LAN_AUTO") == "1":
        try:
            address, network = default_lan()
        except (OSError, ValueError):
            print("LAN mining disabled: the default interface has no supported private IPv4 subnet.", flush=True)
            await asyncio.Event().wait()
            return
    else:
        print("LAN mining is disabled.", flush=True)
        await asyncio.Event().wait()
        return
    relay = MinerRelay(network)
    server = await asyncio.start_server(relay.handle, address, PORT, family=AF_INET, backlog=16)
    stopping = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig, stopping.set)
    async with server:
        if status:
            record_endpoint(status, address)
        print("LAN mining listener is active.", flush=True)
        try:
            await stopping.wait()
        finally:
            if status:
                status.unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main())
