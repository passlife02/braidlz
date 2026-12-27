from __future__ import annotations

import random
import unittest

from braidlz.bitio import BitReader, BitWriter
from braidlz.errors import CodecError
from braidlz.huffman import (
    HuffmanDecoder,
    build_code_lengths,
    canonical_codes,
    pack_lengths,
    unpack_lengths,
)


class BitIoTests(unittest.TestCase):
    def test_mixed_width_fields_round_trip_msb_first(self) -> None:
        fields = [(0, 1), (5, 3), (0, 0), (255, 8), (1, 1), (4095, 12), (0, 7), (42, 6)]
        writer = BitWriter()
        for value, bits in fields:
            writer.write(value, bits)
        self.assertEqual(writer.bit_length, sum(width for _, width in fields))
        payload = writer.finish()
        self.assertEqual(len(payload), (writer.bit_length + 7) // 8)
        reader = BitReader(payload)
        for value, bits in fields:
            self.assertEqual(reader.read(bits), value)
        self.assertEqual(reader.trailing_bits(), "0" * (len(payload) * 8 - writer.bit_length))
        self.assertEqual(reader.bits_left, 0)

    def test_first_written_bit_is_most_significant_bit(self) -> None:
        writer = BitWriter()
        writer.write(0b101, 3)
        writer.write(0b11, 2)
        self.assertEqual(writer.finish(), bytes([0b10111000]))

    def test_truncated_read_is_an_error(self) -> None:
        reader = BitReader(b"\x80")
        self.assertEqual(reader.read(1), 1)
        with self.assertRaises(CodecError):
            reader.read(8)

    def test_writer_rejects_out_of_range_fields(self) -> None:
        with self.assertRaises(ValueError):
            BitWriter().write(8, 3)
        with self.assertRaises(ValueError):
            BitWriter().write(-1, 3)
        with self.assertRaises(ValueError):
            BitWriter().write(1, -1)


class HuffmanTests(unittest.TestCase):
    def _assert_full_tree(self, lengths: list[int]) -> None:
        self.assertLessEqual(max(lengths, default=0), 15)
        longest = max(lengths, default=0)
        if sum(1 for length in lengths if length) > 1:
            self.assertEqual(sum(1 << (longest - length) for length in lengths if length), 1 << longest)

    def test_two_symbols_get_one_bit_each(self) -> None:
        lengths = build_code_lengths([10, 0, 5])
        self.assertEqual(lengths, [1, 0, 1])
        self.assertEqual(canonical_codes(lengths), [0, 0, 1])

    def test_single_symbol_uses_zero_bit_code(self) -> None:
        lengths = build_code_lengths([0, 17, 0])
        self.assertEqual(lengths, [0, 1, 0])
        self.assertEqual(canonical_codes(lengths), [0, 0, 0])
        writer = BitWriter()
        writer.write(0, 1)
        writer.write(0, 1)
        reader = BitReader(writer.finish())
        decoder = HuffmanDecoder(lengths)
        self.assertEqual([decoder.read_symbol(reader), decoder.read_symbol(reader)], [1, 1])

    def test_pathological_fibonacci_histogram_is_capped_at_15_bits(self) -> None:
        # A pure Huffman tree on this distribution is deeper than DEFLATE allows.
        frequencies = [1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233, 377, 610, 987, 1597, 2584, 4181]
        lengths = build_code_lengths(frequencies)
        self._assert_full_tree(lengths)
        self.assertTrue(all(length > 0 for length in lengths))

    def test_random_histograms_produce_complete_trees(self) -> None:
        rng = random.Random(20261227)
        for trial in range(100):
            count = rng.randint(1, 50)
            freqs = [0] * 50
            for index in range(count):
                freqs[index] = rng.choice([0, 1, 1, 2, 5, 20, 1000, 10**9])
            if not any(freqs):
                freqs[0] = 1
            lengths = build_code_lengths(freqs)
            self._assert_full_tree(lengths)
            codes = canonical_codes(lengths)
            words = [format(code, f"0{length}b") for code, length in zip(codes, lengths) if length]
            self.assertEqual(len(words), len(set(words)), f"trial {trial}")
            self.assertFalse(any(a != b and b.startswith(a) for a in words for b in words if len(a) <= len(b)), f"trial {trial}")
            stream = BitWriter()
            chosen = [index for index, length in enumerate(lengths) if length]
            sequence = [rng.choice(chosen) for _ in range(300)]
            for symbol in sequence:
                stream.write(codes[symbol], lengths[symbol])
            reader = BitReader(stream.finish())
            decoder = HuffmanDecoder(lengths)
            self.assertEqual([decoder.read_symbol(reader) for _ in sequence], sequence)

    def test_canonical_codes_are_sorted_by_length_then_symbol(self) -> None:
        lengths = [2, 0, 2, 1]
        self.assertEqual(canonical_codes(lengths), [0b10, 0, 0b11, 0])
        # Longer symbols follow shorter ones in canonical numeric order.
        lengths = [2, 0, 2, 2, 3, 3]
        self.assertEqual(canonical_codes(lengths), [0b00, 0, 0b01, 0b10, 0b110, 0b111])

    def test_nibble_table_round_trip(self) -> None:
        lengths = [0, 1, 15, 2, 9, 14, 0, 7, 4]
        self.assertEqual(unpack_lengths(pack_lengths(lengths), len(lengths)), lengths)
        self.assertEqual(pack_lengths([15, 0, 1]), bytes([0xF0, 0x10]))

    def test_oversubscribed_code_rejected(self) -> None:
        with self.assertRaises(CodecError):
            canonical_codes([1, 1, 1])

    def test_negative_frequency_rejected(self) -> None:
        with self.assertRaises(ValueError):
            build_code_lengths([-1, 2])


if __name__ == "__main__":
    unittest.main()
