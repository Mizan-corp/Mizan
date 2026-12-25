"""Webhook egress (SYSTEM-REVIEW R18): a module's webhook address cannot reach inside the network.

A community module names its own webhook address, so the address is hostile. `deliver_due` used to
check the address with one DNS answer and then let `urllib` resolve the name again and follow
redirects, so a name that changed its answer in between (rebinding) or a 3xx to an internal
address reached whatever the server can reach.

These tests run the real delivery (`events.deliver_due`) against local HTTPS servers. A test
resolver and a test network stand in for DNS and the internet (`network()`), so nothing leaves the
machine: `PUBLIC` is a public address that is routed to the receiver, and 127.0.0.1:443 is the
"internal service" a rebound name would reach. The test CA is trusted through SSL_CERT_FILE, which
is how both the old and the new code load trust.
"""
import http.server
import ipaddress
import os
import socket
import ssl
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

import main  # noqa: F401
from app.framework import package as mzm
from tests.test_community_packages import developer, files

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

HOST = "acme.example"            # the manifest's webhooks.url is https://acme.example/mizan
PUBLIC = "93.184.215.14"         # a public address; the test network routes it to the receiver
INTERNAL = "127.0.0.1"           # the internal service a rebound name or a redirect points at


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


# --- certificates ------------------------------------------------------------------------------

def _usage(**on):
    names = ("digital_signature", "content_commitment", "key_encipherment", "data_encipherment",
             "key_agreement", "key_cert_sign", "crl_sign", "encipher_only", "decipher_only")
    return x509.KeyUsage(**{n: on.get(n, False) for n in names})


def _cert(subject, issuer, key, signer, ca: bool, dns: str | None = None, issuer_key=None):
    now = datetime.now(UTC)
    b = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(key.public_key())
         .serial_number(x509.random_serial_number())
         .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False))
    if ca:
        b = b.add_extension(_usage(key_cert_sign=True, crl_sign=True), critical=True)
    else:
        b = (b.add_extension(_usage(digital_signature=True), critical=True)
             .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
             .add_extension(x509.SubjectAlternativeName([x509.DNSName(dns)]), critical=False)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
                            critical=False))
    return b.sign(signer, hashes.SHA256())


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    """One test CA for the module, trusted through SSL_CERT_FILE, and a server certificate per name.
    One CA, not one per test: urllib builds its TLS context once per process and keeps it."""
    folder = tmp_path_factory.mktemp("pki")
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Mizan webhook test CA")])
    ca = _cert(ca_name, ca_name, ca_key, ca_key, ca=True)
    (folder / "ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    with patch.dict(os.environ, {"SSL_CERT_FILE": str(folder / "ca.pem")}):
        os.environ.pop("SSL_CERT_DIR", None)

        def server_cert(dns: str) -> tuple[str, str]:
            cert_path, key_path = folder / f"{dns}.pem", folder / f"{dns}.key"
            if not cert_path.exists():
                key = ec.generate_private_key(ec.SECP256R1())
                cert = _cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, dns)]), ca_name, key, ca_key,
                             ca=False, dns=dns, issuer_key=ca_key)
                cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
                key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
            return str(cert_path), str(key_path)

        yield server_cert


# --- servers and the test network ---------------------------------------------------------------

class Server:
    """A local HTTP(S) server that records what reaches it and answers `status` (and `location`)."""

    def __init__(self, cert: tuple[str, str] | None = None, status: int = 200, location: str | None = None):
        self.requests: list[dict] = []
        self.sni: list[str | None] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                outer.requests.append({"method": self.command, "path": self.path, "host": self.headers.get("Host"),
                                       "body": self.rfile.read(length) if length else b""})
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST = _answer

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer((INTERNAL, 0), Handler)
        if cert:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(*cert)
            ctx.sni_callback = lambda sock, name, c: outer.sni.append(name)
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@contextmanager
def network(answers: dict[str, list[list[str]]], routes: dict[tuple[str, int], int]):
    """DNS answers per name (one list per lookup; the last one repeats) and the only reachable
    (address, port) pairs, each routed to a local port. Anything else is refused: nothing leaves
    the machine."""
    real_getaddrinfo, real_connect = socket.getaddrinfo, socket.create_connection
    seen = {"lookups": [], "connects": []}

    def getaddrinfo(host, port, *args, **kwargs):
        if host not in answers:
            return real_getaddrinfo(host, port, *args, **kwargs)
        seen["lookups"].append(host)
        script = answers[host]
        addresses = script.pop(0) if len(script) > 1 else script[0]
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                 (a, port, 0, 0) if ":" in a else (a, port)) for a in addresses]

    def create_connection(address, timeout=None, source_address=None, **kwargs):
        host, port = address[0], int(address[1])
        try:
            ips = [str(ipaddress.ip_address(host))]
        except ValueError:
            ips = [info[4][0] for info in getaddrinfo(host, port)]
        for ip in ips:
            seen["connects"].append((ip, port))
            if (ip, port) in routes:
                return real_connect((INTERNAL, routes[(ip, port)]), timeout)
        raise ConnectionRefusedError(f"test network: nothing reachable at {ips} port {port}")

    with patch.object(socket, "getaddrinfo", getaddrinfo), patch.object(socket, "create_connection", create_connection):
        yield seen


# --- a workspace with the module installed -------------------------------------------------------

@pytest.fixture
async def workspace(monkeypatch):
    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.community import events, service
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant

    monkeypatch.setattr(events, "deliver_soon", lambda ids: None)  # each test delivers explicitly
    key, cert = developer()
    pkg = mzm.verify(mzm.build(files(), key, cert))
    tid = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add(Tenant(id=tid, name=f"Egress {tid.hex[:6]}", slug=f"egress-{tid.hex[:8]}", status="active"))
        await db.commit()
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, tid)
        await service.install(db, pkg, None, approved_scopes=pkg.manifest["scopes"])
        await db.commit()
    current_tenant_id.set(None)
    try:
        yield tid
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
            await db.commit()


async def deliver(tid):
    """Publish one sale.confirmed for the workspace, run the delivery, return the delivery row."""
    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.community import events
    from app.platform.community.models import WebhookDelivery
    from app.platform.tenancy.context import bind_tenant, current_tenant_id

    async with AsyncSessionLocal() as db:
        await bind_tenant(db, tid)
        ids = await events.publish(db, "sale.confirmed", {"id": "s1"})
        await db.commit()
    current_tenant_id.set(None)
    assert len(ids) == 1
    await events.deliver_due(ids=ids)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        return await db.get(WebhookDelivery, ids[0])


# --- the delivery --------------------------------------------------------------------------------

async def test_a_rebound_name_still_reaches_only_the_validated_address(workspace, pki):
    receiver, internal = Server(pki(HOST)), Server(pki(HOST))
    try:
        # The first answer is public; every later lookup says 127.0.0.1.
        with network({HOST: [[PUBLIC], [INTERNAL]]},
                     {(PUBLIC, 443): receiver.port, (INTERNAL, 443): internal.port}) as seen:
            d = await deliver(workspace)
        assert internal.requests == [], "the rebound name reached the internal address"
        assert d.status == "delivered" and d.last_status_code == 200
        assert [r["method"] for r in receiver.requests] == ["POST"]
        assert receiver.requests[0]["host"] == HOST and receiver.requests[0]["path"] == "/mizan"
        assert seen["lookups"] == [HOST], "the name must be resolved exactly once per delivery"
    finally:
        receiver.close()
        internal.close()


async def test_a_redirect_to_an_internal_address_is_not_followed(workspace, pki):
    internal = Server()  # plain HTTP, like a metadata endpoint
    receiver = Server(pki(HOST), status=302, location=f"http://{INTERNAL}:{internal.port}/latest/meta-data/")
    try:
        with network({HOST: [[PUBLIC]]}, {(PUBLIC, 443): receiver.port, (INTERNAL, internal.port): internal.port}):
            d = await deliver(workspace)
        assert internal.requests == [], "the redirect was followed"
        assert d.status == "pending" and d.last_status_code == 302
        assert "Redirects are not followed" in (d.last_error or "")
    finally:
        receiver.close()
        internal.close()


async def test_the_certificate_is_checked_against_the_name_not_the_address(workspace, pki):
    good = Server(pki(HOST))
    wrong = Server(pki("other.example"))  # a valid certificate, for another name
    try:
        with network({HOST: [[PUBLIC]]}, {(PUBLIC, 443): good.port}):
            d = await deliver(workspace)
        assert d.status == "delivered" and good.sni == [HOST]

        with network({HOST: [[PUBLIC]]}, {(PUBLIC, 443): wrong.port}):
            d = await deliver(workspace)
        assert d.status == "pending" and d.last_status_code is None
        assert "certificate" in (d.last_error or "").lower() and wrong.requests == []
    finally:
        good.close()
        wrong.close()


async def test_an_unreachable_address_falls_back_to_the_next_validated_one(workspace, pki):
    receiver = Server(pki(HOST))
    try:
        with network({HOST: [["93.184.215.200", PUBLIC]]}, {(PUBLIC, 443): receiver.port}) as seen:
            d = await deliver(workspace)
        assert d.status == "delivered"
        assert seen["connects"] == [("93.184.215.200", 443), (PUBLIC, 443)]
    finally:
        receiver.close()


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.1.2.3", "172.18.0.5", "192.168.1.20", "169.254.169.254", "0.0.0.0",
    "100.64.0.1", "100.100.100.200",          # shared address space (Alibaba's metadata endpoint)
    "168.63.129.16",                          # Azure's wire server: public, but the host's own
    "224.0.0.1", "255.255.255.255",
    "::1", "::", "fe80::1", "fd00:ec2::254", "ff02::1",
    "::ffff:127.0.0.1", "::ffff:169.254.169.254",          # IPv4-mapped
    "::127.0.0.1",                                         # IPv4-compatible
    "64:ff9b::a9fe:a9fe", "64:ff9b::a00:1",               # NAT64 of 169.254.169.254 and 10.0.0.1
    "2002:a9fe:a9fe::1",                                  # 6to4 of 169.254.169.254
])
def test_non_public_addresses_are_refused(address):
    from app.platform.community.events import safe_url

    with network({HOST: [[address]]}, {}):
        assert not safe_url(f"https://{HOST}/hook"), address
    with network({HOST: [[PUBLIC, address]]}, {}):
        assert not safe_url(f"https://{HOST}/hook"), f"{address} next to a public one"


def test_public_addresses_and_https_only():
    from app.platform.community.events import safe_url

    for address in (PUBLIC, "8.8.8.8", "2606:4700::1111", "::ffff:8.8.8.8", "64:ff9b::808:808"):
        with network({HOST: [[address]]}, {}):
            assert safe_url(f"https://{HOST}/hook"), address
    with network({HOST: [[PUBLIC]]}, {}):
        assert not safe_url(f"http://{HOST}/hook")
        assert not safe_url(f"https://{HOST}:99999/hook")
        assert not safe_url("https:///hook")
