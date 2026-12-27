"""Adaptive block codec: STORE, canonical Huffman, RLE, and combined LZ parsing."""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .bitio import BitReader, BitWriter
from .errors import CodecError
from .huffman import (
    HuffmanDecoder,
    build_code_lengths,
    canonical_codes,
    pack_lengths,
    unpack_lengths,
)
from .lz import (
    DIST_BASE,
    DIST_EXTRA,
    DISTANCE_ALPHABET,
    EFFORTS,
    LEN_BASE,
    LEN_EXTRA,
    LITERAL_COUNT,
    MATCH_BASE,
    RUN_BASE,
    SYMBOL_ALPHABET,
    distance_code,
    length_code,
    tokenize_lz,
    tokenize_rle,
)
from .varint import decode_uvarint, encode_uvarint

METHODS = ("STORE", "HUFF", "RLE", "LZ")
METHOD_IDS = {name: i for i, name in enumerate(METHODS)}
DEFAULT_BLOCK_SIZE = 32768
MAX_BLOCK_SIZE = 4 * 1024 * 1024

_ALPHABET_SIZE = {1: 256, 2: 286, 3: 315}


@dataclass(frozen=True, slots=True)
class BlockStat:
    """Accounting for one independently decoded block."""

    index: int
    offset: int
    input_size: int
    output_size: int
    method: str
    payload_size: int
    header_size: int
    candidate_sizes: dict[str, int]

    @property
    def saved(self) -> int:
        return self.input_size - self.output_size

    @property
    def ratio(self) -> float:
        return self.output_size / self.input_size if self.input_size else 0.0


@dataclass(slots=True)
class CompressionResult:
    """The compressed raw stream plus per-block decisions and optional traces."""

    payload: bytes
    original_size: int
    compressed_size: int
    block_size: int
    effort: str
    blocks: list[BlockStat]
    traces: list[dict] | None = None

    @property
    def saved(self) -> int:
        return self.original_size - self.compressed_size

    @property
    def ratio(self) -> float:
        return self.compressed_size / self.original_size if self.original_size else 0.0

    def to_dict(self, include_traces: bool = False) -> dict:
        result = {
            "original_size": self.original_size,
            "compressed_size": self.compressed_size,
            "saved": self.saved,
            "ratio": self.ratio,
            "block_size": self.block_size,
            "effort": self.effort,
            "blocks": [
                {
                    "index": b.index,
                    "offset": b.offset,
                    "input_size": b.input_size,
                    "output_size": b.output_size,
                    "method": b.method,
                    "payload_size": b.payload_size,
                    "header_size": b.header_size,
                    "saved": b.saved,
                    "ratio": b.ratio,
                    "candidate_sizes": b.candidate_sizes,
                }
                for b in self.blocks
            ],
        }
        if include_traces:
            result["traces"] = self.traces or []
        return result


@dataclass(slots=True)
class _Encoded:
    method: str
    method_id: int
    payload: bytes
    tokens: list[tuple] | None = None
    symbol_lengths: list[int] | None = None
    distance_lengths: list[int] | None = None
    frequencies: list[int] | None = None
    distance_frequencies: list[int] | None = None
    bit_length: int = 0


def _block_header(out_len: int, payload_len: int) -> bytes:
    return bytes([0]) + encode_uvarint(out_len) + encode_uvarint(payload_len) + b"\x00\x00\x00\x00"


def _header_size(out_len: int, payload_len: int) -> int:
    return 1 + len(encode_uvarint(out_len)) + len(encode_uvarint(payload_len)) + 4


def _count_token(symbol: int, distance: int | None, freqs: list[int], dist_freqs: list[int] | None) -> None:
    if not 0 <= symbol < len(freqs):
        raise AssertionError(f"symbol {symbol} outside its alphabet")
    freqs[symbol] += 1
    if distance is not None:
        if dist_freqs is None:
            raise AssertionError("distance without a distance alphabet")
        dist_freqs[distance] += 1


def _token_symbol(token: tuple) -> tuple[int, int | None]:
    kind = token[0]
    if kind == "lit":
        return token[1], None
    if kind == "run":
        return RUN_BASE + length_code(token[2]), None
    if kind == "match":
        return MATCH_BASE + length_code(token[1]), distance_code(token[2])
    raise AssertionError(f"unknown token kind {kind!r}")


def _token_frequencies(tokens: Iterable[tuple], method: str) -> tuple[list[int], list[int] | None]:
    alpha = _ALPHABET_SIZE[METHOD_IDS[method]]
    freqs = [0] * alpha
    dist_freqs = [0] * DISTANCE_ALPHABET if method == "LZ" else None
    distances = 0
    for token in tokens:
        symbol, distance = _token_symbol(token)
        if symbol >= alpha:
            raise AssertionError(f"{method} cannot encode symbol {symbol}")
        freqs[symbol] += 1
        if distance is not None:
            assert dist_freqs is not None
            dist_freqs[distance] += 1
            distances += 1
    if dist_freqs is not None and distances == 0:
        dist_freqs = [0] * DISTANCE_ALPHABET
    return freqs, dist_freqs


def _encode_stream(
    tokens: Sequence[tuple],
    method: str,
    symbol_lengths: Sequence[int],
    distance_lengths: Sequence[int] | None = None,
    *,
    detail: bool = False,
) -> tuple[bytes, int, list[dict]]:
    """Encode token fields with canonical codes and optionally explain every bit."""
    symbol_codes = canonical_codes(symbol_lengths)
    distance_codes = canonical_codes(distance_lengths) if distance_lengths is not None else None
    writer = BitWriter()
    records: list[dict] = []
    position = 0

    for token in tokens:
        kind = token[0]
        start_bit = writer.bit_length
        start = position
        fields: list[dict] = []

        def emit(role: str, label: str, value: int, bits: int) -> None:
            writer.write(value, bits)
            if detail and bits:
                fields.append(
                    {
                        "role": role,
                        "label": label,
                        "bits": format(value, f"0{bits}b"),
                        "value": value,
                        "width": bits,
                    }
                )

        def emit_symbol(symbol: int, role: str = "symbol") -> None:
            length = symbol_lengths[symbol]
            if not length:
                raise AssertionError(f"symbol {symbol} has no code in {method} stream")
            label = "字面符号" if symbol < 256 else f"长度符号 {symbol}"
            emit(role, label, symbol_codes[symbol], length)

        if kind == "lit":
            byte = token[1]
            emit_symbol(byte)
            position += 1
            record = {"kind": "lit", "byte": byte, "start": start, "end": position}
        elif kind == "run":
            byte, length = token[1], token[2]
            slot = length_code(length)
            symbol = RUN_BASE + slot
            emit_symbol(symbol)
            emit("length_extra", f"长度余数 +{LEN_BASE[slot]}", length - LEN_BASE[slot], LEN_EXTRA[slot])
            emit("byte", "重复字节", byte, 8)
            position += length
            record = {
                "kind": "run",
                "byte": byte,
                "length": length,
                "start": start,
                "end": position,
                "symbol": symbol,
            }
        elif kind == "match":
            if method != "LZ" or distance_lengths is None or distance_codes is None:
                raise AssertionError("back-reference outside an LZ stream")
            length, distance = token[1], token[2]
            slot = length_code(length)
            symbol = MATCH_BASE + slot
            emit_symbol(symbol)
            emit("length_extra", f"长度余数 +{LEN_BASE[slot]}", length - LEN_BASE[slot], LEN_EXTRA[slot])
            dslot = distance_code(distance)
            if not distance_lengths[dslot]:
                raise AssertionError(f"distance symbol {dslot} has no code")
            emit("distance_symbol", f"距离符号 {dslot}", distance_codes[dslot], distance_lengths[dslot])
            emit("distance_extra", f"距离余数 +{DIST_BASE[dslot]}", distance - DIST_BASE[dslot], DIST_EXTRA[dslot])
            position += length
            record = {
                "kind": "match",
                "length": length,
                "distance": distance,
                "start": start,
                "end": position,
                "symbol": symbol,
                "distance_symbol": dslot,
            }
        else:
            raise AssertionError(f"unknown token kind {kind!r}")

        if detail:
            record["bit_start"] = start_bit
            record["bit_end"] = writer.bit_length
            record["total_bits"] = writer.bit_length - start_bit
            record["fields"] = fields
            records.append(record)

    return writer.finish(), writer.bit_length, records


def _encode_candidate(method: str, block: bytes, effort: str) -> _Encoded:
    method_id = METHOD_IDS[method]
    if method == "STORE":
        return _Encoded(method, method_id, bytes(block), bit_length=len(block) * 8)

    if method == "HUFF":
        tokens: list[tuple] | None = None
        freqs = [0] * 256
        for byte in block:
            freqs[byte] += 1
        lengths = build_code_lengths(freqs)
        codes_enc = canonical_codes(lengths)
        writer = BitWriter()
        for byte in block:
            writer.write(codes_enc[byte], lengths[byte])
        payload = pack_lengths(lengths) + writer.finish()
        return _Encoded(method, method_id, payload, tokens, lengths, None, freqs, None, writer.bit_length)

    if method == "RLE":
        tokens = tokenize_rle(block)
    elif method == "LZ":
        tokens = tokenize_lz(block, effort)
    else:
        raise AssertionError(method)
    freqs, dist_freqs = _token_frequencies(tokens, method)
    lengths = build_code_lengths(freqs)
    dist_lengths = build_code_lengths(dist_freqs) if dist_freqs is not None else None
    bits, bit_length, _ = _encode_stream(tokens, method, lengths, dist_lengths)
    alpha = _ALPHABET_SIZE[method_id]
    payload = pack_lengths(lengths[:alpha])
    if dist_lengths is not None:
        payload += pack_lengths(dist_lengths)
    payload += bits
    return _Encoded(
        method,
        method_id,
        payload,
        tokens,
        lengths,
        dist_lengths,
        freqs,
        dist_freqs,
        bit_length,
    )


def _symbol_names(symbol: int) -> tuple[str, str]:
    if symbol < 256:
        char = chr(symbol)
        glyph = char if 32 <= symbol < 127 else f"{symbol:02X}"
        return f"字面 0x{symbol:02X}", glyph
    if symbol < MATCH_BASE:
        slot = symbol - RUN_BASE
        upper = 258 if slot == 28 else min(257, LEN_BASE[slot] + (1 << LEN_EXTRA[slot]) - 1)
        return f"游程 {LEN_BASE[slot]}–{upper}", "R" + str(LEN_BASE[slot])
    slot = symbol - MATCH_BASE
    upper = 258 if slot == 28 else min(257, LEN_BASE[slot] + (1 << LEN_EXTRA[slot]) - 1)
    return f"匹配长度 {LEN_BASE[slot]}–{upper}", "M" + str(LEN_BASE[slot])


def _build_trace(
    block: bytes,
    encoded: _Encoded,
    *,
    index: int,
    offset: int,
    output_size: int,
    header_size: int,
    candidate_sizes: dict[str, int],
) -> dict:
    trace: dict = {
        "index": index,
        "offset": offset,
        "input_size": len(block),
        "method": encoded.method,
        "method_id": encoded.method_id,
        "payload_size": len(encoded.payload),
        "header_size": header_size,
        "output_size": output_size,
        "saved": len(block) - output_size,
        "ratio": output_size / len(block) if block else 0.0,
        "candidate_sizes": candidate_sizes,
        "bitstream_bits": encoded.bit_length,
        "symbols": [],
    }
    if encoded.method == "STORE":
        trace["table_size"] = 0
        trace["bitstream_bytes"] = len(encoded.payload)
        trace["tokens"] = [
            {
                "kind": "store",
                "start": 0,
                "end": len(block),
                "byte_length": len(block),
                "total_bits": len(block) * 8,
                "fields": [],
            }
        ]
        return trace

    assert encoded.symbol_lengths is not None
    if encoded.method == "HUFF":
        tokens: list[tuple] = [("lit", byte) for byte in block]
    else:
        assert encoded.tokens is not None
        tokens = encoded.tokens
    bitstream, bits, records = _encode_stream(
        tokens,
        encoded.method,
        encoded.symbol_lengths,
        encoded.distance_lengths,
        detail=True,
    )
    alpha = _ALPHABET_SIZE[encoded.method_id]
    table_size = (alpha + 1) // 2
    if encoded.distance_lengths is not None:
        table_size += (DISTANCE_ALPHABET + 1) // 2
    expected_payload = encoded.payload[:table_size] + bitstream
    if expected_payload != encoded.payload or bits != encoded.bit_length:
        raise AssertionError("trace encoder disagrees with the selected encoder")

    codes = canonical_codes(encoded.symbol_lengths)
    assert encoded.frequencies is not None
    active = [(freq, symbol) for symbol, freq in enumerate(encoded.frequencies) if freq]
    active.sort(key=lambda item: (-item[0], item[1]))
    codebook = []
    for frequency, symbol in active[:12]:
        name, glyph = _symbol_names(symbol)
        length = encoded.symbol_lengths[symbol]
        codebook.append(
            {
                "symbol": symbol,
                "name": name,
                "glyph": glyph,
                "frequency": frequency,
                "code": format(codes[symbol], f"0{length}b"),
                "length": length,
            }
        )
    trace.update(
        {
            "table_size": table_size,
            "bitstream_bytes": len(encoded.payload) - table_size,
            "symbol_count": len(active),
            "symbols": codebook,
            "tokens": records,
        }
    )
    return trace


def compress(
    data: bytes | bytearray | memoryview,
    *,
    block_size: int = DEFAULT_BLOCK_SIZE,
    effort: str = "balanced",
    trace: bool = False,
) -> CompressionResult:
    """Compress bytes and choose the smallest candidate independently per block."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")
    block = bytes(data)
    if not isinstance(block_size, int) or not 1 <= block_size <= MAX_BLOCK_SIZE:
        raise ValueError(f"block_size must be within 1..{MAX_BLOCK_SIZE}")
    if effort not in EFFORTS:
        raise ValueError(f"unknown effort {effort!r}; choose from {', '.join(EFFORTS)}")

    output = bytearray()
    stats: list[BlockStat] = []
    traces: list[dict] | None = [] if trace else None
    for index, offset in enumerate(range(0, len(block), block_size)):
        chunk = block[offset : offset + block_size]
        candidates = [_encode_candidate(name, chunk, effort) for name in METHODS]
        sizes: dict[str, int] = {}
        for candidate in candidates:
            sizes[candidate.method] = _header_size(len(chunk), len(candidate.payload)) + len(candidate.payload)
        chosen = min(candidates, key=lambda c: (len(c.payload), c.method_id))
        header_size = _header_size(len(chunk), len(chosen.payload))
        header = bytearray(_block_header(len(chunk), len(chosen.payload)))
        header[0] = chosen.method_id
        header[-4:] = zlib.crc32(chunk).to_bytes(4, "little")
        output.extend(header)
        output.extend(chosen.payload)
        output_size = header_size + len(chosen.payload)
        stats.append(
            BlockStat(
                index=index,
                offset=offset,
                input_size=len(chunk),
                output_size=output_size,
                method=chosen.method,
                payload_size=len(chosen.payload),
                header_size=header_size,
                candidate_sizes=sizes,
            )
        )
        if traces is not None:
            traces.append(
                _build_trace(
                    chunk,
                    chosen,
                    index=index,
                    offset=offset,
                    output_size=output_size,
                    header_size=header_size,
                    candidate_sizes=sizes,
                )
            )
    payload = bytes(output)
    return CompressionResult(payload, len(block), len(payload), block_size, effort, stats, traces)


def compress_bytes(
    data: bytes | bytearray | memoryview,
    *,
    block_size: int = DEFAULT_BLOCK_SIZE,
    effort: str = "balanced",
) -> bytes:
    """Convenience wrapper returning only the raw compressed stream."""
    return compress(data, block_size=block_size, effort=effort).payload


def _decode_payload(method_id: int, out_len: int, payload: bytes, *, max_block: int = MAX_BLOCK_SIZE) -> bytes:
    """Decode one block payload (without its method/length/CRC header)."""
    if out_len < 0 or out_len > max_block:
        raise CodecError(f"块输出长度 {out_len} 超出允许范围")
    if method_id == 0:
        if len(payload) != out_len:
            raise CodecError("STORE 块长度与声明不符")
        return bytes(payload)
    if method_id not in _ALPHABET_SIZE:
        raise CodecError(f"未知压缩方法 {method_id}")

    alpha = _ALPHABET_SIZE[method_id]
    table_size = (alpha + 1) // 2
    dist_lengths: list[int] | None = None
    if method_id == 3:
        table_size += (DISTANCE_ALPHABET + 1) // 2
    if len(payload) < table_size:
        raise CodecError("码长表被截断")
    symbol_lengths = unpack_lengths(payload[: (alpha + 1) // 2], alpha)
    symbol_decoder = HuffmanDecoder(symbol_lengths)
    distance_decoder: HuffmanDecoder | None = None
    if method_id == 3:
        start = (alpha + 1) // 2
        dist_lengths = unpack_lengths(payload[start : start + 15], DISTANCE_ALPHABET)
        # A legal LZ stream with no back-references carries an all-zero table.
        if any(dist_lengths):
            distance_decoder = HuffmanDecoder(dist_lengths)

    reader = BitReader(payload[table_size:])
    out = bytearray()
    while len(out) < out_len:
        symbol = symbol_decoder.read_symbol(reader)
        if symbol < LITERAL_COUNT:
            out.append(symbol)
            continue
        if RUN_BASE <= symbol < MATCH_BASE:
            slot = symbol - RUN_BASE
            if slot >= len(LEN_BASE):
                raise CodecError("RLE 长度符号越界")
            length = LEN_BASE[slot] + reader.read(LEN_EXTRA[slot])
            if len(out) + length > out_len:
                raise CodecError("游程展开超过声明的块长度")
            repeated = reader.read(8)
            out.extend(bytes([repeated]) * length)
            continue
        if method_id == 3 and MATCH_BASE <= symbol < SYMBOL_ALPHABET:
            slot = symbol - MATCH_BASE
            if distance_decoder is None:
                raise CodecError("出现了回指，但距离码表为空")
            length = LEN_BASE[slot] + reader.read(LEN_EXTRA[slot])
            if len(out) + length > out_len:
                raise CodecError("回指展开超过声明的块长度")
            distance_symbol = distance_decoder.read_symbol(reader)
            if distance_symbol >= DISTANCE_ALPHABET:
                raise CodecError("距离符号越界")
            distance = DIST_BASE[distance_symbol] + reader.read(DIST_EXTRA[distance_symbol])
            if distance < 1 or distance > len(out):
                raise CodecError("回指距离越过当前输出起点")
            for _ in range(length):
                out.append(out[-distance])
            continue
        raise CodecError(f"符号 {symbol} 不属于当前压缩方法")

    if len(out) != out_len:
        raise CodecError("块输出长度与声明不符")
    if reader.bits_left >= 8:
        raise CodecError("编码负载包含未消费的尾随字节")
    padding = reader.trailing_bits()
    if "1" in padding:
        raise CodecError("位流填充位必须为零")
    return bytes(out)


def decompress(payload: bytes | bytearray | memoryview) -> bytes:
    """Decode a raw stream produced by :func:`compress` (block CRCs verified)."""
    data = bytes(payload)
    pos = 0
    out = bytearray()
    while pos < len(data):
        method_id = data[pos]
        pos += 1
        out_len, pos = decode_uvarint(data, pos)
        payload_len, pos = decode_uvarint(data, pos)
        if pos + 4 > len(data):
            raise CodecError("块头被截断")
        expected_crc = int.from_bytes(data[pos : pos + 4], "little")
        pos += 4
        if payload_len > len(data) - pos:
            raise CodecError("块负载被截断")
        block_payload = data[pos : pos + payload_len]
        pos += payload_len
        block = _decode_payload(method_id, out_len, block_payload)
        if zlib.crc32(block) & 0xFFFFFFFF != expected_crc:
            raise CodecError(f"第 {len(out)} 字节处的块 CRC32 校验失败")
        out.extend(block)
    return bytes(out)
