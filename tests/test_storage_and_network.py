"""Unit tests for Arabic-safe storage, path-traversal protection, and LAN IP detection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from it_share.server.network import find_free_port, get_local_lan_ip, list_candidate_lan_ips
from it_share.server.storage import resolve_unique_path, sanitize_filename


@dataclass
class _FakeIP:
    ip: str
    is_IPv4: bool = True


@dataclass
class _FakeAdapter:
    name: str
    nice_name: str
    ips: list[_FakeIP]


def test_arabic_filename_preserved() -> None:
    raw = "تقرير المبيعات ٢٠٢٦ - نهائي.pdf"
    assert sanitize_filename(raw) == raw


def test_path_traversal_blocked(tmp_path: Path) -> None:
    malicious_names = [
        "../../etc/passwd",
        "..\\..\\Windows\\System32\\drivers\\etc\\hosts",
        "/absolute/path/secret.txt",
        "folder/sub/ملف_مهم.docx",
        "bad\x00name.jpg",
        "CON.txt",
    ]
    for raw in malicious_names:
        resolved = resolve_unique_path(tmp_path, raw)
        assert resolved.parent == tmp_path.resolve()
        assert ".." not in resolved.name

    assert sanitize_filename("CON.txt") == "_CON.txt"


def test_duplicate_filename_auto_numbering(tmp_path: Path) -> None:
    first = resolve_unique_path(tmp_path, "صورة.jpg")
    first.write_bytes(b"1")

    second = resolve_unique_path(tmp_path, "صورة.jpg")
    assert second.name == "صورة (1).jpg"
    second.write_bytes(b"2")

    third = resolve_unique_path(tmp_path, "صورة.jpg")
    assert third.name == "صورة (2).jpg"


def test_lan_ip_filters_virtual_adapters_and_prefers_wifi() -> None:
    fake_adapters = [
        _FakeAdapter("lo", "Loopback Pseudo-Interface 1", [_FakeIP("127.0.0.1")]),
        _FakeAdapter("eth_wsl", "vEthernet (WSL)", [_FakeIP("172.24.80.1")]),
        _FakeAdapter("vmnet8", "VMware Network Adapter VMnet8", [_FakeIP("192.168.137.1")]),
        _FakeAdapter("docker0", "DockerNAT", [_FakeIP("10.0.75.1")]),
        _FakeAdapter("eth0", "Ethernet", [_FakeIP("192.168.1.55")]),
        _FakeAdapter("wlan0", "Wi-Fi", [_FakeIP("192.168.1.42")]),
    ]
    ranked = list_candidate_lan_ips(adapters=fake_adapters)
    ips = [c.ip for c in ranked]
    assert "127.0.0.1" not in ips
    assert "172.24.80.1" not in ips
    assert "192.168.137.1" not in ips
    assert "10.0.75.1" not in ips
    assert get_local_lan_ip(adapters=fake_adapters) == "192.168.1.42"


def test_find_free_port_returns_valid_port() -> None:
    port = find_free_port(start_port=18765, host="127.0.0.1")
    assert 1024 <= port <= 65535
