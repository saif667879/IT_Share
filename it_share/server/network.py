"""Network utilities: real LAN Wi-Fi IP detection, free port selection, and Windows Firewall helper."""

from __future__ import annotations

import ipaddress
import socket
import subprocess
import sys
from dataclasses import dataclass
from typing import Iterable

import ifaddr

from it_share.config import DEFAULT_PORT, PORT_SEARCH_RANGE

VIRTUAL_ADAPTER_KEYWORDS = (
    "wsl",
    "vmware",
    "vmnet",
    "hyper-v",
    "vethernet",
    "virtualbox",
    "vbox",
    "virtual",
    "docker",
    "br-",
    "veth",
    "tailscale",
    "zerotier",
    "hamachi",
    "wireguard",
    "wg",
    "tun",
    "tap",
    "utun",
    "loopback",
    "npcap",
    "nordlynx",
    "teredo",
    "isatap",
    "bluetooth",
)

WIFI_KEYWORDS = (
    "wi-fi",
    "wifi",
    "wlan",
    "wireless",
    "airport",
    "wlp",
    "wlx",
)

ETHERNET_KEYWORDS = (
    "ethernet",
    "eth",
    "enp",
    "eno",
    "lan",
)


@dataclass(frozen=True)
class NetworkInterfaceCandidate:
    ip: str
    adapter_name: str
    score: int


@dataclass(frozen=True)
class FirewallStatus:
    is_windows: bool
    firewall_enabled: bool
    rule_present: bool
    message_ar: str
    fix_command: str


def _is_virtual_adapter(name: str) -> bool:
    lower = name.lower()
    return any(keyword in lower for keyword in VIRTUAL_ADAPTER_KEYWORDS)


def _score_candidate(ip_str: str, adapter_name: str) -> int | None:
    """Return a priority score for an IPv4 address, or None if unusable."""
    try:
        ip_obj = ipaddress.IPv4Address(ip_str)
    except ValueError:
        return None

    if ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        return None

    if _is_virtual_adapter(adapter_name):
        return None

    score = 0
    lower = adapter_name.lower()

    # Prefer Wi-Fi adapters first, then Ethernet
    if any(k in lower for k in WIFI_KEYWORDS):
        score += 100
    elif any(k in lower for k in ETHERNET_KEYWORDS):
        score += 60
    else:
        score += 30

    # Prefer common home/office LAN ranges
    if ip_obj.is_private:
        score += 50
        if ip_str.startswith("192.168."):
            score += 30
        elif ip_str.startswith("10."):
            score += 20
        elif ip_str.startswith("172."):
            score += 10

    return score


def list_candidate_lan_ips(adapters: Iterable[ifaddr.Adapter] | None = None) -> list[NetworkInterfaceCandidate]:
    """Return ranked physical LAN IPv4 candidates (highest priority first)."""
    if adapters is None:
        try:
            adapters = ifaddr.get_adapters()
        except Exception:
            adapters = []

    candidates: list[NetworkInterfaceCandidate] = []
    seen_ips: set[str] = set()

    for adapter in adapters:
        label = f"{adapter.nice_name or ''} {adapter.name or ''}".strip()
        for ip_info in adapter.ips:
            if not ip_info.is_IPv4:
                continue
            ip_str = str(ip_info.ip)
            if ip_str in seen_ips:
                continue
            score = _score_candidate(ip_str, label)
            if score is not None:
                seen_ips.add(ip_str)
                candidates.append(
                    NetworkInterfaceCandidate(
                        ip=ip_str,
                        adapter_name=adapter.nice_name or adapter.name or ip_str,
                        score=score,
                    )
                )

    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates


def _probe_outbound_ip() -> str | None:
    """Fallback LAN IP probe using OS routing table (no packets transmitted)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        ip_str = sock.getsockname()[0]
        ip_obj = ipaddress.IPv4Address(ip_str)
        if not ip_obj.is_loopback and not ip_obj.is_link_local:
            return ip_str
    except OSError:
        return None
    finally:
        sock.close()
    return None


def get_local_lan_ip(adapters: Iterable[ifaddr.Adapter] | None = None) -> str:
    """Detect the best real local Wi-Fi / LAN IPv4 address."""
    candidates = list_candidate_lan_ips(adapters=adapters)
    if candidates:
        return candidates[0].ip

    probed = _probe_outbound_ip()
    if probed:
        return probed

    return "127.0.0.1"


def find_free_port(
    start_port: int = DEFAULT_PORT,
    max_tries: int = PORT_SEARCH_RANGE,
    host: str = "0.0.0.0",
) -> int:
    """Find an available TCP port starting at start_port."""
    for port in range(start_port, start_port + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue

    # Fall back to OS-assigned ephemeral port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def check_windows_firewall_status(port: int) -> FirewallStatus:
    """Inspect Windows Firewall status and return a clear Arabic guidance message."""
    fix_cmd = (
        f'netsh advfirewall firewall add rule name="IT Share (TCP {port})" '
        f'dir=in action=allow protocol=TCP localport={port} profile=private,domain'
    )

    if sys.platform != "win32":
        return FirewallStatus(
            is_windows=False,
            firewall_enabled=False,
            rule_present=True,
            message_ar="الخادم يعمل على الشبكة المحلية وجاهز لاستقبال الاتصال من الهواتف.",
            fix_command=fix_cmd,
        )

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    firewall_enabled = True
    rule_present = False

    try:
        profile_out = subprocess.run(
            ["netsh", "advfirewall", "show", "currentprofile", "state"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=creationflags,
        )
        stdout_lower = (profile_out.stdout or "").lower()
        if "off" in stdout_lower and "on" not in stdout_lower:
            firewall_enabled = False
    except Exception:
        pass

    try:
        rule_out = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name=IT Share (TCP {port})"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=creationflags,
        )
        if rule_out.returncode == 0 and str(port) in (rule_out.stdout or ""):
            rule_present = True
    except Exception:
        pass

    if not firewall_enabled or rule_present:
        msg = f"جدار حماية Windows مهيّأ بشكل سليم للمنفذ {port}."
    else:
        msg = (
            f"إذا تعذر فتح الرابط من الهاتف، تأكد من اتصال الجهازين بنفس شبكة Wi-Fi "
            f"والسماح لتطبيق IT Share عبر جدار حماية Windows (المنفذ {port})."
        )

    return FirewallStatus(
        is_windows=True,
        firewall_enabled=firewall_enabled,
        rule_present=rule_present,
        message_ar=msg,
        fix_command=fix_cmd,
    )


def open_windows_firewall_port(port: int) -> bool:
    """Request UAC elevation on Windows to add an inbound LAN rule for IT Share."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        params = (
            f'advfirewall firewall add rule name="IT Share (TCP {port})" '
            f'dir=in action=allow protocol=TCP localport={port} profile=private,domain'
        )
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", "netsh.exe", params, None, 0)
        return int(ret) > 32
    except Exception:
        return False
