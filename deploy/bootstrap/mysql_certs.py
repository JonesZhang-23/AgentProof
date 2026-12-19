"""Provision a private CA and an RFC 5280 server certificate for the Compose network."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def build(name, public_key, issuer, date):
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(date - timedelta(days=1))
        .not_valid_after(date + timedelta(days=1825))
    )


def main():
    public = Path("/tls/agentproof-ca.pem")
    private = Path("/private-tls")
    if public.exists() and all(
        (private / name).exists() for name in ("server.pem", "server.key")
    ):
        return
    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(65537, 3072)
    server_key = rsa.generate_private_key(65537, 2048)
    ca_name = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "AgentProof local MySQL CA")]
    )
    server_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "mysql")])
    identifier = x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key())
    ca = (
        build(ca_name, ca_key.public_key(), ca_name, now)
        .add_extension(identifier, False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    server = (
        build(server_name, server_key.public_key(), ca_name, now)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(identifier),
            False,
        )
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("mysql")]), False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(ca_key, hashes.SHA256())
    )
    os.umask(0o077)
    (private / "server.key").write_bytes(
        server_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    (private / "server.pem").write_bytes(
        server.public_bytes(serialization.Encoding.PEM)
    )
    public.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    public.chmod(0o644)


if __name__ == "__main__":
    main()
