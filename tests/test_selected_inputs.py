"""Exercise both archive formats with small, deliberately ambiguous inputs."""

import json
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
import unittest

from scripts.verify_selected_result import FORMAT, digest, inventory, path, read_record


class Inputs(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.package = self.root / "package"
        self.package.mkdir()
        self.source = self.package / "manifest.json"
        self.source.write_text("{}")
        self.note = self.package / "note"
        self.note.write_bytes(b"data" * 500000)

    def test_legacy_excludes_own_manifest(self) -> None:
        self.assertEqual(
            inventory(self.root, self.source, {}), {"note": digest(self.note)}
        )

    def test_legacy_rejects_alias(self) -> None:
        (self.package / "alias").symlink_to(self.note)
        with self.assertRaisesRegex(ValueError, "Symlink"):
            inventory(self.root, self.source, {})

    def test_nested_symlink_cannot_hide_under_a_valid_root(self) -> None:
        (self.package / "other").symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Symlink"):
            inventory(
                self.root, self.source, {"format": FORMAT, "package_roots": ["package"]}
            )

    def test_rejects_ambiguous_path_and_format(self) -> None:
        for name in (
            "./package/note",
            "package/../package/note",
            str(self.note),
            "package//note",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                path(self.root, name)
        for manifest in (
            {"format": "v2"},
            {"package_roots": ["package"]},
            {"format": FORMAT, "package_roots": "package"},
        ):
            with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                inventory(self.root, self.source, manifest)

    def test_nested_roots_cannot_overlap_even_when_empty(self) -> None:
        (self.package / "empty").mkdir()
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            inventory(
                self.root,
                self.source,
                {"format": FORMAT, "package_roots": ["package/empty", "package"]},
            )

    def test_duplicate_keys_are_rejected_at_any_depth(self) -> None:
        self.source.write_text('{"files":{"a":1,"a":2}}')
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            read_record(self.source)

    def test_big_integer_input_preserves_interpreter_policy(self) -> None:
        before = sys.get_int_max_str_digits()
        digits = "9" * 15000
        self.source.write_text('{"value":' + digits + "}")
        self.assertEqual(read_record(self.source)["value"], digits)
        self.assertEqual(sys.get_int_max_str_digits(), before)

    def test_bad_record_never_writes_receipt(self) -> None:
        receipt = self.root / "receipt.json"
        self.source.write_text(json.dumps({"certificate": "missing"}))
        result = run(
            [
                sys.executable,
                "scripts/verify_selected_result.py",
                "--record",
                str(self.source),
                "--output",
                str(receipt),
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(receipt.exists())
        self.assertNotIn("Traceback", result.stderr)
