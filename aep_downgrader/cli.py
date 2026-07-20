"""Command-line interface for batch downgrading."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core import DowngradeError, downgrade_file, read_info
from .versions import AE_VERSIONS, MIN_TARGET_YEAR, version_for_year

SUPPORTED_EXT = (".aep", ".ffx")


def _collect(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for ext in SUPPORTED_EXT:
                files.extend(sorted(p.rglob(f"*{ext}")))
        elif p.suffix.lower() in SUPPORTED_EXT:
            files.append(p)
    # de-duplicate preserving order
    seen: set[Path] = set()
    unique = []
    for f in files:
        if f not in seen:
            seen.add(f)
            unique.append(f)
    return unique


def build_parser() -> argparse.ArgumentParser:
    years = sorted((v.year for v in AE_VERSIONS if v.year >= MIN_TARGET_YEAR))
    parser = argparse.ArgumentParser(
        prog="aep-downgrader",
        description="Downgrade After Effects .aep/.ffx files to an older version tag.",
    )
    parser.add_argument("inputs", nargs="+", help="Files or folders (.aep/.ffx).")
    parser.add_argument(
        "-y", "--year", type=int, choices=years,
        help=f"Target After Effects year (>= {MIN_TARGET_YEAR}). Required unless --info.",
    )
    parser.add_argument("-o", "--output-dir", help="Output folder (default: next to source).")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing outputs.")
    parser.add_argument("--info", action="store_true", help="Only print detected versions, do not write.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    files = _collect(args.inputs)
    if not files:
        print("Не найдено .aep/.ffx файлов.", file=sys.stderr)
        return 2

    if args.info:
        for f in files:
            try:
                info = read_info(f)
                print(f"{f}: {info.file_kind} {info.display_version}")
            except DowngradeError as e:
                print(f"{f}: ОШИБКА: {e}", file=sys.stderr)
        return 0

    if args.year is None:
        print("Укажите целевой год через -y/--year (или используйте --info).", file=sys.stderr)
        return 2

    target = version_for_year(args.year)
    ok = fail = 0
    for f in files:
        try:
            result = downgrade_file(f, target, output_dir=args.output_dir, overwrite=args.overwrite)
            status = "ok" if result.changed else "no-change"
            print(f"[{status}] {f} -> {result.output_path}")
            ok += 1
        except DowngradeError as e:
            print(f"[fail] {f}: {e}", file=sys.stderr)
            fail += 1
    print(f"\nГотово. Успешно: {ok}, ошибок: {fail}.")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
