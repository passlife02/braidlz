"""BRAID1 archive container: multi-file, integrity-checked, traversal-safe."""

from __future__ import annotations

import os
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from .codec import (
    DEFAULT_BLOCK_SIZE,
    MAX_BLOCK_SIZE,
    METHODS,
    _decode_payload,
    compress,
)
from .errors import ArchiveError, BraidError, CodecError
from .varint import decode_uvarint, encode_uvarint

ARCHIVE_MAGIC = b"BRAID1\x00\x01"
ARCHIVE_VERSION = 1
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_BAD_PATH_CHARS = set('<>:"|?*\\')


@dataclass(slots=True)
class ArchiveBlock:
    method_id: int
    out_len: int
    payload_len: int
    crc32: int
    payload: bytes
    stored_size: int

    @property
    def method(self) -> str:
        return METHODS[self.method_id] if 0 <= self.method_id < len(METHODS) else "?"


@dataclass(slots=True)
class ArchiveEntry:
    path: str
    size: int
    crc32: int
    blocks: list[ArchiveBlock]
    stored_size: int


@dataclass(slots=True)
class ParsedArchive:
    block_size: int
    entries: list[ArchiveEntry]
    archive_size: int


def normalize_entry_path(path: str) -> str:
    """Reject absolute, traversal, drive, and non-portable archive names."""
    if not isinstance(path, str) or not path:
        raise ArchiveError("归档路径不能为空")
    if len(path) > 4096:
        raise ArchiveError("归档路径过长")
    if "\\" in path or path.startswith("/") or "\x00" in path:
        raise ArchiveError(f"不允许的归档路径：{path!r}")
    parts = path.split("/")
    for part in parts:
        if not part or part in {".", ".."}:
            raise ArchiveError(f"归档路径包含空段或目录穿越：{path!r}")
        if len(part.encode("utf-8")) > 255 or len(part) > 255:
            raise ArchiveError(f"归档路径的单个文件名过长：{path!r}")
        if any(ch in _BAD_PATH_CHARS or ord(ch) < 32 for ch in part):
            raise ArchiveError(f"归档路径含有跨平台不安全字符：{path!r}")
        if part.endswith((" ", ".")):
            raise ArchiveError(f"归档路径段不能以空格或点结束：{path!r}")
        if part.split(".", 1)[0].upper() in RESERVED_NAMES:
            raise ArchiveError(f"归档路径包含 Windows 保留名：{part!r}")
    return "/".join(parts)


def _ordered_mapping(items: Iterable[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    mapping: dict[str, bytes] = {}
    folded: dict[str, str] = {}
    for raw_path, raw_data in items:
        path = normalize_entry_path(raw_path)
        key = path.casefold()
        if key in mapping:
            raise ArchiveError(f"归档中有重名（不区分大小写）：{path} ↔ {folded[key]}")
        mapping[key] = bytes(raw_data)
        folded[key] = path
    ordered = sorted(zip(folded.values(), mapping.values()), key=lambda item: item[0].casefold())
    # A file cannot also be a parent directory.
    prefixes: set[str] = set()
    for path, _ in ordered:
        parts = path.split("/")
        for i in range(1, len(parts)):
            prefixes.add("/".join(parts[:i]).casefold())
    for path, _ in ordered:
        if path.casefold() in prefixes:
            raise ArchiveError(f"归档中同名路径同时充当文件和目录：{path}")
    return ordered


def create_archive(
    items: Mapping[str, bytes] | Iterable[tuple[str, bytes]],
    *,
    block_size: int = DEFAULT_BLOCK_SIZE,
    effort: str = "balanced",
) -> bytes:
    """Create a deterministic archive from ``(archive_path, bytes)`` pairs."""
    if not isinstance(block_size, int) or not 1 <= block_size <= MAX_BLOCK_SIZE:
        raise ValueError(f"block_size must be within 1..{MAX_BLOCK_SIZE}")
    pairs = items.items() if isinstance(items, Mapping) else items
    ordered = _ordered_mapping(pairs)
    out = bytearray(ARCHIVE_MAGIC)
    out.extend(encode_uvarint(block_size))
    for path, data in ordered:
        result = compress(data, block_size=block_size, effort=effort)
        path_bytes = path.encode("utf-8")
        out.append(1)
        out.extend(encode_uvarint(len(path_bytes)))
        out.extend(path_bytes)
        out.extend(encode_uvarint(len(data)))
        out.extend((zlib.crc32(data) & 0xFFFFFFFF).to_bytes(4, "little"))
        out.extend(result.payload)
    out.append(0)
    return bytes(out)


def collect_paths(paths: Sequence[str | os.PathLike[str]]) -> list[tuple[str, bytes]]:
    """Read files/directories into archive entries; directories keep their root name."""
    if not paths:
        raise ArchiveError("至少提供一个文件或目录")
    collected: list[tuple[str, bytes]] = []
    for raw in paths:
        path = Path(raw)
        if path.is_symlink():
            raise ArchiveError(f"不跟随符号链接：{path}")
        if path.is_dir():
            root_name = path.resolve().name or "root"
            for current, dirnames, filenames in os.walk(path, followlinks=False):
                dirnames.sort()
                filenames.sort()
                base = Path(current)
                for dirname in dirnames:
                    if (base / dirname).is_symlink():
                        raise ArchiveError(f"不支持符号链接目录：{base / dirname}")
                for filename in filenames:
                    file_path = base / filename
                    if file_path.is_symlink():
                        raise ArchiveError(f"不跟随符号链接：{file_path}")
                    arcname = root_name + "/" + file_path.relative_to(path).as_posix()
                    collected.append((arcname, file_path.read_bytes()))
        elif path.is_file():
            collected.append((path.name, path.read_bytes()))
        else:
            raise ArchiveError(f"输入路径不存在或不是普通文件：{path}")
    # Validate here so packing fails before an expensive compression run.
    _ordered_mapping(collected)
    return collected


def pack_paths(
    paths: Sequence[str | os.PathLike[str]],
    *,
    block_size: int = DEFAULT_BLOCK_SIZE,
    effort: str = "balanced",
) -> bytes:
    """Collect and pack paths using :func:`create_archive`."""
    return create_archive(collect_paths(paths), block_size=block_size, effort=effort)


def parse_archive(data: bytes | bytearray | memoryview) -> ParsedArchive:
    """Parse all framing and payload boundaries without decompressing blocks."""
    raw = bytes(data)
    if len(raw) < len(ARCHIVE_MAGIC):
        raise ArchiveError("不是 braidlz 归档：文件过短")
    if raw[: len(ARCHIVE_MAGIC)] != ARCHIVE_MAGIC:
        if raw[:6] == b"BRAID1":
            raise ArchiveError("不支持的 BRAID 归档版本")
        raise ArchiveError("不是 braidlz 归档：魔数不匹配")
    pos = len(ARCHIVE_MAGIC)
    try:
        block_size, pos = decode_uvarint(raw, pos)
    except CodecError as exc:
        raise ArchiveError(f"归档头损坏：{exc}") from exc
    if not 1 <= block_size <= MAX_BLOCK_SIZE:
        raise ArchiveError(f"归档块大小超出范围：{block_size}")

    entries: list[ArchiveEntry] = []
    seen: set[str] = set()
    while True:
        if pos >= len(raw):
            raise ArchiveError("归档缺少结束标记（疑似截断）")
        kind = raw[pos]
        pos += 1
        if kind == 0:
            if pos != len(raw):
                raise ArchiveError("归档结束标记之后仍有尾随字节")
            break
        if kind != 1:
            raise ArchiveError(f"未知的归档条目类型：{kind}")
        entry_start = pos - 1
        try:
            path_len, pos = decode_uvarint(raw, pos)
        except CodecError as exc:
            raise ArchiveError(f"条目路径长度损坏：{exc}") from exc
        if path_len <= 0 or path_len > 4096 or pos + path_len > len(raw):
            raise ArchiveError("条目路径被截断或长度非法")
        try:
            path = raw[pos : pos + path_len].decode("utf-8", "strict")
        except UnicodeDecodeError as exc:
            raise ArchiveError("条目路径不是合法的 UTF-8") from exc
        pos += path_len
        path = normalize_entry_path(path)
        folded = path.casefold()
        if folded in seen:
            raise ArchiveError(f"归档条目重名：{path}")
        seen.add(folded)
        try:
            size, pos = decode_uvarint(raw, pos)
            if pos + 4 > len(raw):
                raise ArchiveError("条目 CRC 被截断")
            file_crc = int.from_bytes(raw[pos : pos + 4], "little")
            pos += 4
            blocks: list[ArchiveBlock] = []
            produced = 0
            while produced < size:
                block_start = pos
                if pos >= len(raw):
                    raise ArchiveError(f"条目 {path} 的块头被截断")
                method_id = raw[pos]
                pos += 1
                if method_id >= len(METHODS):
                    raise ArchiveError(f"条目 {path} 使用了未知压缩方法 {method_id}")
                out_len, pos = decode_uvarint(raw, pos)
                payload_len, pos = decode_uvarint(raw, pos)
                if pos + 4 > len(raw):
                    raise ArchiveError(f"条目 {path} 的块 CRC 被截断")
                block_crc = int.from_bytes(raw[pos : pos + 4], "little")
                pos += 4
                if not 1 <= out_len <= block_size:
                    raise ArchiveError(f"条目 {path} 的块输出长度非法：{out_len}")
                if produced + out_len > size:
                    raise ArchiveError(f"条目 {path} 的块越过声明的文件长度")
                if payload_len > len(raw) - pos:
                    raise ArchiveError(f"条目 {path} 的块负载被截断")
                payload = raw[pos : pos + payload_len]
                pos += payload_len
                blocks.append(
                    ArchiveBlock(
                        method_id=method_id,
                        out_len=out_len,
                        payload_len=payload_len,
                        crc32=block_crc,
                        payload=payload,
                        stored_size=pos - block_start,
                    )
                )
                produced += out_len
            if produced != size:
                raise ArchiveError(f"条目 {path} 的块长度之和与文件大小不符")
        except CodecError as exc:
            raise ArchiveError(f"条目 {path} 的字段损坏：{exc}") from exc
        entries.append(
            ArchiveEntry(
                path=path,
                size=size,
                crc32=file_crc,
                blocks=blocks,
                stored_size=pos - entry_start,
            )
        )
    prefixes = {
        "/".join(entry.path.split("/")[:i]).casefold()
        for entry in entries
        for i in range(1, len(entry.path.split("/")))
    }
    for entry in entries:
        if entry.path.casefold() in prefixes:
            raise ArchiveError(f"归档条目同时充当文件和目录：{entry.path}")
    return ParsedArchive(block_size=block_size, entries=entries, archive_size=len(raw))


def _decoded_entry(entry: ArchiveEntry) -> bytes:
    out = bytearray()
    for index, block in enumerate(entry.blocks):
        try:
            decoded = _decode_payload(block.method_id, block.out_len, block.payload)
        except CodecError as exc:
            raise ArchiveError(f"条目 {entry.path} 的第 {index} 块无法解码：{exc}") from exc
        if len(decoded) != block.out_len:
            raise ArchiveError(f"条目 {entry.path} 的第 {index} 块输出长度不符")
        if zlib.crc32(decoded) & 0xFFFFFFFF != block.crc32:
            raise ArchiveError(f"条目 {entry.path} 的第 {index} 块 CRC32 校验失败")
        out.extend(decoded)
    if len(out) != entry.size:
        raise ArchiveError(f"条目 {entry.path} 的输出长度不符")
    if zlib.crc32(out) & 0xFFFFFFFF != entry.crc32:
        raise ArchiveError(f"条目 {entry.path} 的文件 CRC32 校验失败")
    return bytes(out)


def verify_archive(data: bytes | bytearray | memoryview) -> dict:
    """Decode every block and verify every block/file CRC without writing."""
    archive = parse_archive(data)
    total_original = 0
    for entry in archive.entries:
        _decoded_entry(entry)
        total_original += entry.size
    return {
        "ok": True,
        "entries": len(archive.entries),
        "original_size": total_original,
        "archive_size": archive.archive_size,
    }


def inspect_archive(data: bytes | bytearray | memoryview) -> dict:
    """Return a JSON-serializable description (framing only; no block decoding)."""
    archive = parse_archive(data)
    return {
        "format": "BRAID1",
        "version": ARCHIVE_VERSION,
        "block_size": archive.block_size,
        "archive_size": archive.archive_size,
        "original_size": sum(entry.size for entry in archive.entries),
        "entries": [
            {
                "path": entry.path,
                "size": entry.size,
                "stored_size": entry.stored_size,
                "crc32": f"{entry.crc32:08x}",
                "blocks": [
                    {
                        "index": index,
                        "method": block.method,
                        "method_id": block.method_id,
                        "input_size": block.out_len,
                        "payload_size": block.payload_len,
                        "stored_size": block.stored_size,
                        "crc32": f"{block.crc32:08x}",
                    }
                    for index, block in enumerate(entry.blocks)
                ],
            }
            for entry in archive.entries
        ],
    }


def list_archive(data: bytes | bytearray | memoryview) -> list[dict]:
    """Compact listing used by the CLI and library callers."""
    archive = parse_archive(data)
    return [
        {
            "path": entry.path,
            "size": entry.size,
            "stored_size": entry.stored_size,
            "methods": [block.method for block in entry.blocks],
        }
        for entry in archive.entries
    ]


def extract_archive(
    data: bytes | bytearray | memoryview,
    destination: str | os.PathLike[str],
    *,
    force: bool = False,
) -> list[str]:
    """Safely extract an archive after CRC checks, returning extracted paths."""
    archive = parse_archive(data)
    root = Path(destination)
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ArchiveError(f"无法创建输出目录 {root}：{exc}") from exc
    if not root.is_dir():
        raise ArchiveError(f"输出目标不是目录：{root}")
    root_resolved = root.resolve()

    targets: list[tuple[ArchiveEntry, Path]] = []
    for entry in archive.entries:
        target = root.joinpath(*entry.path.split("/"))
        try:
            resolved = target.resolve(strict=False)
            resolved.relative_to(root_resolved)
        except (OSError, ValueError) as exc:
            raise ArchiveError(f"拒绝写出到输出目录之外：{entry.path}") from exc
        # Reject file-vs-directory conflicts before touching the filesystem.
        cursor = root
        for part in entry.path.split("/")[:-1]:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ArchiveError(f"输出路径包含符号链接：{cursor}")
            if cursor.exists() and not cursor.is_dir():
                raise ArchiveError(f"输出路径的父级不是目录：{cursor}")
        if target.is_symlink():
            raise ArchiveError(f"拒绝覆盖符号链接：{target}")
        if target.exists():
            if not target.is_file():
                raise ArchiveError(f"输出位置已存在且不是普通文件：{target}")
            if not force:
                raise ArchiveError(f"目标文件已存在（加 --force 覆盖）：{target}")
        targets.append((entry, target))

    written: list[str] = []
    for entry, target in targets:
        content = _decoded_entry(entry)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=target.parent, prefix=".braid-", suffix=".tmp", delete=False
            ) as handle:
                tmp_name = handle.name
                handle.write(content)
            os.replace(tmp_name, target)
            tmp_name = None
        except OSError as exc:
            raise ArchiveError(f"无法写出 {target}：{exc}") from exc
        finally:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        written.append(entry.path)
    return written
