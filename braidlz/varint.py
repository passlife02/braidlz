"""Compact unsigned LEB128 integers for block and archive framing."""

from __future__ import annotations

from .errors import CodecError

MAX_SHIFT = 63


def encode_uvarint(value: int) -> bytes:
    if not isinstance(value, int) or value < 0:
        raise ValueError("uvarint requires a non-negative integer")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def decode_uvarint(data: bytes | bytearray | memoryview, pos: int = 0) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if pos >= len(data):
            raise CodecError("变长整数在流末尾被截断")
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7
        if shift > MAX_SHIFT:
            raise CodecError("变长整数过长")
