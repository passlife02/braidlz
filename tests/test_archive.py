from __future__ import annotations

import tempfile
import unittest
import zlib
from pathlib import Path

from braidlz.archive import (
    ARCHIVE_MAGIC,
    collect_paths,
    create_archive,
    extract_archive,
    inspect_archive,
    list_archive,
    normalize_entry_path,
    parse_archive,
    verify_archive,
)
from braidlz.errors import ArchiveError
from braidlz.varint import encode_uvarint


class ArchivePathTests(unittest.TestCase):
    def test_safe_paths(self) -> None:
        for path in ("a.txt", "dir/sub/文件.txt", "a.b/c-d_e/1+2=3", "naïve/é.txt"):
            self.assertEqual(normalize_entry_path(path), path)

    def test_traversal_and_absolute_paths_rejected(self) -> None:
        bad = ("", "/etc/passwd", "../evil.txt", "a/../../evil.txt", "a//b", "a/./b", "a/", "C:/evil.txt",
               "a\\b", "a/b\x00c", "CON", "dir/NUL.txt", "a/COM1", "trail./file", "bad:stream", "what?.txt")
        for path in bad:
            with self.subTest(path=path), self.assertRaises(ArchiveError):
                normalize_entry_path(path)

    def test_create_refuses_duplicates_and_prefix_collisions(self) -> None:
        with self.assertRaises(ArchiveError):
            create_archive({"a.txt": b"1", "A.txt": b"2"})
        with self.assertRaises(ArchiveError):
            create_archive({"a": b"file", "a/b": b"nested"})
        with self.assertRaises(ArchiveError):
            create_archive({"../bad": b"x"})


class ArchiveRoundTripTests(unittest.TestCase):
    def setUp(self) -> None:
        self.files = {
            "readme.txt": b"braidlz archive\n" * 20,
            "nested/empty.bin": b"",
            "nested/随机数据.bin": bytes(range(256)) * 3,
            "another/deep/program.py": b"for i in range(100):\n    print(i)\n" * 15,
        }
        self.payload = create_archive(self.files, block_size=512, effort="fast")

    def test_deterministic_order(self) -> None:
        reversed_files = dict(reversed(list(self.files.items())))
        self.assertEqual(create_archive(reversed_files, block_size=512, effort="fast"), self.payload)

    def test_parse_list_inspect_verify(self) -> None:
        archive = parse_archive(self.payload)
        self.assertEqual(archive.block_size, 512)
        self.assertEqual([entry.path for entry in archive.entries], sorted(self.files, key=str.casefold))
        listed = list_archive(self.payload)
        self.assertEqual({row["path"] for row in listed}, set(self.files))
        empty = next(row for row in listed if row["path"].endswith("empty.bin"))
        self.assertEqual(empty["size"], 0)
        self.assertEqual(empty["methods"], [])
        report = inspect_archive(self.payload)
        self.assertEqual(report["format"], "BRAID1")
        self.assertEqual(report["original_size"], sum(len(data) for data in self.files.values()))
        self.assertEqual(report["archive_size"], len(self.payload))
        for entry in report["entries"]:
            for block in entry["blocks"]:
                self.assertIn(block["method"], {"STORE", "HUFF", "RLE", "LZ"})
                self.assertGreater(block["input_size"], 0)
        verification = verify_archive(self.payload)
        self.assertTrue(verification["ok"])
        self.assertEqual(verification["entries"], len(self.files))
        self.assertEqual(verification["original_size"], report["original_size"])

    def test_extract_round_trip_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp) / "out"
            names = extract_archive(self.payload, destination)
            self.assertEqual(set(names), set(self.files))
            for path, content in self.files.items():
                self.assertEqual((destination / Path(*path.split("/"))).read_bytes(), content)
            with self.assertRaisesRegex(ArchiveError, "已存在"):
                extract_archive(self.payload, destination)
            # Existing files are unchanged after a rejected non-force extraction.
            for path, content in self.files.items():
                self.assertEqual((destination / Path(*path.split("/"))).read_bytes(), content)

    def test_force_overwrites_regular_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp)
            target = destination / "readme.txt"
            target.write_bytes(b"old content")
            extract_archive(self.payload, destination, force=True)
            self.assertEqual(target.read_bytes(), self.files["readme.txt"])

    def test_duplicate_paths_not_possible_on_disk_but_checked_at_parse(self) -> None:
        # Hand-build a tiny archive with two entries differing only by case.
        def entry(name: str) -> bytes:
            raw = name.encode("utf-8")
            return b"\x01" + encode_uvarint(len(raw)) + raw + b"\x00" + b"\x00\x00\x00\x00"

        blob = ARCHIVE_MAGIC + encode_uvarint(1024) + entry("A.txt") + entry("a.txt") + b"\x00"
        with self.assertRaisesRegex(ArchiveError, "重名"):
            parse_archive(blob)

    def test_empty_archive(self) -> None:
        empty = create_archive({})
        self.assertEqual(parse_archive(empty).entries, [])
        self.assertEqual(list_archive(empty), [])
        self.assertTrue(verify_archive(empty)["ok"])
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(extract_archive(empty, temp), [])

    def test_collect_directory_keeps_root_and_nested_structure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "项目"
            (root / "sub").mkdir(parents=True)
            (root / "a.txt").write_bytes(b"alpha")
            (root / "sub" / "b.txt").write_bytes(b"beta")
            collected = dict(collect_paths([root]))
            self.assertEqual(set(collected), {"项目/a.txt", "项目/sub/b.txt"})
            self.assertEqual(collected["项目/sub/b.txt"], b"beta")

    def test_collect_multiple_inputs_and_missing_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            first = Path(temp) / "one.txt"
            second = Path(temp) / "two.txt"
            first.write_bytes(b"1")
            second.write_bytes(b"22")
            self.assertEqual(create_archive(collect_paths([first, second])), create_archive({"two.txt": b"22", "one.txt": b"1"}))
            with self.assertRaises(ArchiveError):
                collect_paths([Path(temp) / "missing"])


class ArchiveCorruptionTests(unittest.TestCase):
    def test_every_truncation_point_fails_cleanly(self) -> None:
        blob = create_archive({"a.txt": b"hello hello hello", "b.txt": b"A" * 100}, block_size=80)
        for cut in range(len(blob)):
            with self.subTest(cut=cut), self.assertRaises(ArchiveError):
                parse_archive(blob[:cut])

    def test_magic_version_header_and_trailing_garbage(self) -> None:
        blob = create_archive({"a.txt": b"hello"})
        with self.assertRaises(ArchiveError):
            parse_archive(b"not an archive")
        with self.assertRaises(ArchiveError):
            parse_archive(b"BRAID1\x00\x09" + blob[8:])
        with self.assertRaises(ArchiveError):
            parse_archive(blob + b"\x00")
        with self.assertRaises(ArchiveError):
            parse_archive(blob[:-1])
        with self.assertRaises(ArchiveError):
            parse_archive(ARCHIVE_MAGIC + encode_uvarint(99_000_000) + b"\x00")

    def test_unsafe_path_rejected_during_parse(self) -> None:
        for raw_path in (b"../evil.txt", b"/abs.txt", b"C:/evil.txt", b"a\\b.txt"):
            body = b"\x01" + encode_uvarint(len(raw_path)) + raw_path + b"\x00\x00\x00\x00\x00"
            blob = ARCHIVE_MAGIC + encode_uvarint(1024) + body
            with self.subTest(path=raw_path), self.assertRaises(ArchiveError):
                parse_archive(blob)

    def test_block_payload_damage_fails_verify_and_does_not_write(self) -> None:
        data = bytes(range(256))
        blob = bytearray(create_archive({"raw.bin": data}, block_size=1024))
        position = blob.find(data)
        self.assertGreater(position, 0)
        blob[position + 17] ^= 0x04
        with self.assertRaises(ArchiveError):
            verify_archive(blob)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ArchiveError):
                extract_archive(blob, temp)
            self.assertFalse((Path(temp) / "raw.bin").exists())

    def test_archive_inspect_does_not_need_valid_payload(self) -> None:
        data = bytes(range(64))
        blob = bytearray(create_archive({"raw.bin": data}))
        position = blob.find(data)
        blob[position + 1] ^= 1
        report = inspect_archive(blob)
        self.assertEqual(report["entries"][0]["size"], 64)
        with self.assertRaises(ArchiveError):
            verify_archive(blob)

    def test_file_crc_mismatch_is_detected(self) -> None:
        # Hand-build a one-entry STORE archive with an intentionally wrong file CRC.
        content = b"hello"
        path = b"a.txt"
        raw = bytes([0]) + encode_uvarint(len(content)) + encode_uvarint(len(content))
        raw += zlib.crc32(content).to_bytes(4, "little") + content
        entry = b"\x01" + encode_uvarint(len(path)) + path + encode_uvarint(len(content))
        entry += (zlib.crc32(content) ^ 1).to_bytes(4, "little") + raw
        blob = ARCHIVE_MAGIC + encode_uvarint(1024) + entry + b"\x00"
        with self.assertRaisesRegex(ArchiveError, "文件 CRC32"):
            verify_archive(blob)


if __name__ == "__main__":
    unittest.main()
