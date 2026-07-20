"""AEP / FFX Downgrader — lower the version tag of After Effects files."""

from .core import (
    DowngradeError,
    DowngradeResult,
    FileInfo,
    downgrade_bytes,
    downgrade_file,
    read_info,
)
from .versions import AE_VERSIONS, MIN_TARGET_YEAR, AEVersion, version_for_year

__all__ = [
    "AE_VERSIONS",
    "AEVersion",
    "DowngradeError",
    "DowngradeResult",
    "FileInfo",
    "MIN_TARGET_YEAR",
    "downgrade_bytes",
    "downgrade_file",
    "read_info",
    "version_for_year",
]

__version__ = "1.0.0"
