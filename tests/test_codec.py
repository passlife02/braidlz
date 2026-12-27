from __future__ import annotations

import random
import unittest

from braidlz.codec import (
    METHODS,
    _decode_payload,
    _encode_candidate,
    compress,
    compress_bytes,
    decompress,
)
from braidlz.corpus import make_corpus
from braidlz.errors import CodecError
from braidlz.lz import (
    DIST_BASE,
    DIST_EXTRA,
    EFFORTS,
    LEN_BASE,
    LEN_EXTRA,
    MAX_MATCH,
    WINDOW,
    distance_code,
    expand_tokens,
    length_code,
    tokenize_lz,
    tokenize_rle,
)


class ParsingTests(unittest.TestCase):
    def test_length_slots_cover_every_length_once(self) -> None:
        for length in range(3, MAX_MATCH + 1):
            slot = length_code(length)
            self.assertTrue(LEN_BASE[slot] <= length <= LEN_BASE[slot] + (1 << LEN_EXTRA[slot]) - 1)
        self.assertEqual(length_code(10), length_code(10))
        self.assertEqual(length_code(258), 28)
        with self.assertRaises(ValueError):
            length_code(2)
        with self.assertRaises(ValueError):
            length_code(259)

    def test_distance_slots_cover_the_entire_window(self) -> None:
        for distance in range(1, WINDOW + 1):
            slot = distance_code(distance)
            self.assertTrue(DIST_BASE[slot] <= distance < DIST_BASE[slot] + (1 << DIST_EXTRA[slot]))
        with self.assertRaises(ValueError):
            distance_code(0)
        with self.assertRaises(ValueError):
            distance_code(WINDOW + 1)

    def test_rle_tokens_expand_for_short_and_split_runs(self) -> None:
        for length in (1, 2, 3, 4, 5, 257, 258, 259, 260, 261, 262, 515, 516, 517, 1000):
            data = b"x" + b"a" * length + b"yz"
            tokens = tokenize_rle(data)
            self.assertTrue(all(t[0] in ("lit", "run") for t in tokens))
            self.assertTrue(all(4 <= t[2] <= 258 for t in tokens if t[0] == "run"))
            self.assertEqual(expand_tokens(tokens), data)

    def test_lz_tokens_expand_for_every_effort_and_edge_content(self) -> None:
        rng = random.Random(11)
        samples = [
            b"",
            b"a",
            b"abcabcabcabcabcabc",
            b"a" * 600,
            bytes(range(256)) * 8,
            b"banana bandana abracadabra " * 70,
            bytes(rng.randrange(5) for _ in range(1500)),
        ]
        for effort in EFFORTS:
            for data in samples:
                tokens = tokenize_lz(data, effort)
                self.assertEqual(expand_tokens(tokens, len(data)), data)
                produced = 0
                for token in tokens:
                    if token[0] == "match":
                        self.assertTrue(3 <= token[1] <= 258)
                        self.assertTrue(1 <= token[2] <= WINDOW)
                        self.assertLessEqual(token[2], produced)
                        produced += token[1]
                    elif token[0] == "run":
                        produced += token[2]
                    else:
                        produced += 1
                self.assertEqual(produced, len(data))

    def test_overlapping_back_reference(self) -> None:
        self.assertEqual(expand_tokens([("lit", ord("a")), ("lit", ord("b")), ("match", 8, 2)]), b"ababababab")


class RoundTripTests(unittest.TestCase):
    def test_empty_and_tiny_inputs(self) -> None:
        for data in (b"", b"\x00", b"\xff", b"abc"):
            result = compress(data, block_size=64)
            self.assertEqual(decompress(result.payload), data)
            self.assertEqual(result.original_size, len(data))
            self.assertEqual(result.compressed_size, len(result.payload))
        empty = compress(b"")
        self.assertEqual(empty.payload, b"")
        self.assertEqual(empty.blocks, [])

    def test_random_binary_round_trip_across_block_sizes_and_efforts(self) -> None:
        rng = random.Random(123456)
        cases = {
            "random": bytes(rng.randrange(256) for _ in range(1500)),
            "low-entropy": bytes(rng.randrange(4) for _ in range(2500)),
            "long-runs": b"A" * 1200 + b"B" * 600 + b"A" * 900,
            "text": ("Braid the bits; unwind the truth.\n" * 90).encode(),
        }
        for name, data in cases.items():
            for effort in EFFORTS:
                for block_size in (64, 257, 1024, 32768):
                    with self.subTest(name=name, effort=effort, block_size=block_size):
                        result = compress(data, block_size=block_size, effort=effort)
                        self.assertEqual(decompress(result.payload), data)
                        self.assertEqual(result.compressed_size, len(result.payload))
                        self.assertTrue(all(block.input_size <= block_size for block in result.blocks))
                        self.assertEqual(sum(block.input_size for block in result.blocks), len(data))

    def test_each_method_has_a_direct_round_trip(self) -> None:
        samples = {
            "STORE": bytes(range(64)),
            "HUFF": b"A" * 4 + b"B" * 2 + b"C" * 1 + b"AB" * 10,
            "RLE": b"A" * 30 + b"B" * 20 + b"x" * 8 + b"y" * 8,
            "LZ": b"the quick brown fox jumps over the lazy dog. " * 12,
        }
        for method in METHODS:
            with self.subTest(method=method):
                data = samples[method]
                encoded = _encode_candidate(method, data, "balanced")
                decoded = _decode_payload(encoded.method_id, len(data), encoded.payload)
                self.assertEqual(decoded, data)

    def test_single_symbol_huffman_and_rle_tables(self) -> None:
        for amount in (1, 7, 100, 1000):
            data = b"\x00" * amount
            huff = _encode_candidate("HUFF", data, "balanced")
            rle = _encode_candidate("RLE", data, "balanced")
            lz = _encode_candidate("LZ", data, "balanced")
            self.assertEqual(_decode_payload(1, len(data), huff.payload), data)
            self.assertEqual(_decode_payload(2, len(data), rle.payload), data)
            self.assertEqual(_decode_payload(3, len(data), lz.payload), data)

    def test_public_benchmark_corpus_hits_all_four_methods(self) -> None:
        chosen: set[str] = set()
        for name, data in make_corpus().items():
            result = compress(data, block_size=2048, effort="balanced")
            self.assertEqual(decompress(result.payload), data, name)
            chosen.update(block.method for block in result.blocks)
            for block in result.blocks:
                self.assertEqual(block.output_size, min(block.candidate_sizes.values()))
                self.assertEqual(block.method, min(METHODS, key=lambda method: (block.candidate_sizes[method], METHODS.index(method))))
        self.assertEqual(chosen, set(METHODS))

    def test_deterministic_output(self) -> None:
        data = make_corpus()["prose"]
        a = compress(data, block_size=1024, effort="balanced")
        b = compress(data, block_size=1024, effort="balanced")
        self.assertEqual(a.payload, b.payload)
        self.assertEqual(a.to_dict(), b.to_dict())
        self.assertEqual(compress_bytes(data, block_size=1024), a.payload)

    def test_effort_smaller_candidates_on_repetitive_text(self) -> None:
        data = (b"weaving a lens into a graph; " * 400) + make_corpus()["prose"][:3000]
        sizes = {e: compress(data, block_size=4096, effort=e).compressed_size for e in EFFORTS}
        # More search effort should not have a smaller search space on this fixed parse.
        self.assertLessEqual(sizes["intense"], sizes["balanced"])
        self.assertLessEqual(sizes["balanced"], sizes["fast"])

    def test_compression_limits_and_types(self) -> None:
        with self.assertRaises(ValueError):
            compress(b"x", block_size=0)
        with self.assertRaises(ValueError):
            compress(b"x", block_size=10_000_000)
        with self.assertRaises(ValueError):
            compress(b"x", effort="ultra")
        with self.assertRaises(TypeError):
            compress("not bytes")  # type: ignore[arg-type]


class TraceTests(unittest.TestCase):
    def test_trace_ledger_is_consistent_for_every_method(self) -> None:
        seen: set[str] = set()
        for data in make_corpus().values():
            result = compress(data, block_size=2048, effort="balanced", trace=True)
            self.assertIsNotNone(result.traces)
            assert result.traces is not None
            self.assertEqual(len(result.traces), len(result.blocks))
            for block, trace in zip(result.blocks, result.traces):
                seen.add(trace["method"])
                self.assertEqual(trace["method"], block.method)
                self.assertEqual(trace["output_size"], block.output_size)
                self.assertEqual(trace["candidate_sizes"], block.candidate_sizes)
                self.assertEqual(trace["payload_size"], block.payload_size)
                self.assertEqual(trace["header_size"], block.header_size)
                self.assertEqual(trace["saved"], block.input_size - block.output_size)
                tokens = trace["tokens"]
                self.assertTrue(tokens)
                self.assertEqual(tokens[0]["start"], 0)
                self.assertEqual(tokens[-1]["end"], block.input_size)
                for previous, current in zip(tokens, tokens[1:]):
                    self.assertEqual(previous["end"], current["start"])
                if trace["method"] == "STORE":
                    self.assertEqual(len(tokens), 1)
                    self.assertEqual(tokens[0]["kind"], "store")
                    self.assertEqual(tokens[0]["byte_length"], block.input_size)
                    continue
                self.assertEqual(sum(token["total_bits"] for token in tokens), trace["bitstream_bits"])
                cursor = 0
                for token in tokens:
                    self.assertEqual(token["bit_start"], cursor)
                    cursor = token["bit_end"]
                    widths = [len(field["bits"]) for field in token["fields"]]
                    self.assertEqual(sum(widths), token["total_bits"])
                    self.assertTrue(all(set(field["bits"]) <= {"0", "1"} for field in token["fields"]))
                    for field in token["fields"]:
                        self.assertEqual(int(field["bits"], 2), field["value"])
                        self.assertEqual(len(field["bits"]), field["width"])
                self.assertEqual(cursor, trace["bitstream_bits"])
                self.assertTrue(0 < trace["table_size"] < block.payload_size)
                self.assertEqual(trace["table_size"] + trace["bitstream_bytes"], block.payload_size)
                self.assertEqual(len(trace["symbols"]), min(12, trace["symbol_count"]))
                self.assertTrue(all(symbol["length"] == len(symbol["code"]) for symbol in trace["symbols"]))
                self.assertGreater(trace["symbol_count"], 0)
                if trace["method"] == "LZ":
                    self.assertTrue(any(token["kind"] == "match" for token in tokens) or trace["symbol_count"] > 0)
        self.assertEqual(seen, set(METHODS))

    def test_trace_does_not_change_payload(self) -> None:
        data = make_corpus()["source"]
        plain = compress(data, block_size=2048)
        traced = compress(data, block_size=2048, trace=True)
        self.assertEqual(plain.payload, traced.payload)
        self.assertIsNone(plain.traces)

    def test_serialized_result_contains_expected_fields(self) -> None:
        result = compress(b"hello hello hello", block_size=16, trace=True)
        record = result.to_dict(include_traces=True)
        self.assertEqual(record["original_size"], 17)
        self.assertEqual(record["compressed_size"], len(result.payload))
        self.assertEqual(len(record["blocks"]), 2)
        self.assertEqual(len(record["traces"]), 2)
        self.assertIn("candidate_sizes", record["blocks"][0])
        self.assertIn("tokens", record["traces"][0])


class CorruptionTests(unittest.TestCase):
    def test_payload_bit_flip_is_detected(self) -> None:
        data = make_corpus()["prose"][:1000]
        payload = bytearray(compress(data, block_size=512).payload)
        payload[-1] ^= 0x01
        with self.assertRaises(CodecError):
            decompress(payload)

    def test_store_block_crc(self) -> None:
        data = bytes(range(64))
        payload = bytearray(compress(data, block_size=1024).payload)
        # Find the literal payload inside STORE framing and flip one byte.
        position = payload.find(data)
        self.assertGreater(position, 0)
        payload[position + 8] ^= 0x80
        with self.assertRaisesRegex(CodecError, "CRC32"):
            decompress(payload)

    def test_truncation_and_trailing_garbage(self) -> None:
        payload = compress(make_corpus()["base64"][:700], block_size=500).payload
        for cut in (1, 2, 3, 5, 11, len(payload) // 2, len(payload) - 1):
            with self.subTest(cut=cut), self.assertRaises(CodecError):
                decompress(payload[:cut])
        with self.assertRaises(CodecError):
            decompress(payload + b"\x00")

    def test_unknown_method_rejected(self) -> None:
        payload = bytearray(compress(b"hello", block_size=64).payload)
        payload[0] = 99
        with self.assertRaisesRegex(CodecError, "未知压缩方法"):
            decompress(payload)

    def test_truncated_huffman_table_rejected(self) -> None:
        with self.assertRaises(CodecError):
            _decode_payload(1, 10, b"\x00" * 5)
        with self.assertRaises(CodecError):
            _decode_payload(3, 10, b"\x00" * 20)

    def test_invalid_declared_output_length(self) -> None:
        with self.assertRaises(CodecError):
            _decode_payload(0, 10, b"short")
        with self.assertRaises(CodecError):
            _decode_payload(0, -1, b"")


if __name__ == "__main__":
    unittest.main()
