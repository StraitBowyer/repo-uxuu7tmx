"""Core logic to read and downgrade After Effects .aep / .ffx files.

The downgrade is a version-tag patch: only the version byte inside the RIFX
``head`` chunk is rewritten. This is the same mechanism every working AE
downgrader uses. It does NOT convert newer features/effects to older
equivalents, so a project that relies on capabilities missing from the target
version may still fail to open or render incorrectly.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from .versions import (
    AEVersion,
    MIN_TARGET_YEAR,
    closest_version,
    version_for_byte,
)

RIFX_MAGIC = b"RIFX"
AEP_FORM = b"Egg!"          # After Effects project
FFX_FORM = b"FaFX"          # After Effects animation preset
HEAD_CHUNK = b"head"

# In a standard file the head chunk sits at 0x18; its data starts 8 bytes later
# (4-byte id + 4-byte size). The version byte is head_data[1].
HEAD_EXPECTED_OFFSET = 0x18
VERSION_BYTE_IN_HEAD = 1
MIN_FILE_SIZE = 52


class DowngradeError(Exception):
    """Raised for any invalid input or unsupported operation."""


@dataclass
class FileInfo:
    path: Path
    file_kind: str                 # "aep" or "ffx"
    version_byte: int
    version: AEVersion | None      # None if byte is unknown
    version_byte_offset: int       # absolute offset of the version byte in file

    @property
    def display_version(self) -> str:
        if self.version is not None:
            return f"{self.version.label} ({self.version.year})"
        near = closest_version(self.version_byte)
        return f"Unknown 0x{self.version_byte:02x} (near {near.label})"


def _find_head_offset(data: bytes) -> int | None:
    """Return the offset of the 'head' chunk header, or None if not found."""
    if data[HEAD_EXPECTED_OFFSET:HEAD_EXPECTED_OFFSET + 4] == HEAD_CHUNK:
        return HEAD_EXPECTED_OFFSET

    offset = 12  # skip RIFX(4) + size(4) + form(4)
    limit = min(len(data), 4096)
    while offset + 8 <= limit:
        chunk_id = data[offset:offset + 4]
        chunk_size = struct.unpack_from(">I", data, offset + 4)[0]
        if chunk_id == HEAD_CHUNK:
            return offset
        advance = 8 + chunk_size
        if advance % 2:  # RIFX chunks are word-aligned
            advance += 1
        if advance < 8:
            break
        offset += advance
    return None


def read_info(path: str | Path, data: bytes | None = None) -> FileInfo:
    """Parse a .aep/.ffx file and return version information."""
    path = Path(path)
    if data is None:
        data = path.read_bytes()

    if len(data) < MIN_FILE_SIZE:
        raise DowngradeError("Файл слишком мал для .aep/.ffx (нужно минимум 52 байта).")

    if data[:4] != RIFX_MAGIC:
        raise DowngradeError(
            f"Это не RIFX-файл (сигнатура {data[:4]!r}). Нужен корректный .aep или .ffx."
        )

    form = data[8:12]
    if form == FFX_FORM:
        file_kind = "ffx"
    elif form == AEP_FORM:
        file_kind = "aep"
    else:
        # Fall back to the file extension but keep going.
        file_kind = "ffx" if path.suffix.lower() == ".ffx" else "aep"

    head_offset = _find_head_offset(data)
    if head_offset is None:
        raise DowngradeError("Не найден блок 'head' — файл повреждён или не поддерживается.")

    version_byte_offset = head_offset + 8 + VERSION_BYTE_IN_HEAD
    version_byte = data[version_byte_offset]

    return FileInfo(
        path=path,
        file_kind=file_kind,
        version_byte=version_byte,
        version=version_for_byte(version_byte),
        version_byte_offset=version_byte_offset,
    )


@dataclass
class DowngradeResult:
    input_path: Path
    output_path: Path
    source: FileInfo
    target: AEVersion
    changed: bool                  # False if file was already <= target
    warnings: list[str]


def _warnings_for(src_byte: int, target: AEVersion) -> list[str]:
    warnings = [
        "Патчится только метка версии — новые эффекты/выражения/фичи не конвертируются. "
        "Если проект их использует, он может не открыться или отрисоваться неверно в старой версии."
    ]
    src = version_for_byte(src_byte)
    gap = (src.major - target.major) if src else None
    if gap is not None and gap >= 4:
        warnings.append("Большой разрыв версий — обязательно проверьте проект перед работой.")
    return warnings


def downgrade_bytes(data: bytes, target: AEVersion) -> tuple[bytes, FileInfo, bool]:
    """Return (patched_bytes, source_info, changed)."""
    info = read_info(Path("<memory>"), data=data)

    if info.version_byte <= target.byte:
        return data, info, False

    patched = bytearray(data)
    patched[info.version_byte_offset] = target.byte
    return bytes(patched), info, True


def default_output_path(input_path: Path, target: AEVersion, output_dir: Path | None = None) -> Path:
    stem = input_path.stem
    suffix = input_path.suffix
    name = f"{stem}_AE{target.year}{suffix}"
    directory = output_dir if output_dir is not None else input_path.parent
    return directory / name


def downgrade_file(
    input_path: str | Path,
    target: AEVersion,
    output_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    overwrite: bool = False,
) -> DowngradeResult:
    """Downgrade a single .aep/.ffx file. Never overwrites the source in place."""
    input_path = Path(input_path)
    if target.year < MIN_TARGET_YEAR:
        raise DowngradeError(f"Минимальная целевая версия — {MIN_TARGET_YEAR}.")

    data = input_path.read_bytes()
    patched, source, changed = downgrade_bytes(data, target)

    if output_path is not None:
        out = Path(output_path)
    else:
        out = default_output_path(
            input_path, target, Path(output_dir) if output_dir else None
        )

    if out.resolve() == input_path.resolve():
        raise DowngradeError("Выходной файл совпадает с исходным — выберите другое имя/папку.")
    if out.exists() and not overwrite:
        raise DowngradeError(f"Файл уже существует: {out.name} (включите перезапись).")

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(patched)

    return DowngradeResult(
        input_path=input_path,
        output_path=out,
        source=source,
        target=target,
        changed=changed,
        warnings=_warnings_for(source.version_byte, target),
    )
