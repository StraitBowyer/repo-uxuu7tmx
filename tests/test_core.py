import struct
from pathlib import Path

import pytest

from aep_downgrader import (
    DowngradeError,
    downgrade_bytes,
    downgrade_file,
    read_info,
)
from aep_downgrader.versions import version_for_year


def build_rifx(form: bytes, version_byte: int, head_at_expected: bool = True) -> bytes:
    """Build a minimal but structurally valid RIFX AE file."""
    head_data = bytearray(20)
    head_data[0] = 0x00
    head_data[1] = version_byte
    head_chunk = b"head" + struct.pack(">I", len(head_data)) + bytes(head_data)

    svap = b"svap" + struct.pack(">I", 4) + b"\x0b\x00\x06\xeb"

    if head_at_expected:
        body = svap + head_chunk
    else:
        # Insert an extra chunk before head so it is not at 0x18.
        extra = b"xtra" + struct.pack(">I", 6) + b"\x00" * 6  # padded to even
        body = svap + extra + head_chunk

    payload = form + body
    return b"RIFX" + struct.pack(">I", len(payload)) + payload


def test_read_info_aep():
    data = build_rifx(b"Egg!", 0x5E)  # AE 2023
    info = read_info("mem.aep", data=data)
    assert info.file_kind == "aep"
    assert info.version_byte == 0x5E
    assert info.version.year == 2023


def test_read_info_ffx():
    data = build_rifx(b"FaFX", 0x60)  # AE 2025
    info = read_info("mem.ffx", data=data)
    assert info.file_kind == "ffx"
    assert info.version.year == 2025


def test_read_info_head_not_at_expected_offset():
    data = build_rifx(b"Egg!", 0x5F, head_at_expected=False)
    info = read_info("mem.aep", data=data)
    assert info.version_byte == 0x5F
    assert info.version.year == 2024


def test_downgrade_changes_only_version_byte():
    data = build_rifx(b"Egg!", 0x60)  # 2025
    target = version_for_year(2019)
    patched, source, changed = downgrade_bytes(data, target)
    assert changed is True
    assert source.version.year == 2025
    # Exactly one byte differs, and it is the version byte set to target.
    diffs = [i for i in range(len(data)) if data[i] != patched[i]]
    assert diffs == [source.version_byte_offset]
    assert patched[source.version_byte_offset] == target.byte


def test_downgrade_noop_when_already_lower():
    data = build_rifx(b"Egg!", 0x57)  # 2019
    target = version_for_year(2022)
    patched, _, changed = downgrade_bytes(data, target)
    assert changed is False
    assert patched == data


def test_rejects_non_rifx():
    with pytest.raises(DowngradeError):
        read_info("bad.aep", data=b"NOPE" + b"\x00" * 60)


def test_rejects_too_small():
    with pytest.raises(DowngradeError):
        read_info("bad.aep", data=b"RIFX\x00\x00\x00\x04Egg!")


def test_downgrade_file_writes_output(tmp_path: Path):
    src = tmp_path / "project.aep"
    src.write_bytes(build_rifx(b"Egg!", 0x60))
    result = downgrade_file(src, version_for_year(2020), output_dir=tmp_path)
    assert result.changed is True
    assert result.output_path.name == "project_AE2020.aep"
    out_info = read_info(result.output_path)
    assert out_info.version.year == 2020


def test_downgrade_file_refuses_overwriting_source(tmp_path: Path):
    src = tmp_path / "project.aep"
    src.write_bytes(build_rifx(b"Egg!", 0x60))
    with pytest.raises(DowngradeError):
        downgrade_file(src, version_for_year(2020), output_path=src)


def test_downgrade_file_no_overwrite_without_flag(tmp_path: Path):
    src = tmp_path / "project.aep"
    src.write_bytes(build_rifx(b"Egg!", 0x60))
    out = tmp_path / "out.aep"
    out.write_bytes(b"existing")
    with pytest.raises(DowngradeError):
        downgrade_file(src, version_for_year(2020), output_path=out)
    # With overwrite it succeeds.
    result = downgrade_file(src, version_for_year(2020), output_path=out, overwrite=True)
    assert result.output_path == out
