# SPDX-License-Identifier: Apache-2.0
import asyncio
import datetime
import socket
import ssl
import time
from ipaddress import IPv4Address, ip_address, ip_network

import h11
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from saigonos_core import outbound
from saigonos_core.outbound import (
    CUT_SHORT,
    NO_REPLY,
    Exchange,
    Outbound,
    OutboundError,
    Target,
    connected_networks,
    networks_of,
    open_stream,
    refusal,
    resolve,
    target_of,
)

ROUTES = """\
Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT
eth0\t00000000\t010012AC\t0003\t0\t0\t0\t00000000\t0\t0\t0
eth0\t000012AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0
eth1\t000013AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0
eth2\t0010A8C0\t00000000\t0001\t0\t0\t0\t00F0FFFF\t0\t0\t0
dong-hong
"""
IPV6_ROUTES = """\
fd0000000000000000000000000000ab 40 00000000000000000000000000000000 00 \
00000000000000000000000000000000 00000100 00000001 00000000 00000001 eth0
fe800000000000000000000000000000 40 00000000000000000000000000000000 00 \
00000000000000000000000000000000 00000100 00000001 00000000 00000001 eth0
00000000000000000000000000000000 00 00000000000000000000000000000000 00 \
fd000000000000000000000000000001 00000400 00000001 00000000 00000003 eth0
khong-du-cot
"""
CONNECTED = [
    ip_network("172.18.0.0/16"),
    ip_network("172.19.0.0/16"),
    ip_network("192.168.16.0/20"),
    ip_network("fd00::/64"),
    ip_network("fe80::/64"),
]
PUBLIC = "93.184.216.34"
HOST = "ai.example.com"
TARGET = Target(False, HOST, 80, HOST, "/api/v1")
INTERNAL = "thuộc mạng nội bộ. Dải mạng nội bộ phải được khai trong SAIGONOS_SERVICE_NETWORKS"
CORE = (
    "là địa chỉ loopback, link-local, multicast, địa chỉ dành riêng "
    "hoặc thuộc mạng của các service lõi"
)
REASONS = {"public": None, "internal": INTERNAL, "core": CORE}


def test_target_keeps_host_port_and_base_path_of_service():
    assert target_of("https://ai.example.com/api/v1/") == Target(True, HOST, 443, HOST, "/api/v1")
    assert target_of("http://192.168.1.50:11434") == Target(
        False, "192.168.1.50", 11434, "192.168.1.50:11434", ""
    )
    assert target_of("https://[2001:db8::5]:8443/v1") == Target(
        True, "2001:db8::5", 8443, "[2001:db8::5]:8443", "/v1"
    )


def test_listed_networks_are_split_by_comma_or_space_and_bad_values_are_kept_apart():
    networks, invalid = networks_of(
        " 192.168.1.0/24, 10.0.5.7 2001:db8::/32,,khong-phai, 10.0.0.0/33"
    )

    assert networks == (
        ip_network("192.168.1.0/24"),
        ip_network("10.0.5.7/32"),
        ip_network("2001:db8::/32"),
    )
    assert invalid == ("khong-phai", "10.0.0.0/33")
    assert networks_of("") == ((), ())


def test_connected_networks_come_from_routes_without_gateway():
    assert connected_networks(ROUTES, IPV6_ROUTES) == CONNECTED
    assert connected_networks("", "") == []


@pytest.mark.parametrize(
    ("address", "reason"),
    [
        (PUBLIC, "public"),
        ("2606:4700:4700::1111", "public"),
        ("::ffff:93.184.216.34", "public"),
        ("10.0.0.5", "internal"),
        ("192.168.1.50", "internal"),
        ("100.64.0.1", "internal"),
        ("fc00::1", "internal"),
        ("::ffff:10.0.0.5", "internal"),
        ("2002:a00:5::1", "internal"),
        ("127.0.0.1", "core"),
        ("::ffff:127.0.0.1", "core"),
        ("::1", "core"),
        ("169.254.169.254", "core"),
        ("64:ff9b::a9fe:a9fe", "core"),
        ("fe80::1", "core"),
        ("0.0.0.0", "core"),
        ("224.0.0.1", "core"),
        ("240.0.0.1", "core"),
        ("172.18.0.9", "core"),
    ],
)
def test_only_public_addresses_pass_without_listing(address, reason):
    found = refusal(ip_address(address), (), CONNECTED)

    expected = REASONS[reason]
    assert found == (None if expected is None else f"địa chỉ {address} {expected}")


def test_listed_network_opens_internal_address_but_not_loopback_or_networks_of_core():
    listed = (ip_network("10.0.0.0/24"), ip_network("127.0.0.0/8"), ip_network("172.16.0.0/12"))

    assert refusal(ip_address("10.0.0.5"), listed, CONNECTED) is None
    assert refusal(ip_address("10.0.1.5"), listed, CONNECTED) is not None
    assert refusal(ip_address("127.0.0.1"), listed, CONNECTED) is not None
    assert refusal(ip_address("172.18.0.9"), listed, CONNECTED) is not None
    assert refusal(ip_address("172.20.0.9"), listed, CONNECTED) is None


def test_address_in_url_is_used_without_asking_dns(monkeypatch):
    def refuse(*args, **options):
        raise AssertionError("không được hỏi DNS")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    assert asyncio.run(resolve("2001:db8::5", 443, 1)) == [ip_address("2001:db8::5")]


def test_name_resolves_to_each_address_once_with_tcp_and_configured_families(monkeypatch):
    asked = []

    def lookup(host, port, family=0, type=0, proto=0, flags=0):
        asked.append((host, port, type, flags))
        tcp = (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC, port))
        ipv6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:4700::1", port, 0, 0))
        return [tcp, tcp, ipv6]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)

    found = asyncio.run(resolve(HOST, 443, 1))

    assert found == [ip_address(PUBLIC), ip_address("2606:4700::1")]
    assert asked == [(HOST, 443, socket.SOCK_STREAM, socket.AI_ADDRCONFIG)]


@pytest.mark.parametrize(
    "answer", [socket.gaierror(socket.EAI_NONAME, "Name or service not known"), []]
)
def test_name_without_address_is_refused_as_bad_gateway(monkeypatch, answer):
    def lookup(*args, **options):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(socket, "getaddrinfo", lookup)

    with pytest.raises(OutboundError) as error:
        asyncio.run(resolve(HOST, 443, 1))

    assert (error.value.status, error.value.detail) == (502, f"Không phân giải được tên máy {HOST}")


def test_slow_dns_is_reported_as_gateway_timeout(monkeypatch):
    def lookup(*args, **options):
        time.sleep(0.3)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", lookup)

    with pytest.raises(OutboundError) as error:
        asyncio.run(resolve(HOST, 443, 0.05))

    assert (error.value.status, error.value.detail) == (
        504,
        f"Không phân giải được tên máy {HOST} sau 0.05 giây",
    )


class FakeTransport:
    def __init__(self):
        self.ended = None

    def abort(self):
        self.ended = "abort"


class FakeWriter:
    def __init__(self):
        self.transport = FakeTransport()

    def close(self):
        self.transport.ended = "close"


class FakeNetwork:
    def __init__(self, answers, failures=None):
        self.answers = [ip_address(answer) for answer in answers]
        self.failures = failures or {}
        self.opened = []

    async def resolve(self, host, port, timeout):
        return self.answers

    async def open(self, address, target, timeout):
        self.opened.append(str(address))
        failure = self.failures.get(str(address))
        if failure is not None:
            raise failure
        return None, FakeWriter()


def outbound_for(network, tmp_path, **options):
    routes = tmp_path / "route"
    routes.write_text(ROUTES, encoding="ascii")
    return Outbound(
        networks=options.pop("networks", ()),
        routes=routes,
        ipv6_routes=tmp_path / "khong-co",
        resolver=network.resolve,
        opener=network.open,
        **options,
    )


def opened(outbound_service):
    async def main():
        exchange = await outbound_service.open(TARGET)
        exchange.close(False)

    asyncio.run(main())


def refused(outbound_service):
    with pytest.raises(OutboundError) as error:
        opened(outbound_service)
    return error.value.status, error.value.detail


def test_service_is_called_only_at_addresses_that_pass(tmp_path):
    network = FakeNetwork(["10.0.0.5", "172.18.0.9", PUBLIC])

    opened(outbound_for(network, tmp_path))

    assert network.opened == [PUBLIC]


def test_service_whose_addresses_are_all_internal_is_not_called(tmp_path):
    network = FakeNetwork(["10.0.0.5"])

    assert refused(outbound_for(network, tmp_path)) == (
        502,
        f"Lõi không gọi tới {HOST} vì địa chỉ 10.0.0.5 {INTERNAL}",
    )
    assert network.opened == []


def test_networks_of_core_stay_closed_even_when_listed(tmp_path):
    network = FakeNetwork(["172.18.0.9"])
    service = outbound_for(network, tmp_path, networks=(ip_network("172.16.0.0/12"),))

    assert refused(service) == (502, f"Lõi không gọi tới {HOST} vì địa chỉ 172.18.0.9 {CORE}")
    assert network.opened == []


def test_listed_network_lets_service_in_local_network_be_called(tmp_path):
    network = FakeNetwork(["192.168.1.50"])

    opened(outbound_for(network, tmp_path, networks=(ip_network("192.168.1.50/32"),)))

    assert network.opened == ["192.168.1.50"]


def test_next_address_is_tried_after_one_fails(tmp_path):
    network = FakeNetwork(
        [PUBLIC, "93.184.216.35"], {PUBLIC: ConnectionRefusedError(111, "Từ chối")}
    )

    opened(outbound_for(network, tmp_path))

    assert network.opened == [PUBLIC, "93.184.216.35"]


def test_every_address_timing_out_is_gateway_timeout(tmp_path):
    network = FakeNetwork(
        [PUBLIC, "93.184.216.35"], dict.fromkeys([PUBLIC, "93.184.216.35"], TimeoutError())
    )

    assert refused(outbound_for(network, tmp_path, connect_timeout=3)) == (
        504,
        f"Không kết nối được tới {HOST} ({PUBLIC}: quá 3 giây; 93.184.216.35: quá 3 giây)",
    )


def test_failed_connections_are_bad_gateway_with_reason_of_each_address(tmp_path):
    certificate = ssl.SSLCertVerificationError(1, "certificate verify failed")
    certificate.verify_message = "Hostname mismatch"
    network = FakeNetwork(
        [PUBLIC, "93.184.216.35", "93.184.216.36"],
        {
            PUBLIC: TimeoutError(),
            "93.184.216.35": certificate,
            "93.184.216.36": ConnectionRefusedError(111, "Connection refused"),
        },
    )

    assert refused(outbound_for(network, tmp_path, connect_timeout=3)) == (
        502,
        f"Không kết nối được tới {HOST} ({PUBLIC}: quá 3 giây; "
        "93.184.216.35: chứng chỉ TLS không hợp lệ, Hostname mismatch; "
        "93.184.216.36: Connection refused)",
    )


def usage(**allowed):
    names = ["digital_signature", "content_commitment", "key_encipherment", "data_encipherment"]
    names += ["key_agreement", "key_cert_sign", "crl_sign", "encipher_only", "decipher_only"]
    return x509.KeyUsage(**{name: allowed.get(name, False) for name in names})


def signed(subject, key, issuer, issuer_key, extensions):
    now = datetime.datetime.now(datetime.UTC)
    builder = x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
    builder = builder.public_key(key.public_key()).serial_number(x509.random_serial_number())
    builder = builder.not_valid_before(now - datetime.timedelta(minutes=5))
    builder = builder.not_valid_after(now + datetime.timedelta(hours=1))
    identifier = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
    authority = x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key())
    for extension, critical in [*extensions, (identifier, False), (authority, False)]:
        builder = builder.add_extension(extension, critical=critical)
    return builder.sign(issuer_key, hashes.SHA256())


def certificates_for(name):
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CA thu")])
    ca_extensions = [
        (x509.BasicConstraints(ca=True, path_length=None), True),
        (usage(key_cert_sign=True, crl_sign=True), True),
    ]
    ca = signed(ca_name, ca_key, ca_name, ca_key, ca_extensions)
    leaf_extensions = [
        (x509.SubjectAlternativeName([x509.DNSName(name)]), False),
        (x509.BasicConstraints(ca=False, path_length=None), True),
        (usage(digital_signature=True), True),
        (x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False),
    ]
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    leaf = signed(subject, key, ca_name, ca_key, leaf_extensions)
    secret = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return (
        ca.public_bytes(serialization.Encoding.PEM),
        leaf.public_bytes(serialization.Encoding.PEM),
        secret,
    )


@pytest.fixture
def tls_service(tmp_path, monkeypatch):
    authority, certificate, secret = certificates_for(HOST)
    (tmp_path / "cert.pem").write_bytes(certificate)
    (tmp_path / "key.pem").write_bytes(secret)
    server = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    server.load_cert_chain(tmp_path / "cert.pem", tmp_path / "key.pem")
    client = ssl.create_default_context(cadata=authority.decode())
    monkeypatch.setattr(outbound, "client_context", lambda: client)
    return server


def tls_call(server_context, name):
    async def main():
        greeted = asyncio.Event()

        async def serve(reader, writer):
            writer.write(b"xin chao")
            await writer.drain()
            greeted.set()
            writer.close()

        server = await asyncio.start_server(serve, "127.0.0.1", 0, ssl=server_context)
        port = server.sockets[0].getsockname()[1]
        async with server:
            target = Target(True, name, port, f"{name}:{port}", "")
            reader, writer = await open_stream(IPv4Address("127.0.0.1"), target, 5)
            data = await reader.read(100)
            writer.close()
            return data

    return asyncio.run(main())


def test_tls_connection_checks_certificate_against_host_name_of_url(tls_service):
    assert tls_call(tls_service, HOST) == b"xin chao"


def test_tls_connection_refuses_certificate_of_other_host(tls_service):
    with pytest.raises(ssl.SSLCertVerificationError):
        tls_call(tls_service, "other.example.com")


async def with_service(handler, client, timeout=5):
    async with await asyncio.start_server(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        streams = await asyncio.open_connection("127.0.0.1", port)
        return await client(Exchange(streams, timeout))


async def read_request(reader):
    head = await reader.readuntil(b"\r\n\r\n")
    length = next(
        (
            int(line.split(b":", 1)[1])
            for line in head.split(b"\r\n")
            if line.lower().startswith(b"content-length:")
        ),
        0,
    )
    return head + await reader.readexactly(length)


def test_request_is_sent_with_given_target_headers_and_body():
    received = []

    async def handler(reader, writer):
        received.append(await read_request(reader))
        writer.write(b"HTTP/1.1 204 No Content\r\n\r\n")
        await writer.drain()
        writer.close()

    body = '{"hỏi": "vì sao"}'.encode()

    async def client(exchange):
        headers = [
            ("host", HOST),
            ("content-length", str(len(body))),
            ("Authorization", "Bearer k"),
        ]
        await exchange.send("POST", "/api/v1/chat?stream=1", headers, body)
        reply = await exchange.reply()
        exchange.close(True)
        return reply.status_code

    assert asyncio.run(with_service(handler, client)) == 204
    assert received == [
        b"POST /api/v1/chat?stream=1 HTTP/1.1\r\nhost: ai.example.com\r\n"
        + f"content-length: {len(body)}\r\nAuthorization: Bearer k\r\n\r\n".encode()
        + body
    ]


def test_reply_skips_informational_responses_and_body_arrives_piece_by_piece():
    async def handler(reader, writer):
        await read_request(reader)
        writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\n")
        writer.write(b"transfer-encoding: chunked\r\n\r\n")
        for piece in (b": dang xu ly\n\n", b"data: mot\n\n", b"data: hai\n\n"):
            writer.write(b"%x\r\n%s\r\n" % (len(piece), piece))
            await writer.drain()
            await asked.get()
        writer.write(b"0\r\n\r\n")
        await writer.drain()
        writer.close()

    asked = asyncio.Queue()

    async def client(exchange):
        await exchange.send("GET", "/su-kien", [("host", HOST)], b"")
        reply = await exchange.reply()
        pieces = []
        async for chunk in exchange.chunks():
            pieces.append(chunk)
            asked.put_nowait(True)
        exchange.close(True)
        return reply.status_code, reply.headers, pieces

    status, headers, pieces = asyncio.run(with_service(handler, client))

    assert status == 200
    assert (b"content-type", b"text/event-stream") in headers
    assert pieces == [b": dang xu ly\n\n", b"data: mot\n\n", b"data: hai\n\n"]


def test_body_cut_short_is_a_protocol_error():
    async def handler(reader, writer):
        await read_request(reader)
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 10\r\n\r\nmot ")
        await writer.drain()
        writer.close()

    async def client(exchange):
        await exchange.send("GET", "/", [("host", HOST)], b"")
        await exchange.reply()
        with pytest.raises(h11.RemoteProtocolError, match=f"^{CUT_SHORT}$"):
            async for _ in exchange.chunks():
                pass
        exchange.close(False)

    asyncio.run(with_service(handler, client))


def test_service_closing_without_reply_is_a_protocol_error():
    async def handler(reader, writer):
        await read_request(reader)
        writer.close()

    async def client(exchange):
        await exchange.send("GET", "/", [("host", HOST)], b"")
        with pytest.raises(h11.RemoteProtocolError, match=f"^{NO_REPLY}$"):
            await exchange.reply()
        exchange.close(False)


def test_reply_that_is_not_http_keeps_reason_of_parser():
    async def handler(reader, writer):
        await read_request(reader)
        writer.write(b"khong phai HTTP\r\n\r\n")
        await writer.drain()
        await asyncio.sleep(0.2)
        writer.close()

    async def client(exchange):
        await exchange.send("GET", "/", [("host", HOST)], b"")
        with pytest.raises(h11.RemoteProtocolError) as error:
            await exchange.reply()
        exchange.close(False)
        return str(error.value)

    assert asyncio.run(with_service(handler, client)) != NO_REPLY

    asyncio.run(with_service(handler, client))


def test_silent_service_times_out_while_waiting_for_reply():
    async def handler(reader, writer):
        await read_request(reader)
        await asyncio.sleep(1)
        writer.close()

    async def client(exchange):
        await exchange.send("GET", "/", [("host", HOST)], b"")
        with pytest.raises(TimeoutError):
            await exchange.reply()
        exchange.close(False)

    asyncio.run(with_service(handler, client, timeout=0.05))


@pytest.mark.parametrize("complete", [True, False])
def test_closing_exchange_ends_connection_to_service(complete):
    ended = []

    async def handler(reader, writer):
        await read_request(reader)
        try:
            ended.append(await reader.read(10))
        except ConnectionResetError:
            ended.append("reset")
        writer.close()

    async def client(exchange):
        await exchange.send("GET", "/", [("host", HOST)], b"")
        await asyncio.sleep(0.05)
        exchange.close(complete)
        await asyncio.sleep(0.05)

    asyncio.run(with_service(handler, client))

    assert ended in ([b""], ["reset"])
