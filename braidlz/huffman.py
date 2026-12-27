"""Canonical Huffman codes with a deterministic, rate-limited fallback."""

from __future__ import annotations

import heapq
from typing import Sequence

from .errors import CodecError

MAX_BITS = 15


def _tree_lengths(freqs: Sequence[int], shift: int) -> list[int]:
    """Build a Huffman tree over positive frequencies, rounded by ``shift``."""
    active = [i for i, f in enumerate(freqs) if f > 0]
    lengths = [0] * len(freqs)
    if not active:
        return lengths
    if len(active) == 1:
        lengths[active[0]] = 1
        return lengths

    children: list[tuple[int, int] | None] = [None] * len(active)
    heap: list[tuple[int, int, int]] = []
    for order, symbol in enumerate(active):
        scaled = max(1, (int(freqs[symbol]) + shift) >> shift) if shift else int(freqs[symbol])
        heap.append((scaled, order, order))
    heapq.heapify(heap)
    next_order = len(active)
    while len(heap) > 1:
        f1, _, n1 = heapq.heappop(heap)
        f2, _, n2 = heapq.heappop(heap)
        children.append((n1, n2))
        heapq.heappush(heap, (f1 + f2, next_order, len(children) - 1))
        next_order += 1

    root = heap[0][2]
    stack = [(root, 0)]
    while stack:
        node, depth = stack.pop()
        pair = children[node]
        if pair is None:
            lengths[active[node]] = depth
        else:
            stack.append((pair[0], depth + 1))
            stack.append((pair[1], depth + 1))
    return lengths


def build_code_lengths(freqs: Sequence[int], max_bits: int = MAX_BITS) -> list[int]:
    """Return canonical code lengths, never longer than ``max_bits``.

    Skewed histograms can produce a tree deeper than 15 bits. Instead of
    emitting an invalid table, we progressively round frequencies up until the
    resulting Huffman tree fits. The final lengths always describe a complete
    binary prefix code (a single symbol uses the one-bit code ``0``).
    """
    if any(int(f) < 0 for f in freqs):
        raise ValueError("frequencies cannot be negative")
    shift = 0
    while True:
        lengths = _tree_lengths(freqs, shift)
        if not lengths or max(lengths, default=0) <= max_bits:
            return lengths
        shift += 1
        if shift > 64:
            raise AssertionError("frequency smoothing failed to bound code lengths")


def canonical_codes(lengths: Sequence[int]) -> list[int]:
    """Compute canonical integer codewords from code lengths."""
    if not lengths:
        return []
    if any(l < 0 or l > MAX_BITS for l in lengths):
        raise CodecError("码长超出 0..15 的范围")
    max_len = max(lengths)
    if max_len == 0:
        return [0] * len(lengths)
    counts = [0] * (max_len + 1)
    for length in lengths:
        if length:
            counts[length] += 1
    # A one-symbol alphabet has one code of length 1 and Kraft sum 1/2.
    nonzero = sum(counts)
    if nonzero > 1:
        kraft = sum(c << (max_len - i) for i, c in enumerate(counts) if i)
        if kraft != 1 << max_len:
            raise CodecError("Huffman 码长表不是完整前缀树")
    elif nonzero == 1:
        if counts[1] != 1:
            raise CodecError("单符号字母表必须使用 1 位码")
    next_code = [0] * (max_len + 1)
    code = 0
    for bits in range(1, max_len + 1):
        code = (code + counts[bits - 1]) << 1
        next_code[bits] = code
    codes = [0] * len(lengths)
    for symbol, length in enumerate(lengths):
        if length:
            value = next_code[length]
            if value >= 1 << length:
                raise CodecError("Huffman 码字溢出")
            codes[symbol] = value
            next_code[length] += 1
    return codes


def pack_lengths(lengths: Sequence[int]) -> bytes:
    """Pack code lengths (0..15) as high-nibble-first bytes."""
    out = bytearray((len(lengths) + 1) // 2)
    for i, length in enumerate(lengths):
        if length < 0 or length > 15:
            raise ValueError("code length does not fit a nibble")
        if i & 1:
            out[i >> 1] |= length
        else:
            out[i >> 1] = length << 4
    return bytes(out)


def unpack_lengths(data: bytes, count: int) -> list[int]:
    need = (count + 1) // 2
    if len(data) < need:
        raise CodecError("码长表被截断")
    lengths: list[int] = []
    for i in range(count):
        byte = data[i >> 1]
        lengths.append((byte >> 4) if not (i & 1) else (byte & 0x0F))
    return lengths


class HuffmanDecoder:
    """Bit-at-a-time canonical decoder (bounded by at most 15 bits)."""

    __slots__ = ("lengths", "max_len", "_by_length")

    def __init__(self, lengths: Sequence[int]) -> None:
        self.lengths = list(lengths)
        codes = canonical_codes(self.lengths)
        self.max_len = max(self.lengths, default=0)
        by_length: list[dict[int, int]] = [{} for _ in range(self.max_len + 1)]
        for symbol, (code, length) in enumerate(zip(codes, self.lengths)):
            if length:
                by_length[length][code] = symbol
        self._by_length = by_length
        if self.max_len == 0:
            raise CodecError("空 Huffman 码表")

    def read_symbol(self, reader) -> int:
        code = 0
        for length in range(1, self.max_len + 1):
            code = (code << 1) | reader.read(1)
            symbol = self._by_length[length].get(code)
            if symbol is not None:
                return symbol
        raise CodecError("遇到不在码表中的比特序列")
