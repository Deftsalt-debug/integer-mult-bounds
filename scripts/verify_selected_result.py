#!/usr/bin/env python3
"""Check the published selection against its frozen finite evidence.

This is a binding check. The record's reproduce command runs the finite replay.
Douglas Colkitt, with OpenAI Codex assistance. Apache-2.0.
"""

import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FORMAT = "repository-packages-sha256-v1"
Record = dict[str, Any]


def _unique(pairs: list[tuple[str, object]]) -> Record:
    data: Record = {}
    for name, value in pairs:
        if name in data:
            raise ValueError(f"Duplicate JSON key: {name}")
        data[name] = value
    return data


def read_record(source: Path) -> Record:
    # Some certificates contain 14,000-digit integers. Only exact kappa and
    # manifest metadata are needed here. Leave unrelated integers as text.
    data = json.loads(source.read_bytes(), parse_int=str, object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {source.name}")
    return data


def digest(source: Path) -> str:
    with source.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def path(root: Path, relative: str, *, directory: bool = False) -> Path:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError(f"Invalid selected path: {relative!r}")
    current = root
    for part in relative.split("/"):
        if part in {"", ".", ".."}:
            raise ValueError(f"Invalid selected path: {relative}")
        current /= part
        if current.is_symlink():
            raise ValueError(f"Symlink in selected path: {relative}")
    if not (current.is_dir() if directory else current.is_file()):
        raise ValueError(f"Invalid selected path: {relative}")
    return current


def inventory(root: Path, source: Path, manifest: Record) -> dict[str, str]:
    if "format" not in manifest:
        if "package_roots" in manifest or source.parent == root:
            raise ValueError("Invalid legacy package")
        base = source.parent
        packages = [base]
    elif manifest["format"] == FORMAT:
        base = root
        roots = manifest.get("package_roots")
        if not isinstance(roots, list) or not roots:
            raise ValueError("Invalid package roots")
        packages = [path(root, relative, directory=True) for relative in roots]
        seen: set[Path] = set()
        for package in sorted(packages, key=lambda folder: len(folder.parts)):
            if package in seen or seen.intersection(package.parents):
                raise ValueError("Overlapping package roots")
            seen.add(package)
    else:
        raise ValueError("Unknown source inventory format")

    actual = {}
    for package in packages:
        for member in package.rglob("*"):
            if member.is_symlink():
                raise ValueError("Symlink in selected package")
            if member.is_dir() or (base != root and member == source):
                continue
            if not member.is_file():
                raise ValueError("Invalid source file")
            actual[member.relative_to(base).as_posix()] = digest(member)
    return actual


def check(record: Record, root: Path = ROOT) -> Fraction:
    root = root.resolve()
    certificate_path = path(root, record["certificate"])
    if digest(certificate_path) != record["certificate_sha256"]:
        raise ValueError("Selected certificate bytes changed")
    certificate = read_record(certificate_path)
    kappa = Fraction(record["kappa"])
    if kappa <= 0 or kappa != Fraction(certificate["kappa"]):
        raise ValueError("Selected kappa differs from finite certificate")
    if kappa != Fraction(record["decimal"]):
        raise ValueError("Selected decimal differs from exact kappa")

    source = path(root, record["source_manifest"])
    manifest = read_record(source)
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("Empty selected source inventory")
    if inventory(root, source, manifest) != files:
        raise ValueError("Selected package inventory or bytes changed")

    supplements = record.get("proof_supplements")
    if not isinstance(supplements, dict) or not supplements:
        raise ValueError("Missing construction proof supplement")
    for relative, expected in supplements.items():
        if digest(path(root, relative)) != expected:
            raise ValueError(f"Selected proof supplement changed: {relative}")
    for key in ("proof", "review", "validation"):
        path(root, record[key])
    return kappa


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--record", type=Path, help="Selected or historical checkpoint"
    )
    selection.add_argument(
        "--all", action="store_true", help="Include historical records"
    )
    parser.add_argument(
        "--output", type=Path, help="Write a JSON receipt after all checks pass"
    )
    args = parser.parse_args()
    if sys.flags.optimize:
        parser.error("Assertions must remain enabled for the verification pipeline")
    paths = [args.record or ROOT / "certificates/selected-result.json"]
    if args.all:
        paths.extend(sorted((ROOT / "certificates/checkpoints").glob("*.json")))
    receipts = []
    try:
        for source in paths:
            record = read_record(source)
            kappa = check(record)
            receipts.append(
                {"record": source.name, "sha256": digest(source), "kappa": str(kappa)}
            )
            print(f"PASS {source.name}: {kappa}")
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            # Refuse to overwrite inputs. The build removes only its previous receipt.
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(receipts, stream, indent=2)
                stream.write("\n")
    except (ValueError, TypeError, KeyError, OSError, ZeroDivisionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
