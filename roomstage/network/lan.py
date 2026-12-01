"""LAN interface discovery, QR code generation, and mDNS (.local) service publishing."""

from __future__ import annotations

import base64
import io
import ipaddress
import logging
import socket
from dataclasses import asdict, dataclass
from typing import List, Optional

import ifaddr
import qrcode

logger = logging.getLogger(__name__)


@dataclass
class LanInterfaceInfo:
    name: str
    ip: str
    prefix_len: int
    is_preferred: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _is_virtual_adapter(name: str) -> bool:
    low = name.lower()
    bad = ("vethernet", "wsl", "hyper-v", "vmware", "virtualbox", "loopback", "tailscale", "zerotier", "clash", "mihomo", "wintun", "sing-box", "tun", "tap")
    return any(k in low for k in bad)


def _detect_primary_route_ip() -> Optional[str]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.1.1", 80))
            return s.getsockname()[0]
    except Exception:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                return s.getsockname()[0]
        except Exception:
            return None


def list_lan_interfaces() -> List[LanInterfaceInfo]:
    """Enumerate private LAN IPv4 interfaces, prioritizing the active Wi-Fi/Ethernet NIC."""
    primary = _detect_primary_route_ip()
    found: List[LanInterfaceInfo] = []

    for adapter in ifaddr.get_adapters():
        aname = str(adapter.nice_name or adapter.name)
        for ip_obj in adapter.ips:
            if not isinstance(ip_obj.ip, str):
                continue
            try:
                addr = ipaddress.IPv4Address(ip_obj.ip)
            except ValueError:
                continue
            if addr.is_loopback or addr.is_link_local or not addr.is_private:
                continue
            # Exclude RFC 2544 benchmark / proxy fake-IP TUN ranges (e.g., 198.18.0.0/15)
            if addr in ipaddress.IPv4Network("198.18.0.0/15"):
                continue
            found.append(
                LanInterfaceInfo(
                    name=aname,
                    ip=str(addr),
                    prefix_len=int(ip_obj.network_prefix),
                    is_preferred=(str(addr) == primary and not _is_virtual_adapter(aname)),
                )
            )

    found.sort(
        key=lambda x: (
            0 if x.is_preferred else 1,
            1 if _is_virtual_adapter(x.name) else 0,
            0 if x.ip.startswith("192.168.") else 1,
            x.ip,
        )
    )
    if found and not any(x.is_preferred for x in found):
        found[0].is_preferred = True
    return found


def make_qr_data_url(url: str) -> str:
    """Render a high-contrast PNG QR code encoded as a data:image/png;base64 URL."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


class MdnsPublisher:
    """Publishes <hostname>.local on the selected LAN IPv4 asynchronously (never blocks startup)."""

    def __init__(self) -> None:
        self._zc = None
        self._info = None
        self._stop_flag = False

    def start(self, hostname: str, ip: str, port: int) -> bool:
        import threading

        self.stop()
        self._stop_flag = False

        def _worker() -> None:
            try:
                from zeroconf import ServiceInfo, Zeroconf

                if self._stop_flag:
                    return
                zc = Zeroconf(interfaces=[ip])
                info = ServiceInfo(
                    type_="_https._tcp.local.",
                    name=f"{hostname}._https._tcp.local.",
                    addresses=[socket.inet_aton(ip)],
                    port=int(port),
                    properties={"app": "RoomStage Lite"},
                    server=f"{hostname}.local.",
                )
                zc.register_service(info, allow_name_change=True)
                if self._stop_flag:
                    zc.unregister_service(info)
                    zc.close()
                    return
                self._zc = zc
                self._info = info
                logger.info("mDNS published: https://%s.local:%d -> %s", hostname, port, ip)
            except Exception as exc:
                logger.debug("mDNS publish skipped: %s", exc)

        threading.Thread(target=_worker, name="RoomStage Lite-mDNS", daemon=True).start()
        return True

    def stop(self) -> None:
        self._stop_flag = True
        zc, info = self._zc, self._info
        self._zc = None
        self._info = None
        if zc is not None:
            try:
                if info is not None:
                    zc.unregister_service(info)
                zc.close()
            except Exception:
                pass
