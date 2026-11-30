# SPDX-License-Identifier: Apache-2.0
import asyncio
import socket
import ssl
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from pathlib import Path
from urllib.parse import urlsplit

import h11

CONNECT_TIMEOUT = 10
REPLY_TIMEOUT = 240
CHUNK_SIZE = 65536
ROUTES = Path("/proc/net/route")
IPV6_ROUTES = Path("/proc/net/ipv6_route")
NAT64 = IPv6Network("64:ff9b::/96")

Address = IPv4Address | IPv6Address
Network = IPv4Network | IPv6Network
Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]


class OutboundError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class Target:
    secure: bool
    host: str
    port: int
    authority: str
    base: str


def target_of(url: str) -> Target:
    parts = urlsplit(url)
    secure = parts.scheme == "https"
    port = parts.port or (443 if secure else 80)
    return Target(secure, parts.hostname or "", port, parts.netloc, parts.path.rstrip("/"))


def networks_of(value: str) -> tuple[tuple[Network, ...], tuple[str, ...]]:
    networks: list[Network] = []
    invalid: list[str] = []
    for item in value.replace(",", " ").split():
        try:
            networks.append(ip_network(item, strict=False))
        except ValueError:
            invalid.append(item)
    return tuple(networks), tuple(invalid)


def connected_networks(routes: str, ipv6_routes: str) -> list[Network]:
    found: list[Network] = []
    for line in routes.splitlines()[1:]:
        fields = line.split()
        try:
            destination, gateway, mask = (
                socket.ntohl(int(fields[index], 16)) for index in (1, 2, 7)
            )
        except (IndexError, ValueError):
            continue
        if destination and not gateway:
            found.append(
                ip_network(f"{IPv4Address(destination)}/{IPv4Address(mask)}", strict=False)
            )
    for line in ipv6_routes.splitlines():
        fields = line.split()
        try:
            destination, prefix, nexthop = (int(fields[index], 16) for index in (0, 1, 4))
        except (IndexError, ValueError):
            continue
        if prefix and not nexthop:
            found.append(ip_network(f"{IPv6Address(destination)}/{prefix}", strict=False))
    return found


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError):
        return ""


def inner_addresses(address: Address) -> list[Address]:
    if isinstance(address, IPv4Address):
        return [address]
    if address.ipv4_mapped is not None:
        return [address.ipv4_mapped]
    found: list[Address] = [address]
    if address.sixtofour is not None:
        found.append(address.sixtofour)
    if address.teredo is not None:
        found += address.teredo
    if address in NAT64:
        found.append(IPv4Address(int(address) & 0xFFFFFFFF))
    return found


def always_blocked(address: Address) -> bool:
    return (
        address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
        or address.is_reserved
    )


def refusal(
    address: Address, listed: Sequence[Network], connected: Sequence[Network]
) -> str | None:
    for item in inner_addresses(address):
        if always_blocked(item) or any(item in network for network in connected):
            return (
                f"địa chỉ {address} là địa chỉ loopback, link-local, multicast, địa chỉ dành riêng "
                "hoặc thuộc mạng của các service lõi"
            )
        if not item.is_global and not any(item in network for network in listed):
            return (
                f"địa chỉ {address} thuộc mạng nội bộ. Dải mạng nội bộ phải được khai trong "
                "SAIGONOS_SERVICE_NETWORKS"
            )
    return None


async def resolve(host: str, port: int, timeout: float) -> list[Address]:
    try:
        return [ip_address(host)]
    except ValueError:
        pass
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(timeout):
            found = await loop.getaddrinfo(
                host, port, type=socket.SOCK_STREAM, flags=socket.AI_ADDRCONFIG
            )
    except TimeoutError:
        raise OutboundError(
            504, f"Không phân giải được tên máy {host} sau {timeout:g} giây"
        ) from None
    except OSError:
        found = []
    if not found:
        raise OutboundError(502, f"Không phân giải được tên máy {host}")
    return list(dict.fromkeys(ip_address(info[4][0]) for info in found))


@cache
def client_context() -> ssl.SSLContext:
    return ssl.create_default_context()


async def open_stream(address: Address, target: Target, timeout: float) -> Streams:
    context = client_context() if target.secure else None
    async with asyncio.timeout(timeout):
        return await asyncio.open_connection(
            str(address), target.port, ssl=context, server_hostname=target.host if context else None
        )


NO_REPLY = "service đóng kết nối trước khi trả lời"
CUT_SHORT = "service đóng kết nối trước khi trả lời xong"


class Exchange:
    def __init__(self, streams: Streams, timeout: float) -> None:
        self.reader, self.writer = streams
        self.timeout = timeout
        self.connection = h11.Connection(h11.CLIENT)
        self.ended = False

    async def send(
        self, method: str, path: str, headers: list[tuple[str, str]], body: bytes
    ) -> None:
        data = self.connection.send(h11.Request(method=method, target=path, headers=headers))
        if body:
            data += self.connection.send(h11.Data(data=body))
        data += self.connection.send(h11.EndOfMessage())
        self.writer.write(data)
        async with asyncio.timeout(self.timeout):
            await self.writer.drain()

    async def next_event(self, closed: str) -> h11.Event | type[h11.PAUSED]:
        while True:
            try:
                event = self.connection.next_event()
            except h11.RemoteProtocolError:
                if self.ended:
                    raise h11.RemoteProtocolError(closed) from None
                raise
            if event is not h11.NEED_DATA:
                return event
            async with asyncio.timeout(self.timeout):
                data = await self.reader.read(CHUNK_SIZE)
            self.ended = not data
            self.connection.receive_data(data)

    async def reply(self) -> h11.Response:
        while True:
            event = await self.next_event(NO_REPLY)
            if isinstance(event, h11.Response):
                return event
            if not isinstance(event, h11.InformationalResponse):
                raise h11.RemoteProtocolError(NO_REPLY)

    async def chunks(self) -> AsyncIterator[bytes]:
        while True:
            event = await self.next_event(CUT_SHORT)
            if isinstance(event, h11.EndOfMessage):
                return
            if not isinstance(event, h11.Data):
                raise h11.RemoteProtocolError(CUT_SHORT)
            yield bytes(event.data)

    def close(self, complete: bool) -> None:
        if complete:
            self.writer.close()
        else:
            self.writer.transport.abort()


@dataclass(frozen=True)
class Outbound:
    keys: Mapping[str, str] = field(default_factory=dict, repr=False)
    networks: tuple[Network, ...] = ()
    routes: Path = ROUTES
    ipv6_routes: Path = IPV6_ROUTES
    connect_timeout: float = CONNECT_TIMEOUT
    timeout: float = REPLY_TIMEOUT
    resolver: Callable[[str, int, float], Awaitable[list[Address]]] = resolve
    opener: Callable[[Address, Target, float], Awaitable[Streams]] = open_stream

    def connected(self) -> list[Network]:
        return connected_networks(read_text(self.routes), read_text(self.ipv6_routes))

    async def open(self, target: Target) -> Exchange:
        found = await self.resolver(target.host, target.port, self.connect_timeout)
        connected = self.connected()
        reasons = {address: refusal(address, self.networks, connected) for address in found}
        allowed = [address for address, reason in reasons.items() if reason is None]
        if not allowed:
            raise OutboundError(502, f"Lõi không gọi tới {target.host} vì {reasons[found[0]]}")
        problems = []
        timeouts = 0
        for address in allowed:
            try:
                return Exchange(
                    await self.opener(address, target, self.connect_timeout), self.timeout
                )
            except TimeoutError:
                timeouts += 1
                problems.append(f"{address}: quá {self.connect_timeout:g} giây")
            except ssl.SSLCertVerificationError as error:
                problems.append(f"{address}: chứng chỉ TLS không hợp lệ, {error.verify_message}")
            except OSError as error:
                problems.append(f"{address}: {error.strerror or error}")
        raise OutboundError(
            504 if timeouts == len(allowed) else 502,
            f"Không kết nối được tới {target.host} ({'; '.join(problems)})",
        )
