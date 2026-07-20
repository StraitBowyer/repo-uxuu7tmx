"""After Effects version registry.

The version that After Effects checks when opening a project (.aep) or an
animation preset (.ffx) is stored in the ``head`` chunk of the RIFX container,
at ``head_data[1]`` (i.e. byte offset 33 in a standard file layout).

Formula (confirmed against real files for AE 22/23 and consistent with the
open-source references):

    version_byte = 0x5b + (major_version - 20)

For example AE 2023 has major version 23 -> 0x5b + 3 = 0x5e.

Note on the numbering gap: Adobe jumped from After Effects 18.x (2021) straight
to 22.x (2022), so bytes 0x5a/0x5b/0x5c (majors 19/20/21) never shipped.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AEVersion:
    major: int          # AE internal major version, e.g. 23
    year: int           # marketing year, e.g. 2023
    label: str          # human label, e.g. "After Effects 2023"

    @property
    def byte(self) -> int:
        return 0x5B + (self.major - 20)

    @property
    def hex(self) -> str:
        return f"0x{self.byte:02x}"


# Ordered newest -> oldest. 2019 (major 16) is the lowest supported target.
AE_VERSIONS: list[AEVersion] = [
    AEVersion(major=25, year=2025, label="After Effects 2025"),
    AEVersion(major=24, year=2024, label="After Effects 2024"),
    AEVersion(major=23, year=2023, label="After Effects 2023"),
    AEVersion(major=22, year=2022, label="After Effects 2022"),
    AEVersion(major=18, year=2021, label="After Effects 2021"),
    AEVersion(major=17, year=2020, label="After Effects 2020"),
    AEVersion(major=16, year=2019, label="After Effects CC 2019"),
]

# Lowest year we allow downgrading to (product requirement).
MIN_TARGET_YEAR = 2019

BYTE_TO_VERSION: dict[int, AEVersion] = {v.byte: v for v in AE_VERSIONS}
YEAR_TO_VERSION: dict[int, AEVersion] = {v.year: v for v in AE_VERSIONS}


def version_for_byte(byte: int) -> AEVersion | None:
    return BYTE_TO_VERSION.get(byte)


def version_for_year(year: int) -> AEVersion | None:
    return YEAR_TO_VERSION.get(year)


def closest_version(byte: int) -> AEVersion:
    """Return the known version whose byte is nearest to ``byte``."""
    return min(AE_VERSIONS, key=lambda v: abs(v.byte - byte))
