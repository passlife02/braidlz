"""MSB-first bit streams used by the token codewords."""

from __future__ import annotations

from .errors import CodecError


class BitWriter:
    """Accumulate arbitrarily sized unsigned fields, emit MSB first."""

    __slots__ = ("_out", "_acc", "_count", "bit_length")

    def __init__(self) -> None:
        self._out = bytearray()
        self._acc = 0
        self._count = 0
        self.bit_length = 0

    def write(self, value: int, bits: int) -> None:
        if bits < 0:
            raise ValueError("bit count must be non-negative")
        if bits == 0:
            return
        if value < 0 or value >= (1 << bits):
            raise ValueError(f"value {value} does not fit in {bits} bits")
        self._acc = (self._acc << bits) | value
        self._count += bits
        self.bit_length += bits
        while self._count >= 8:
            self._count -= 8
            self._out.append((self._acc >> self._count) & 0xFF)
            self._acc &= (1 << self._count) - 1 if self._count else 0

    def write_bits(self, bits: str) -> None:
        """Append a binary string; handy for tests and trace output."""
        value = int(bits, 2) if bits else 0
        self.write(value, len(bits))

    def finish(self) -> bytes:
        if self._count:
            self._out.append((self._acc << (8 - self._count)) & 0xFF)
            self._acc = 0
            self._count = 0
        return bytes(self._out)


class BitReader:
    """Read unsigned fields MSB first and fail loudly at end of stream."""

    __slots__ = ("_data", "_pos", "_total")

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0
        self._total = len(data) * 8

    @property
    def bits_left(self) -> int:
        return self._total - self._pos

    def read(self, bits: int) -> int:
        if bits < 0:
            raise ValueError("bit count must be non-negative")
        if bits == 0:
            return 0
        if bits > self.bits_left:
            raise CodecError("压缩流在码字中途结束（疑似截断）")
        value = 0
        remaining = bits
        while remaining:
            byte_index = self._pos >> 3
            bit_offset = self._pos & 7
            take = min(remaining, 8 - bit_offset)
            chunk = (self._data[byte_index] >> (8 - bit_offset - take)) & ((1 << take) - 1)
            value = (value << take) | chunk
            self._pos += take
            remaining -= take
        return value

    def read_bits(self, bits: int) -> str:
        return format(self.read(bits), f"0{bits}b") if bits else ""

    def trailing_bits(self) -> str:
        """Return all unread bits as a string (diagnostics/tests only)."""
        n = self.bits_left
        return self.read_bits(n)
