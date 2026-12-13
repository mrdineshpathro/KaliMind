"""OS-support and hardware-probe tests."""

from __future__ import annotations

from kalimind.system.hardware import detect_os, is_supported_kali


def test_detect_os_reads_mocked_kali_release(kali_release) -> None:
    info = detect_os()
    assert info.is_kali is True
    assert info.id == "kali"
    assert info.pretty_name.startswith("Kali Linux")


def test_detect_os_rejects_debian(debian_release) -> None:
    info = detect_os()
    assert info.is_kali is False
    assert is_supported_kali() is False


def test_missing_release_file_is_not_kali(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("KALIMIND_OS_RELEASE_PATH", str(tmp_path / "missing"))
    info = detect_os()
    assert info.is_kali is False
    assert is_supported_kali() is False
