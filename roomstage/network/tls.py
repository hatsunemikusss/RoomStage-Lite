"""Automatic local self-signed Root CA & LAN HTTPS certificate generator using cryptography.

Provides a secure context (https:// + wss://) on LAN IPv4 and .local hostnames so mobile
browsers unlock AudioWorklet precision scheduling and getUserMedia (phone reference mic).
"""

from __future__ import annotations

import datetime
import ipaddress
import json
from pathlib import Path
from typing import Iterable, Tuple

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from roomstage.config import get_app_data_dir


def ensure_lan_certificates(
    lan_ips: Iterable[str],
    mdns_hostname: str = "roomstage",
    cert_dir: Path | None = None,
) -> Tuple[Path, Path, Path]:
    """Ensure local Root CA and SAN-matched server cert/key exist. Returns (ca_crt, server_crt, server_key)."""
    out_dir = cert_dir or (get_app_data_dir() / "certs")
    out_dir.mkdir(parents=True, exist_ok=True)

    ca_key_path = out_dir / "roomstage-ca.key"
    ca_crt_path = out_dir / "roomstage-ca.crt"
    srv_key_path = out_dir / "server.key"
    srv_crt_path = out_dir / "server.crt"
    meta_path = out_dir / "san_meta.json"

    now = datetime.datetime.now(datetime.timezone.utc)

    # 1. Load or generate persistent local Root CA
    if ca_key_path.exists() and ca_crt_path.exists():
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        ca_cert = x509.load_pem_x509_certificate(ca_crt_path.read_bytes())
    else:
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ca_name = x509.Name(
            [
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "RoomStage Lite Local Audio"),
                x509.NameAttribute(NameOID.COMMON_NAME, "RoomStage Lite Local LAN Root CA"),
            ]
        )
        ca_cert = (
            x509.CertificateBuilder()
            .subject_name(ca_name)
            .issuer_name(ca_name)
            .public_key(ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .sign(ca_key, hashes.SHA256())
        )
        ca_key_path.write_bytes(
            ca_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.TraditionalOpenSSL,
                serialization.NoEncryption(),
            )
        )
        ca_crt_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))

    # 2. Check if existing server cert already covers current LAN IPs & hostname
    ips_sorted = sorted(set(["127.0.0.1", *[ip for ip in lan_ips if ip]]))
    dns_sorted = sorted(set(["localhost", f"{mdns_hostname}.local"]))
    want_meta = {"ips": ips_sorted, "dns": dns_sorted}

    if srv_key_path.exists() and srv_crt_path.exists() and meta_path.exists():
        try:
            old_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if old_meta == want_meta:
                return ca_crt_path, srv_crt_path, srv_key_path
        except Exception:
            pass

    # 3. Generate server certificate signed by our local Root CA
    srv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    san_entries = [x509.DNSName(d) for d in dns_sorted]
    for ip_str in ips_sorted:
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_str)))
        except ValueError:
            pass

    srv_name = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "RoomStage Lite Local Audio"),
            x509.NameAttribute(NameOID.COMMON_NAME, ips_sorted[0] if ips_sorted else "localhost"),
        ]
    )
    srv_cert = (
        x509.CertificateBuilder()
        .subject_name(srv_name)
        .issuer_name(ca_cert.subject)
        .public_key(srv_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=820))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    srv_key_path.write_bytes(
        srv_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    srv_crt_path.write_bytes(srv_cert.public_bytes(serialization.Encoding.PEM))
    meta_path.write_text(json.dumps(want_meta, indent=2), encoding="utf-8")
    return ca_crt_path, srv_crt_path, srv_key_path
